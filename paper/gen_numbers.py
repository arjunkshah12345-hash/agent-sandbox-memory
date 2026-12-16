"""Write paper/numbers.tex and paper/data/* from results/.

Every paper macro is derived here. Optional results/q1_summary.json fills
data/q1_section.tex when present; otherwise that file is empty so \\input is safe.
"""
from __future__ import annotations

import json
import os
import statistics

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "results")
DATA = os.path.join(HERE, "data")
os.makedirs(DATA, exist_ok=True)


def load_jsonl(name: str):
    p = os.path.join(RES, name)
    if not os.path.exists(p):
        return None
    return [json.loads(l) for l in open(p) if l.strip()]


def load_json(name: str):
    p = os.path.join(RES, name)
    if not os.path.exists(p):
        return None
    return json.load(open(p))


def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))]


def kb(b):
    return f"{b/1e6:.1f}\\,MB" if b >= 1e6 else f"{b/1e3:.0f}\\,KB"


def msf(s):
    return f"{s*1000:.0f}\\,ms" if s < 1 else f"{s:.1f}\\,s"


def pct(x, digits=1):
    return f"{100.0 * x:.{digits}f}"


def tex_escape(s: str) -> str:
    return (
        s.replace("\\", "\\textbackslash{}")
        .replace("%", "\\%")
        .replace("&", "\\&")
        .replace("#", "\\#")
        .replace("_", "\\_")
        .replace("{", "\\{")
        .replace("}", "\\}")
    )


m: dict[str, str] = {}

# ---------------------------------------------------------------------------
# p1
# ---------------------------------------------------------------------------
p1 = load_json("p1_static_scan.json")
oh, sw = p1["openhands"], p1["sweagent"]
m["pOneRuns"] = f"{oh['traj'] + sw['traj']:,}"
m["pOneCalls"] = f"{(oh['steps'] + sw['steps'])/1e6:.1f}M"
m["pOneOhLivePct"] = pct(oh["steps_live"] / oh["steps"], 2)
m["pOneSwLivePct"] = pct(sw["steps_live"] / sw["steps"], 2)
m["pOneOhNever"] = pct((oh["traj"] - oh["traj_live"]) / oh["traj"], 1)
m["pOneSwNever"] = pct((sw["traj"] - sw["traj_live"]) / sw["traj"], 1)
m["pOneOhShell"] = pct(oh["flags"]["shell_state"] / oh["steps"], 0)
m["pOneSwShell"] = pct(sw["flags"]["shell_state"] / sw["steps"], 0)
m["pOneOhTraj"] = f"{oh['traj']:,}"
m["pOneSwTraj"] = f"{sw['traj']:,}"
m["pOneOhSteps"] = f"{oh['steps']:,}"
m["pOneSwSteps"] = f"{sw['steps']:,}"

# ---------------------------------------------------------------------------
# p2 write volume
# ---------------------------------------------------------------------------
R2 = load_jsonl("p2_replay_deltas.jsonl")
if R2:
    steps = [s for r in R2 for s in r["steps"]]
    zero = sum(1 for s in steps if s["files_changed"] == 0)
    wb = [s["write_bytes"] for s in steps]
    m["pTwoSteps"] = f"{len(steps):,}"
    m["pTwoZeroPct"] = pct(zero / len(steps), 1)
    m["pTwoWriteNinety"] = kb(q(wb, 0.9))
    m["pTwoWriteNinetyNine"] = kb(q(wb, 0.99))

# ---------------------------------------------------------------------------
# p4–p6 fidelity
# ---------------------------------------------------------------------------
for ph in ("p4", "p5", "p6"):
    R = load_jsonl(f"{ph}_fidelity.jsonl")
    if not R:
        continue
    F = [f for r in R for f in r["fidelity"]]
    t = ph.replace("p4", "Four").replace("p5", "Five").replace("p6", "Six")
    same = sum(f["same"] for f in F)
    m[f"p{t}Same"] = f"{same:,}"
    m[f"p{t}N"] = f"{len(F):,}"
    m[f"p{t}Pct"] = f"{100 * same / len(F):.1f}"
    m[f"p{t}Runs"] = f"{len(R)}"
    m[f"p{t}Steps"] = f"{sum(r['n_steps'] for r in R):,}"
    m[f"p{t}Live"] = f"{sum(r['live_steps'] for r in R)}"
    m[f"p{t}LivePct"] = f"{100 * sum(r['live_steps'] for r in R) / sum(r['n_steps'] for r in R):.2f}"
    for k, f_ in (("delta_gz", kb), ("t_ckpt", msf), ("t_apply", msf)):
        xs = [f[k] for f in F]
        for p, pn in ((0.5, "Med"), (0.9, "Ninety"), (0.99, "NinetyNine")):
            key = (
                k.replace("_", "")
                .replace("deltagz", "Gz")
                .replace("tckpt", "Ckpt")
                .replace("tapply", "Apply")
            )
            m[f"p{t}{key}{pn}"] = f_(q(xs, p))
        key = (
            k.replace("_", "")
            .replace("deltagz", "Gz")
            .replace("tckpt", "Ckpt")
            .replace("tapply", "Apply")
        )
        m[f"p{t}{key}Max"] = f_(max(xs))
    xs = [f["delta_files"] for f in F]
    m[f"p{t}FilesMed"] = str(q(xs, 0.5))
    m[f"p{t}FilesNinety"] = str(q(xs, 0.9))
    m[f"p{t}FilesNinetyNine"] = str(q(xs, 0.99))

