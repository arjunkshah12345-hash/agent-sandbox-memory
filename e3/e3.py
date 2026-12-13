"""E3: observational (read-set-validated) memoization of agent tool calls vs history-keyed (TVCache-style).

Real execution of recorded OpenHands tool calls (SWE-rebench tasks) in fresh copies of each task's
base environment. Every bash call runs under strace; each call's read set and write set are recorded.
Shadow evaluation: before executing a call we check whether a cached entry would be valid, then execute
anyway to get ground truth. Pre-registration: research/registry/H2_observational_memo.md
"""
import os
os.environ["HF_HOME"] = "/var/hf"; os.environ["UV_CACHE_DIR"] = "/var/uvcache"
import ast, collections, hashlib, json, random, re, shutil, signal, subprocess as sp, sys, time
import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download

T0 = time.time(); BUDGET = float(os.environ.get("BUDGET_H", "10.6")) * 3600
REPOS = int(os.environ.get("REPOS", "6")); TASKS_PER_REPO = int(os.environ.get("TPR", "3")); RUNS_PER_TASK = int(os.environ.get("RPT", "4"))
MAX_CALLS = 120
def log(*a): print(f"[{time.time()-T0:6.0f}s]", *a, flush=True)
sp.run("pip install -q uv; apt-get install -y -q strace rsync >/dev/null 2>&1", shell=True)
log("strace:", sp.run("strace -V | head -1", shell=True, capture_output=True, text=True).stdout.strip())

# ---------------- task selection ----------------
meta = {}
for f in ["data/test-00000-of-00002.parquet", "data/test-00001-of-00002.parquet"]:
    p = hf_hub_download("nebius/SWE-rebench", f, repo_type="dataset")
    for r in pq.read_table(p, columns=["instance_id", "repo", "base_commit", "install_config"]).to_pylist(): meta[r["instance_id"]] = r
TP = hf_hub_download("nebius/SWE-rebench-openhands-trajectories", "trajectories.parquet", repo_type="dataset")
cnt = collections.Counter()
for b in pq.ParquetFile(TP).iter_batches(batch_size=5000, columns=["instance_id"]):
    for iid in b.column(0).to_pylist():
        if iid in meta: cnt[iid] += 1
def ic_of(m):
    try: ic = ast.literal_eval(m["install_config"]) if isinstance(m["install_config"], str) else m["install_config"]
    except Exception: return None
    inst = (ic or {}).get("install") or ""
    if (ic or {}).get("env_yml_path") or "conda" in inst or not inst.startswith("pip install"): return None
    return ic
by_repo = collections.defaultdict(list)
for iid, c in cnt.items():
    if c >= RUNS_PER_TASK and ic_of(meta[iid]) is not None: by_repo[meta[iid]["repo"]].append(iid)
cands = sorted([r for r, v in by_repo.items() if len(v) >= TASKS_PER_REPO])
random.Random(3).shuffle(cands)
log("repos with >=%d eligible tasks:" % TASKS_PER_REPO, len(cands), "| tasks with >=%d runs:" % RUNS_PER_TASK, sum(len(v) for v in by_repo.values()))
plan = []
for repo in cands[:REPOS * 2]:
    tasks = sorted(by_repo[repo]); random.Random(repo).shuffle(tasks)
    plan.append((repo, tasks[:TASKS_PER_REPO]))
want = {t for _, ts in plan for t in ts}
runs_by = collections.defaultdict(list)
for b in pq.ParquetFile(TP).iter_batches(batch_size=500, columns=["instance_id", "trajectory"]):
    for r in b.to_pylist():
        if r["instance_id"] in want: runs_by[r["instance_id"]].append(r["trajectory"])

# ---------------- normalization (same rules as p6) ----------------
NORM = [(re.compile(rb"0x[0-9a-f]{6,}"), b"0xADDR"), (re.compile(rb"\d+\.\d+s\b"), b"Ts"), (re.compile(rb"in \d+(\.\d+)? ?(s|seconds|ms)"), b"in T"),
        (re.compile(rb"/tmp/[\w.\-/]+"), b"/tmp/X"), (re.compile(rb"\b\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d[\d.:+]*"), b"DATE"), (re.compile(rb"pid[ =]\d+", re.I), b"pid=N"),
        (re.compile(rb"DATE,\d+"), b"DATE"), (re.compile(rb"bash: line \d+:"), b"bash: line N:"),
        (re.compile(rb"\d+(\.\d+)? ?(ms|sec|seconds|s)\b"), b"T"), (re.compile(rb"pip-[\w-]+"), b"pip-X"), (re.compile(rb"\b[0-9a-f]{32,64}\b"), b"HASH"),
        (re.compile(rb"\d+(\.\d+)? ?[kMG]B/s"), b"RATE"), (re.compile(rb"PROCESS \d+"), b"PROCESS N"), (re.compile(rb"127\.0\.0\.1:\d+"), b"127.0.0.1:PORT")]
