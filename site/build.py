#!/usr/bin/env python3
"""Build docs/index.html (GitHub Pages) from site/template.html + results/ + paper/numbers.tex.

Single entry point. Optional results (q1_summary.json, e3_summary.json) are skipped
gracefully when missing. Never hard-codes measured numbers: they come from data files
or numbers.tex macros derived from those files.
"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import statistics
from typing import Any

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
RES = os.path.join(ROOT, "results")
SITE = os.path.join(ROOT, "site")
OUT = os.path.join(ROOT, "docs")
os.makedirs(OUT, exist_ok=True)


def load_json(path: str) -> Any | None:
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def load_jsonl(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    rows = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def median(xs: list[float]) -> float | None:
    return statistics.median(xs) if xs else None


def mean_ci(xs: list[float], n_boot: int = 2000, seed: int = 0) -> tuple[float | None, float | None, float | None]:
    """Return (median, ci_lo, ci_hi) with bootstrap CI on the mean; value plotted is median."""
    if not xs:
        return None, None, None
    med = statistics.median(xs)
    rnd = random.Random(seed)
    boots = []
    n = len(xs)
    for _ in range(n_boot):
        s = [xs[rnd.randrange(n)] for _ in range(n)]
        boots.append(statistics.mean(s))
    boots.sort()
    lo = boots[int(0.025 * n_boot)]
    hi = boots[int(0.975 * n_boot) - 1]
    return med, lo, hi


def pct(n: float, d: float) -> float:
    return 100.0 * n / d if d else 0.0


def fmt_pct(x: float, digits: int = 2) -> str:
    return f"{x:.{digits}f}"


def fmt_int(n: int) -> str:
    return f"{n:,}"


def thin_space(s: str) -> str:
    return s.replace("\\,", "&#8239;").replace("~", " ")


# ---------------------------------------------------------------------------
# numbers.tex
# ---------------------------------------------------------------------------
nums: dict[str, str] = dict(
    re.findall(
        r"\\newcommand\{\\(\w+)\}\{(.*)\}",
        open(os.path.join(ROOT, "paper", "numbers.tex")).read(),
    )
)
nums = {k: thin_space(v) for k, v in nums.items()}

# kvmLede is filled after p7 is loaded (data-driven); keep a safe default.
nums["kvmLede"] = ""
nums["kvmRatioLo"] = ""
nums["kvmRatioHi"] = ""
nums["kvmResumeMed"] = ""
nums["kvmPoolMed"] = ""
nums["kvmIdentical"] = ""
nums["kvmTrialsTotal"] = ""

# ---------------------------------------------------------------------------
# p1 static scan table (from results/p1_static_scan.json)
# ---------------------------------------------------------------------------
p1 = load_json(os.path.join(RES, "p1_static_scan.json")) or {}
p1_table_rows = ""
p1_payload: dict[str, Any] = {}
if p1:
    oh, sw = p1["openhands"], p1["sweagent"]
    oh_live_pct = pct(oh["steps_live"], oh["steps"])
    sw_live_pct = pct(sw["steps_live"], sw["steps"])
    oh_never = pct(oh["traj"] - oh["traj_live"], oh["traj"])
    sw_never = pct(sw["traj"] - sw["traj_live"], sw["traj"])
    oh_shell = pct(oh["flags"]["shell_state"], oh["steps"])
    sw_shell = pct(sw["flags"]["shell_state"], sw["steps"])
    p1_payload = {
        "openhands": {
            "traj": oh["traj"],
            "steps": oh["steps"],
            "steps_live": oh["steps_live"],
            "live_pct": oh_live_pct,
            "never_live_pct": oh_never,
            "shell_pct": oh_shell,
        },
        "sweagent": {
            "traj": sw["traj"],
            "steps": sw["steps"],
            "steps_live": sw["steps_live"],
            "live_pct": sw_live_pct,
            "never_live_pct": sw_never,
            "shell_pct": sw_shell,
        },
    }
    p1_table_rows = f"""
