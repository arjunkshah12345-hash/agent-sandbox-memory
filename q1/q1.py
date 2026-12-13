"""q1: workload characterization + cross-agent execution memoization (H1).

Streams every trajectory in nebius/SWE-rebench-openhands-trajectories and
nebius/SWE-agent-trajectories. No replay: uses the recorded tool outputs.
Pre-registration: research/registry/H1_memoization.md
"""
import collections, hashlib, json, random, re, sys, time
import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download

random.seed(0)
T0 = time.time()
def log(*a): print(f"[{time.time()-T0:7.0f}s]", *a, flush=True)

# ---------------- command classification ----------------
Q = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?.*?\n.*?\n\1\b", re.S)
SAFE_REDIR = re.compile(r"\d?>&\d|&?\d?>>?\s*/dev/null")
RO = set("""ls cat head tail grep egrep fgrep rg find wc pwd echo printf tree which file stat du df sort uniq cut awk sed
nl less more diff cmp basename dirname realpath readlink true false history date id whoami uname type test [ env printenv
hostname tr column xxd od hexdump md5sum sha256sum sha1sum jq yq locate whereis apropos man help ps top free uptime nproc
lsof netstat ss sleep clear set""".split())
GIT_RO = set("status log diff show branch grep ls-files blame rev-parse describe shortlog remote config tag reflog ls-tree cat-file stash-list".split())
PY_RO = re.compile(r"^(python3?|pip3?)\s+(--version|-V|list|show|freeze|-c\s+''\s*$)")

def segs(c):
    return [s.strip() for s in re.split(r"&&|\|\||;|\||\n", c) if s.strip()]

def classify_shell(cmd):
    """-> (kind, cd_target). kind in ro | mut | interrupt | input"""
    if re.match(r"^\s*(C-c|C-d|C-z)\s*$", cmd): return "interrupt", None
    c = HEREDOC.sub(" HEREDOC ", cmd)
    c = Q.sub("''", c)
    cd = None
    if ">" in SAFE_REDIR.sub("", c): return "mut", None
    for s in segs(c):
        w = s.split()
        while w and re.match(r"^\w+=", w[0]): w = w[1:]          # VAR=x cmd
        while w and w[0] in ("sudo", "time", "timeout", "nice", "command", "builtin"):
            w = w[2:] if w[0] == "timeout" and len(w) > 1 else w[1:]
        if not w: continue
        p = w[0].split("/")[-1]
        if p == "cd": cd = w[1] if len(w) > 1 else "~"; continue
        if p == "git" and len(w) > 1 and w[1] in GIT_RO and not (w[1] in ("branch", "tag", "remote", "config", "stash") and len(w) > 2 and not w[2].startswith("-")): continue
        if p == "sed" and any(x.startswith("-i") or x == "--in-place" for x in w[1:]): return "mut", None
        if p == "find" and any(x in ("-delete", "-exec", "-execdir", "-ok", "-fprint") for x in w): return "mut", None
        if p == "awk" and "system" in s: return "mut", None
        if p in RO: continue
        if PY_RO.match(" ".join(w)): continue
        return "mut", None
    return "ro", cd

def shell_category(cmd):
    c = cmd
    if re.search(r"\b(pytest|py\.test|nosetests|tox|unittest|manage\.py\s+test|nox)\b", c): return "test"
    if re.search(r"\b(pip3?|conda|apt(-get)?|npm|yarn|poetry|uv)\s+(install|add|update|upgrade)\b", c): return "install"
    if re.search(r"\bpython3?\b", c): return "python"
    if re.search(r"\bgit\b", c): return "git"
    if re.search(r"\b(sed\s+-i|mv|rm|cp|mkdir|touch|chmod|ln|tee|patch)\b|>", c): return "fs"
    return "other"

