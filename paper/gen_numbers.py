"""Write paper/numbers.tex and paper/data/p7_table.tex from the raw results."""
import json, os, statistics

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "results")


def load(name):
    p = os.path.join(RES, name)
    return [json.loads(l) for l in open(p)] if os.path.exists(p) else None


def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))]


def kb(b):
    return f"{b/1e6:.1f}\\,MB" if b >= 1e6 else f"{b/1e3:.0f}\\,KB"


def msf(s):
    return f"{s*1000:.0f}\\,ms" if s < 1 else f"{s:.1f}\\,s"


m = {}
p1 = json.load(open(os.path.join(RES, "p1_static_scan.json")))
m["pOneRuns"] = f"{p1['openhands']['traj'] + p1['sweagent']['traj']:,}"
m["pOneCalls"] = f"{(p1['openhands']['steps'] + p1['sweagent']['steps'])/1e6:.1f}M"

for ph in ("p4", "p5", "p6"):
    R = load(f"{ph}_fidelity.jsonl")
    if not R:
        continue
    F = [f for r in R for f in r["fidelity"]]
    t = ph.replace("p4", "Four").replace("p5", "Five").replace("p6", "Six")
    same = sum(f["same"] for f in F)
    m[f"p{t}Same"] = f"{same:,}"
    m[f"p{t}N"] = f"{len(F):,}"
    m[f"p{t}Pct"] = f"{100*same/len(F):.1f}"
    m[f"p{t}Runs"] = f"{len(R)}"
    m[f"p{t}Steps"] = f"{sum(r['n_steps'] for r in R):,}"
    m[f"p{t}Live"] = f"{sum(r['live_steps'] for r in R)}"
    m[f"p{t}LivePct"] = f"{100*sum(r['live_steps'] for r in R)/sum(r['n_steps'] for r in R):.2f}"
    for k, f_ in (("delta_gz", kb), ("t_ckpt", msf), ("t_apply", msf)):
        xs = [f[k] for f in F]
        for p, pn in ((0.5, "Med"), (0.9, "Ninety"), (0.99, "NinetyNine")):
            m[f"p{t}{k.replace('_','').replace('deltagz','Gz').replace('tckpt','Ckpt').replace('tapply','Apply')}{pn}"] = f_(q(xs, p))
        m[f"p{t}{k.replace('_','').replace('deltagz','Gz').replace('tckpt','Ckpt').replace('tapply','Apply')}Max"] = f_(max(xs))
    xs = [f["delta_files"] for f in F]
    m[f"p{t}FilesMed"], m[f"p{t}FilesNinety"], m[f"p{t}FilesNinetyNine"] = (str(q(xs, p)) for p in (0.5, 0.9, 0.99))

p7p = os.path.join(RES, "p7_kvm.json")
if os.path.exists(p7p):
    d = json.load(open(p7p))
    rows = []
    for name, v in d.items():
        R = v["rows"]
        med = lambda k: statistics.median([r[k] for r in R if r.get(k) is not None])
        dirty = [r["mem_dirty_bytes"] for r in R if r.get("mem_dirty_bytes")]
        rows.append(" & ".join([
            name.replace("%", "\\%"),
            kb(med("mem_dirty_bytes")) if dirty else "n/a", kb(med("diff_bytes")),
            f"{med('mem_pause_ms'):.0f}", f"{med('diff_ckpt_ms'):.0f}",
            f"{med('mem_resume_exec_ms'):.0f}", f"{med('diff_restore_fresh_ms'):.0f}", f"{med('diff_restore_pool_ms'):.0f}",
            f"{sum(r['diff_identical'] for r in R)}/{len(R)}",
        ]) + " \\\\")
        m.setdefault("pSevenTrials", str(len(R)))
    m["pSevenRows"] = " ".join(rows)
    m["pSevenCreate"] = f"{statistics.median([r['create_ms'] for v in d.values() for r in v['rows']]):.0f}"

R6 = load("p6_fidelity.jsonl")
if R6:
    xs = sorted(max(f["delta_gz"], 100) for r in R6 for f in r["fidelity"])
    with open(os.path.join(HERE, "data", "p6_cdf.dat"), "w") as o:
        o.write("kb frac\n")
        for i, x in enumerate(xs):
            if i % 6 == 0 or i == len(xs) - 1:
                o.write(f"{x/1000:.3f} {(i+1)/len(xs):.4f}\n")
mm = os.path.join(RES, "p6_mismatch.json")
if os.path.exists(mm):
    items = json.load(open(mm))
    tex = lambda s: s.replace("%", "\\%").replace("&", "\\&").replace("<span class=\"mono\">", "\\texttt{").replace("</span>", "}")
    with open(os.path.join(HERE, "data", "p6_mismatch.tex"), "w") as o:
        o.write("\\paragraph{The remaining mismatches (p6).}\n\\begin{itemize}\n")
        for it in items:
            o.write(f"\\item \\textbf{{{it['n']} {tex(it['title'])}.}} {tex(it['text'])}\n")
        o.write("\\end{itemize}\n")

with open(os.path.join(HERE, "numbers.tex"), "w") as o:
    for k, v in sorted(m.items()):
        o.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")
print(len(m), "macros")
