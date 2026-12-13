
# ======================= E2: memoized multi-rollout execution =======================
# Pre-registration: research/registry/H1_memoization.md (E2 section).
# For each task with >= K recorded runs, every run is executed twice in a real sandbox:
#   BASE: every tool call executes (one sandbox per run, today's architecture).
#   MEMO: a cache shared by all runs of the task answers any call whose (state, call) was seen;
#         on a miss the sandbox is materialized from the stored diff of that state, then executes.
# Compared per call (output) and per run (final filesystem content), plus executions and seconds.
import collections
RO_PROGS = set("""ls cat head tail grep egrep fgrep rg find wc pwd echo printf tree which file stat du df sort uniq cut awk sed
nl less more diff cmp basename dirname realpath readlink true false history date id whoami uname type test [ env printenv
hostname tr column xxd od hexdump md5sum sha256sum sha1sum jq locate whereis ps free uptime nproc sleep clear""".split())
GIT_RO = set("status log diff show grep ls-files blame rev-parse describe shortlog ls-tree cat-file".split())
QQ = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
HD = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?.*?\n.*?\n\1\b", re.S)
SAFE = re.compile(r"\d?>&\d|&?\d?>>?\s*/dev/null")
def is_ro(cmd):
    """True if the command provably cannot change files or shell state (no cd/export either)."""
    c = QQ.sub("''", HD.sub(" HD ", cmd))
    if ">" in SAFE.sub("", c) or "HD" in c: return False
    for s in [x.strip() for x in re.split(r"&&|\|\||;|\||\n", c) if x.strip()]:
        w = s.split()
        if not w: continue
        p = w[0].split("/")[-1]
        if p == "git" and len(w) > 1 and w[1] in GIT_RO: continue
        if p == "sed" and any(x.startswith("-i") for x in w[1:]): return False
        if p == "find" and any(x in ("-delete", "-exec", "-execdir") for x in w): return False
        if p in RO_PROGS: continue
        return False
    return True

def view(a):
    path = a.get("path", "")
    try:
        if os.path.isdir(path):
            out = sp.run(f"find {path} -maxdepth 2 -not -path '*/.*' | sort", shell=True, capture_output=True).stdout
            return out
        L = open(path, "rb").read().split(b"\n")
        vr = a.get("view_range")
        if isinstance(vr, list) and len(vr) == 2:
            s_, e_ = int(vr[0]), int(vr[1]); e_ = len(L) if e_ == -1 else e_
            L2 = list(enumerate(L, 1))[s_ - 1:e_]
        else: L2 = list(enumerate(L, 1))
        return b"\n".join(b"%6d\t%s" % (i, l) for i, l in L2)
    except Exception as e:
        return ("ERR " + type(e).__name__).encode()

def call_key(name, a):
    if name == "str_replace_editor":
        return json.dumps({k: a.get(k) for k in ("command", "path", "old_str", "new_str", "file_text", "insert_line", "view_range")}, sort_keys=True)
    return "BASH:" + (a.get("command") or "") + ("|INPUT" if str(a.get("is_input", "")).lower() == "true" else "")

def mutating(name, a):
    if name == "str_replace_editor": return a.get("command") != "view"
    cmd = (a.get("command") or "").strip()
    return not is_ro(cmd)

def cacheable(name, a):
    if name == "str_replace_editor": return True
    cmd = (a.get("command") or "").strip()
    return cmd and str(a.get("is_input", "")).lower() != "true" and cmd not in ("C-c", "C-d", "C-z")

def exec_call(sh, name, a):
    """Run one call in the live sandbox; returns (output bytes, finished, secs)."""
    t = time.time()
    if name == "str_replace_editor":
        if a.get("command") == "view": out = view(a)
        else: editor(a, lambda p_: p_); out = b"OK"
        return out, True, time.time() - t
    cmd = a.get("command", "") or ""
    if str(a.get("is_input", "")).lower() == "true" or cmd.strip() in ("C-c", "C-d", "C-z"):
        if cmd.strip() in ("C-c", "C-d", "C-z"): sh.interrupt(); time.sleep(0.5)
        else:
            try: sh.p.stdin.write((cmd + "\n").encode()); sh.p.stdin.flush()
            except Exception: pass
            time.sleep(0.5)
        return b"", True, time.time() - t
    if not cmd.strip(): return b"", True, 0.0
    tos = str(a.get("timeout", ""))
    fin, _ = sh.run(cmd, timeout=min(float(tos), 120) if tos.replace('.', '', 1).isdigit() else 30)
    return sh.last, fin, time.time() - t

def restore_golden(roots):
    for r_ in roots:
        sp.run(f"mkdir -p {r_} && rsync -a --delete /golden{r_}/ {r_}/", shell=True)