<tr><td>Steps that may leave a process</td><td>{fmt_pct(oh_live_pct)}%</td><td>{fmt_pct(sw_live_pct)}%</td></tr>
<tr><td>Runs that never do</td><td>{fmt_pct(oh_never, 1)}%</td><td>{fmt_pct(sw_never, 1)}%</td></tr>
<tr><td>Steps that change shell state</td><td>{fmt_pct(oh_shell, 0)}%</td><td>{fmt_pct(sw_shell, 0)}%</td></tr>
""".strip()
    nums["p1OhLivePct"] = fmt_pct(oh_live_pct)
    nums["p1SwLivePct"] = fmt_pct(sw_live_pct)
    nums["p1OhNever"] = fmt_pct(oh_never, 1)
    nums["p1SwNever"] = fmt_pct(sw_never, 1)
    nums["p1OhShell"] = fmt_pct(oh_shell, 0)
    nums["p1SwShell"] = fmt_pct(sw_shell, 0)
    nums["p1OhTraj"] = fmt_int(oh["traj"])
    nums["p1SwTraj"] = fmt_int(sw["traj"])
    nums["p1OhSteps"] = fmt_int(oh["steps"])
    nums["p1SwSteps"] = fmt_int(sw["steps"])

# ---------------------------------------------------------------------------
# Fidelity: CDF sizes + per-iteration identical rates
# ---------------------------------------------------------------------------
def fidelity_points(path: str) -> list[dict]:
    pts = []
    for row in load_jsonl(path):
        for f in row.get("fidelity") or []:
            pts.append(f)
    return pts


fid_series = {}
cdf_sizes: list[int] = []
for tag in ("p4", "p5", "p6"):
    pts = fidelity_points(os.path.join(RES, f"{tag}_fidelity.jsonl"))
    n = len(pts)
    same = sum(1 for f in pts if f.get("same"))
    fid_series[tag] = {
        "n": n,
        "same": same,
        "pct": (100.0 * same / n) if n else None,
    }
    if tag == "p6":
        cdf_sizes = [max(int(f.get("delta_gz") or 0), 1) for f in pts]

# Downsample CDF for the payload (keep shape; full n used for fractions in JS via sorted list)
cdf_payload = sorted(cdf_sizes)
if len(cdf_payload) > 600:
    step = max(1, len(cdf_payload) // 400)
    cdf_payload = cdf_payload[::step]
    if cdf_sizes:
        cdf_payload.append(sorted(cdf_sizes)[-1])

# ---------------------------------------------------------------------------
# p6 mismatches
# ---------------------------------------------------------------------------
mismatch = load_json(os.path.join(RES, "p6_mismatch.json")) or []
mismatch_html = "".join(
    f'<li><span class="refmark">{m["n"]}</span> <b>{m["title"]}.</b> {m["text"]}</li>'
    for m in mismatch
)

# ---------------------------------------------------------------------------
# p7 Firecracker comparison
# ---------------------------------------------------------------------------
p7 = load_json(os.path.join(RES, "p7_kvm.json")) or {}
p7_rows_html = ""
p7_chart: dict[str, Any] = {"categories": [], "state": [], "latency": []}
if p7:
    short = {
        "p50 (6 files, 11 KB)": "p50",
        "p90 (31 files, 229 KB)": "p90",
        "p99 (135 files, 12 MB)": "p99",
        "pip install requests": "pip install",
    }
    cats, dirty_v, dirty_lo, dirty_hi = [], [], [], []
    diff_v, diff_lo, diff_hi = [], [], []
    pause_v, pause_lo, pause_hi = [], [], []
    pool_v, pool_lo, pool_hi = [], [], []
    resume_v, resume_lo, resume_hi = [], [], []
    table_bits = []
    for i, (name, block) in enumerate(p7.items()):
        rows = block["rows"]
        dirty = [r["mem_dirty_bytes"] for r in rows if r.get("mem_dirty_bytes") is not None]
        diff = [r["diff_bytes"] for r in rows]
        pause = [r["mem_pause_ms"] for r in rows]
        ckpt = [r["diff_ckpt_ms"] for r in rows]
        resume = [r["mem_resume_exec_ms"] for r in rows]
        fresh = [r["diff_restore_fresh_ms"] for r in rows]
        pool = [r["diff_restore_pool_ms"] for r in rows]
        d_m, d_lo, d_hi = mean_ci(dirty, seed=10 + i)
        f_m, f_lo, f_hi = mean_ci(diff, seed=20 + i)
        p_m, p_lo, p_hi = mean_ci(pause, seed=30 + i)
        c_m = median(ckpt)
        r_m, r_lo, r_hi = mean_ci(resume, seed=40 + i)
        fr_m = median(fresh)
        po_m, po_lo, po_hi = mean_ci(pool, seed=50 + i)
        ok = f"{sum(1 for r in rows if r.get('diff_identical'))}/{len(rows)}"
        label = short.get(name, name)

        def fb(b):
            if b is None:
                return "n/a"
            if b >= 1e6:
                return f"{b/1e6:.1f} MB"
            if b >= 1e3:
                return f"{b/1e3:.0f} KB"
            return f"{b:.0f} B"

        table_bits.append(
            "<tr>"
            f"<td>{name}</td>"
            f"<td>{fb(d_m)}</td>"
            f'<td class="num-em">{fb(f_m)}</td>'
            f"<td>{p_m:.0f}</td>"
            f"<td>{c_m:.0f}</td>"
            f"<td>{r_m:.0f}</td>"
            f"<td>{fr_m:.0f}</td>"
            f'<td class="num-em">{po_m:.0f}</td>'
            f"<td>{ok}</td>"
            "</tr>"
        )
        cats.append(label)
        dirty_v.append(d_m); dirty_lo.append(d_lo); dirty_hi.append(d_hi)
        diff_v.append(f_m); diff_lo.append(f_lo); diff_hi.append(f_hi)
        pause_v.append(p_m); pause_lo.append(p_lo); pause_hi.append(p_hi)
        pool_v.append(po_m); pool_lo.append(po_lo); pool_hi.append(po_hi)
        resume_v.append(r_m); resume_lo.append(r_lo); resume_hi.append(r_hi)

    p7_rows_html = "\n".join(table_bits)
    p7_chart = {
        "categories": cats,
        "state": [
            {"label": "Dirty memory", "values": dirty_v, "lo": dirty_lo, "hi": dirty_hi},
            {"label": "File diff", "values": diff_v, "lo": diff_lo, "hi": diff_hi},
        ],
        "latency": [
            {"label": "Memory resume+exec", "values": resume_v, "lo": resume_lo, "hi": resume_hi},
            {"label": "Diff → warm VM", "values": pool_v, "lo": pool_lo, "hi": pool_hi},
        ],
    }

    # Data-driven lede + abstract macros from medians
    ratios = [d / f for d, f in zip(dirty_v, diff_v) if d and f]
    ratio_lo, ratio_hi = (min(ratios), max(ratios)) if ratios else (None, None)
    # Typical = first workload (p50) when present
    resume_typ = resume_v[0] if resume_v else None
    pool_typ = pool_v[0] if pool_v else None
    # Large-diff slowdown (p99 / pip): pool - resume
    slow = []
    for r, p in zip(resume_v[2:], pool_v[2:]):
        if r is not None and p is not None:
            slow.append(p - r)
    ok_n = sum(
        sum(1 for r in block["rows"] if r.get("diff_identical"))
        for block in p7.values()
    )
    n_trials = sum(len(block["rows"]) for block in p7.values())
    n_per = len(next(iter(p7.values()))["rows"]) if p7 else 0

    def fmt_ratio(x: float) -> str:
        if x >= 100:
            return f"{x:,.0f}"
        if x >= 10:
            return f"{x:.0f}"
        return f"{x:.1f}"

    if ratio_lo is not None:
        nums["kvmRatioLo"] = fmt_ratio(ratio_lo)
        nums["kvmRatioHi"] = fmt_ratio(ratio_hi)
    if resume_typ is not None:
        nums["kvmResumeMed"] = f"{resume_typ:.0f}"
        nums["kvmPoolMed"] = f"{pool_typ:.0f}"
    nums["kvmIdentical"] = fmt_int(ok_n)
    nums["kvmTrialsTotal"] = fmt_int(n_trials)
    nums["pSevenTrials"] = nums.get("pSevenTrials") or str(n_per)

    slow_txt = ""
    if slow:
        slow_lo, slow_hi = min(slow), max(slow)
        slow_txt = (
            f" Large diffs are {slow_lo:.0f}–{slow_hi:.0f}&nbsp;ms slower, and our "
            f"prototype’s save is slower too, because it walks the whole filesystem."
        )
    pause_med = median(pause_v) if pause_v else None
    ckpt_med = median([median([r["diff_ckpt_ms"] for r in b["rows"]]) for b in p7.values()])
    walk_txt = ""
    if pause_med is not None and ckpt_med is not None:
        walk_txt = (
            f" A real system would read changes from an overlay or block tracking "
            f"(prototype save median ≈&nbsp;{ckpt_med:.0f}&nbsp;ms vs pause "
            f"≈&nbsp;{pause_med:.0f}&nbsp;ms)."
        )

    nums["kvmLede"] = (
        f'We ran <a href="https://tryjasmine.dev">Jasmine</a> (Firecracker microVMs) '
        f"on a KVM runner and checkpointed the same sandbox state both ways. A file "
        f"diff is <b>{nums['kvmRatioLo']}× to {nums['kvmRatioHi']}× smaller</b> than "
        f"the dirty memory a Firecracker diff snapshot stores. Restoring a typical "
        f"diff into a warm VM is about as fast as resuming the snapshot "
        f"({nums['kvmPoolMed']} vs {nums['kvmResumeMed']}&nbsp;ms at the median)."
        f"{slow_txt}{walk_txt} All {nums['kvmIdentical']} restores reproduced every "
        f"file byte for byte."
    )

# ---------------------------------------------------------------------------
# Optional: q1_summary.json (workload characterization / memoization)
# ---------------------------------------------------------------------------
q1 = load_json(os.path.join(RES, "q1_summary.json"))
# Also accept q1.json if that is what the kernel wrote and someone copied it over.
if q1 is None:
    q1 = load_json(os.path.join(RES, "q1.json"))

q1_section = ""
q1_chart: dict[str, Any] | None = None
if q1:
    # Flexible: support the schema produced by q1/q1.py
    stats = q1.get("stats") or {}
    memo = q1.get("memo") or {}
    scaling = q1.get("scaling") or {}

    # Stacked taxonomy from categories
    frameworks = list(stats.keys())
    cat_keys: list[str] = []
    for fw in frameworks:
        for k in (stats[fw].get("categories") or {}):
            if k not in cat_keys:
                cat_keys.append(k)
    stacks = []
    for cat in cat_keys:
        stacks.append({
            "label": cat,
            "values": [int((stats[fw].get("categories") or {}).get(cat, 0)) for fw in frameworks],
        })
    taxonomy = {"categories": frameworks, "stacks": stacks} if frameworks and stacks else None

    # Hit rates by kind for eval splits (bar + optional CI if present)
    hit_cats, hit_series = [], []
    eval_keys = [k for k in memo if k.endswith("/eval")] or list(memo.keys())
    # Prefer "all" plus per-kind
    kinds_order = ["all", "file_r", "file_w", "sh_ro", "sh_mut"]
    for ek in eval_keys[:2]:
        block = memo[ek]
        kinds = [k for k in kinds_order if k in block] or list(block.keys())
        if not hit_cats:
            hit_cats = kinds
        vals, los, his = [], [], []
        for k in hit_cats:
            cell = block.get(k) or {}
            rate = cell.get("hit_rate")
            if rate is None and cell.get("hits") is not None and cell.get("calls"):
                rate = cell["hits"] / max(1, cell["calls"])
            vals.append(rate)
            ci = cell.get("ci95")
            if ci and len(ci) == 2:
                los.append(ci[0]); his.append(ci[1])
            else:
                los.append(None); his.append(None)
        series = {"label": ek, "values": vals}
        if any(x is not None for x in los):
            series["lo"] = los
            series["hi"] = his
        hit_series.append(series)
    hit_bars = {"categories": hit_cats, "series": hit_series} if hit_cats and hit_series else None

    # Scaling line: hit rate vs k
    scale_series = []
    for fw, block in scaling.items():
        ks, ys, los, his = [], [], [], []
        for key in sorted(block.keys(), key=lambda x: int(x) if str(x).isdigit() else 10**9):
            if not str(key).isdigit():
                continue
            cell = block[key]
            ks.append(int(key))
            ys.append(cell.get("hit_rate"))
            ci = cell.get("ci95") or [None, None]
            los.append(ci[0]); his.append(ci[1])
        if ks:
            scale_series.append({"label": fw, "x": ks, "y": ys, "lo": los, "hi": his})
    scale_line = {"series": scale_series} if scale_series else None

    q1_chart = {"taxonomy": taxonomy, "hits": hit_bars, "scaling": scale_line}

    # Prose from EVAL splits + taxonomy + determinism (macro-aligned with paper)
    tax = q1.get("taxonomy_shares") or {}
    det = q1.get("determinism") or {}
    parts = []
    oh_t, sw_t = tax.get("openhands") or {}, tax.get("sweagent") or {}
    if oh_t or sw_t:
        oh_light = (oh_t.get("light") or {}).get("share_of_sandbox")
        sw_light = (sw_t.get("light") or {}).get("share_of_sandbox")
        oh_vm = oh_t.get("need_vm_share")
        sw_vm = sw_t.get("need_vm_share")
        if oh_vm is not None and sw_vm is not None and oh_light is not None and sw_light is not None:
            parts.append(
                f" Sandbox-touching calls are <b>{oh_vm*100:.1f}%</b> / "
                f"<b>{sw_vm*100:.1f}%</b> (OpenHands / SWE-agent); of those, "
                f"<b>{oh_light*100:.1f}%</b> / <b>{sw_light*100:.1f}%</b> are light "
                f"(view/edit/read-only shell)."
            )

    def _eval_line(label: str, cell: dict) -> str:
        hr = cell.get("hit_rate")
        if hr is None:
            return ""
        s = (
            f" {label} EVAL hit <b>{hr*100:.1f}%</b>"
            f" ({fmt_int(int(cell.get('hits', 0)))}/{fmt_int(int(cell.get('calls', 0)))})"
        )
        if cell.get("correct_norm") is not None:
            s += f", <b>{cell['correct_norm']*100:.1f}%</b> normalized-correct"
        return s + "."

    oh_eval = (memo.get("openhands/eval") or {}).get("all") or {}
    sw_eval = (memo.get("sweagent/eval") or {}).get("all") or {}
    oh_line = _eval_line("OpenHands", oh_eval)
    sw_line = _eval_line("SWE-agent", sw_eval)
    parts.append(oh_line)
    parts.append(sw_line)

    # H1 pre-registered outcome
    h1_bits = []
    if oh_eval.get("hit_rate") is not None and oh_eval["hit_rate"] < 0.10:
        h1_bits.append(
            f"OpenHands full-EVAL hit {oh_eval['hit_rate']*100:.1f}% &lt; 10% → "
            f"<b>H1 rejected</b>"
        )
    if sw_eval.get("correct_norm") is not None and sw_eval["correct_norm"] < 0.90:
        h1_bits.append(
            f"SWE-agent normalized correctness {sw_eval['correct_norm']*100:.1f}% "
            f"&lt; 90% → <b>H1 rejected as unsafe</b>"
        )
    if h1_bits:
        parts.append(" Pre-registered outcome: " + "; ".join(h1_bits) + ".")

    oh_det = (det.get("openhands/eval") or {}).get("all") or oh_eval
    sw_det = (det.get("sweagent/eval") or {}).get("all") or sw_eval
    oh_dn = oh_det.get("differ_norm")
    if oh_dn is None and oh_det.get("correct_norm") is not None:
        oh_dn = 1.0 - float(oh_det["correct_norm"])
    sw_dn = sw_det.get("differ_norm")
    if sw_dn is None and sw_det.get("correct_norm") is not None:
        sw_dn = 1.0 - float(sw_det["correct_norm"])
    if oh_dn is not None and sw_dn is not None:
        parts.append(
            f" Determinism observation: identical (history, call) keys disagree after "
            f"normalization in <b>{oh_dn*100:.1f}%</b> (OpenHands) and "
            f"<b>{sw_dn*100:.1f}%</b> (SWE-agent) of EVAL hits—evidence that "
            f"state+args caches (TVCache-style) can serve incorrect results on real "
            f"traces; alternative explanations include log-based keys, the cwd-token "
            f"limitation in q1, environment drift, and normalizer limits."
        )

    sw_k = (scaling.get("sweagent") or {})
    if sw_k.get("2") and sw_k.get("32"):
        parts.append(
            f" SWE-agent <i>k</i>-scaling: "
            f"{sw_k['2']['hit_rate']*100:.1f}%→{sw_k['32']['hit_rate']*100:.1f}% "
            f"for <i>k</i>=2..32 (n={int(sw_k.get('n_instances') or 0)})."
        )

    hit_txt = "".join(p for p in parts if p)

    q1_section = f"""