def norm(b):
    for r_, t_ in NORM: b = r_.sub(t_, b)
    return b.strip()
def H(b): return hashlib.sha256(b).hexdigest()[:24]

# ---------------- read-only classifier (for the history baseline variant) ----------------
RO_PROGS = set("""ls cat head tail grep egrep fgrep rg find wc pwd echo printf tree which file stat du df sort uniq cut awk sed
nl less more diff cmp basename dirname realpath readlink true false history date id whoami uname type test [ env printenv
hostname tr column xxd od hexdump md5sum sha256sum sha1sum jq ps free uptime nproc sleep clear""".split())
GIT_RO = set("status log diff show grep ls-files blame rev-parse describe shortlog ls-tree cat-file".split())
QQ = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\""); HD = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?.*?\n.*?\n\1\b", re.S)
SAFE = re.compile(r"\d?>&\d|&?\d?>>?\s*/dev/null")
def is_ro(cmd):
    c = QQ.sub("''", HD.sub(" HD ", cmd))
    if ">" in SAFE.sub("", c) or " HD " in c: return False
    for s in [x.strip() for x in re.split(r"&&|\|\||;|\||\n", c) if x.strip()]:
        w = s.split()
        if not w: continue
        pr = w[0].split("/")[-1]
        if pr == "git" and len(w) > 1 and w[1] in GIT_RO: continue
        if pr == "sed" and any(x.startswith("-i") for x in w[1:]): return False
        if pr == "find" and any(x in ("-delete", "-exec", "-execdir") for x in w): return False
        if pr in RO_PROGS or pr == "cd": continue
        return False
    return True

# ---------------- traced executor ----------------
WS = "/workspace/repo"; VENV = "/opt/venv"; HOME = "/home/agent"; SCR = "/tmp/agentws"
ROOTS = [WS, VENV, HOME, SCR]
IGNORE_PREFIX = ("/proc", "/sys", "/dev", "/run", "/var/st", "/var/jstate")
# Regenerable caches are excluded from read and write sets (documented assumption; output checks still apply).
IGNORE_RE = re.compile(r"/__pycache__(/|$)|\.pyc$|/\.pytest_cache(/|$)|/\.coverage|/\.mypy_cache(/|$)|/\.ruff_cache(/|$)")
def ignored(q): return q is None or q.startswith(IGNORE_PREFIX) or bool(IGNORE_RE.search(q))
SYSCALLS = "openat,open,creat,stat,lstat,newfstatat,statx,access,faccessat,faccessat2,readlink,readlinkat,getdents64,execve,connect,chdir,fchdir,unlink,unlinkat,rename,renameat,renameat2,mkdir,mkdirat,rmdir,clone,clone3,fork,vfork,truncate,symlink,symlinkat,link,linkat,utimensat,chmod,fchmodat"
LINE = re.compile(r'^(\d+)\s+(\w+)\((.*)\)\s+=\s+(-?\d+|\?)(?:\s+(\w+))?')
STR = re.compile(r'"((?:[^"\\]|\\.)*)"')

def resolve(cwd, pth):
    if not pth: return None
    q = pth if pth.startswith("/") else os.path.join(cwd, pth)
    return os.path.normpath(q)

