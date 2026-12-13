#!/usr/bin/env python3
"""Deterministic analysis of results/q1.json → results/q1_summary.json + findings.

Stdlib only. Preserves q1.py keys (stats / memo / scaling) for site/build.py,
adds taxonomy shares, determinism by call type, distribution checks, and a lede.
Pre-registration: research/registry/H1_memoization.md (measurement only; see N1).
"""
from __future__ import annotations

import json
import math
import os
import statistics
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
INP = os.path.join(ROOT, "results", "q1.json")
OUT_SUMMARY = os.path.join(ROOT, "results", "q1_summary.json")
OUT_FINDINGS = os.path.join(ROOT, "research", "analysis", "q1_findings.md")

# Call kinds that touch the sandbox / need a VM (meta "none" excluded).
SANDBOX_KINDS = ("file_r", "file_w", "sh_ro", "sh_mut", "sh_ro_cd")
# "Light" sandbox work: editor view/edit + provably read-only shell.
LIGHT_KINDS = ("file_r", "file_w", "sh_ro", "sh_ro_cd")
KINDS_ORDER = ("all", "file_r", "file_w", "sh_ro", "sh_mut")


def rate(n: float, d: float) -> float:
    return (n / d) if d else 0.0


def round6(x: float | None) -> float | None:
    if x is None:
        return None
    return round(float(x), 6)


def taxonomy_shares(calls: dict) -> dict:
    """Per-framework taxonomy shares for site + findings.

    need_vm: share of all recorded calls that touch the sandbox.
    light_of_sandbox: editor view/edit + read-only shell among sandbox calls.
    heavy_of_sandbox: mutating shell among sandbox calls.
    """
    total = sum(int(v) for v in calls.values())
    sandbox = sum(int(calls.get(k, 0)) for k in SANDBOX_KINDS)
    light = sum(int(calls.get(k, 0)) for k in LIGHT_KINDS)
    heavy = int(calls.get("sh_mut", 0))
    meta = int(calls.get("none", 0))
    file_r = int(calls.get("file_r", 0))
    file_w = int(calls.get("file_w", 0))
    sh_ro = int(calls.get("sh_ro", 0)) + int(calls.get("sh_ro_cd", 0))
    return {
        "total_calls": total,
        "sandbox_calls": sandbox,
        "meta_calls": meta,
        "need_vm_share": round6(rate(sandbox, total)),
        "light": {
            "file_r": file_r,
            "file_w": file_w,
            "sh_ro": sh_ro,
            "n": light,
            "share_of_all": round6(rate(light, total)),
            "share_of_sandbox": round6(rate(light, sandbox)),
        },
        "heavy_shell": {
            "sh_mut": heavy,
            "share_of_all": round6(rate(heavy, total)),
            "share_of_sandbox": round6(rate(heavy, sandbox)),
        },
        "by_kind_share_of_all": {
            k: round6(rate(int(calls.get(k, 0)), total))
            for k in ("file_r", "file_w", "sh_ro", "sh_mut", "none")
        },
    }


def determinism_from_memo(memo_block: dict) -> dict:
    """Fraction of hit pairs whose logged outputs differ (exact / after norm)."""
    out = {}
    for kind, cell in memo_block.items():
        hits = int(cell.get("hits") or 0)
        cn = cell.get("correct_norm")
        cx = cell.get("correct_exact")
        # Prefer reconstructing from rates when present.
        differ_exact = None if cx is None else round6(1.0 - float(cx))
        differ_norm = None if cn is None else round6(1.0 - float(cn))
        out[kind] = {
            "hits": hits,
            "calls": int(cell.get("calls") or 0),
            "hit_rate": round6(cell.get("hit_rate")),
            "correct_norm": round6(cn),
            "correct_exact": round6(cx),
            "differ_exact": differ_exact,
            "differ_norm": differ_norm,
        }
    return out