<section id="workload" class="optional">
  <h2><span class="secnum">{{{{secWorkload}}}}</span> Workload characterization</h2>
  <p>Tool-call taxonomy and history-keyed cross-run memoization over the public
  trajectories (H1 <em>measurement only</em>). The mechanism is anticipated by
  TVCache and BunshinRL; we do not claim it as novel.{hit_txt}</p>
  <figure id="fig-taxonomy">
    <div class="plot-host" id="plot-taxonomy" data-plot="taxonomy"></div>
    <figcaption>Figure {{{{figTaxonomy}}}}: Sandbox tool-call taxonomy by framework (counts from <span class="mono">q1</span>).</figcaption>
  </figure>
  <figure id="fig-hits">
    <div class="plot-host" id="plot-hits" data-plot="hits"></div>
    <figcaption>Figure {{{{figHits}}}}: Cross-run memoization hit rate by call kind (eval split). Error bars are 95% CIs when present in the summary.</figcaption>
  </figure>
  <figure id="fig-scaling">
    <div class="plot-host" id="plot-scaling" data-plot="scaling"></div>
    <figcaption>Figure {{{{figScaling}}}}: Hit rate versus number of rollouts <i>k</i> per task (instances with ≥&nbsp;32 runs). Shaded band is the bootstrap 95% CI over instances.</figcaption>
  </figure>
