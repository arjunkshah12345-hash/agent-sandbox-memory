import pyarrow.parquet as pq, json, re, os, subprocess as sp, time, random, ast, shutil, select, signal, sys
from huggingface_hub import hf_hub_download
N_TRAJ = int(os.environ.get("N_TRAJ", "40")); BUDGET = 10*3600; T0 = time.time()
random.seed(1)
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
        if random.random() < 0.15:
            seen.add(r["instance_id"]); cands.append((r, m, ic))
    if len(cands) >= N_TRAJ * 3: break
random.shuffle(cands); print("cands", len(cands), flush=True)

class Shell:
    def __init__(self, cwd, env):
        self.p = sp.Popen(["bash","--noprofile","--norc"], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.STDOUT, cwd=cwd, env=env, start_new_session=True)
        self.n = 0
    def run(self, cmd, timeout=30):
        self.n += 1; tag = f"__DONE_{self.n}__"
        self.p.stdin.write((cmd + f"\necho; echo {tag}$?\n").encode()); self.p.stdin.flush()
        buf = b""; t = time.time()
        while time.time() - t < timeout:
            r,_,_ = select.select([self.p.stdout],[],[],0.5)
            if r:
                chunk = os.read(self.p.stdout.fileno(), 65536); buf += chunk
                if tag.encode() in buf: return True, time.time()-t
        return False, time.time()-t   # still running -> agent would see timeout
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

out = open("/kaggle/working/p2.jsonl","w"); done = 0
for r, m, ic in cands:
    if done >= N_TRAJ or time.time()-T0 > BUDGET: break
    first = next((x["content"] for x in r["trajectory"] if x["role"]=="user"), "") or ""
    mm = re.search(r"/workspace/([\w.\-]+)", first)
    if not mm: continue
    ws = f"/workspace/{mm.group(1)}"; shutil.rmtree("/workspace", ignore_errors=True); os.makedirs("/workspace")
    t_setup = time.time()
    ok = sp.run(f"git clone -q https://github.com/{m['repo']}.git {ws} && cd {ws} && git checkout -q {m['base_commit']}", shell=True, timeout=600).returncode == 0
    if not ok: print("clone fail", m["instance_id"], flush=True); continue
    venv = "/opt/venv"; shutil.rmtree(venv, ignore_errors=True)
    sp.run(f"uv venv -q -p 3.11 {venv} || uv venv -q {venv}", shell=True)
    env = dict(os.environ, VIRTUAL_ENV=venv, PATH=f"{venv}/bin:"+os.environ["PATH"], HOME="/root")
    pk = " ".join(ic.get("pip_packages") or [])
    inst = ic.get("install","").replace("pip install", "uv pip install", 1)
    sp.run(f"cd {ws} && {('uv pip install -q '+pk+' ;') if pk else ''} {inst} -q; uv pip install -q pytest", shell=True, env=env, timeout=900, capture_output=True)
    sp.run(f"cd {ws} && git config user.email a@b && git config user.name a", shell=True)
    t_setup = time.time()-t_setup
    roots = [ws, "/tmp", "/root", venv]
    sh = Shell(ws, env); steps = []; base_rss = None
    pend = {}
    for x in r["trajectory"]:
        if x["role"] != "assistant" or not x.get("tool_calls"): continue
        for tc in x["tool_calls"]:
            name = tc["function"]["name"]
            try: a = json.loads(tc["function"]["arguments"] or "{}")
            except Exception: a = {}
            if name not in ("execute_bash","str_replace_editor"): continue
            before = snapshot(roots); t = time.time(); finished = True
            if name == "execute_bash":
                cmd = a.get("command","") or ""
                if str(a.get("is_input","")).lower()=="true":
                    if cmd.strip() in ("C-c","C-d","C-z"): sh.interrupt(); time.sleep(1)
                    else: sh.p.stdin.write((cmd+"\n").encode()); sh.p.stdin.flush(); time.sleep(1)
                elif cmd.strip():
                    finished, _ = sh.run(cmd, timeout=float(a.get("timeout") or 30) if str(a.get("timeout","")).replace('.','',1).isdigit() else 30)
            else:
                editor(a, lambda p_: p_)
            dt = time.time()-t
            after = snapshot(roots)
            changed = [k for k,v in after.items() if before.get(k) != v]; deleted = [k for k in before if k not in after]
            wbytes = sum(after[k][1] for k in changed)
            procs = sh.descendants()
            try: cwd, envlen = sh.state()
            except Exception: cwd, envlen = "", 0
            steps.append(dict(tool=name, cmd=(a.get("command") if name=="execute_bash" else a.get("command"))[:200] if a.get("command") else "", finished=finished, secs=round(dt,3),
                files_changed=len(changed), files_deleted=len(deleted), write_bytes=wbytes,
                changed_sample=[c.replace(ws,"$WS") for c in changed[:5]],
                live_procs=len(procs), live_rss_kb=sum(p_[1] for p_ in procs), live_comm=[p_[2] for p_ in procs][:5], cwd=cwd.replace(ws,"$WS"), env_bytes=envlen))
            if not finished:  # agent loop would continue; leave it running like OpenHands does
                pass
    sh.close()
    rec = dict(instance_id=m["instance_id"], repo=m["repo"], resolved=r["resolved"], setup_secs=round(t_setup,1), n_steps=len(steps), steps=steps)
    out.write(json.dumps(rec)+"\n"); out.flush(); done += 1
    live = sum(1 for s in steps if s["live_procs"]); 
    print(f"[{done}] {m['instance_id']} steps={len(steps)} live_steps={live} max_write={max([s['write_bytes'] for s in steps] or [0])} t={time.time()-T0:.0f}s", flush=True)
print("DONE", done)