def expand_steps_hist(hist: dict) -> list[float]:
    """Expand binned steps_hist {bin_lo: count} to pseudo-observations at bin midpoints.

    Bins are floor(n/10)*10 capped at 300 (see q1.py). Used only for exploratory GOF;
    the top bin (300) is right-censored.
    """
    xs: list[float] = []
    for k, c in hist.items():
        lo = int(k)
        # Represent each count at bin center; cap bin is [300, inf).
        mid = float(lo) + 5.0 if lo < 300 else 320.0
        xs.extend([mid] * int(c))
    return xs


def try_lognormal_gof(xs: list[float]) -> dict:
    """Fit lognormal via MLE on positive xs; Kolmogorov–Smirnov against fitted CDF.

    Returns fit dict or {"fit": None, "reason": ...}. No external deps.
    """
    pos = [x for x in xs if x > 0]
    n = len(pos)
    if n < 50:
        return {"fit": None, "reason": f"too_few_points:{n}"}
    logs = [math.log(x) for x in pos]
    mu = statistics.mean(logs)
    # population stdev for MLE of normal on logs
    var = sum((x - mu) ** 2 for x in logs) / n
    if var <= 0:
        return {"fit": None, "reason": "zero_variance"}
    sigma = math.sqrt(var)

    def cdf(x: float) -> float:
        # Φ((ln x - μ)/σ) via erf
        z = (math.log(x) - mu) / sigma
        return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))

    # KS statistic
    pos_sorted = sorted(pos)
    d_plus = d_minus = 0.0
    for i, x in enumerate(pos_sorted, start=1):
        F = cdf(x)
        d_plus = max(d_plus, i / n - F)
        d_minus = max(d_minus, F - (i - 1) / n)
    ks = max(d_plus, d_minus)
    # Approximate p-value for KS (Massey); not exact under estimated params → exploratory.
    # With estimated params, treat p as upper-biased; only claim fit if ks is tiny.
    lam = ks * (math.sqrt(n) + 0.12 + 0.11 / math.sqrt(n))
    # asymptotic survival of KS limiting distribution (approx)
    p = 0.0
    for j in range(1, 100):
        p += (-1) ** (j - 1) * math.exp(-2.0 * (j * lam) ** 2)
    p = max(0.0, min(1.0, 2.0 * p))
    # Conservative: reject "good fit" unless p > 0.05 AND we flag estimated-params caveat.
    good = p > 0.05 and ks < 0.05
    return {
        "fit": "lognormal" if good else None,
        "params": {"mu": round6(mu), "sigma": round6(sigma)},
        "n": n,
        "ks": round6(ks),
        "p_approx": round6(p),
        "accepted": good,
        "caveat": "KS p-value ignores parameter estimation; exploratory only.",
    }


def try_powerlaw_gof(xs: list[float], xmin: float | None = None) -> dict:
    """Discrete/continuous power-law MLE for x >= xmin; KS against fitted CDF.

    Continuous form p(x) = (α-1) xmin^{α-1} x^{-α}. Exploratory only.
    """
    pos = sorted(x for x in xs if x > 0)
    n_all = len(pos)
    if n_all < 50:
        return {"fit": None, "reason": f"too_few_points:{n_all}"}
    if xmin is None:
        # Use median as a simple xmin (not Clauset optimization — flag as exploratory).
        xmin = statistics.median(pos)
    tail = [x for x in pos if x >= xmin]
    n = len(tail)
    if n < 50:
        return {"fit": None, "reason": f"too_few_tail:{n}", "xmin": xmin}
    # MLE α = 1 + n / sum(ln(x/xmin))
    s = sum(math.log(x / xmin) for x in tail)
    if s <= 0:
        return {"fit": None, "reason": "degenerate_sum"}
    alpha = 1.0 + n / s

    def cdf(x: float) -> float:
        if x < xmin:
            return 0.0
        return 1.0 - (x / xmin) ** (1.0 - alpha)

    d_plus = d_minus = 0.0
    for i, x in enumerate(tail, start=1):
        F = cdf(x)
        d_plus = max(d_plus, i / n - F)
        d_minus = max(d_minus, F - (i - 1) / n)
    ks = max(d_plus, d_minus)
    # Same rough p approx
    lam = ks * (math.sqrt(n) + 0.12 + 0.11 / math.sqrt(n))
    p = 0.0
    for j in range(1, 100):
        p += (-1) ** (j - 1) * math.exp(-2.0 * (j * lam) ** 2)
    p = max(0.0, min(1.0, 2.0 * p))
    good = p > 0.05 and ks < 0.05
    return {
        "fit": "powerlaw" if good else None,
        "params": {"alpha": round6(alpha), "xmin": round6(xmin)},
        "n_tail": n,
        "n_all": n_all,
        "ks": round6(ks),
        "p_approx": round6(p),
        "accepted": good,
        "caveat": "xmin=median (not Clauset); KS ignores estimation; exploratory only.",
    }