</section>
""".strip()

# ---------------------------------------------------------------------------
# Optional: e3_summary.json (observational memoization)
# ---------------------------------------------------------------------------
e3 = load_json(os.path.join(RES, "e3_summary.json"))
if e3 is None:
    e3 = load_json(os.path.join(RES, "e3.json"))

e3_section = ""
e3_chart: dict[str, Any] | None = None
if e3:
    # Expected flexible schema:
    # { "by_scope": [{scope, hit_rate, ci95:[lo,hi], ...}], "baselines": [...], "lede": "..." }
    # or { "scopes": {...}, "hit_rates": {...} }
    by_scope = e3.get("by_scope") or e3.get("scopes") or []
    if isinstance(by_scope, dict):
        scope_order = ["run", "task", "repo", "all"]
        keys = [k for k in scope_order if k in by_scope] + [
            k for k in by_scope if k not in scope_order
        ]
        by_scope = [
            {
                "scope": k,
                **(
                    by_scope[k]
                    if isinstance(by_scope[k], dict)
                    else {"hit_rate": by_scope[k]}
                ),
            }
            for k in keys
        ]
    cats, vals, los, his = [], [], [], []
    for row in by_scope:
        cats.append(str(row.get("scope") or row.get("label") or "?"))
        rate = row.get("hit_rate")
        if rate is None and row.get("hits") is not None:
            rate = row["hits"] / max(1, row.get("calls") or row.get("n") or 1)
        vals.append(rate)
        ci = row.get("ci95") or row.get("ci") or [None, None]
        if isinstance(ci, dict):
            ci = [ci.get("lo"), ci.get("hi")]
        los.append(ci[0] if len(ci) > 0 else None)
        his.append(ci[1] if len(ci) > 1 else None)

    series = [{"label": "Observational", "values": vals}]
    if any(x is not None for x in los):
        series[0]["lo"] = los
        series[0]["hi"] = his

    # Optional history baseline alongside
    baselines = e3.get("baselines") or e3.get("history") or []
    if isinstance(baselines, dict):
        baselines = [{"label": k, **(v if isinstance(v, dict) else {"hit_rate": v})} for k, v in baselines.items()]
    for b in baselines:
        bvals = []
        for cat in cats:
            # match by scope key if present
            if "by_scope" in b and isinstance(b["by_scope"], dict):
                cell = b["by_scope"].get(cat) or {}
                bvals.append(cell.get("hit_rate") if isinstance(cell, dict) else cell)
            elif "values" in b:
                bvals = b["values"]
                break
            else:
                bvals.append(b.get("hit_rate"))
        if bvals:
            bseries = {
                "label": b.get("label") or b.get("name") or "History",
                "values": bvals,
            }
            bci = b.get("ci95") or b.get("ci")
            if isinstance(bci, (list, tuple)) and len(bci) == 2:
                bseries["lo"] = [bci[0]] * len(bvals)
                bseries["hi"] = [bci[1]] * len(bvals)
            series.append(bseries)

    e3_chart = {"categories": cats, "series": series} if cats else None

    by = e3.get("by_scope") or {}
    if isinstance(by, list):
        by = {r.get("scope"): r for r in by if isinstance(r, dict)}
    base = e3.get("baselines") or {}
    if isinstance(base, list):
        base = {(b.get("label") or b.get("name")): b for b in base}

    def _hr(block, default=None):
        if not isinstance(block, dict):
            return default
        return block.get("hit_rate")

    task_hr = _hr(by.get("task"))
    all_hr = _hr(by.get("all"))
    run_hr = _hr(by.get("run"))
    repo_hr = _hr(by.get("repo"))
    hist_all = _hr(base.get("history_all"))
    hist_ro = _hr(base.get("history_ro"))
    fair = (task_hr / hist_ro) if task_hr is not None and hist_ro else None
    all_vs = (all_hr / hist_all) if all_hr is not None and hist_all else None

    # Economics from raw jsonl when present
    saved = tval = None
    editor_share = None
    e3_path = os.path.join(RES, "e3.jsonl")
    if os.path.exists(e3_path):
        saved = tval = 0.0
        obs_hits = editor_hits = 0
        for line in open(e3_path):
            row = json.loads(line)
            for c in row.get("calls") or []:
                if c.get("kind") == "skip" or not c.get("cacheable"):
                    continue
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
        editor_share = (100.0 * editor_hits / obs_hits) if obs_hits else None
        n_runs = e3.get("n_runs") or 1
        save_per = saved / n_runs if saved is not None else None
    else:
        save_per = None

    all_block = by.get("all") or {}
    repo_block = by.get("repo") or {}
    corr = all_block.get("correct_norm")
    corr_x = all_block.get("correct_exact")
    corr_w = all_block.get("correct_writes")
    repo_corr = repo_block.get("correct_norm")
    n_bad = e3.get("n_incorrect_obs")

    fair_txt = ""
    if fair is not None and task_hr is not None and hist_ro is not None:
        fair_txt = (
            f" Primary (fair) comparison: <b>task-scope observational "
            f"{task_hr*100:.1f}%</b> vs history with read-only skip "
            f"<b>{hist_ro*100:.1f}%</b> (≈{fair:.1f}×). "
        )
    sec_txt = ""
    if all_vs is not None and all_hr is not None and hist_all is not None:
        sec_txt = (
            f"Secondary all-scope vs history_all: {all_hr*100:.1f}% vs "
            f"{hist_all*100:.1f}% ({all_vs:.1f}×), reported with the caveat that "
            f"history keys are per-task and cannot match same-run/cross-task reuse the same way. "
        )
    scope_txt = ""
    if run_hr is not None and repo_hr is not None:
        scope_txt = (
            f"Same-run {run_hr*100:.1f}%; cross-task {repo_hr*100:.1f}"
            f"{f'% (normalized correctness only {repo_corr*100:.1f}% — a risk, not a win)' if repo_corr is not None else '%'}. "
        )
    corr_txt = ""
    if corr is not None:
        corr_txt = (
            f"Hits are {corr*100:.1f}% normalized-correct"
            f"{f', {corr_x*100:.1f}% exact' if corr_x is not None else ''}"
            f"{f', {corr_w*100:.1f}% write-effects' if corr_w is not None else ''}"
            f"{f'; {n_bad} incorrect' if n_bad is not None else ''}. "
        )
    triv_txt = ""
    if editor_share is not None:
        triv_txt = f"Editor views are {editor_share:.1f}% of observational hits. "
    econ_txt = ""
    if saved is not None and tval is not None:
        econ_txt = (
            f"<b>Negative economic finding:</b> validation cost ({tval:.1f}&nbsp;s) "
            f"approximately cancels claimed savings ({saved:.1f}&nbsp;s"
            f"{f'; {save_per:.2f}&nbsp;s/run' if save_per is not None else ''}). "
            f"On this SWE-style workload, tool execution is not the bottleneck. "
        )
    mech_txt = (
        "The technique is classical observational / forward-build memoization "
        "(Vesta, Rattle, Bazel), applied to agent <span class=\"mono\">(command, cwd, env)</span> "
        "with strace-derived read sets—not a new caching theory. Soundness gaps include "
        "no mmap tracking, ignored <span class=\"mono\">/proc</span>, and order-sensitive "
        "<span class=\"mono\">find|head</span>/<span class=\"mono\">ls</span>."
    )

    lede = (
        f"On {e3.get('n_repos', '?')} repositories / {e3.get('n_tasks', '?')} tasks / "
        f"{e3.get('n_runs', '?')} runs ({fmt_int(int(e3.get('n_cacheable') or 0))} cacheable "
        f"sandbox calls), {fair_txt}{sec_txt}{scope_txt}{corr_txt}{triv_txt}{econ_txt}{mech_txt}"
    )

    e3_section = f"""