R6 = load_jsonl("p6_fidelity.jsonl")
if R6:
    xs = sorted(max(f["delta_gz"], 100) for r in R6 for f in r["fidelity"])
    with open(os.path.join(DATA, "p6_cdf.dat"), "w") as o:
        o.write("kb frac\n")
        for i, x in enumerate(xs):
            if i % 6 == 0 or i == len(xs) - 1:
                o.write(f"{x/1000:.3f} {(i+1)/len(xs):.4f}\n")

mm = load_json("p6_mismatch.json")
if mm:
    def mismatch_tex(s: str) -> str:
        return (
            s.replace("%", "\\%")
            .replace("&", "\\&")
            .replace('<span class="mono">', "\\texttt{")
            .replace("</span>", "}")
        )

    with open(os.path.join(DATA, "p6_mismatch.tex"), "w") as o:
        o.write("\\paragraph{The remaining mismatches (p6).}\n\\begin{itemize}\n")
        for it in mm:
            o.write(
                f"\\item \\textbf{{{it['n']} {mismatch_tex(it['title'])}.}} "
                f"{mismatch_tex(it['text'])}\n"
            )
        o.write("\\end{itemize}\n")

# ---------------------------------------------------------------------------
# p7
# ---------------------------------------------------------------------------
p7 = load_json("p7_kvm.json")
if p7:
    rows_tex = []
    ratios = []
    for name, v in p7.items():
        R = v["rows"]
        med = lambda k: statistics.median([r[k] for r in R if r.get(k) is not None])
        dirty = [r["mem_dirty_bytes"] for r in R if r.get("mem_dirty_bytes")]
        dmed = med("mem_dirty_bytes") if dirty else None
        fmed = med("diff_bytes")
        if dmed and fmed:
            ratios.append(dmed / fmed)
        rows_tex.append(
            " & ".join(
                [
                    name.replace("%", "\\%"),
                    kb(dmed) if dirty else "n/a",
                    kb(fmed),
                    f"{med('mem_pause_ms'):.0f}",
                    f"{med('diff_ckpt_ms'):.0f}",
                    f"{med('mem_resume_exec_ms'):.0f}",
                    f"{med('diff_restore_fresh_ms'):.0f}",
                    f"{med('diff_restore_pool_ms'):.0f}",
                    f"{sum(r['diff_identical'] for r in R)}/{len(R)}",
                ]
            )
            + " \\\\"
        )
        m.setdefault("pSevenTrials", str(len(R)))
    m["pSevenRows"] = " ".join(rows_tex)
    m["pSevenCreate"] = (
        f"{statistics.median([r['create_ms'] for v in p7.values() for r in v['rows']]):.0f}"
    )
    if ratios:
        m["pSevenRatioLo"] = f"{min(ratios):.1f}" if min(ratios) < 10 else f"{min(ratios):.0f}"
        m["pSevenRatioHi"] = f"{max(ratios):,.0f}"
    # keep hand-written p7_text.tex; rewrite ratios into a small snippet if needed
    with open(os.path.join(DATA, "p7_text.tex"), "w") as o:
        o.write(
            r"""We ran Jasmine on a GitHub Actions \texttt{ubuntu-24.04} runner (AMD EPYC 9V74, 4
vCPU, 16\,GB, \texttt{/dev/kvm}) with a \texttt{python:3.12-slim} template. Each trial
creates a sandbox, runs one agent-like step, then checkpoints the same state both ways.
The \emph{memory path} is Jasmine's pause, a Firecracker Diff snapshot of dirty pages
merged onto a reflink of the base memory, followed by resume and a first
\texttt{exec}. The \emph{diff path} tars every file newer than a marker inside the guest
and copies it to the host; restore writes the tarball into either a freshly created
sandbox or a pre-warmed one, extracts it and runs a first \texttt{exec}. Three workloads
write random (incompressible) files sized to the p5 p50, p90 and p99 checkpoints; the
fourth is a real \texttt{pip install requests}. Table~\ref{tab:p7} reports medians of
\pSevenTrials{} trials each.

\begin{table*}[t]\centering\footnotesize\setlength{\tabcolsep}{5pt}
\begin{tabular}{lrrrrrrrr}\toprule
 & \multicolumn{2}{c}{state stored} & \multicolumn{2}{c}{save (ms)} & \multicolumn{3}{c}{restore to first exec (ms)} & \\
\cmidrule(lr){2-3}\cmidrule(lr){4-5}\cmidrule(lr){6-8}
Workload & dirty memory & file diff & pause & diff & resume & diff, fresh VM & diff, warm VM & files identical\\\midrule
\pSevenRows
\bottomrule
\end{tabular}
\caption{p7: Firecracker memory snapshots (Jasmine pause/resume) against file-diff
checkpoints for the same sandbox state on the same host. Medians of \pSevenTrials{}
trials. Creating a sandbox from the template takes \pSevenCreate\,ms (median).}\label{tab:p7}
\end{table*}

\paragraph{State size.} The file diff is \pSevenRatioLo$\times$ to \pSevenRatioHi$\times$ smaller than the
dirty memory a diff snapshot must store (17\,MB against 11\,KB at the p50 workload),
and the memory path also keeps the changed disk blocks on top. Most dirty memory is
page cache and allocator state the next step does not need.

\paragraph{Restore latency.} For the median and p90 checkpoint, restoring into a warm
sandbox takes 55--76\,ms against 65--66\,ms to resume the snapshot: roughly parity. For
the 12\,MB and \texttt{pip install} workloads the diff path is 200--230\,ms slower,
because the tarball crosses the host--guest file API and is extracted by \texttt{tar}.
Restoring into a freshly created sandbox adds the create time.

\paragraph{Save latency.} Our prototype's diff save (301--698\,ms) is slower than
pause (234--688\,ms). Almost all of it is the prototype walking the entire guest
filesystem with \texttt{find}: the p50 and p90 saves differ by only 13\,ms despite
20$\times$ more data, which puts the walk at roughly 290\,ms. A production system
would read the diff directly from an overlay upper directory or block-level change
tracking, removing the walk; we have not measured that.

\paragraph{Fidelity.} All 80 diff restores reproduced every changed file byte for byte
(SHA-256).

\paragraph{Takeaway.} On the same host, file diffs win decisively on state size, which
is what sets the cost of idle agents, migration and forking, and are at parity on
restore latency for typical checkpoints. Large checkpoints and our walk-based save are
slower than Firecracker's highly optimized snapshot path. That supports diff-first
checkpoints as the default for storage and portability, with memory snapshots kept for
live processes and large, latency-sensitive restores.
"""
        )