def apply_state(blob, deleted, dirmt):
    import gzip as _gz
    dm = _gz.compress(json.dumps(dirmt).encode())
    with tarfile.open(fileobj=io.BytesIO(blob[:len(blob) - len(dm)]), mode="r:gz") as tf:
        tf.extractall("/", filter="fully_trusted") if sys.version_info >= (3, 12) else tf.extractall("/")
    for d_ in sorted(deleted, key=len, reverse=True):
        try:
            if os.path.isdir(d_) and not os.path.islink(d_): shutil.rmtree(d_, ignore_errors=True)
            else: os.remove(d_)
        except Exception: pass
    for k_, mt_ in sorted(dirmt.items(), key=lambda kv: len(kv[0]), reverse=True):
        try: os.utime(k_, ns=(mt_, mt_), follow_symlinks=False)
        except Exception: pass

def content_state(golden_tree, roots):
    """Hash of file *contents* that differ from golden + deleted paths (mtime-insensitive)."""
    cur = tree(roots); hsh = hashlib.sha256(); n = 0
    for k in sorted(cur):
        v = cur[k]
        if v[0] == "dir" or golden_tree.get(k) == v: continue
        if "__pycache__" in k or k.endswith(".pyc"): continue      # regenerable; reported separately
        try:
            with open(k, "rb") as f: hsh.update(k.encode() + b"\0" + hashlib.sha256(f.read()).digest())
            n += 1
        except Exception: hsh.update(k.encode() + b"\0?")
    for k in sorted(golden_tree):
        if k not in cur and "__pycache__" not in k: hsh.update(b"DEL" + k.encode())
    return hsh.hexdigest(), n

K = int(os.environ.get("K", "8")); N_INST = int(os.environ.get("N_INST", "30"))
# ---- pick tasks with >= K runs ----
runs_by = collections.defaultdict(list)
for b in pq.ParquetFile(p).iter_batches(batch_size=500, columns=["instance_id", "trajectory", "resolved"]):
    for r in b.to_pylist():
        if r["instance_id"] in meta: runs_by[r["instance_id"]].append(r)
elig = []
for iid, rs in runs_by.items():
    if len(rs) < K: continue
    m = meta[iid]
    try: ic = ast.literal_eval(m["install_config"]) if isinstance(m["install_config"], str) else m["install_config"]
    except Exception: continue
    inst = (ic or {}).get("install") or ""
    if (ic or {}).get("env_yml_path") or "conda" in inst or not inst.startswith("pip install"): continue
    elig.append((iid, m, ic))
random.shuffle(elig)
print("tasks with >=K runs:", sum(1 for v in runs_by.values() if len(v) >= K), "eligible:", len(elig), flush=True)

