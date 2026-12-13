import pyarrow.parquet as pq, json, re, collections, random
from huggingface_hub import hf_hub_download
random.seed(0)
Q = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?.*?\n.*?\n\1\b", re.S)
BG = re.compile(r"(?<![&|>0-9])&(?![&>])")
DAEMON = re.compile(r"(?:^|[;&|(]\s*|\n\s*|&&\s*)(?:sudo\s+|timeout\s+\S+\s+|env\s+\S+=\S+\s+)*(?:python3?\s+-m\s+)?(nohup|setsid|disown|tmux|screen\s+-d|daemonize|start-stop-daemon|systemctl\s+start|service\s+\S+\s+start|docker\s+run\s+[^|;]*-d\b|redis-server|mongod|postgres\b|pg_ctl|mysqld|http\.server|uvicorn|gunicorn|flask\s+run|runserver|npm\s+(run\s+)?(start|dev|serve)|yarn\s+(start|dev)|jupyter|celery\s+worker)\b")
SHELLSTATE = re.compile(r"(^|[;&|]\s*|\n)\s*(cd|export|source|\.|alias|set|unset|pushd|popd|conda\s+activate|ulimit|shopt)\b")
INTERRUPT = re.compile(r"^\s*(C-c|C-d|C-z)\s*$")
STILL = re.compile(r"(command (is )?still running|no new output after|\[Command timed out|timed out after|process is still running|send keys to interrupt)", re.I)
def clean(c):
    c = HEREDOC.sub(" ", c); c = Q.sub("''", c); return c
def classify(cmd):
    if re.match(r"\s*(edit|create|open|goto|scroll_|search_|find_file|submit)\b", cmd): return set()
    c = clean(cmd); f = set()
    if BG.search(c): f.add("bg_amp")
    if DAEMON.search(c): f.add("daemon")
    if SHELLSTATE.search(c): f.add("shell_state")
    if INTERRUPT.match(cmd): f.add("interrupt")
    return f
S = {}
ex = collections.defaultdict(list)
def bump(d, k, n=1): d[k] = d.get(k, 0) + n
# ---------- OpenHands ----------
p = hf_hub_download("nebius/SWE-rebench-openhands-trajectories","trajectories.parquet", repo_type="dataset")
oh = dict(traj=0, steps=0, tools=collections.Counter(), flags=collections.Counter(), traj_live=0, traj_shellonly=0, traj_clean=0, steps_live=0, steps_shell=0, live_frac=[], ipy=0)
for b in pq.ParquetFile(p).iter_batches(batch_size=200, columns=["trajectory"]):
    for row in b.column(0).to_pylist():
        oh["traj"] += 1
        pending = {}; live_steps = 0; shell_steps = 0; n = 0
        for m in row:
            if m["role"] == "assistant" and m.get("tool_calls"):
                for tc in m["tool_calls"]:
                    name = tc["function"]["name"]; oh["tools"][name] += 1; n += 1
                    try: a = json.loads(tc["function"]["arguments"] or "{}")
                    except Exception: a = {}
                    fl = set()
                    if "ipython" in name: fl.add("ipython")
                    if name == "execute_bash":
                        cmd = a.get("command", "") or ""
                        fl |= classify(cmd)
                        if str(a.get("is_input","")).lower() == "true": fl.add("is_input")
                    pending[tc["id"]] = (fl, name, a)
            elif m["role"] == "tool" and m.get("tool_call_id") in pending:
                fl, name, a = pending.pop(m["tool_call_id"])
                if name == "execute_bash" and STILL.search(m.get("content") or ""): fl.add("still_running")
                for x in fl: oh["flags"][x] += 1
                live = bool(fl & {"bg_amp","daemon","still_running","ipython"}) or ("is_input" in fl and "interrupt" not in fl)
                if live:
                    live_steps += 1
                    if len(ex["oh_"+sorted(fl & {"bg_amp","daemon","is_input","still_running","ipython"})[0]]) < 15 and random.random() < 0.05:
                        ex["oh_"+sorted(fl & {"bg_amp","daemon","is_input","still_running","ipython"})[0]].append((a.get("command") or a.get("code") or "")[:300])
                elif "shell_state" in fl: shell_steps += 1
        oh["steps"] += n; oh["steps_live"] += live_steps; oh["steps_shell"] += shell_steps
        if live_steps: oh["traj_live"] += 1
        elif shell_steps: oh["traj_shellonly"] += 1
        else: oh["traj_clean"] += 1
        if n: oh["live_frac"].append(live_steps / n)
lf = sorted(oh.pop("live_frac")); oh["live_frac_p50"] = lf[len(lf)//2]; oh["live_frac_p90"] = lf[int(len(lf)*.9)]; oh["live_frac_mean"] = sum(lf)/len(lf)
oh["tools"] = dict(oh["tools"].most_common(12)); oh["flags"] = dict(oh["flags"])
S["openhands"] = oh; print(json.dumps(oh, indent=1), flush=True)
# ---------- SWE-agent ----------
ACT = re.compile(r"```(?:bash|sh)?\n(.*?)```", re.S)
sw = dict(traj=0, steps=0, flags=collections.Counter(), traj_live=0, traj_shellonly=0, traj_clean=0, steps_live=0, steps_shell=0)
for i in range(12):
    p = hf_hub_download("nebius/SWE-agent-trajectories", f"data/train-{i:05d}-of-00012.parquet", repo_type="dataset")
    for b in pq.ParquetFile(p).iter_batches(batch_size=200, columns=["trajectory"]):
        for row in b.column(0).to_pylist():
            sw["traj"] += 1; live_steps = shell_steps = 0
            for m in row:
                if m.get("role") != "ai": continue
                acts = ACT.findall(m.get("text") or "")
                if not acts: continue
                cmd = acts[-1]; sw["steps"] += 1
                fl = classify(cmd)
                for x in fl: sw["flags"][x] += 1
                if fl & {"bg_amp","daemon"}:
                    live_steps += 1
                    if len(ex["swea"]) < 20 and random.random() < 0.05: ex["swea"].append(cmd[:300])
                elif "shell_state" in fl: shell_steps += 1
            sw["steps_live"] += live_steps; sw["steps_shell"] += shell_steps
            if live_steps: sw["traj_live"] += 1
            elif shell_steps: sw["traj_shellonly"] += 1
            else: sw["traj_clean"] += 1
sw["flags"] = dict(sw["flags"]); S["sweagent"] = sw; print(json.dumps(sw, indent=1))
S["examples"] = ex
json.dump(S, open("/kaggle/working/p1.json","w"), indent=1)
print(json.dumps(ex, indent=1)[:6000])
