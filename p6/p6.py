import os
os.environ["HF_HOME"]="/var/hf"; os.environ["UV_CACHE_DIR"]="/var/uvcache"
import pyarrow.parquet as pq, json, re, os, subprocess as sp, time, random, ast, shutil, select, signal, sys
from huggingface_hub import hf_hub_download
N_TRAJ = int(os.environ.get("N_TRAJ", "300")); BUDGET = 10*3600; T0 = time.time()
random.seed(11)
sp.run("pip install -q uv", shell=True)
meta = {}
for f in ["data/test-00000-of-00002.parquet","data/test-00001-of-00002.parquet"]:
    p = hf_hub_download("nebius/SWE-rebench", f, repo_type="dataset")
    for r in pq.read_table(p, columns=["instance_id","repo","base_commit","install_config"]).to_pylist(): meta[r["instance_id"]] = r
print("meta", len(meta), flush=True)
p = hf_hub_download("nebius/SWE-rebench-openhands-trajectories","trajectories.parquet", repo_type="dataset")
cands = []; seen = set()
for b in pq.ParquetFile(p).iter_batches(batch_size=500, columns=["instance_id","repo","trajectory","resolved"]):
    for r in b.to_pylist():
        m = meta.get(r["instance_id"])
        if not m or r["instance_id"] in seen: continue
        try: ic = ast.literal_eval(m["install_config"]) if isinstance(m["install_config"], str) else m["install_config"]
        except Exception: continue
        inst = (ic or {}).get("install") or ""
        if (ic or {}).get("env_yml_path") or "conda" in inst or not inst.startswith("pip install"): continue
        if random.random() < 0.35:
            seen.add(r["instance_id"]); cands.append((r, m, ic))
    if len(cands) >= N_TRAJ * 2: break
random.shuffle(cands); print("cands", len(cands), flush=True)

class Shell:
    def __init__(self, cwd, env):
        self.p = sp.Popen(["bash","--noprofile","--norc"], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.STDOUT, cwd=cwd, env=env, start_new_session=True)
        self.n = 0
    def run(self, cmd, timeout=30):
        self.n += 1; tag = f"__DONE_{self.n}__"
        try:
            self.p.stdin.write((cmd + f"\necho; echo {tag}$?\n").encode()); self.p.stdin.flush()
        except BrokenPipeError:
            self.dead = True; return True, 0.0
        buf = b""; t = time.time(); self.last = b""
        while time.time() - t < timeout:
            r,_,_ = select.select([self.p.stdout],[],[],0.5)
            if r:
                chunk = os.read(self.p.stdout.fileno(), 65536); buf += chunk
                if tag.encode() in buf: self.last = buf.split(tag.encode())[0]; return True, time.time()-t
        self.last = buf; return False, time.time()-t   # still running -> agent would see timeout
    def interrupt(self):
        try: os.killpg(self.p.pid, signal.SIGINT)
        except Exception: pass
    def descendants(self):
        out = sp.run(f"ps -o pid=,ppid=,rss=,comm= --ppid {self.p.pid} ; ps -eo pid=,ppid=,rss=,comm=", shell=True, capture_output=True, text=True).stdout.split("\n")
        rows = [l.split(None,3) for l in out if l.strip()]
        kids = {}; rss = {}; comm = {}
        for r in rows:
            if len(r) < 4: continue
            pid, ppid = int(r[0]), int(r[1]); kids.setdefault(ppid,set()).add(pid); rss[pid]=int(r[2]); comm[pid]=r[3]
        res = []; st = [self.p.pid]
        while st:
            x = st.pop()
            for k in kids.get(x, ()):
                if k not in [y for y,_,_ in res]: res.append((k, rss.get(k,0), comm.get(k,""))); st.append(k)
        return [r for r in res if r[2] not in ("ps","sh")]
    def envdict(self):
        raw = open(f"/proc/{self.p.pid}/environ","rb").read().split(b"\0")
        return dict(x.decode(errors="replace").split("=",1) for x in raw if b"=" in x)
    def state(self):
        cwd = os.readlink(f"/proc/{self.p.pid}/cwd")
        env = open(f"/proc/{self.p.pid}/environ","rb").read()
        return cwd, len(env)
    def close(self):
        try: os.killpg(self.p.pid, signal.SIGKILL)
        except Exception: pass