# ---------------------------------------------------------------------------
# E2 pilot (history memoization negative)
# ---------------------------------------------------------------------------
e2p = os.path.join(RES, "pilots", "e2_pilot_K3.jsonl")
if os.path.exists(e2p):
    hits = execs = 0
    for line in open(e2p):
        if not line.strip():
            continue
        d = json.loads(line)
        for r in d.get("runs") or []:
            hits += int(r.get("n_hit") or 0)
            execs += int(r.get("n_exec") or 0)
    m["eTwoHits"] = str(hits)
    m["eTwoExecs"] = str(execs)
    m["eTwoHitPct"] = pct(hits / execs, 1) if execs else "0"

# ---------------------------------------------------------------------------
# E3 observational memoization
# ---------------------------------------------------------------------------
e3 = load_json("e3_summary.json")
if e3:
    m["eThreeRepos"] = str(e3["n_repos"])
    m["eThreeTasks"] = str(e3["n_tasks"])
    m["eThreeRuns"] = str(e3["n_runs"])
    m["eThreeCalls"] = f"{e3['n_cacheable']:,}"
    m["eThreeIncorrect"] = str(e3["n_incorrect_obs"])

    scopes = e3["by_scope"]
    for key, prefix in (
        ("all", "eThreeAll"),
        ("run", "eThreeRun"),
        ("task", "eThreeTask"),
        ("repo", "eThreeRepo"),
    ):
        b = scopes[key]
        m[f"{prefix}Hit"] = pct(b["hit_rate"], 1)
        m[f"{prefix}Hits"] = f"{b['hits']:,}"
        m[f"{prefix}CiLo"] = pct(b["ci95"][0], 1)
        m[f"{prefix}CiHi"] = pct(b["ci95"][1], 1)
        m[f"{prefix}Norm"] = pct(b["correct_norm"], 1)
        m[f"{prefix}Exact"] = pct(b["correct_exact"], 1)
        m[f"{prefix}Writes"] = pct(b["correct_writes"], 1)

    ha = e3["baselines"]["history_all"]
    hr = e3["baselines"]["history_ro"]
    m["eThreeHistHit"] = pct(ha["hit_rate"], 1)
    m["eThreeHistHits"] = f"{ha['hits']:,}"
    m["eThreeHistNorm"] = pct(ha["correct_norm"], 1)
    m["eThreeHistCiLo"] = pct(ha["ci95"][0], 1)
    m["eThreeHistCiHi"] = pct(ha["ci95"][1], 1)
    m["eThreeHistRoHit"] = pct(hr["hit_rate"], 1)
    m["eThreeHistRoHits"] = f"{hr['hits']:,}"
    m["eThreeHistRoNorm"] = pct(hr["correct_norm"], 1)
    m["eThreeHistRoCiLo"] = pct(hr["ci95"][0], 1)
    m["eThreeHistRoCiHi"] = pct(hr["ci95"][1], 1)

    task_hr = scopes["task"]["hit_rate"]
    all_hr = scopes["all"]["hit_rate"]
    m["eThreeFairRatio"] = f"{task_hr / hr['hit_rate']:.1f}"
    m["eThreeAllVsHist"] = f"{all_hr / ha['hit_rate']:.1f}"
    m["eThreeAllVsHistRo"] = f"{all_hr / hr['hit_rate']:.1f}"
    m["eThreeSecHit"] = pct(e3["seconds_hit_rate"], 1)

    # Economics from raw jsonl
    saved = tval = secs_all = 0.0
    n_runs = 0
    editor_hits = obs_hits = bash_ro_hits = 0
    strict_wrong_run = 0
    for line in open(os.path.join(RES, "e3.jsonl")):
        row = json.loads(line)
        n_runs += 1
        for c in row.get("calls") or []:
            if c.get("kind") == "skip" or not c.get("cacheable"):
                continue
            secs_all += float(c.get("secs") or 0)
            tval += float(c.get("t_val") or 0)
            if "obs" not in c:
                continue
            o = c["obs"]
            obs_hits += 1
            if o.get("ok_n"):
                saved += float(o.get("saved") or 0)
            cmd = c.get("cmd") or ""
            if c.get("tool") == "str_replace_editor" and (
                c.get("ro") or cmd.startswith("editor:view")
            ):
                editor_hits += 1
            elif c.get("ro"):
                bash_ro_hits += 1
            if (not o.get("ok_n")) and o.get("strict") and o.get("scope") == "run":
                strict_wrong_run += 1

    m["eThreeSavedSec"] = f"{saved:.1f}"
    m["eThreeValSec"] = f"{tval:.1f}"
    m["eThreeCacheSec"] = f"{secs_all:.1f}"
    m["eThreeSavePerRun"] = f"{saved / n_runs:.2f}"
    m["eThreeEditorShare"] = pct(editor_hits / obs_hits, 1) if obs_hits else "0"
    m["eThreeTrivialShare"] = (
        pct((editor_hits + bash_ro_hits) / obs_hits, 1) if obs_hits else "0"
    )
    m["eThreeStrictWrongRun"] = str(strict_wrong_run)
    m["eThreeVerdict"] = e3.get("verdict", "")

    # Scope hit-rate bars for pgfplots
    with open(os.path.join(DATA, "e3_scope.dat"), "w") as o:
        o.write("label obs histro histall\n")
        # order for figure: task (primary), all, run, repo, plus baselines as separate table
        o.write(
            f"task {scopes['task']['hit_rate']:.6f} {hr['hit_rate']:.6f} {ha['hit_rate']:.6f}\n"
        )
        o.write(
            f"all {scopes['all']['hit_rate']:.6f} {hr['hit_rate']:.6f} {ha['hit_rate']:.6f}\n"
        )
        o.write(
            f"run {scopes['run']['hit_rate']:.6f} {hr['hit_rate']:.6f} {ha['hit_rate']:.6f}\n"
        )
        o.write(
            f"repo {scopes['repo']['hit_rate']:.6f} {hr['hit_rate']:.6f} {ha['hit_rate']:.6f}\n"
        )

    with open(os.path.join(DATA, "e3_ctype.dat"), "w") as o:
        o.write("type calls obs histro\n")
        order = [
            "editor_view",
            "bash_test",
            "bash_ro",
            "bash_other",
            "bash_python",
            "bash_install",
            "editor_edit",
            "bash_git",
        ]
        for ct in order:
            v = e3["by_call_type"].get(ct)
            if not v:
                continue
            o.write(
                f"{ct.replace('_', '')} {v['calls']} {v['obs_hit_rate']:.6f} "
                f"{v['hist_ro_hit_rate']:.6f}\n"
            )

    with open(os.path.join(DATA, "e3_econ.dat"), "w") as o:
        o.write("metric seconds\n")
        o.write(f"saved {saved:.3f}\n")
        o.write(f"validation {tval:.3f}\n")
        o.write(f"cacheable {secs_all:.3f}\n")

    # Call-type table rows
    rows = []
    for ct in order:
        v = e3["by_call_type"].get(ct)
        if not v:
            continue
        label = ct.replace("_", "\\_")
        rows.append(
            f"{label} & {v['calls']:,} & {pct(v['obs_hit_rate'], 1)}\\% & "
            f"{pct(v['hist_ro_hit_rate'], 1)}\\% & {pct(v['seconds_hit_rate'], 1)}\\% \\\\"
        )
    m["eThreeCtypeRows"] = "\n".join(rows)

    # Incorrect-hit short table (categories, not full cmds to save space)
    cats = {
        "git log / incomplete .git obs": 0,
        "order-sensitive find/ls": 0,
        "pipeline / content drift": 0,
        "strict-matched nondeterminism": 0,
    }
    for inc in e3.get("incorrect_obs_hits") or []:
        cmd = (inc.get("cmd") or "").lower()
        if "git log" in cmd:
            cats["git log / incomplete .git obs"] += 1
        elif "find " in cmd or cmd.rstrip().endswith("ls tests/") or "ls tests" in cmd:
            cats["order-sensitive find/ls"] += 1
        elif "grep" in cmd:
            cats["pipeline / content drift"] += 1
        else:
            cats["strict-matched nondeterminism"] += 1
    m["eThreeIncorrectCats"] = "\n".join(
        f"{tex_escape(k)} & {v} \\\\" for k, v in cats.items() if v
    )