out = open("/kaggle/working/e2.jsonl", "w"); done = 0
for iid, m, ic in elig:
    if done >= N_INST or time.time() - T0 > BUDGET: break
    runs = random.Random(iid).sample(runs_by[iid], K)
    first = next((x["content"] for x in runs[0]["trajectory"] if x["role"] == "user"), "") or ""
    mm = re.search(r"/workspace/([\w.\-]+)", first)
    if not mm: continue
    ws = f"/workspace/{mm.group(1)}"
    for d_ in ("/workspace", "/home/agent", "/tmp/agentws"): shutil.rmtree(d_, ignore_errors=True)
    os.makedirs("/workspace"); os.makedirs("/home/agent")
    t_setup = time.time()
    try: ok = sp.run(f"git clone -q https://github.com/{m['repo']}.git {ws} && cd {ws} && git checkout -q {m['base_commit']}", shell=True, timeout=600).returncode == 0
    except Exception: ok = False
    if not ok: print("clone fail", iid, flush=True); continue
    venv = "/opt/venv"; shutil.rmtree(venv, ignore_errors=True)
    sp.run(f"uv venv -q -p 3.11 {venv} || uv venv -q {venv}", shell=True)
    env = dict(os.environ, VIRTUAL_ENV=venv, PATH=f"{venv}/bin:" + os.environ["PATH"], HOME="/home/agent")
    pk = " ".join(ic.get("pip_packages") or [])
    inst = ic.get("install", "").replace("pip install", "uv pip install", 1)
    try: sp.run(f"cd {ws} && {('uv pip install -q ' + pk + ' ;') if pk else ''} {inst} -q; uv pip install -q pytest", shell=True, env=env, timeout=900, capture_output=True)
    except Exception: pass
    sp.run(f"cd {ws} && git config user.email a@b && git config user.name a", shell=True)
    roots = [ws, "/home/agent", venv, "/tmp/agentws"]; os.makedirs("/tmp/agentws", exist_ok=True)
    shutil.rmtree("/golden", ignore_errors=True); os.makedirs("/golden")
    sp.run(f"cp -a --parents {' '.join(roots)} /golden/", shell=True)
    golden_tree = tree(roots); t_setup = time.time() - t_setup
    traj_calls = []
    for r in runs:
        cs = []
        for x in r["trajectory"]:
            if x["role"] != "assistant" or not x.get("tool_calls"): continue
            for tc in x["tool_calls"]:
                name = tc["function"]["name"]
                try: a = json.loads(tc["function"]["arguments"] or "{}")
                except Exception: a = {}
                if name in ("execute_bash", "str_replace_editor"): cs.append((name, a))
        traj_calls.append(cs[:150])

    # ---------------- BASE ----------------
    base = []
    for ri, cs in enumerate(traj_calls):
        restore_golden(roots); sh = Shell(ws, env); outs = []; secs = 0.0; t_run = time.time()
        for name, a in cs:
            o, fin, dt = exec_call(sh, name, a); secs += dt; outs.append(hashlib.sha1(norm(o or b"")).hexdigest())
        sh.close(); time.sleep(0.2)
        fs, nf = content_state(golden_tree, roots)
        base.append(dict(outs=outs, secs=secs, wall=time.time() - t_run, final=fs, nfiles=nf))

    # ---------------- MEMO ----------------
    cache = {}            # (state, callkey) -> (out_hash, next_state)
    states = {"S0": None} # state -> (blob, deleted, dirmt, cwd, env) ; S0 = golden
    memo = []
    for ri, cs in enumerate(traj_calls):
        state = "S0"; live = None; live_state = None; pinned = False
        n_exec = n_hit = n_mat = 0; secs = mat_secs = ckpt_secs = 0.0; outs = []; t_run = time.time()
        for name, a in cs:
            ck = call_key(name, a)
            key = (state, ck)
            if not pinned and cacheable(name, a) and key in cache:
                oh, nxt = cache[key]; outs.append(oh); state = nxt; n_hit += 1; continue
            # miss: need a live sandbox at `state`
            if live is None or live_state != state:
                if live is not None: live.close(); time.sleep(0.1)
                t0 = time.time(); restore_golden(roots)
                st_ = states[state]
                cwd_, env_ = ws, env
                if st_ is not None:
                    apply_state(st_[0], st_[1], st_[2]); cwd_ = st_[3] or ws; env_ = st_[4] or env
                live = Shell(cwd_ if os.path.isdir(cwd_) else ws, env_); live_state = state
                mat_secs += time.time() - t0; n_mat += 1
            o, fin, dt = exec_call(live, name, a); secs += dt; n_exec += 1
            oh = hashlib.sha1(norm(o or b"")).hexdigest(); outs.append(oh)
            if pinned or not fin or live.descendants():
                pinned = True; state = f"LIVE{ri}:{len(outs)}"; live_state = state; continue
            if mutating(name, a):
                nxt = hashlib.sha1((state + "\0" + ck).encode()).hexdigest()[:16]
                if nxt not in states:
                    t0 = time.time(); blob, deleted, _, _, dirmt = make_delta(golden_tree, roots); cwd_, env_ = shell_state(live)
                    states[nxt] = (blob, deleted, dirmt, cwd_, env_); ckpt_secs += time.time() - t0
            else: nxt = state
            if cacheable(name, a) and key not in cache: cache[key] = (oh, nxt)
            state = nxt; live_state = nxt
        # final state for comparison
        if live is None or live_state != state:
            if live is not None: live.close()
            restore_golden(roots); st_ = states.get(state)
            if st_ is not None: apply_state(st_[0], st_[1], st_[2])
        else: live.close()
        time.sleep(0.2)
        fs, nf = content_state(golden_tree, roots)
        memo.append(dict(outs=outs, n_exec=n_exec, n_hit=n_hit, n_mat=n_mat, secs=secs, mat_secs=mat_secs, ckpt_secs=ckpt_secs,
                         wall=time.time() - t_run, final=fs, nfiles=nf, pinned=pinned))
    rec = dict(instance_id=iid, repo=m["repo"], setup_secs=round(t_setup, 1), K=K,
               state_bytes=sum(len(v[0]) for v in states.values() if v), n_states=len(states) - 1, runs=[])
    for ri in range(K):
        b_, m_ = base[ri], memo[ri]
        same_calls = sum(1 for x, y in zip(b_["outs"], m_["outs"]) if x == y)
        rec["runs"].append(dict(calls=len(b_["outs"]), same_calls=same_calls, final_same=b_["final"] == m_["final"],
            base_secs=round(b_["secs"], 2), base_wall=round(b_["wall"], 2), **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in m_.items() if k not in ("outs", "final")}))
    out.write(json.dumps(rec) + "\n"); out.flush(); done += 1
    R_ = rec["runs"]
    print(f"[{done}] {iid} calls={sum(x['calls'] for x in R_)} exec={sum(x['n_exec'] for x in R_)} hit={sum(x['n_hit'] for x in R_)} "
          f"same_calls={sum(x['same_calls'] for x in R_)} final_same={sum(x['final_same'] for x in R_)}/{K} "
          f"base_s={sum(x['base_secs'] for x in R_):.1f} memo_s={sum(x['secs'] for x in R_):.1f} mat_s={sum(x['mat_secs'] for x in R_):.1f} t={time.time()-T0:.0f}", flush=True)
print("DONE", done)