def editor(a, ws_map):
    path = ws_map(a.get("path","")); cmd = a.get("command")
    try:
        if cmd == "create":
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True); open(path,"w").write(a.get("file_text") or "")
        elif cmd == "str_replace":
            s = open(path).read(); o = a.get("old_str") or ""
            if s.count(o) == 1: open(path,"w").write(s.replace(o, a.get("new_str") or ""))
        elif cmd == "insert":
            L = open(path).read().split("\n"); i = int(a.get("insert_line") or 0)
            L[i:i] = (a.get("new_str") or "").split("\n"); open(path,"w").write("\n".join(L))
    except Exception: pass

def snapshot(roots):
    d = {}
    for root in roots:
        for dp, dn, fn in os.walk(root):
            if "/.git/" in dp + "/" : 
                if dp.endswith("/.git"): pass
            for f in fn:
                q = os.path.join(dp, f)
                try: st = os.lstat(q); d[q] = (st.st_mtime_ns, st.st_size)
                except Exception: pass
    return d


import hashlib, tarfile, io
NORM = [(re.compile(rb"0x[0-9a-f]{6,}"), b"0xADDR"), (re.compile(rb"\d+\.\d+s\b"), b"Ts"), (re.compile(rb"in \d+(\.\d+)? ?(s|seconds|ms)"), b"in T"),
        (re.compile(rb"/tmp/[\w.\-/]+"), b"/tmp/X"), (re.compile(rb"\b\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d[\d.:+]*"), b"DATE"), (re.compile(rb"pid[ =]\d+", re.I), b"pid=N"),
        (re.compile(rb"__DONE_\d+__\d*"), b""), (re.compile(rb"DATE,\d+"), b"DATE"), (re.compile(rb"bash: line \d+:"), b"bash: line N:"),
        (re.compile(rb"\d+(\.\d+)? ?(ms|sec|seconds|s)\b"), b"T"), (re.compile(rb"pip-[\w-]+"), b"pip-X"), (re.compile(rb"\b[0-9a-f]{32,64}\b"), b"HASH"), (re.compile(rb"\d+(\.\d+)? ?[kMG]B/s"), b"RATE"), (re.compile(rb"PROCESS \d+"), b"PROCESS N"), (re.compile(rb"127\.0\.0\.1:\d+"), b"127.0.0.1:PORT")]
def norm(b):
    for r_, t_ in NORM: b = r_.sub(t_, b)
    return b.strip()
def shell_state(sh):
    ok,_ = sh.run('printf "__CWD__%s__END__" "$PWD"; env -0 | base64 -w0; echo', timeout=10)
    raw = sh.last
    m_ = re.search(rb"__CWD__(.*?)__END__(\S*)", raw)
    if not m_: return None, {}
    import base64
    env = {}
    for kv in base64.b64decode(m_.group(2) + b"==="[: (4 - len(m_.group(2)) % 4) % 4]).split(b"\0"):
        if b"=" in kv: k_, v_ = kv.split(b"=",1); env[k_.decode(errors="replace")] = v_.decode(errors="replace")
    return m_.group(1).decode(), env
def tree(roots):
    d = {}
    for root in roots:
        for dp, dn, fn in os.walk(root):
            for x in dn:
                q = os.path.join(dp, x)
                if not os.path.islink(q):
                    try: d[q] = ("dir", os.lstat(q).st_mtime_ns)
                    except Exception: pass
            for f in fn:
                q = os.path.join(dp, f)
                try: st_ = os.lstat(q); d[q] = (st_.st_mtime_ns, st_.st_size)
                except Exception: pass
    return d
def make_delta(golden_tree, roots):
    cur = tree(roots); buf = io.BytesIO(); n = 0; raw = 0; dirmt = {}
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=6) as tf:
        for k, v in cur.items():
            if golden_tree.get(k) != v:
                if v[0] == "dir":
                    dirmt[k] = v[1]
                    if k in golden_tree: continue
                    raw_ = 0
                else: raw_ = v[1]
                try: tf.add(k, arcname=k.lstrip("/"), recursive=False); n += 1; raw += raw_
                except Exception: pass
    deleted = [k for k in golden_tree if k not in cur]
    import gzip as _gz
    dm = _gz.compress(json.dumps(dirmt).encode())
    return buf.getvalue() + dm, deleted, n, raw, dirmt
def run_in(ws_dir_env, cwd, env, cmd, timeout):
    sh2 = Shell(cwd if os.path.isdir(cwd) else ws_dir_env, env); ok, dt = sh2.run(cmd, timeout=timeout); outp = sh2.last; sh2.close(); return ok, outp, dt

