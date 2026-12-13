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
# Optional Q1
# ---------------------------------------------------------------------------
q1 = load_json("q1_summary.json")
q1_section_path = os.path.join(DATA, "q1_section.tex")
if q1 is None:
    with open(q1_section_path, "w") as o:
        o.write("% q1_summary.json not present; section omitted.\n")
    m["qOnePresent"] = "0"
else:
    m["qOnePresent"] = "1"
    stats = q1.get("stats") or {}
    memo = q1.get("memo") or {}
    scaling = q1.get("scaling") or {}
    findings = ""
    findings_path = os.path.join(HERE, "..", "research", "analysis", "q1_findings.md")
    if os.path.exists(findings_path):
        # Prefer structured fields from summary; findings.md is free prose backup
        pass

    # Prefer eval split "all"
    eval_all = None
    eval_label = None
    for k, v in memo.items():
        if str(k).endswith("/eval") and isinstance(v, dict) and "all" in v:
            eval_all = v["all"]
            eval_label = k
            break
    if eval_all is None:
        for k, v in memo.items():
            if isinstance(v, dict) and "all" in v:
                eval_all = v["all"]
                eval_label = k
                break

    hit_txt = ""
    if eval_all is not None:
        hr_ = eval_all.get("hit_rate")
        if hr_ is None and eval_all.get("hits") is not None and eval_all.get("calls"):
            hr_ = eval_all["hits"] / max(1, eval_all["calls"])
        m["qOneHit"] = pct(hr_ or 0, 1)
        m["qOneHits"] = f"{int(eval_all.get('hits', 0)):,}"
        m["qOneCalls"] = f"{int(eval_all.get('calls', 0)):,}"
        if eval_all.get("correct_norm") is not None:
            m["qOneNorm"] = pct(eval_all["correct_norm"], 1)
        hit_txt = (
            f"On the held-out eval split ({tex_escape(str(eval_label))}), the overall "
            f"cross-run history-keyed hit rate is \\qOneHit\\% "
            f"(\\qOneHits{{}}/\\qOneCalls{{}} calls)"
        )
        if "qOneNorm" in m:
            hit_txt += (
                f", with \\qOneNorm\\% of hits matching under the output normalizer"
            )
        hit_txt += "."

    # Taxonomy dat
    frameworks = list(stats.keys())
    cat_keys: list[str] = []
    for fw in frameworks:
        for k in (stats[fw].get("categories") or {}):
            if k not in cat_keys:
                cat_keys.append(k)
    if frameworks and cat_keys:
        with open(os.path.join(DATA, "q1_taxonomy.dat"), "w") as o:
            o.write("fw " + " ".join(cat_keys) + "\n")
            for fw in frameworks:
                cats = stats[fw].get("categories") or {}
                o.write(fw.replace(" ", "") + " ")
                o.write(" ".join(str(int(cats.get(c, 0))) for c in cat_keys) + "\n")

    # Scaling dat
    scale_lines = []
    for fw, block in scaling.items():
        for key in sorted(block.keys(), key=lambda x: int(x) if str(x).isdigit() else 10**9):
            if not str(key).isdigit():
                continue
            cell = block[key]
            hr_ = cell.get("hit_rate")
            if hr_ is None:
                continue
            scale_lines.append(f"{fw} {key} {hr_:.6f}")
    if scale_lines:
        with open(os.path.join(DATA, "q1_scaling.dat"), "w") as o:
            o.write("fw k hit\n")
            for line in scale_lines:
                o.write(line + "\n")

    tax_fig = ""
    if frameworks and cat_keys:
        tax_fig = r"""
\begin{figure}[t]\centering
\begin{tikzpicture}
\begin{axis}[ybar stacked, width=\columnwidth, height=4.4cm,
  symbolic x coords={""" + ",".join(fw.replace(" ", "") for fw in frameworks) + r"""},
  xtick=data, ylabel={tool calls}, tick label style={font=\scriptsize},
  legend style={font=\scriptsize, at={(0.5,1.02)}, anchor=south, legend columns=3},
  enlarge x limits=0.25]
"""
        # stacked from dat is awkward in pgfplots without columns; emit simple bars of totals
        tax_fig = r"""
\begin{figure}[t]\centering\footnotesize
\begin{tabular}{l""" + "r" * len(cat_keys) + r"""}\toprule
Framework """ + "".join(f"& {tex_escape(c)} " for c in cat_keys) + r"""\\\midrule
"""
        for fw in frameworks:
            cats = stats[fw].get("categories") or {}
            tax_fig += tex_escape(fw) + "".join(
                f"& {int(cats.get(c, 0)):,} " for c in cat_keys
            ) + "\\\\\n"
        tax_fig += (
            r"\bottomrule\end{tabular}"
            r"\caption{Q1 tool-call taxonomy by framework (from \texttt{q1\_summary.json}).}"
            r"\label{tab:q1tax}\end{figure}"
        )

    scale_fig = ""
    if scale_lines:
        scale_fig = r"""
\begin{figure}[t]\centering
\begin{tikzpicture}
\begin{axis}[width=\columnwidth, height=4.2cm, xlabel={rollouts $k$},
  ylabel={hit rate}, ymin=0, ymax=1, grid=major, grid style={gray!20},
  tick label style={font=\scriptsize}, legend style={font=\scriptsize}]
"""
        for fw, block in scaling.items():
            coords = []
            for key in sorted(block.keys(), key=lambda x: int(x) if str(x).isdigit() else 10**9):
                if not str(key).isdigit():
                    continue
                cell = block[key]
                hr_ = cell.get("hit_rate")
                if hr_ is None:
                    continue
                coords.append(f"({key},{hr_:.4f})")
            if coords:
                scale_fig += (
                    f"\\addplot[thick,mark=*] coordinates {{{' '.join(coords)}}};"
                    f"\\addlegendentry{{{tex_escape(fw)}}}\n"
                )
        scale_fig += (
            r"\end{axis}\end{tikzpicture}"
            r"\caption{Q1 history-keyed hit rate versus number of rollouts $k$ per task.}"
            r"\label{fig:q1scale}\end{figure}"
        )

    with open(q1_section_path, "w") as o:
        o.write(
            r"""
\section{Workload characterization (Q1)}\label{sec:q1}
This section reports the pre-registered H1 \emph{measurement} on public trajectories:
history-keyed cross-run reuse of sandbox tool calls. We do not claim the mechanism as
novel; it is anticipated by TVCache and BunshinRL (\S\ref{sec:neg}).
"""
            + (hit_txt + "\n" if hit_txt else "")
            + tax_fig
            + scale_fig
            + "\n"
        )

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