# ---------------- output normalization ----------------
NORM = [
    (re.compile(r"\x1b\[[0-9;]*[a-zA-Z]"), ""),
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "0xX"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?\S*"), "DATE"),
    (re.compile(r"\b\d{1,2}:\d{2}(:\d{2})?\b"), "TIME"),
    (re.compile(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b.*?\b\d{4}\b"), "DATE"),
    (re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d+\s+(\d{4}|\d\d:\d\d)"), "DATE"),
    (re.compile(r"\d+(\.\d+)?\s?(ms|s|sec|secs|seconds|minutes|min)\b"), "DUR"),
    (re.compile(r"/tmp/[\w./-]+"), "/tmp/X"),
    (re.compile(r"\b(pid|PID|process)\s*[=:]?\s*\d+"), "PID"),
    (re.compile(r"\b[0-9a-f]{7,64}\b"), "HASH"),
    (re.compile(r"\d+(\.\d+)?\s?[kKMG]i?B(/s)?"), "SIZE"),
    (re.compile(r"\[\d+\]\s*\d+"), "[J] P"),
    (re.compile(r"[ \t]+"), " "),
]
def norm(s):
    s = (s or "")[:50000]
    for r, t in NORM: s = r.sub(t, s)
    return s.strip()
def h(*parts):
    m = hashlib.blake2b(digest_size=12)
    for p in parts: m.update(p.encode("utf-8", "replace")); m.update(b"\x00")
    return m.digest()

# ---------------- per-run processing ----------------
def split_of(iid): return "dev" if int(hashlib.sha1(iid.encode()).hexdigest(), 16) % 2 == 0 else "eval"

STATS = {}
def S(fw): return STATS.setdefault(fw, dict(runs=0, calls=collections.Counter(), cats=collections.Counter(),
    steps_hist=collections.Counter(), mut_frac=[], states_per_run=[], instances=collections.Counter(), out_bytes=collections.Counter()))

RUNS = collections.defaultdict(list)   # (fw, iid) -> list of runs; each run = list of (callkey, cat, outn_hash, outx_hash)

def process_run(fw, iid, calls):
    """calls: list of (kind, key_string, output, category)  kind in file_r, file_w, sh_ro, sh_mut, none"""
    st = S(fw); st["runs"] += 1; st["instances"][iid] += 1
    state = h(iid); cwd = ""; seq = []; nmut = 0; nstates = 1
    for kind, key, out, cat in calls:
        st["calls"][kind] += 1; st["cats"][cat] += 1
        if kind == "none": continue
        st["out_bytes"][kind] += len(out or "")
        ck = h(state.hex(), cwd, key)
        seq.append((ck, kind if kind != "sh_mut" else "sh_mut:" + cat, h(norm(out)), h(out or "")))
        if kind in ("file_w", "sh_mut"):
            state = h(state.hex(), key); nmut += 1; nstates += 1
        elif kind == "sh_ro_cd":
            pass
    n = sum(1 for c in calls if c[0] != "none")
    st["steps_hist"][min(n // 10 * 10, 300)] += 1
    if n: st["mut_frac"].append(nmut / n)
    st["states_per_run"].append(nstates)
    RUNS[(fw, iid)].append(seq)

def oh_calls(traj):
    pending = {}; out = []
    for m in traj:
        if m["role"] == "assistant" and m.get("tool_calls"):
            for tc in m["tool_calls"]:
                name = tc["function"]["name"]
                try: a = json.loads(tc["function"]["arguments"] or "{}")
                except Exception: a = {}
                pending[tc["id"]] = (name, a)
        elif m["role"] == "tool" and m.get("tool_call_id") in pending:
            name, a = pending.pop(m["tool_call_id"])
            content = m.get("content") or ""
            if isinstance(content, list): content = " ".join(x.get("text", "") for x in content if isinstance(x, dict))
            if name == "str_replace_editor":
                sub = a.get("command", "")
                key = json.dumps({k: a.get(k) for k in ("command", "path", "old_str", "new_str", "file_text", "insert_line", "view_range")}, sort_keys=True)
                out.append(("file_r" if sub == "view" else "file_w", key, content, "view" if sub == "view" else "edit"))
            elif name == "execute_bash":
                cmd = a.get("command", "") or ""
                if str(a.get("is_input", "")).lower() == "true":
                    out.append(("sh_mut", "INPUT:" + cmd, content, "input")); continue
                kind, cd = classify_shell(cmd)
                if kind == "interrupt": out.append(("sh_mut", cmd, content, "interrupt"))
                elif kind == "ro": out.append(("sh_ro", cmd, content, "ro"))
                else: out.append(("sh_mut", cmd, content, shell_category(cmd)))
            else:
                out.append(("none", name, content, "meta"))
    return out

ACT = re.compile(r"```(?:bash|sh)?\n(.*?)```", re.S)
SWE_R = re.compile(r"^\s*(open|goto|scroll_up|scroll_down|search_file|search_dir|find_file)\b")
SWE_W = re.compile(r"^\s*(edit|create|insert|append)\b")
def swe_calls(traj):
    out = []; last = None
    for m in traj:
        role = m.get("role"); text = m.get("text") or m.get("content") or ""
        if role == "ai":
            acts = ACT.findall(text)
            last = acts[-1].strip() if acts else None
        elif last is not None and role in ("user", "tool", "human"):
            cmd = last; last = None
            if re.match(r"^\s*submit\b", cmd): out.append(("none", cmd, text, "meta")); continue
            if SWE_R.match(cmd): out.append(("file_r", cmd, text, "view"))
            elif SWE_W.match(cmd): out.append(("file_w", cmd, text, "edit"))
            else:
                kind, cd = classify_shell(cmd)
                if kind == "ro": out.append(("sh_ro", cmd, text, "ro"))
                else: out.append(("sh_mut", cmd, text, shell_category(cmd)))
    return out

# ---------------- load ----------------
p = hf_hub_download("nebius/SWE-rebench-openhands-trajectories", "trajectories.parquet", repo_type="dataset")
pf = pq.ParquetFile(p); log("openhands schema", pf.schema_arrow.names)
cols = [c for c in ("instance_id", "trajectory", "resolved", "model") if c in pf.schema_arrow.names]
RESOLVED = {}
for b in pf.iter_batches(batch_size=200, columns=cols):
    d = b.to_pydict()
    for i in range(len(d["instance_id"])):
        iid = d["instance_id"][i]
        process_run("openhands", iid, oh_calls(d["trajectory"][i]))
log("openhands done", STATS["openhands"]["runs"])

first = True
for i in range(12):
    p = hf_hub_download("nebius/SWE-agent-trajectories", f"data/train-{i:05d}-of-00012.parquet", repo_type="dataset")
    pf = pq.ParquetFile(p)
    if first: log("swe-agent schema", pf.schema_arrow.names); first = False
    names = pf.schema_arrow.names
    idc = "instance_id" if "instance_id" in names else names[0]
    for b in pf.iter_batches(batch_size=200, columns=[idc, "trajectory"]):
        d = b.to_pydict()
        for j in range(len(d[idc])):
            process_run("sweagent", str(d[idc][j]), swe_calls(d["trajectory"][j]))
    log("swe-agent shard", i, STATS["sweagent"]["runs"])

# ---------------- memoization analysis ----------------
def analyze(runs_by_inst, order_seed=0):
    """Online cache across all runs of each instance, in a random order. Returns counters per kind."""
    rnd = random.Random(order_seed)
    tot = collections.Counter(); hit = collections.Counter(); ok_n = collections.Counter(); ok_x = collections.Counter()
    for (fw, iid), runs in runs_by_inst:
        runs = runs[:]; rnd.shuffle(runs)
        seen = {}
        for r_idx, seq in enumerate(runs):
            mine = {}
            for ck, kind, on, ox in seq:
                base = kind.split(":")[0]
                tot[base] += 1; tot["all"] += 1
                if ck in seen and seen[ck][0] != r_idx:
                    hit[base] += 1; hit["all"] += 1
                    if seen[ck][1] == on: ok_n[base] += 1; ok_n["all"] += 1
                    if seen[ck][2] == ox: ok_x[base] += 1; ok_x["all"] += 1
                if ck not in seen: mine[ck] = (r_idx, on, ox)
            for k, v in mine.items(): seen.setdefault(k, v)
    return tot, hit, ok_n, ok_x

RES = {"stats": {}, "memo": {}, "scaling": {}}
for fw, st in STATS.items():
    mf = sorted(st["mut_frac"]); sp = sorted(st["states_per_run"])
    inst = st["instances"]
    RES["stats"][fw] = dict(runs=st["runs"], n_instances=len(inst),
        runs_per_instance=dict(p50=sorted(inst.values())[len(inst)//2], max=max(inst.values()), mean=st["runs"]/len(inst)),
        calls=dict(st["calls"]), categories=dict(st["cats"]), steps_hist=dict(sorted(st["steps_hist"].items())),
        mut_frac=dict(p10=mf[len(mf)//10], p50=mf[len(mf)//2], p90=mf[int(len(mf)*.9)]),
        states_per_run=dict(p50=sp[len(sp)//2], p90=sp[int(len(sp)*.9)]), out_bytes=dict(st["out_bytes"]))
    log(fw, json.dumps(RES["stats"][fw])[:1500])

for fw in STATS:
    for split in ("dev", "eval"):
        items = [(k, v) for k, v in RUNS.items() if k[0] == fw and split_of(k[1]) == split]
        tot, hit, okn, okx = analyze(items)
        RES["memo"][f"{fw}/{split}"] = {k: dict(calls=tot[k], hits=hit[k], hit_rate=hit[k]/max(1, tot[k]),
            correct_norm=okn[k]/max(1, hit[k]), correct_exact=okx[k]/max(1, hit[k])) for k in tot}
        log("memo", fw, split, json.dumps(RES["memo"][f"{fw}/{split}"]["all"]))

# scaling: hit rate vs k rollouts per task, instances with >= 32 runs
for fw in STATS:
    big = [(k, v) for k, v in RUNS.items() if k[0] == fw and len(v) >= 32]
    RES["scaling"][fw] = {"n_instances": len(big)}
    for k_ in (2, 4, 8, 16, 32):
        per_inst = []
        for (key, runs) in big:
            rates = []
            for draw in range(10):
                rnd = random.Random(hash((key, k_, draw)) & 0xffffffff)
                sub = rnd.sample(runs, k_)
                tot, hit, okn, _ = analyze([(key, sub)], order_seed=draw)
                rates.append((hit["all"] / max(1, tot["all"]), okn["all"] / max(1, hit["all"]) if hit["all"] else None))
            per_inst.append((sum(r[0] for r in rates) / len(rates),
                             [r[1] for r in rates if r[1] is not None]))
        hr = [x[0] for x in per_inst]
        boots = []
        for b in range(1000):
            s = [hr[random.randrange(len(hr))] for _ in hr]; boots.append(sum(s) / len(s))
        boots.sort()
        cor = [c for x in per_inst for c in x[1]]
        RES["scaling"][fw][str(k_)] = dict(hit_rate=sum(hr)/max(1, len(hr)), ci95=[boots[25], boots[974]] if hr else None,
                                           correct_norm=sum(cor)/max(1, len(cor)))
        log("scaling", fw, k_, json.dumps(RES["scaling"][fw][str(k_)]))

# examples of incorrect hits (dev only) for normalizer inspection
json.dump(RES, open("/kaggle/working/q1.json", "w"), indent=1)
log("done")