def _clear(p):
    for c in os.listdir(p):
        q=os.path.join(p,c)
        if os.path.isdir(q) and not os.path.islink(q): shutil.rmtree(q, ignore_errors=True)
        else:
            try: os.remove(q)
            except Exception: pass
def swap_out(p):
    st=f"/var/stash{p}"; shutil.rmtree(st, ignore_errors=True)
    if os.path.ismount(p):
        os.makedirs(st, exist_ok=True)
        for c in os.listdir(p): shutil.move(os.path.join(p,c), os.path.join(st,c))
    elif os.path.exists(p):
        os.makedirs(os.path.dirname(st), exist_ok=True); shutil.move(p, st)
def swap_in(src, p):
    if os.path.ismount(p):
        if os.path.isdir(src):
            for c in os.listdir(src): shutil.move(os.path.join(src,c), os.path.join(p,c))
    else:
        if os.path.isdir(src): shutil.move(src, p)
        else: os.makedirs(p, exist_ok=True)
def swap_back(p):
    st=f"/var/stash{p}"
    if os.path.ismount(p):
        _clear(p)
        for c in os.listdir(st): shutil.move(os.path.join(st,c), os.path.join(p,c))
    else:
        shutil.rmtree(p, ignore_errors=True); shutil.move(st, p)