def pct(x: float | None, digits: int = 1) -> str:
    if x is None:
        return "n/a"
    return f"{100.0 * x:.{digits}f}%"


def fmt_int(n: int) -> str:
    return f"{n:,}"


def build_lede(summary: dict) -> str:
    stats = summary["stats"]
    memo = summary["memo"]
    scaling = summary["scaling"]
    tax = summary["taxonomy_shares"]

    total_runs = sum(int(st.get("runs", 0)) for st in stats.values())
    total_inst = sum(int(st.get("n_instances", 0)) for st in stats.values())
    fw_bits = []
    for fw, st in stats.items():
        t = tax[fw]
        fw_bits.append(
            f"{fw}: {fmt_int(int(st['runs']))} runs / {fmt_int(int(st['n_instances']))} tasks, "
            f"{pct(t['need_vm_share'])} of calls touch the sandbox, "
            f"of which {pct(t['light']['share_of_sandbox'])} are editor view/edit or read-only shell"
        )

    eval_bits = []
    for key, block in memo.items():
        if not key.endswith("/eval") or "all" not in block:
            continue
        a = block["all"]
        eval_bits.append(
            f"{key.split('/')[0]} eval hit rate {pct(a.get('hit_rate'))} "
            f"({fmt_int(int(a.get('hits', 0)))}/{fmt_int(int(a.get('calls', 0)))}), "
            f"{pct(a.get('correct_norm'))} correct under normalization / "
            f"{pct(a.get('correct_exact'))} exact"
        )

    scale_bits = []
    for fw, block in scaling.items():
        n_big = block.get("n_instances", 0)
        cell8 = block.get("8") or block.get(8)
        if not cell8:
            continue
        ci = cell8.get("ci95") or [None, None]
        scale_bits.append(
            f"{fw} k=8 on {n_big} tasks with ≥32 runs: hit {pct(cell8.get('hit_rate'))} "
            f"(95% CI {pct(ci[0])}–{pct(ci[1])}), "
            f"correct_norm {pct(cell8.get('correct_norm'))}"
        )

    det = summary.get("determinism") or {}
    det_bits = []
    for key, block in det.items():
        if not key.endswith("/eval") or "all" not in block:
            continue
        d = block["all"]
        det_bits.append(
            f"{key.split('/')[0]}: {pct(d.get('differ_exact'))} of hits disagree exactly "
            f"({pct(d.get('differ_norm'))} after normalization)"
        )

    parts = [
        f"Across {fmt_int(total_runs)} public agent trajectories on {fmt_int(total_inst)} tasks "
        f"({' + '.join(stats.keys())}), history-keyed cross-run memoization was measured as an "
        f"empirical characterization only (H1 abandoned as a contribution; see N1 / TVCache).",
        "; ".join(fw_bits) + ".",
    ]
    if eval_bits:
        parts.append("Held-out eval: " + "; ".join(eval_bits) + ".")
    if scale_bits:
        parts.append("Scaling: " + "; ".join(scale_bits) + ".")
    if det_bits:
        parts.append("Determinism among hits: " + "; ".join(det_bits) + ".")
    return " ".join(parts)