def parse_trace(path, cwd0):
    """-> reads: dict path->kind (first observation wins), writes: set, net: bool"""
    cwd = collections.defaultdict(lambda: cwd0); reads = {}; writes = set(); net = False
    try: lines = open(path, errors="replace").read().splitlines()
    except Exception: return reads, writes, True
    for ln in lines:
        m = LINE.match(ln)
        if not m: continue
        pid, sc, args, ret, err = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
        strs = STR.findall(args)
        if sc in ("clone", "clone3", "fork", "vfork"):
            if ret.isdigit(): cwd[ret] = cwd[pid]
            continue
        if sc == "chdir" and ret == "0" and strs: cwd[pid] = resolve(cwd[pid], strs[0]); continue
        if sc == "connect":
            if ("AF_INET" in args and "127.0.0.1" not in args) or ("AF_INET6" in args and "::1" not in args): net = True
            continue
        if not strs: continue
        def rec(pth, kind):
            q = resolve(cwd[pid], pth)
            if not pth or ignored(q): return
            if q in writes: return                       # read-after-own-write is not an input
            reads.setdefault(q, kind)
        if sc in ("openat", "open", "creat"):
            fl = args
            wr = any(x in fl for x in ("O_WRONLY", "O_RDWR", "O_CREAT", "O_TRUNC", "O_APPEND")) or sc == "creat"
            pth = strs[0]
            if wr:
                if ret != "-1" and not ignored(resolve(cwd[pid], pth)): writes.add(resolve(cwd[pid], pth))
                else: rec(pth, "absent")
            elif ret == "-1": rec(pth, "absent")
            elif "O_DIRECTORY" in fl: rec(pth, "dir")
            else: rec(pth, "file")
        elif sc in ("stat", "lstat", "newfstatat", "statx", "access", "faccessat", "faccessat2", "readlink", "readlinkat"):
            pth = strs[0]
            if sc == "newfstatat" and pth == "" : continue
            rec(pth, "absent" if ret == "-1" else ("link" if "readlink" in sc else "meta"))
        elif sc == "execve":
            rec(strs[0], "absent" if ret == "-1" else "file")
        elif sc == "getdents64":
            pass  # directory was opened with O_DIRECTORY -> already recorded as "dir"
        elif sc in ("unlink", "unlinkat", "rmdir", "mkdir", "mkdirat", "truncate", "symlink", "symlinkat", "utimensat", "chmod", "fchmodat"):
            q = resolve(cwd[pid], strs[-1] if sc in ("symlink", "symlinkat") else strs[0])
            if q and not ignored(q) and ret != "-1": writes.add(q)
        elif sc in ("rename", "renameat", "renameat2", "link", "linkat"):
            for s_ in strs[:2]:
                q = resolve(cwd[pid], s_)
                if q and not ignored(q) and ret != "-1": writes.add(q)
    return reads, writes, net

def observe(path, kind, strict):
    """Current value of one read-set element."""
    try:
        if kind == "absent": return "A" if not os.path.lexists(path) else "P"
        if kind == "link": return "L" + os.readlink(path) if os.path.islink(path) else "N"
        st = os.stat(path)
        if kind == "dir" or os.path.isdir(path):
            return "D" + H("\0".join(sorted(os.listdir(path))).encode()) if kind == "dir" else "d"
        if kind == "meta":
            return f"M{st.st_mode}:{st.st_size}" + (f":{st.st_mtime_ns}" if strict else "")
        with open(path, "rb") as f: return "F" + H(f.read())
    except FileNotFoundError: return "A"
    except Exception as e: return "E" + type(e).__name__

def snap_writes(paths):
    out = {}
    for q in sorted(paths):
        try:
            if os.path.isdir(q): out[q] = "dir"
            elif os.path.lexists(q):
                with open(q, "rb") as f: out[q] = H(f.read())
            else: out[q] = "deleted"
        except Exception as e: out[q] = "E"
    return out