out = open("/kaggle/working/p6.jsonl","w"); done = 0
for r, m, ic in cands:
    if done >= N_TRAJ or time.time()-T0 > BUDGET: break
    first = next((x["content"] for x in r["trajectory"] if x["role"]=="user"), "") or ""
    mm = re.search(r"/workspace/([\w.\-]+)", first)
    if not mm: continue
    ws = f"/workspace/{mm.group(1)}"; shutil.rmtree("/workspace", ignore_errors=True); os.makedirs("/workspace"); shutil.rmtree("/home/agent", ignore_errors=True); os.makedirs("/home/agent")
    t_setup = time.time()
    try:
        ok = sp.run(f"git clone -q https://github.com/{m['repo']}.git {ws} && cd {ws} && git checkout -q {m['base_commit']}", shell=True, timeout=600).returncode == 0
    except Exception: ok = False
    if not ok: print("clone fail", m["instance_id"], flush=True); continue
    venv = "/opt/venv"; shutil.rmtree(venv, ignore_errors=True)
    sp.run(f"uv venv -q -p 3.11 {venv} || uv venv -q {venv}", shell=True)
    env = dict(os.environ, VIRTUAL_ENV=venv, PATH=f"{venv}/bin:"+os.environ["PATH"], HOME="/home/agent")
    pk = " ".join(ic.get("pip_packages") or [])
    inst = ic.get("install","").replace("pip install", "uv pip install", 1)
    try: sp.run(f"cd {ws} && {('uv pip install -q '+pk+' ;') if pk else ''} {inst} -q; uv pip install -q pytest", shell=True, env=env, timeout=900, capture_output=True)
    except Exception: pass
    sp.run(f"cd {ws} && git config user.email a@b && git config user.name a", shell=True)
    t_setup = time.time()-t_setup
    os.makedirs("/home/agent", exist_ok=True); roots = [ws, "/tmp", "/home/agent", venv]
    # golden image = the pre-provisioned base every pooled sandbox starts from
    shutil.rmtree("/golden", ignore_errors=True); os.makedirs("/golden")
    sp.run(f"cp -a --parents {ws} {venv} /home/agent /golden/ 2>/dev/null; mkdir -p /golden/tmp", shell=True)
    golden_tree = tree(roots)
    calls = []
    for x in r["trajectory"]:
        if x["role"] != "assistant" or not x.get("tool_calls"): continue
        for tc in x["tool_calls"]:
            name = tc["function"]["name"]
            try: a = json.loads(tc["function"]["arguments"] or "{}")
            except Exception: a = {}
            if name in ("execute_bash","str_replace_editor"): calls.append((name, a))
    bash_idx = [i for i,(n_,a_) in enumerate(calls) if n_=="execute_bash" and i>0 and str(a_.get("is_input","")).lower()!="true" and (a_.get("command") or "").strip() not in ("","C-c","C-d","C-z")]
    checks = set(random.sample(bash_idx, min(4, len(bash_idx))))
    sh = Shell(ws, env); steps = []; fid = []
    for i,(name,a) in enumerate(calls):
        if getattr(sh, "dead", False): sh = Shell(ws, env)
        if i in checks:
            # ---- checkpoint = file delta vs golden + shell state ----
            t0 = time.time(); blob, deleted, nfiles, raw, dirmt = make_delta(golden_tree, roots); cwd, senv = shell_state(sh); t_ckpt = time.time()-t0
            live = sh.descendants()
            # ---- restore into a fresh sandbox: golden copy + delta ----
            shutil.rmtree("/restore", ignore_errors=True); t1 = time.time()
            sp.run("cp -a /golden /restore", shell=True); t_pool = time.time()-t1
            t2 = time.time()
            with tarfile.open(fileobj=io.BytesIO(blob[:len(blob)-len(__import__("gzip").compress(json.dumps(dirmt).encode()))]), mode="r:gz") as tf: tf.extractall("/restore", filter="fully_trusted") if sys.version_info >= (3,12) else tf.extractall("/restore")
            for d_ in sorted(deleted, key=len, reverse=True):
                q_ = "/restore"+d_
                try:
                    if os.path.isdir(q_) and not os.path.islink(q_): shutil.rmtree(q_, ignore_errors=True)
                    else: os.remove(q_)
                except Exception: pass
            t_apply = time.time()-t2
            cmd = a.get("command"); to = 30
            # swap restored sandbox into place, run next command, swap back
            for p_ in roots: swap_out(p_)
            for p_ in roots: swap_in("/restore"+p_, p_)
            senv = senv or env
            sp.run(f"git -C {ws} update-index -q --refresh >/dev/null 2>&1", shell=True)
            for k_, mt_ in sorted(dirmt.items(), key=lambda kv: len(kv[0]), reverse=True):
                try: os.utime(k_, ns=(mt_, mt_), follow_symlinks=False)
                except Exception: pass
            ok_r, out_r, _ = run_in(ws, cwd or ws, senv, cmd, to)
            for p_ in roots: swap_back(p_)
            # run in original
            sh.run("true", timeout=5); ok_o, _ = sh.run(cmd, timeout=to); out_o = sh.last
            same = norm(out_r) == norm(out_o)
            fid.append(dict(step=i, cmd=cmd[:200], same=same, ok_r=ok_r, ok_o=ok_o, delta_gz=len(blob), delta_files=nfiles, delta_raw=raw, deleted=len(deleted),
                            live_procs=len(live), cwd=(cwd or "").replace(ws,"$WS"), env_bytes=sum(len(k)+len(v) for k,v in (senv or {}).items()),
                            t_ckpt=round(t_ckpt,3), t_apply=round(t_apply,3), t_pool_copy=round(t_pool,2),
                            diff=None if same else [norm(out_o)[-6000:].decode(errors="replace"), norm(out_r)[-6000:].decode(errors="replace")]))
            steps.append(dict(tool=name, i=i, checkpoint=True)); continue
        t = time.time(); finished = True
        if name == "execute_bash":
            cmd = a.get("command","") or ""
            if str(a.get("is_input","")).lower()=="true" or cmd.strip() in ("C-c","C-d","C-z"):
                if cmd.strip() in ("C-c","C-d","C-z"): sh.interrupt(); time.sleep(1)
                else:
                    try: sh.p.stdin.write((cmd+"\n").encode()); sh.p.stdin.flush()
                    except Exception: pass
                    time.sleep(1)
            elif cmd.strip():
                tos = str(a.get("timeout",""))
                finished, _ = sh.run(cmd, timeout=float(tos) if tos.replace('.','',1).isdigit() else 30)
        else:
            editor(a, lambda p_: p_)
        steps.append(dict(tool=name, i=i, finished=finished, secs=round(time.time()-t,3), live_procs=len(sh.descendants())))
    sh.close()
    rec = dict(instance_id=m["instance_id"], repo=m["repo"], setup_secs=round(t_setup,1), n_steps=len(steps), fidelity=fid,
               live_steps=sum(1 for s_ in steps if s_.get("live_procs")), unfinished=sum(1 for s_ in steps if s_.get("finished") is False))
    out.write(json.dumps(rec)+"\n"); out.flush(); done += 1
    print(f"[{done}] {m['instance_id']} steps={len(steps)} checks={len(fid)} same={sum(f_['same'] for f_ in fid)} delta_gz={[f_['delta_gz'] for f_ in fid]} t={time.time()-T0:.0f}s", flush=True)
print("DONE", done)