# ---------------------------------------------------------------------------
# Optional Q1 (history-keyed memoization measurement on full public corpus)
# ---------------------------------------------------------------------------
q1 = load_json("q1_summary.json")
q1_section_path = os.path.join(DATA, "q1_section.tex")
if q1 is None:
    with open(q1_section_path, "w") as o:
        o.write("% q1_summary.json not present; section omitted.\n")
    m["qOnePresent"] = "0"
    # Stubs so abstract macros resolve if the sentence remains while q1 is absent.
    for k, v in (
        ("qOneRuns", "?"),
        ("qOneTasks", "?"),
        ("qOneOhEvalHit", "?"),
        ("qOneSwEvalHit", "?"),
        ("qOneSwEvalNorm", "?"),
        ("qOneOhDifferNorm", "?"),
        ("qOneSwDifferNorm", "?"),
    ):
        m[k] = v
else:
    m["qOnePresent"] = "1"
    stats = q1.get("stats") or {}
    memo = q1.get("memo") or {}
    scaling = q1.get("scaling") or {}
    tax = q1.get("taxonomy_shares") or {}
    det = q1.get("determinism") or {}

    oh_s, sw_s = stats.get("openhands") or {}, stats.get("sweagent") or {}
    oh_t, sw_t = tax.get("openhands") or {}, tax.get("sweagent") or {}
    oh_runs = int(oh_s.get("runs") or 0)
    sw_runs = int(sw_s.get("runs") or 0)
    oh_tasks = int(oh_s.get("n_instances") or 0)
    sw_tasks = int(sw_s.get("n_instances") or 0)
    m["qOneRuns"] = f"{oh_runs + sw_runs:,}"
    m["qOneTasks"] = f"{oh_tasks + sw_tasks:,}"
    m["qOneOhRuns"] = f"{oh_runs:,}"
    m["qOneSwRuns"] = f"{sw_runs:,}"
    m["qOneOhTasks"] = f"{oh_tasks:,}"
    m["qOneSwTasks"] = f"{sw_tasks:,}"
    m["qOneOhNeedVm"] = pct(oh_t.get("need_vm_share") or 0, 1)
    m["qOneSwNeedVm"] = pct(sw_t.get("need_vm_share") or 0, 1)
    m["qOneOhLight"] = pct((oh_t.get("light") or {}).get("share_of_sandbox") or 0, 1)
    m["qOneSwLight"] = pct((sw_t.get("light") or {}).get("share_of_sandbox") or 0, 1)

    def _memo_cell(split: str, kind: str = "all") -> dict:
        return ((memo.get(split) or {}).get(kind)) or {}

    def _det_cell(split: str, kind: str = "all") -> dict:
        return ((det.get(split) or {}).get(kind)) or _memo_cell(split, kind)

    oh_eval = _memo_cell("openhands/eval")
    sw_eval = _memo_cell("sweagent/eval")
    oh_fr = _memo_cell("openhands/eval", "file_r")
    oh_fw = _memo_cell("openhands/eval", "file_w")
    sw_fr = _memo_cell("sweagent/eval", "file_r")

    m["qOneOhEvalHit"] = pct(oh_eval.get("hit_rate") or 0, 1)
    m["qOneOhEvalNorm"] = pct(oh_eval.get("correct_norm") or 0, 1)
    m["qOneOhEvalExact"] = pct(oh_eval.get("correct_exact") or 0, 1)
    m["qOneOhEvalHits"] = f"{int(oh_eval.get('hits') or 0):,}"
    m["qOneOhEvalCalls"] = f"{int(oh_eval.get('calls') or 0):,}"
    m["qOneSwEvalHit"] = pct(sw_eval.get("hit_rate") or 0, 1)
    m["qOneSwEvalNorm"] = pct(sw_eval.get("correct_norm") or 0, 1)
    m["qOneSwEvalExact"] = pct(sw_eval.get("correct_exact") or 0, 1)
    m["qOneSwEvalHits"] = f"{int(sw_eval.get('hits') or 0):,}"
    m["qOneSwEvalCalls"] = f"{int(sw_eval.get('calls') or 0):,}"
    m["qOneOhFileRHit"] = pct(oh_fr.get("hit_rate") or 0, 1)
    m["qOneOhFileWHit"] = pct(oh_fw.get("hit_rate") or 0, 2)
    m["qOneSwFileRNorm"] = pct(sw_fr.get("correct_norm") or 0, 1)

    oh_det = _det_cell("openhands/eval")
    sw_det = _det_cell("sweagent/eval")
    # differ_norm = 1 - correct_norm when only memo is available
    oh_dn = oh_det.get("differ_norm")
    if oh_dn is None and oh_det.get("correct_norm") is not None:
        oh_dn = 1.0 - float(oh_det["correct_norm"])
    sw_dn = sw_det.get("differ_norm")
    if sw_dn is None and sw_det.get("correct_norm") is not None:
        sw_dn = 1.0 - float(sw_det["correct_norm"])
    oh_de = oh_det.get("differ_exact")
    if oh_de is None and oh_det.get("correct_exact") is not None:
        oh_de = 1.0 - float(oh_det["correct_exact"])
    sw_de = sw_det.get("differ_exact")
    if sw_de is None and sw_det.get("correct_exact") is not None:
        sw_de = 1.0 - float(sw_det["correct_exact"])
    m["qOneOhDifferNorm"] = pct(oh_dn or 0, 1)
    m["qOneSwDifferNorm"] = pct(sw_dn or 0, 1)
    m["qOneOhDifferExact"] = pct(oh_de or 0, 1)
    m["qOneSwDifferExact"] = pct(sw_de or 0, 1)

    # Pre-registered H1 falsification (H1_memoization.md): reject if hit <10% at k=8
    # OR correct_norm <90%. We also report the full-EVAL hit (OpenHands <10%).
    oh_scale = scaling.get("openhands") or {}
    sw_scale = scaling.get("sweagent") or {}
    m["qOneOhScaleN"] = str(int(oh_scale.get("n_instances") or 0))
    m["qOneSwScaleN"] = str(int(sw_scale.get("n_instances") or 0))
    k_names = {2: "Two", 4: "Four", 8: "Eight", 16: "Sixteen", 32: "ThirtyTwo"}
    for fw_prefix, block in (("Oh", oh_scale), ("Sw", sw_scale)):
        for k, kn in k_names.items():
            cell = block.get(str(k)) or {}
            if not cell:
                continue
            tag = f"qOne{fw_prefix}ScaleK{kn}"
            m[tag] = pct(cell.get("hit_rate") or 0, 1)
            ci = cell.get("ci95") or [None, None]
            if ci[0] is not None:
                m[f"{tag}Lo"] = pct(ci[0], 1)
            if ci[1] is not None:
                m[f"{tag}Hi"] = pct(ci[1], 1)
            if cell.get("correct_norm") is not None:
                m[f"{tag}Norm"] = pct(cell["correct_norm"], 1)

    # H1 outcomes (per framework, EVAL)
    oh_hit = float(oh_eval.get("hit_rate") or 0)
    oh_norm = float(oh_eval.get("correct_norm") or 0)
    sw_hit = float(sw_eval.get("hit_rate") or 0)
    sw_norm = float(sw_eval.get("correct_norm") or 0)
    # OpenHands: full EVAL hit 9.83% < 10% → reject; SWE-agent: 85.5% < 90% → reject unsafe
    # ASCII-only prose (no %, $, \\) so macros are safe in \\newcommand; thresholds
    # are restated with proper math in the surrounding section text.
    # Letter-only names: TeX control sequences cannot contain digits.
    m["qOneOhHOne"] = (
        "rejected on hit-rate falsification"
        if oh_hit < 0.10
        else (
            "rejected on correctness"
            if oh_norm < 0.90
            else "not rejected on EVAL thresholds"
        )
    )
    m["qOneSwHOne"] = (
        "rejected as unsafe"
        if sw_norm < 0.90
        else (
            "rejected on hit-rate falsification"
            if sw_hit < 0.10
            else "not rejected on EVAL thresholds"
        )
    )

    # Scaling dat with CIs for pgfplots
    with open(os.path.join(DATA, "q1_scaling.dat"), "w") as o:
        o.write("fw k hit lo hi\n")
        for fw, block in scaling.items():
            for key in sorted(
                block.keys(), key=lambda x: int(x) if str(x).isdigit() else 10**9
            ):
                if not str(key).isdigit():
                    continue
                cell = block[key]
                hr_ = cell.get("hit_rate")
                if hr_ is None:
                    continue
                ci = cell.get("ci95") or [hr_, hr_]
                o.write(
                    f"{fw} {key} {hr_:.6f} {float(ci[0]):.6f} {float(ci[1]):.6f}\n"
                )

    # Compact taxonomy table (light vs heavy of sandbox; need-VM share)
    tax_table = r"""
\begin{table}[t]\centering\footnotesize\setlength{\tabcolsep}{3.5pt}
\begin{tabular}{@{}lrrrr@{}}\toprule
Framework & runs & tasks & sandbox & light/sandbox\\\midrule
OpenHands & \qOneOhRuns & \qOneOhTasks & \qOneOhNeedVm\% & \qOneOhLight\%\\
SWE-agent & \qOneSwRuns & \qOneSwTasks & \qOneSwNeedVm\% & \qOneSwLight\%\\
\bottomrule
\end{tabular}
\caption{Q1 taxonomy: share of calls that touch the sandbox, and of those, the
share that are light (editor view/edit or read-only shell).}\label{tab:q1tax}
\end{table}
"""

    # Scaling figure with explicit y error bars (bootstrap 95\% CIs)
    scale_fig = r"""
\begin{figure}[t]\centering
\begin{tikzpicture}
\begin{axis}[width=\columnwidth, height=4.4cm, xlabel={rollouts $k$},
  ylabel={hit rate}, ymin=0, ymax=0.28, xmin=1.5, xmax=40,
  xmode=log, log basis x=2,
  xtick={2,4,8,16,32}, xticklabels={2,4,8,16,32},
  grid=major, grid style={gray!20},
  tick label style={font=\scriptsize},
  legend style={font=\scriptsize, at={(0.02,0.98)}, anchor=north west},
  error bars/y dir=both, error bars/y explicit]
"""
    colors = {"openhands": "leaf", "sweagent": "ink"}
    for fw, block in scaling.items():
        coords = []
        for key in sorted(
            block.keys(), key=lambda x: int(x) if str(x).isdigit() else 10**9
        ):
            if not str(key).isdigit():
                continue
            cell = block[key]
            hr_ = cell.get("hit_rate")
            if hr_ is None:
                continue
            ci = cell.get("ci95") or [hr_, hr_]
            # pgfplots error bars: (x,y) +- (0, abs err)
            yerr_lo = max(0.0, hr_ - float(ci[0]))
            yerr_hi = max(0.0, float(ci[1]) - hr_)
            coords.append(
                f"({key},{hr_:.4f}) -= (0,{yerr_lo:.4f}) += (0,{yerr_hi:.4f})"
            )
        if coords:
            col = colors.get(fw, "black")
            scale_fig += (
                f"\\addplot[{col},thick,mark=*,mark size=1.4pt] coordinates "
                f"{{{' '.join(coords)}}};\\addlegendentry{{{tex_escape(fw)}}}\n"
            )
    scale_fig += (
        r"\end{axis}\end{tikzpicture}"
        r"\caption{Q1 history-keyed hit rate vs.\ rollouts $k$ (instances with "
        r"$\ge 32$ runs; 10 random draws per $k$). Error bars are bootstrap 95\% "
        r"CIs over instances (OpenHands $n{=}\qOneOhScaleN$; SWE-agent "
        r"$n{=}\qOneSwScaleN$).}"
        r"\label{fig:q1scale}\end{figure}"
    )

    section = r"""
\section{Workload characterization (Q1)}\label{sec:q1}
This section reports the pre-registered H1 \emph{measurement} on
\qOneRuns{} public trajectories across \qOneTasks{} tasks: history-keyed
cross-run reuse of sandbox tool calls~\cite{tvcache,bunshin}. We do not claim
the mechanism as novel (\S\ref{sec:neg}).

\paragraph{Taxonomy.}
Table~\ref{tab:q1tax}: \qOneOhNeedVm\% / \qOneSwNeedVm\% of calls touch the
sandbox; of those, \qOneOhLight\% / \qOneSwLight\% are light
(view/edit/read-only shell). OpenHands file-write hits are only
\qOneOhFileWHit\% against file-read \qOneOhFileRHit\% on EVAL---edits almost
never collide at a shared history key.

""" + tax_table + r"""
\paragraph{EVAL hit rates and pre-registered H1 outcome.}
On the held-out EVAL split, OpenHands history-keyed hit rate is
\qOneOhEvalHit\% (\qOneOhEvalHits{}/\qOneOhEvalCalls{} calls) with
\qOneOhEvalNorm\% normalized / \qOneOhEvalExact\% exact correctness among hits;
SWE-agent is \qOneSwEvalHit\% (\qOneSwEvalHits{}/\qOneSwEvalCalls{}) with
\qOneSwEvalNorm\% / \qOneSwEvalExact\%.
Pre-registration (\texttt{research/registry/H1\_memoization.md}) rejects H1 if
hit rate ${<}10\%$ at $k{=}8$ or if ${<}90\%$ of hits are normalized-correct.
\textbf{OpenHands:} full-EVAL hit \qOneOhEvalHit\% ${<}10\%$ $\Rightarrow$
\qOneOhHOne{} (the $k{=}8$ scaling subset is \qOneOhScaleKEight\% with CI
[\qOneOhScaleKEightLo, \qOneOhScaleKEightHi] on only \qOneOhScaleN{} tasks and
straddles 10\%).
\textbf{SWE-agent:} normalized correctness \qOneSwEvalNorm\% ${<}90\%$
$\Rightarrow$ \qOneSwHOne{} (file reads alone are \qOneSwFileRNorm\%).
SWE-agent $k$-scaling rises from \qOneSwScaleKTwo\% at $k{=}2$ to
\qOneSwScaleKThirtyTwo\% at $k{=}32$ ($n{=}\qOneSwScaleN{}$).

\paragraph{Determinism observation (not a proof).}
Among EVAL hits, logged outputs for identical (history, call) keys disagree
after normalization in \qOneOhDifferNorm\% of OpenHands cases and
\qOneSwDifferNorm\% of SWE-agent cases (\qOneOhDifferExact\% /
\qOneSwDifferExact\% exact). This is evidence that history-keyed caches
assuming outputs depend only on state{+}args (as in TVCache) can serve
incorrect results on real traces. Alternative explanations include: log-based
keys without live sandbox replay; the documented cwd-token limitation in the
shipped \texttt{q1.py} (cwd stays empty across \texttt{cd}); environment drift
between dataset runs; and residual normalizer limits. We present this as an
observation, not a proof of agent nondeterminism.

""" + scale_fig + "\n"

    with open(q1_section_path, "w") as o:
        o.write(section)

# Always ensure q1_section exists
if not os.path.exists(q1_section_path):
    with open(q1_section_path, "w") as o:
        o.write("% q1 omitted\n")

# ---------------------------------------------------------------------------
# Write numbers.tex
# ---------------------------------------------------------------------------
with open(os.path.join(HERE, "numbers.tex"), "w") as o:
    for k, v in sorted(m.items()):
        o.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")

print(len(m), "macros")
print("q1 present:", m.get("qOnePresent", "0"))
print("e3 present:", "eThreeAllHit" in m)