def run_bash(cmd, cwd, env, timeout):
    """Run one agent bash command with persistent cwd/env semantics, traced. -> dict

    Kaggle CPU containers allow strace of child processes (verified on agentvm-e3s:
    strace 6.8, nonempty read sets). If the trace file is empty after a finished
    run we treat the call as uncacheable (ptrace failure / empty observation).
    """
    os.makedirs("/var/jstate", exist_ok=True)
    for f in ("cwd", "env"):
        try: os.remove(f"/var/jstate/{f}")
        except FileNotFoundError: pass
    script = "trap 'pwd > /var/jstate/cwd; env -0 > /var/jstate/env' EXIT\n" + cmd + "\n"
    open("/var/jstate/cmd.sh", "w").write(script)
    tr = "/var/st/trace"; os.makedirs("/var/st", exist_ok=True)
    try: os.remove(tr)
    except FileNotFoundError: pass
    t = time.time(); finished = True
    pr = sp.Popen(["strace", "-f", "-qq", "-s", "4096", "-e", "trace=" + SYSCALLS, "-o", tr, "bash", "--norc", "/var/jstate/cmd.sh"],
                  cwd=cwd if os.path.isdir(cwd) else WS, env=env, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.STDOUT, start_new_session=True)
    try: out, _ = pr.communicate(timeout=timeout)
    except sp.TimeoutExpired:
        finished = False
        try: os.killpg(pr.pid, signal.SIGKILL)
        except Exception: pass
        out, _ = pr.communicate()
    dt = time.time() - t
    try:
        ncwd = open("/var/jstate/cwd").read().strip() or cwd
        raw = open("/var/jstate/env", "rb").read().split(b"\0")
        nenv = dict(x.decode(errors="replace").split("=", 1) for x in raw if b"=" in x)
        for k in ("SHLVL", "_", "OLDPWD", "PWD"): nenv.pop(k, None)
    except Exception: ncwd, nenv = cwd, env
    reads, writes, net = parse_trace(tr, cwd)
    # Empty trace after a finished bash ⇒ strace did not observe (uncacheable).
    try: tr_empty = (not os.path.exists(tr)) or os.path.getsize(tr) == 0
    except Exception: tr_empty = True
    traced = not tr_empty
    if finished and not traced:
        net = True  # force uncacheable; same gate as network
    return dict(out=out or b"", finished=finished, secs=dt, cwd=ncwd, env=nenv, reads=reads, writes=writes, net=net, traced=traced)

def run_editor(a):
    """str_replace_editor with exact read/write sets. -> dict"""
    t = time.time(); path = a.get("path", ""); cmd = a.get("command"); reads = {}; writes = set(); out = b""
    try:
        if cmd == "view":
            if os.path.isdir(path):
                reads[path] = "dir"
                out = "\n".join(sorted(os.listdir(path))).encode()
            else:
                reads[path] = "file"; L = open(path, "rb").read().split(b"\n"); vr = a.get("view_range")
                if isinstance(vr, list) and len(vr) == 2:
                    s_, e_ = int(vr[0]), int(vr[1]); e_ = len(L) if e_ == -1 else e_; idx = list(enumerate(L, 1))[s_ - 1:e_]
                else: idx = list(enumerate(L, 1))
                out = b"\n".join(b"%6d\t%s" % (i, l) for i, l in idx)
        elif cmd == "create":
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True); open(path, "w").write(a.get("file_text") or ""); writes.add(path); out = b"created"
        elif cmd in ("str_replace", "insert"):
            reads[path] = "file"; s = open(path).read()
            if cmd == "str_replace":
                o = a.get("old_str") or ""
                if s.count(o) == 1: open(path, "w").write(s.replace(o, a.get("new_str") or "")); writes.add(path); out = b"ok"
                else: out = b"no-unique-match %d" % s.count(o)
            else:
                L = s.split("\n"); i = int(a.get("insert_line") or 0); L[i:i] = (a.get("new_str") or "").split("\n")
                open(path, "w").write("\n".join(L)); writes.add(path); out = b"ok"
        else: out = b"unsupported"
    except Exception as e:
        out = ("ERR " + type(e).__name__).encode()
        if path and not os.path.exists(path): reads[path] = "absent"
    return dict(out=out, finished=True, secs=time.time() - t, reads=reads, writes=writes, net=False)

# ---------------- environment setup ----------------
def restore_golden():
    for r_ in ROOTS: sp.run(f"mkdir -p {r_} && rsync -a --delete /golden{r_}/ {r_}/", shell=True)

def setup_task(iid):
    m = meta[iid]; ic = ic_of(m)
    for d_ in ("/workspace", HOME, SCR, VENV, "/golden"): shutil.rmtree(d_, ignore_errors=True)
    os.makedirs("/workspace"); os.makedirs(HOME); os.makedirs(SCR)
    try: ok = sp.run(f"git clone -q https://github.com/{m['repo']}.git {WS} && cd {WS} && git checkout -q {m['base_commit']}", shell=True, timeout=600).returncode == 0
    except Exception: ok = False
    if not ok: return None
    sp.run(f"uv venv -q -p 3.11 {VENV} || uv venv -q {VENV}", shell=True)
    env = {"PATH": f"{VENV}/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "VIRTUAL_ENV": VENV, "HOME": HOME,
           "LANG": "C.UTF-8", "TERM": "xterm", "PYTHONDONTWRITEBYTECODE": "", "USER": "root"}
    env = {k: v for k, v in env.items() if v}
    pk = " ".join(ic.get("pip_packages") or [])
    inst = ic.get("install", "").replace("pip install", "uv pip install", 1)
    try: sp.run(f"cd {WS} && {('uv pip install -q ' + pk + ' ;') if pk else ''} {inst} -q; uv pip install -q pytest", shell=True,
                env=dict(os.environ, VIRTUAL_ENV=VENV, PATH=env["PATH"]), timeout=900, capture_output=True)
    except Exception: pass
    sp.run(f"cd {WS} && git config user.email a@b && git config user.name a", shell=True)
    os.makedirs("/golden"); sp.run(f"cp -a --parents {' '.join(ROOTS)} /golden/", shell=True)
    return env

