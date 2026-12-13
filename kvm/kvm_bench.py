"""p7: memory snapshot vs file-diff checkpoint on the same KVM host.

Runs against a local Jasmine daemon (Firecracker microVMs). For each workload,
one sandbox runs an agent-like step, then is checkpointed both ways:

  memory path  Jasmine pause (Firecracker Diff snapshot of dirty pages, merged
               onto a reflink of the base memory) -> resume -> first exec.
  diff path    in-guest tar.gz of files newer than a marker + cwd -> host.
               Restore = take a sandbox (fresh create, or a pre-warmed one from
               a pool) -> write the tarball -> extract -> first exec.

Every diff restore is checked file by file (sha256) against the original.
Usage: python3 kvm_bench.py --trials 20 --log /tmp/jasmined.log --out kvm.json
"""
import argparse, json, re, statistics, time

from jasmine_sdk import Jasmine

WORKLOADS = {
    # file count and gzip size match p5's p50 / p90 / p99 checkpoints
    "p50 (6 files, 11 KB)": (6, 11_000),
    "p90 (31 files, 229 KB)": (31, 229_000),
    "p99 (135 files, 12 MB)": (135, 12_400_000),
    "pip install requests": None,
}

PRUNE = r"\( -path /proc -o -path /sys -o -path /dev -o -path /run -o -path /tmp/.mark -o -path /tmp/ckpt.tgz \) -prune"
LIST = f"find / -xdev {PRUNE} -o -newer /tmp/.mark \\( -type f -o -type l \\) -print"
LISTF = f"find / -xdev {PRUNE} -o -newer /tmp/.mark -type f -print"
CKPT = (f"cd / && {LIST} | tar -czf /tmp/ckpt.tgz --no-recursion -T - 2>/dev/null; "
        "printf '%s' \"$PWD\"")


def step(sbx, wl):
    if wl is None:
        r = sbx.exec("mkdir -p /work && cd /work && pip install -q --no-cache-dir --disable-pip-version-check requests "
                     "&& printf 'import requests\\nprint(requests.__version__)\\n' > main.py && python3 main.py",
                     timeout_ms=180_000)
    else:
        n, size = wl
        r = sbx.exec(f"mkdir -p /work && python3 -c \"import os\nfor i in range({n}):\n"
                     f"  open(f'/work/f{{i}}.bin','wb').write(os.urandom({size // n}))\"")
    assert r.ok, r.stderr[-500:]


def manifest(sbx, paths):
    r = sbx.exec("cd / && sha256sum " + " ".join(paths) if paths else "true")
    return r.stdout


def diff_alloc(log, sid):
    vals = [int(m.group(1)) for line in open(log, errors="replace")
            if sid in line and "diff snapshot" in line
            for m in [re.search(r"diff_alloc=(\d+)", re.sub(r"\x1b\[[0-9;]*m", "", line))] if m]
    return vals[-1] if vals else None


def ms(t0):
    return round((time.perf_counter() - t0) * 1000, 2)


def trial(j, wl, log):
    out = {}
    t0 = time.perf_counter(); s = j.create(); out["create_ms"] = ms(t0)
    s.exec("touch /tmp/.mark && sleep 0.05")
    step(s, wl)
    # ---- diff checkpoint ----
    t0 = time.perf_counter()
    cwd = s.exec(CKPT).stdout
    blob = s.read_file("/tmp/ckpt.tgz")
    out["diff_ckpt_ms"] = ms(t0)
    out["diff_bytes"] = len(blob)
    paths = [p for p in s.exec(f"cd / && {LISTF}").stdout.split() if p]
    out["diff_files"] = len(paths)
    want = manifest(s, paths)
    # ---- memory checkpoint (same sandbox, same state) ----
    t0 = time.perf_counter(); s.pause(); out["mem_pause_ms"] = ms(t0)
    out["mem_dirty_bytes"] = diff_alloc(log, s.id)
    t0 = time.perf_counter(); s.resume(); out["mem_resume_ms"] = ms(t0)
    s.exec("true"); out["mem_resume_exec_ms"] = ms(t0)
    s.delete()
    # ---- diff restore into a fresh sandbox ----
    t0 = time.perf_counter()
    s2 = j.create()
    s2.write_file("/tmp/ckpt.tgz", blob)
    s2.exec("tar -xzf /tmp/ckpt.tgz -C / && rm /tmp/ckpt.tgz", cwd="/")
    s2.exec("true", cwd=cwd or "/")
    out["diff_restore_fresh_ms"] = ms(t0)
    out["diff_identical"] = manifest(s2, paths) == want
    s2.delete()
    # ---- diff restore into a pre-warmed pool sandbox ----
    s3 = j.create(); s3.exec("true")
    t0 = time.perf_counter()
    s3.write_file("/tmp/ckpt.tgz", blob)
    s3.exec("tar -xzf /tmp/ckpt.tgz -C / && rm /tmp/ckpt.tgz", cwd="/")
    s3.exec("true", cwd=cwd or "/")
    out["diff_restore_pool_ms"] = ms(t0)
    s3.delete()
    return out


def summarize(rows):
    keys = [k for k in rows[0] if isinstance(rows[0][k], (int, float)) and not isinstance(rows[0][k], bool)]
    s = {}
    for k in keys:
        xs = sorted(r[k] for r in rows if r[k] is not None)
        if xs:
            s[k] = {"p50": statistics.median(xs), "p90": xs[min(len(xs) - 1, int(len(xs) * 0.9))], "n": len(xs)}
    s["identical"] = f"{sum(r['diff_identical'] for r in rows)}/{len(rows)}"
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=20)
    ap.add_argument("--log", default="/tmp/jasmined.log")
    ap.add_argument("--out", default="kvm.json")
    a = ap.parse_args()
    j = Jasmine()
    for _ in range(3):  # warm up
        x = j.create(); x.exec("true"); x.delete()
    res = {}
    for name, wl in WORKLOADS.items():
        rows = [trial(j, wl, a.log) for _ in range(a.trials)]
        res[name] = {"summary": summarize(rows), "rows": rows}
        print(name, json.dumps(res[name]["summary"]), flush=True)
    json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