def write_findings(summary: dict, path: str) -> None:
    stats = summary["stats"]
    memo = summary["memo"]
    scaling = summary["scaling"]
    tax = summary["taxonomy_shares"]
    det = summary["determinism"]
    dist = summary.get("distributions") or {}
    explor = summary.get("exploratory") or []

    lines: list[str] = []
    lines.append("# q1 findings — workload characterization & history-keyed memoization")
    lines.append("")
    lines.append("Empirical characterization only. H1-as-mechanism was anticipated by TVCache")
    lines.append("(see `research/negative/N1_history_memoization_anticipated.md`).")
    lines.append("Pre-registration: `research/registry/H1_memoization.md`.")
    lines.append("")
    lines.append("## Lede")
    lines.append("")
    lines.append(summary["lede"])
    lines.append("")

    lines.append("## Taxonomy (per framework)")
    lines.append("")
    lines.append("| framework | runs | tasks | sandbox/VM share | light (view/edit/ro) of sandbox | heavy shell of sandbox |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for fw, st in stats.items():
        t = tax[fw]
        lines.append(
            f"| {fw} | {st['runs']:,} | {st['n_instances']:,} | "
            f"{pct(t['need_vm_share'])} | {pct(t['light']['share_of_sandbox'])} | "
            f"{pct(t['heavy_shell']['share_of_sandbox'])} |"
        )
    lines.append("")
    lines.append("Call-kind shares of all calls:")
    lines.append("")
    lines.append("| framework | file_r | file_w | sh_ro | sh_mut | none |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for fw in stats:
        b = tax[fw]["by_kind_share_of_all"]
        lines.append(
            f"| {fw} | {pct(b['file_r'])} | {pct(b['file_w'])} | {pct(b['sh_ro'])} | "
            f"{pct(b['sh_mut'])} | {pct(b['none'])} |"
        )
    lines.append("")
    lines.append("Category counts (from q1 `categories`):")
    lines.append("")
    for fw, st in stats.items():
        cats = st.get("categories") or {}
        total = sum(cats.values()) or 1
        bits = ", ".join(f"{k}={v:,} ({100*v/total:.1f}%)" for k, v in sorted(cats.items(), key=lambda kv: -kv[1]))
        lines.append(f"- **{fw}**: {bits}")
    lines.append("")

    lines.append("## Runs per task")
    lines.append("")
    lines.append("| framework | mean | p50 | max |")
    lines.append("|---|---:|---:|---:|")
    for fw, st in stats.items():
        r = st.get("runs_per_instance") or {}
        lines.append(f"| {fw} | {r.get('mean', float('nan')):.2f} | {r.get('p50')} | {r.get('max')} |")
    lines.append("")
    lines.append("Full per-task multiplicity is not in `q1.json` (only mean/p50/max), so")
    lines.append("power-law / lognormal GOF on runs-per-task is **not possible** from this artifact.")
    lines.append("")

    lines.append("## Steps / mutating fraction / states")
    lines.append("")
    for fw, st in stats.items():
        mf = st.get("mut_frac") or {}
        sp = st.get("states_per_run") or {}
        lines.append(
            f"- **{fw}**: mut_frac p10/p50/p90 = "
            f"{mf.get('p10')}/{mf.get('p50')}/{mf.get('p90')}; "
            f"states_per_run p50/p90 = {sp.get('p50')}/{sp.get('p90')}"
        )
    lines.append("")

    lines.append("## History-keyed hit rates (DEV vs EVAL)")
    lines.append("")
    lines.append("| split | kind | calls | hits | hit_rate | correct_norm | correct_exact |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")
    for split_key in sorted(memo.keys()):
        block = memo[split_key]
        for kind in KINDS_ORDER:
            if kind not in block:
                continue
            c = block[kind]
            lines.append(
                f"| {split_key} | {kind} | {c.get('calls', 0):,} | {c.get('hits', 0):,} | "
                f"{pct(c.get('hit_rate'), 2)} | {pct(c.get('correct_norm'), 2)} | "
                f"{pct(c.get('correct_exact'), 2)} |"
            )
        # any extra kinds
        for kind, c in sorted(block.items()):
            if kind in KINDS_ORDER:
                continue
            lines.append(
                f"| {split_key} | {kind} | {c.get('calls', 0):,} | {c.get('hits', 0):,} | "
                f"{pct(c.get('hit_rate'), 2)} | {pct(c.get('correct_norm'), 2)} | "
                f"{pct(c.get('correct_exact'), 2)} |"
            )
    lines.append("")

    lines.append("## Determinism (among hits): outputs that differ")
    lines.append("")
    lines.append("| split | kind | hits | differ_exact | differ_norm |")
    lines.append("|---|---|---:|---:|---:|")
    for split_key in sorted(det.keys()):
        for kind, c in sorted(det[split_key].items()):
            lines.append(
                f"| {split_key} | {kind} | {c['hits']:,} | {pct(c.get('differ_exact'), 2)} | "
                f"{pct(c.get('differ_norm'), 2)} |"
            )
    lines.append("")

    lines.append("## Scaling: hit rate vs k rollouts (instances with ≥32 runs)")
    lines.append("")
    lines.append("| framework | n_instances | k | hit_rate | ci95_lo | ci95_hi | correct_norm |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for fw, block in scaling.items():
        n_big = block.get("n_instances", "")
        for key in sorted(block.keys(), key=lambda x: int(x) if str(x).isdigit() else 10**9):
            if not str(key).isdigit():
                continue
            cell = block[key]
            ci = cell.get("ci95") or [None, None]
            lines.append(
                f"| {fw} | {n_big} | {key} | {pct(cell.get('hit_rate'), 2)} | "
                f"{pct(ci[0], 2)} | {pct(ci[1], 2)} | {pct(cell.get('correct_norm'), 2)} |"
            )
    lines.append("")

    lines.append("## Distribution checks (exploratory)")
    lines.append("")
    for fw, d in dist.items():
        lines.append(f"### {fw}")
        lines.append("")
        for name, fit in d.items():
            lines.append(f"- **{name}**: `{json.dumps(fit, sort_keys=True)}`")
        lines.append("")
    if not dist:
        lines.append("No distribution fits attempted (insufficient histogram data).")
        lines.append("")

    lines.append("## Exploratory surprises (not pre-registered)")
    lines.append("")
    if explor:
        for e in explor:
            lines.append(f"- {e}")
    else:
        lines.append("- None flagged beyond the numbered tables.")
    lines.append("")

    lines.append("## Limitations")
    lines.append("")
    for lim in summary.get("limitations") or []:
        lines.append(f"- {lim}")
    lines.append("")

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("\n".join(lines))


def main() -> int:
    if not os.path.exists(INP):
        print(f"missing {INP}", file=sys.stderr)
        return 1
    with open(INP) as f:
        raw = json.load(f)

    # Required keys from q1.py — never drop.
    for key in ("stats", "memo", "scaling"):
        if key not in raw:
            print(f"q1.json missing key {key!r}", file=sys.stderr)
            return 1

    stats = raw["stats"]
    memo = raw["memo"]
    scaling = raw["scaling"]

    taxonomy = {fw: taxonomy_shares(st.get("calls") or {}) for fw, st in stats.items()}
    determinism = {k: determinism_from_memo(v) for k, v in memo.items()}

    distributions: dict = {}
    for fw, st in stats.items():
        hist = st.get("steps_hist") or {}
        xs = expand_steps_hist({str(k): v for k, v in hist.items()})
        distributions[fw] = {
            "steps_per_run_lognormal": try_lognormal_gof(xs),
            "steps_per_run_powerlaw": try_powerlaw_gof(xs),
            "runs_per_task": {
                "fit": None,
                "reason": "q1.json exports only mean/p50/max for runs_per_instance; full multiplicity histogram absent",
            },
        }

    exploratory: list[str] = []
    # Flag: DEV vs EVAL hit-rate gap
    for fw in stats:
        d = (memo.get(f"{fw}/dev") or {}).get("all") or {}
        e = (memo.get(f"{fw}/eval") or {}).get("all") or {}
        if d.get("hit_rate") is not None and e.get("hit_rate") is not None:
            gap = float(d["hit_rate"]) - float(e["hit_rate"])
            if abs(gap) >= 0.05:
                exploratory.append(
                    f"{fw}: DEV hit_rate {pct(d['hit_rate'], 2)} vs EVAL {pct(e['hit_rate'], 2)} "
                    f"(gap {gap*100:+.1f} pp) — large split gap; check leakage / multiplicity imbalance."
                )
        # Correctness far below pre-reg 90% safety bar
        if e.get("correct_norm") is not None and float(e["correct_norm"]) < 0.90:
            exploratory.append(
                f"{fw} EVAL: correct_norm {pct(e['correct_norm'], 2)} < 90% pre-registered safety bar "
                f"(H1 falsification criterion); memoization would be unsafe even when keys hit."
            )
        # Per-kind asymmetries
        ed = memo.get(f"{fw}/eval") or {}
        fr, fw_ = ed.get("file_r") or {}, ed.get("file_w") or {}
        if fr.get("hit_rate") is not None and fw_.get("hit_rate") is not None:
            if float(fr["hit_rate"]) + 0.10 < float(fw_["hit_rate"]):
                exploratory.append(
                    f"{fw} EVAL: file_w hit_rate {pct(fw_['hit_rate'], 2)} exceeds file_r "
                    f"{pct(fr['hit_rate'], 2)} by >10 pp — surprising if reads dominate shared prefixes."
                )
            if float(fw_["hit_rate"]) < 0.01 and float(fr["hit_rate"]) > 0.10:
                exploratory.append(
                    f"{fw} EVAL: file_w hit_rate {pct(fw_['hit_rate'], 2)} ≈0 while file_r is "
                    f"{pct(fr['hit_rate'], 2)} — edits almost never collide at a shared history key "
                    f"(only {int(fw_.get('hits') or 0)} hits / {int(fw_.get('calls') or 0):,} calls)."
                )
        if fr.get("correct_norm") is not None and float(fr["correct_norm"]) < 0.90:
            exploratory.append(
                f"{fw} EVAL: file_r correct_norm {pct(fr['correct_norm'], 2)} < 90% — "
                f"view/read hits are surprisingly non-deterministic after normalization."
            )
        sm = ed.get("sh_mut") or {}
        if (
            sm.get("correct_exact") is not None
            and sm.get("correct_norm") is not None
            and float(sm["correct_norm"]) - float(sm["correct_exact"]) >= 0.20
        ):
            exploratory.append(
                f"{fw} EVAL: sh_mut exact correctness {pct(sm['correct_exact'], 2)} vs "
                f"normalized {pct(sm['correct_norm'], 2)} — large normalizer gap on mutating shell."
            )
        # Full-corpus hit rate vs pre-reg k=8 bar
        if e.get("hit_rate") is not None and float(e["hit_rate"]) < 0.10:
            exploratory.append(
                f"{fw} EVAL full-corpus hit_rate {pct(e['hit_rate'], 2)} < 10% "
                f"(pre-registered k=8 falsification threshold); scaling subset may still clear it."
            )
        # Scaling: does hit rate rise sublinearly?
        sc = scaling.get(fw) or {}
        n_big = int(sc.get("n_instances") or 0)
        if n_big and n_big < 30:
            exploratory.append(
                f"{fw} scaling: only {n_big} instances with ≥32 runs — bootstrap CIs are wide; "
                f"treat the k-curve as fragile."
            )
        ks = sorted(int(k) for k in sc if str(k).isdigit())
        if len(ks) >= 2:
            h2 = (sc.get(str(ks[0])) or {}).get("hit_rate")
            h32 = (sc.get(str(ks[-1])) or {}).get("hit_rate")
            if h2 is not None and h32 is not None and float(h32) < float(h2):
                exploratory.append(
                    f"{fw} scaling: hit_rate at k={ks[-1]} ({pct(h32, 2)}) < k={ks[0]} "
                    f"({pct(h2, 2)}) — monotone increase assumption fails."
                )
            cell8 = sc.get("8")
            if cell8 and cell8.get("ci95"):
                lo, hi = cell8["ci95"]
                if lo is not None and float(lo) < 0.10 < float(hi or 0):
                    exploratory.append(
                        f"{fw} scaling k=8: 95% CI [{pct(lo, 2)}, {pct(hi, 2)}] straddles the "
                        f"10% falsification threshold (point estimate {pct(cell8.get('hit_rate'), 2)})."
                    )

    # Distribution acceptance flags
    for fw, d in distributions.items():
        for name, fit in d.items():
            if isinstance(fit, dict) and fit.get("accepted"):
                exploratory.append(
                    f"{fw}: exploratory GOF accepted {fit.get('fit')} for {name} "
                    f"(ks={fit.get('ks')}, p≈{fit.get('p_approx')}); treat cautiously."
                )

    limitations = [
        "Log-based only: uses recorded tool outputs; no live sandbox replay. Output equality is necessary but not sufficient for post-mutation state equivalence.",
        "Model families / temperatures are those of the public Nebius trajectory dumps; shared prefixes may be inflated by low-temperature or repeated sampling of the same policy.",
        "State key omits a live cwd token update on `cd` in the shipped q1.py (cwd stays \"\"); keys are therefore coarser than the pre-registered definition whenever agents change directories via read-only shell.",
        "Normalizer choices (ANSI, dates, PIDs, /tmp paths, hex addresses, hashes, durations) were inspected on DEV only; residual non-determinism after normalization is an upper bound on true semantic disagreement.",
        "SWE-agent action parsing is regex over fenced code blocks; mis-parses become classification / key noise.",
        "Scaling curve restricted to instances with ≥32 runs and 10 random draws per k; bootstrap CIs are over those instances only.",
        "H1-as-mechanism is anticipated (TVCache); numbers here are a larger-scale empirical estimate, not a novelty claim.",
        "Distribution GOF uses binned steps_hist midpoints (top bin censored) and a non-optimized power-law xmin; runs-per-task full histogram is absent from q1.json.",
    ]

    summary: dict = {
        # Pass-through for site/build.py
        "stats": stats,
        "memo": memo,
        "scaling": scaling,
        # Additions
        "taxonomy_shares": taxonomy,
        "determinism": determinism,
        "distributions": distributions,
        "exploratory": exploratory,
        "limitations": limitations,
        "source": "results/q1.json",
        "preregistration": "research/registry/H1_memoization.md",
        "status": "empirical_characterization_only",
    }
    summary["lede"] = build_lede(summary)

    os.makedirs(os.path.dirname(OUT_SUMMARY), exist_ok=True)
    with open(OUT_SUMMARY, "w") as f:
        json.dump(summary, f, indent=2, sort_keys=True)
        f.write("\n")

    write_findings(summary, OUT_FINDINGS)

    print("q1 report")
    print(f"  frameworks: {list(stats)}")
    for fw, t in taxonomy.items():
        print(
            f"  {fw}: need_vm={pct(t['need_vm_share'])} "
            f"light/sandbox={pct(t['light']['share_of_sandbox'])} "
            f"heavy/sandbox={pct(t['heavy_shell']['share_of_sandbox'])}"
        )
    for k, block in sorted(memo.items()):
        if "all" in block:
            a = block["all"]
            print(
                f"  memo {k}: hit={pct(a.get('hit_rate'), 2)} "
                f"ok_n={pct(a.get('correct_norm'), 2)} ok_x={pct(a.get('correct_exact'), 2)} "
                f"hits={a.get('hits')} calls={a.get('calls')}"
            )
    for fw, block in scaling.items():
        print(f"  scaling {fw} n_instances>={block.get('n_instances')}")
        for key in sorted(block.keys(), key=lambda x: int(x) if str(x).isdigit() else 10**9):
            if not str(key).isdigit():
                continue
            cell = block[key]
            ci = cell.get("ci95") or [None, None]
            print(
                f"    k={key}: hit={pct(cell.get('hit_rate'), 2)} "
                f"ci=[{pct(ci[0], 2)}, {pct(ci[1], 2)}] "
                f"ok_n={pct(cell.get('correct_norm'), 2)}"
            )
    print(f"  wrote {OUT_SUMMARY}")
    print(f"  wrote {OUT_FINDINGS}")
    print("  LEDE:", summary["lede"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