def calls_of(traj, task_ws):
    cs = []
    for x in traj:
        if x["role"] != "assistant" or not x.get("tool_calls"): continue
        for tc in x["tool_calls"]:
            name = tc["function"]["name"]
            if name not in ("execute_bash", "str_replace_editor"): continue
            try: a = json.loads(tc["function"]["arguments"] or "{}")
            except Exception: continue
            a = {k: (v.replace(task_ws, WS) if isinstance(v, str) else v) for k, v in a.items()}   # canonical workspace path
            cs.append((name, a))
    return cs[:MAX_CALLS]

# ---------------- caches ----------------
OBS = collections.defaultdict(list)     # (tool, callkey, cwd, envhash) -> list of entries
HIST = {}                               # history keys -> output hash
def callkey(name, a):
    if name == "str_replace_editor":
        return "E:" + json.dumps({k: a.get(k) for k in ("command", "path", "old_str", "new_str", "file_text", "insert_line", "view_range")}, sort_keys=True)
    return "B:" + (a.get("command") or "")
def envhash(env): return H(json.dumps(sorted(env.items())).encode())

out_f = open("/kaggle/working/e3.jsonl", "w")
summary = collections.Counter()
for repo, tasks in plan:
    if summary["repos"] >= REPOS or time.time() - T0 > BUDGET: break
    repo_done = 0
    for iid in tasks:
        if time.time() - T0 > BUDGET: break
        trajs = runs_by[iid][:]; random.Random(iid).shuffle(trajs); trajs = trajs[:RUNS_PER_TASK]
        first = next((x["content"] for x in trajs[0] if x["role"] == "user"), "") or ""
        mm = re.search(r"/workspace/([\w.\-]+)", first)
        if not mm: continue
        task_ws = f"/workspace/{mm.group(1)}"
        t_s = time.time(); env0 = setup_task(iid)
        if env0 is None: log("setup fail", iid); continue
        t_setup = time.time() - t_s
        for ri, traj in enumerate(trajs):
            if time.time() - T0 > BUDGET: break
            restore_golden(); cwd, env = WS, dict(env0)
            hist_all = (iid,); hist_ro = (iid,); recs = []
            for ci, (name, a) in enumerate(calls_of(traj, task_ws)):
                ck = callkey(name, a)
                if name == "execute_bash":
                    cmd = a.get("command", "") or ""
                    if not cmd.strip() or str(a.get("is_input", "")).lower() == "true" or cmd.strip() in ("C-c", "C-d", "C-z"):
                        recs.append(dict(ci=ci, kind="skip")); continue
                lk = (name, ck, cwd, envhash(env))
                # ---- shadow lookup: observational ----
                t_v = time.time(); hit_obs = None; n_valid = 0
                for e in reversed(OBS.get(lk, [])[-12:]):
                    n_valid += 1
                    if all(observe(pth, kind, False) == val for pth, kind, val in e["reads"]):
                        hit_obs = e; break
                t_val = time.time() - t_v
                hit_obs_strict = None
                if hit_obs is not None:
                    hit_obs_strict = all(observe(pth, kind, True) == val for pth, kind, val in hit_obs["reads_strict"])
                # ---- shadow lookup: history (TVCache default = every call mutates; variant skips provably read-only) ----
                hk_all = hist_all + (ck,); ro = name == "str_replace_editor" and a.get("command") == "view" or (name == "execute_bash" and is_ro(a.get("command") or ""))
                hk_ro = hist_ro + (ck,)
                h_all = HIST.get(("A",) + hk_all); h_ro = HIST.get(("R",) + hk_ro)
                # ---- execute (ground truth) ----
                if name == "execute_bash":
                    tos = str(a.get("timeout", "")); to = min(float(tos), 120) if tos.replace('.', '', 1).isdigit() else 30
                    res = run_bash(a.get("command"), cwd, env, to)
                else:
                    res = run_editor(a)
                on, ox = H(norm(res["out"])), H(res["out"])
                wsnap = snap_writes(res["writes"])
                # Bash with zero observed reads after a finished run is almost always a bad trace.
                traced_ok = True if name != "execute_bash" else (res.get("traced", True) and (len(res["reads"]) > 0 or not res["finished"]))
                cacheable = res["finished"] and not res["net"] and traced_ok
                if name == "execute_bash":
                    cmd_txt = (a.get("command") or "")[:200]
                else:
                    cmd_txt = ("editor:" + str(a.get("command")) + " " + str(a.get("path") or ""))[:200]
                rec = dict(ci=ci, tool=name, cmd=cmd_txt, ro=bool(ro), secs=round(res["secs"], 3), nread=len(res["reads"]), nwrite=len(res["writes"]),
                           net=res["net"], fin=res["finished"], cacheable=cacheable, t_val=round(t_val, 4), n_valid=n_valid)
                if hit_obs is not None:
                    rec["obs"] = dict(scope="run" if (hit_obs["task"], hit_obs["run"]) == (iid, ri) else ("task" if hit_obs["task"] == iid else "repo"),
                                      ok_n=hit_obs["on"] == on, ok_x=hit_obs["ox"] == ox, ok_w=hit_obs["w"] == wsnap, strict=hit_obs_strict,
                                      saved=round(hit_obs["secs"], 3))
                if h_all is not None: rec["hist"] = dict(ok_n=h_all[0] == on, ok_x=h_all[1] == ox)
                if h_ro is not None: rec["hist_ro"] = dict(ok_n=h_ro[0] == on, ok_x=h_ro[1] == ox)
                # ---- insert ----
                if cacheable:
                    rs = sorted(res["reads"].items())
                    writes = res["writes"]
                    def under_write(pth):
                        if pth in writes: return True
                        # post-exec dir hashes are wrong if this call wrote inside the dir
                        return any(w == pth or w.startswith(pth.rstrip("/") + "/") for w in writes)
                    # re-observe is wrong for paths this call wrote; drop those and parent dirs of writes
                    kept = [(pth, k) for pth, k in rs if not under_write(pth)]
                    entry = dict(task=iid, run=ri, on=on, ox=ox, w=wsnap, secs=res["secs"],
                                 reads=[(pth, k, observe(pth, k, False)) for pth, k in kept])
                    entry["reads_strict"] = [(pth, k, observe(pth, k, True)) for pth, k, _ in entry["reads"]]
                    # refuse to cache if a read path was also written (self-dependent) or bash had no deps left
                    entry["unsafe_rw"] = any(pth in writes for pth, _ in rs) or (name == "execute_bash" and not entry["reads"])
                    if not entry["unsafe_rw"]: OBS[lk].append(entry)
                    HIST.setdefault(("A",) + hk_all, (on, ox)); HIST.setdefault(("R",) + hk_ro, (on, ox))
                hist_all = hk_all
                if not ro: hist_ro = hk_ro
                if name == "execute_bash": cwd, env = res["cwd"], {**res["env"]}
                recs.append(rec)
            row = dict(repo=repo, task=iid, run=ri, setup_secs=round(t_setup, 1), calls=recs)
            out_f.write(json.dumps(row) + "\n"); out_f.flush()
            c_ = [r for r in recs if r.get("kind") != "skip"]
            oh = [r for r in c_ if "obs" in r]; hh = [r for r in c_ if "hist" in r]
            log(f"{repo} {iid} run{ri}: calls={len(c_)} obs_hit={len(oh)} (ok={sum(r['obs']['ok_n'] for r in oh)}) "
                f"scopes={collections.Counter(r['obs']['scope'] for r in oh)} hist_hit={len(hh)} hist_ro={sum('hist_ro' in r for r in c_)} "
                f"secs={sum(r['secs'] for r in c_):.1f} saved={sum(r['obs']['saved'] for r in oh if r['obs']['ok_n']):.1f}")
        repo_done += 1
    if repo_done: summary["repos"] += 1
log("DONE", dict(summary))