<section id="observational" class="optional">
  <h2><span class="secnum">{{{{secObs}}}}</span> Observational memoization</h2>
  <p>{lede}</p>
  <figure id="fig-obs">
    <div class="plot-host" id="plot-obs" data-plot="obs"></div>
    <figcaption>Figure {{{{figObs}}}}: Hit rate by reuse scope (observational vs history baselines). The fair headline is task-scope vs history_ro. Error bars are 95% bootstrap CIs when present.</figcaption>
  </figure>
</section>
""".strip()

# ---------------------------------------------------------------------------
# Section / figure numbering
# ---------------------------------------------------------------------------
sec = 1
fig = 1


def next_sec() -> int:
    global sec
    n = sec
    sec += 1
    return n


def next_fig() -> int:
    global fig
    n = fig
    fig += 1
    return n


nums["secIntro"] = str(next_sec())
nums["secFindings"] = str(next_sec())
# Tables and figures numbered independently (Table 1…, Figure 1…).
tbl = 1
nums["tabP1"] = str(tbl); tbl += 1
nums["figCdf"] = str(next_fig())
nums["tabFid"] = str(tbl); tbl += 1
nums["figFid"] = str(next_fig())

if q1_section:
    nums["secWorkload"] = str(next_sec())
    nums["figTaxonomy"] = str(next_fig())
    nums["figHits"] = str(next_fig())
    nums["figScaling"] = str(next_fig())
else:
    nums["secWorkload"] = ""
    nums["figTaxonomy"] = nums["figHits"] = nums["figScaling"] = ""

if e3_section:
    nums["secObs"] = str(next_sec())
    nums["figObs"] = str(next_fig())
else:
    nums["secObs"] = ""
    nums["figObs"] = ""

nums["secKvm"] = str(next_sec())
nums["figState"] = str(next_fig())
nums["figLatency"] = str(next_fig())
nums["tabKvm"] = str(tbl); tbl += 1
nums["secDesign"] = str(next_sec())
nums["secNeg"] = str(next_sec())
nums["secLimits"] = str(next_sec())

# Fidelity table rows from counted data (fallback to numbers.tex if files missing)
def fid_row(tag: str, note: str) -> str:
    s = fid_series.get(tag) or {}
    if s.get("n"):
        return (
            f"<tr><td>{tag}{note}</td>"
            f"<td>{fmt_int(s['same'])}/{fmt_int(s['n'])}</td>"
            f"<td>{s['pct']:.1f}%</td></tr>"
        )
    # fallback macros
    key = {"p4": "Four", "p5": "Five", "p6": "Six"}[tag]
    return (
        f"<tr><td>{tag}{note}</td>"
        f"<td>{{{{p{key}Same}}}}/{{{{p{key}N}}}}</td>"
        f"<td>{{{{p{key}Pct}}}}%</td></tr>"
    )


fid_table_rows = "\n".join([
    fid_row("p4", ""),
    fid_row("p5", " (+dirs, git index)"),
    fid_row("p6", " (+dir mtimes)"),
])

fid_chart = {
    "categories": ["p4", "p5", "p6"],
    "series": [{
        "label": "Identical next-command output",
        "values": [
            (fid_series["p4"]["pct"] / 100.0) if fid_series.get("p4", {}).get("pct") is not None else None,
            (fid_series["p5"]["pct"] / 100.0) if fid_series.get("p5", {}).get("pct") is not None else None,
            (fid_series["p6"]["pct"] / 100.0) if fid_series.get("p6", {}).get("pct") is not None else None,
        ],
    }],
}

# ---------------------------------------------------------------------------
# Assemble page data for JS
# ---------------------------------------------------------------------------
page_data = {
    "cdf": cdf_payload,
    "cdfN": len(cdf_sizes),
    "fidelity": fid_chart,
    "p7": p7_chart,
    "q1": q1_chart,
    "e3": e3_chart,
    "p1": p1_payload,
}

plots_js = open(os.path.join(SITE, "plots.js")).read()
html = open(os.path.join(SITE, "template.html")).read()
html = html.replace("<!--PLOTS_JS-->", plots_js)
html = html.replace("/*DATA*/", "const DATA = " + json.dumps(page_data, separators=(",", ":")) + ";")
html = html.replace("<!--P1_ROWS-->", p1_table_rows)
html = html.replace("<!--FID_ROWS-->", fid_table_rows)
html = html.replace("<!--MISMATCH-->", mismatch_html)
html = html.replace("<!--P7_ROWS-->", p7_rows_html)
html = html.replace("<!--Q1_SECTION-->", q1_section)
html = html.replace("<!--E3_SECTION-->", e3_section)

# Second pass: optional section placeholders still have {{secWorkload}} etc.
html = re.sub(r"\{\{(\w+)\}\}", lambda m: nums.get(m.group(1), m.group(0)), html)

# Drop unresolved optional placeholders if any remain (shouldn't)
html = re.sub(r"\{\{\w+\}\}", "", html)

open(os.path.join(OUT, "index.html"), "w").write(html)

pdf_src = os.path.join(ROOT, "paper", "paper.pdf")
pdf_dst = os.path.join(OUT, "agent-sandboxes-rarely-need-their-memory.pdf")
if os.path.exists(pdf_src):
    shutil.copy(pdf_src, pdf_dst)

open(os.path.join(OUT, ".nojekyll"), "w").close()

missing = []
for req in [
    "p1_static_scan.json",
    "p4_fidelity.jsonl",
    "p5_fidelity.jsonl",
    "p6_fidelity.jsonl",
    "p6_mismatch.json",
    "p7_kvm.json",
]:
    if not os.path.exists(os.path.join(RES, req)):
        missing.append(req)
opt_missing = []
for opt in ["q1_summary.json", "e3_summary.json"]:
    if not os.path.exists(os.path.join(RES, opt)) and not os.path.exists(
        os.path.join(RES, opt.replace("_summary", ""))
    ):
        opt_missing.append(opt)

print("built docs/index.html")
print("  cdf points:", len(cdf_payload), "of", len(cdf_sizes))
print("  fidelity:", {k: v for k, v in fid_series.items()})
print("  optional present:", bool(q1), bool(e3))
if missing:
    print("  MISSING required:", ", ".join(missing))
if opt_missing:
    print("  optional skipped:", ", ".join(opt_missing))
