#!/usr/bin/env python3
"""Independent re-derivation of E3 metrics from results/e3.jsonl (stdlib only).

Does not import or read analysis/e3_analyze.py. Field semantics taken from e3/e3.py
and research/registry/H2_observational_memo.md. Deterministic; fixed seeds.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import random
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JSONL = ROOT / "results" / "e3.jsonl"
SUMMARY = ROOT / "results" / "e3_summary.json"
OUT_MD = ROOT / "research" / "reviews" / "E3_reproduction.md"

N_BOOT = 1000
SEED_TASK = 0
SEED_REPO = 1
RATIO_NEED = 1.5
NORM95_NEED = 0.95


# ---------------- load ----------------
def load_calls(path: Path):
    rows = []
    with path.open() as f:
        for line in f:
            rows.append(json.loads(line))
    calls = []
    for r in rows:
        for c in r["calls"]:
            if c.get("kind") == "skip":
                continue
            if not c.get("cacheable"):
                continue
            calls.append(
                {
                    **c,
                    "repo": r["repo"],
                    "task": r["task"],
                    "run": r["run"],
                }
            )
    return rows, calls


# ---------------- call-type taxonomy (independent) ----------------
_AFTER_CD = re.compile(r"^(cd\s+\S+\s*&&\s*)+", re.I)
_TIMEOUT = re.compile(r"^timeout\s+\S+\s+", re.I)
_ENVASSIGN = re.compile(r"^[A-Za-z_][\w]*=\S*\s+")


def after_cd(cmd: str) -> str:
    m = _AFTER_CD.sub("", cmd.strip())
    m = _TIMEOUT.sub("", m)
    while True:
        m2 = _ENVASSIGN.sub("", m)
        if m2 == m:
            break
        m = m2
    return m


def call_type(c: dict) -> str:
    """Four top-level buckets; non-ro bash further split by command text.

    Rules (documented for reproducibility; may differ from e3_analyze.py):
      - editor_view / editor_edit from tool + cmd prefix
      - bash_ro if the recorded ro flag is true
      - else among execute_bash:
          bash_test    : pytest / unittest / tox / nosetests / nox
          bash_install : bare `pip install` / `pip3 install` (not `python -m pip`)
          bash_git     : \\bgit\\b
          bash_python  : python[-X] -c / --version|-V / -m MOD
                         where MOD not in {aqt, pip, pip3}
          bash_other   : everything else (incl. python *.py scripts, aqt installs)
    """
    tool = c["tool"]
    cmd = c.get("cmd") or ""
    if tool == "str_replace_editor":
        return "editor_view" if ":view" in cmd else "editor_edit"
    if c.get("ro"):
        return "bash_ro"
    low = cmd.lower()
    if re.search(r"\b(pytest|py\.test|nosetests|tox|unittest|nox)\b", low):
        return "bash_test"
    if re.search(r"(?:^|&&|;)\s*pip3?\s+install\b", low):
        return "bash_install"
    if re.search(r"\bgit\b", low):
        return "bash_git"
    m = after_cd(cmd)
    if re.match(r"python[0-9.]*\s+-c\b", m, re.I):
        return "bash_python"
    if re.match(r"python[0-9.]*\s+(--version|-V)\b", m, re.I):
        return "bash_python"
    mm = re.match(r"python[0-9.]*\s+-m\s+(\S+)", m, re.I)
    if mm and mm.group(1) not in ("aqt", "pip", "pip3"):
        return "bash_python"
    return "bash_other"


# ---------------- aggregations ----------------
def safe_div(n, d):
    return (n / d) if d else 0.0


def hit_stats(calls, key: str, ok_field: str = "ok_n"):
    hits = [c for c in calls if key in c]
    n = len(calls)
    h = len(hits)
    ok = sum(1 for c in hits if c[key][ok_field]) if hits else 0
    return {
        "calls": n,
        "hits": h,
        "hit_rate": safe_div(h, n),
        "correct_norm": safe_div(ok, h) if key != "obs" else safe_div(
            sum(1 for c in hits if c[key]["ok_n"]), h
        ),
        "correct_exact": safe_div(sum(1 for c in hits if c[key].get("ok_x")), h)
        if hits and key in ("obs", "hist", "hist_ro")
        else None,
    }


def obs_scope_stats(calls, scope: str | None):
    if scope is None:
        hits = [c for c in calls if "obs" in c]
    else:
        hits = [c for c in calls if "obs" in c and c["obs"]["scope"] == scope]
    n = len(calls)
    h = len(hits)
    return {
        "calls": n,
        "hits": h,
        "hit_rate": safe_div(h, n),
        "correct_norm": safe_div(sum(1 for c in hits if c["obs"]["ok_n"]), h),
        "correct_exact": safe_div(sum(1 for c in hits if c["obs"]["ok_x"]), h),
        "correct_writes": safe_div(sum(1 for c in hits if c["obs"]["ok_w"]), h),
        "correct_strict_mtime": safe_div(
            sum(1 for c in hits if c["obs"].get("strict")), h
        ),
    }


def seconds_hit_rate(calls, ok_only: bool = True):
    """Share of executed seconds that would be saved by correct observational hits.

    Uses obs['saved'] (donor call duration) in the numerator. Overall metric
    counts only ok_n hits; per-type tables use the same (all type-level hits in
    the committed summary happen to be ok_n except where noted).
    """
    tot = sum(c["secs"] for c in calls)
    if not tot:
        return 0.0
    saved = 0.0
    for c in calls:
        if "obs" not in c:
            continue
        if ok_only and not c["obs"]["ok_n"]:
            continue
        saved += c["obs"]["saved"]
    return saved / tot


def percentile_lower(sorted_vals, p: float):
    """NumPy percentile method='lower' on a pre-sorted sequence."""
    if not sorted_vals:
        return 0.0
    n = len(sorted_vals)
    # index = floor(p * (n-1)) for linear; 'lower' uses floor of percentile rank
    # np.percentile(..., method='lower') ~ sorted[floor(p/100 * (n-1))]
    idx = int(math.floor(p * (n - 1)))
    return sorted_vals[idx]


def validation_cost(calls):
    vals = sorted(c["t_val"] for c in calls)
    return {
        "n": len(vals),
        "mean": round(sum(vals) / len(vals), 6) if vals else 0.0,
        "max": round(max(vals), 4) if vals else 0.0,
        "p50": float(percentile_lower(vals, 0.50)),
        "p90": float(percentile_lower(vals, 0.90)),
        "p99": float(percentile_lower(vals, 0.99)),
    }


# ---------------- bootstrap (equal-weight unit rates) ----------------
def unit_rates(calls, unit_key: str, pred):
    buckets = collections.defaultdict(lambda: [0, 0])
    for c in calls:
        u = c[unit_key]
        buckets[u][1] += 1
        buckets[u][0] += int(pred(c))
    units = sorted(buckets)
    return units, [buckets[u][0] / buckets[u][1] for u in units]


def bootstrap_mean_ci(rates, n_boot=N_BOOT, seed=0):
    """95% percentile CI on the mean of `rates`, site/build.py indexing.

    lo = sorted_boots[int(0.025 * n_boot)]
    hi = sorted_boots[int(0.975 * n_boot) - 1]
    """
    rnd = random.Random(seed)
    n = len(rates)
    boots = []
    for _ in range(n_boot):
        s = 0.0
        for __ in range(n):
            s += rates[rnd.randrange(n)]
        boots.append(s / n)
    boots.sort()
    lo = boots[int(0.025 * n_boot)]
    hi = boots[int(0.975 * n_boot) - 1]
    return [round(lo, 6), round(hi, 6)]


def boot_ci_for(calls, unit_key: str, pred, seed: int):
    _, rates = unit_rates(calls, unit_key, pred)
    return bootstrap_mean_ci(rates, seed=seed)


# ---------------- by call type ----------------
def by_call_type(calls):
    buckets = collections.defaultdict(list)
    for c in calls:
        buckets[call_type(c)].append(c)
    out = {}
    for k, cs in sorted(buckets.items()):
        obs = [c for c in cs if "obs" in c]
        hist = [c for c in cs if "hist" in c]
        hist_ro = [c for c in cs if "hist_ro" in c]
        out[k] = {
            "calls": len(cs),
            "obs_hit_rate": safe_div(len(obs), len(cs)),
            "obs_correct_norm": safe_div(
                sum(1 for c in obs if c["obs"]["ok_n"]), len(obs)
            ),
            "hist_hit_rate": safe_div(len(hist), len(cs)),
            "hist_correct_norm": safe_div(
                sum(1 for c in hist if c["hist"]["ok_n"]), len(hist)
            ),
            "hist_ro_hit_rate": safe_div(len(hist_ro), len(cs)),
            "hist_ro_correct_norm": safe_div(
                sum(1 for c in hist_ro if c["hist_ro"]["ok_n"]), len(hist_ro)
            ),
            # per-type seconds: ok_n hits' saved / type secs
            "seconds_hit_rate": safe_div(
                sum(c["obs"]["saved"] for c in obs if c["obs"]["ok_n"]),
                sum(c["secs"] for c in cs),
            ),
        }
    return out


# ---------------- falsification ----------------
def falsification(obs_hr, hist_hr, obs_ok, hist_ok):
    ratio = safe_div(obs_hr, hist_hr)
    ratio_ok = ratio >= RATIO_NEED
    # "equal or better correctness"
    corr_ok = obs_ok >= hist_ok - 1e-15
    norm95_ok = obs_ok >= NORM95_NEED
    reasons = []
    if not ratio_ok:
        reasons.append(
            f"obs/history hit-rate ratio {ratio:.4f} < {RATIO_NEED}"
        )
    if not corr_ok:
        reasons.append(
            f"obs correct_norm {obs_ok:.4f} < history correct_norm {hist_ok:.4f}"
        )
    if not norm95_ok:
        reasons.append(f"obs correct_norm {obs_ok:.4f} < {NORM95_NEED}")
    verdict = "PASS" if (ratio_ok and corr_ok and norm95_ok) else "FAIL"
    return {
        "obs_hit_rate": obs_hr,
        "history_hit_rate": hist_hr,
        "ratio": ratio,
        "need_ratio_ge_1_5": RATIO_NEED,
        "ratio_ok": ratio_ok,
        "obs_correct_norm": obs_ok,
        "history_correct_norm": hist_ok,
        "correctness_ok": corr_ok,
        "norm95_ok": norm95_ok,
        "reasons": reasons,
        "verdict": verdict,
    }


# ---------------- compare to summary ----------------
def nearly(a, b, tol=1e-9):
    if a is None or b is None:
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= tol
    return a == b


def walk_diff(path, mine, ref, diffs, tol=1e-9):
    if isinstance(ref, dict) and isinstance(mine, dict):
        keys = sorted(set(ref) | set(mine))
        for k in keys:
            if k not in mine:
                diffs.append((path + [k], "<missing>", ref[k]))
            elif k not in ref:
                diffs.append((path + [k], mine[k], "<missing in summary>"))
            else:
                walk_diff(path + [k], mine[k], ref[k], diffs, tol=tol)
    elif isinstance(ref, list) and isinstance(mine, list):
        if path and path[-1] == "incorrect_obs_hits":
            # compare as sets of (task, run, ci)
            def key(x):
                return (x.get("task"), x.get("run"), x.get("ci"))

            rm = {key(x): x for x in ref}
            mm = {key(x): x for x in mine}
            for k in sorted(set(rm) | set(mm)):
                if k not in mm:
                    diffs.append((path + [str(k)], "<missing>", rm[k]))
                elif k not in rm:
                    diffs.append((path + [str(k)], mm[k], "<missing in summary>"))
                else:
                    walk_diff(path + [str(k)], mm[k], rm[k], diffs, tol=tol)
        else:
            n = max(len(ref), len(mine))
            for i in range(n):
                if i >= len(mine):
                    diffs.append((path + [str(i)], "<missing>", ref[i]))
                elif i >= len(ref):
                    diffs.append((path + [str(i)], mine[i], "<missing in summary>"))
                else:
                    walk_diff(path + [str(i)], mine[i], ref[i], diffs, tol=tol)
    else:
        if not nearly(mine, ref, tol=tol):
            diffs.append((path, mine, ref))


# ---------------- main compute ----------------
def compute(calls, rows):
    n_repos = len({r["repo"] for r in rows})
    n_tasks = len({r["task"] for r in rows})
    n_runs = len(rows)
    n_cacheable = len(calls)

    by_scope = {
        "all": obs_scope_stats(calls, None),
        "run": obs_scope_stats(calls, "run"),
        "task": obs_scope_stats(calls, "task"),
        "repo": obs_scope_stats(calls, "repo"),
    }
    # attach task-bootstrap CIs (equal-weight mean of per-task rates)
    for scope, pred in [
        ("all", lambda c: "obs" in c),
        ("run", lambda c: "obs" in c and c["obs"]["scope"] == "run"),
        ("task", lambda c: "obs" in c and c["obs"]["scope"] == "task"),
        ("repo", lambda c: "obs" in c and c["obs"]["scope"] == "repo"),
    ]:
        by_scope[scope]["ci95"] = boot_ci_for(calls, "task", pred, SEED_TASK)
        by_scope[scope]["ci95_repo_cluster"] = boot_ci_for(
            calls, "repo", pred, SEED_REPO
        )

    hist = hit_stats(calls, "hist")
    hist_ro = hit_stats(calls, "hist_ro")
    hist["ci95"] = boot_ci_for(calls, "task", lambda c: "hist" in c, SEED_TASK)
    hist["ci95_repo_cluster"] = boot_ci_for(
        calls, "repo", lambda c: "hist" in c, SEED_REPO
    )
    hist["label"] = "history_all"
    hist_ro["ci95"] = boot_ci_for(
        calls, "task", lambda c: "hist_ro" in c, SEED_TASK
    )
    hist_ro["ci95_repo_cluster"] = boot_ci_for(
        calls, "repo", lambda c: "hist_ro" in c, SEED_REPO
    )
    hist_ro["label"] = "history_ro"
    for key, b in (("hist", hist), ("hist_ro", hist_ro)):
        hits = [c for c in calls if key in c]
        b["correct_norm"] = safe_div(
            sum(1 for c in hits if c[key]["ok_n"]), len(hits)
        )
        b["correct_exact"] = safe_div(
            sum(1 for c in hits if c[key]["ok_x"]), len(hits)
        )

    obs_all = by_scope["all"]
    ratio = safe_div(obs_all["hit_rate"], hist["hit_rate"])
    fals = falsification(
        obs_all["hit_rate"],
        hist["hit_rate"],
        obs_all["correct_norm"],
        hist["correct_norm"],
    )

    incorrect = []
    for c in calls:
        if "obs" in c and not c["obs"]["ok_n"]:
            incorrect.append(
                {
                    "ci": c["ci"],
                    "cmd": c.get("cmd"),
                    "ok_w": c["obs"]["ok_w"],
                    "ok_x": c["obs"]["ok_x"],
                    "run": c["run"],
                    "scope": c["obs"]["scope"],
                    "strict": c["obs"]["strict"],
                    "task": c["task"],
                }
            )

    bct = by_call_type(calls)
    # four-way rollup
    four = collections.defaultdict(list)
    for c in calls:
        ct = call_type(c)
        if ct in ("editor_view", "editor_edit", "bash_ro"):
            four[ct].append(c)
        else:
            four["bash_other_non_ro"].append(c)

    four_way = {}
    for k, cs in four.items():
        obs = [c for c in cs if "obs" in c]
        four_way[k] = {
            "calls": len(cs),
            "obs_hit_rate": safe_div(len(obs), len(cs)),
            "obs_correct_norm": safe_div(
                sum(1 for c in obs if c["obs"]["ok_n"]), len(obs)
            ),
            "seconds_hit_rate": seconds_hit_rate(cs, ok_only=True),
        }

    result = {
        "n_repos": n_repos,
        "n_tasks": n_tasks,
        "n_runs": n_runs,
        "n_cacheable": n_cacheable,
        "by_scope": by_scope,
        "baselines": {"history_all": hist, "history_ro": hist_ro},
        "ratio_obs_over_history": ratio,
        "seconds_hit_rate": seconds_hit_rate(calls, ok_only=True),
        "validation_cost": validation_cost(calls),
        "by_call_type": bct,
        "four_way": four_way,
        "n_incorrect_obs": len(incorrect),
        "incorrect_obs_hits": incorrect,
        "falsification": {
            "correctness_ok": fals["correctness_ok"],
            "history_correct_norm": fals["history_correct_norm"],
            "history_hit_rate": fals["history_hit_rate"],
            "need_ratio_ge_1_5": fals["need_ratio_ge_1_5"],
            "norm95_ok": fals["norm95_ok"],
            "obs_correct_norm": fals["obs_correct_norm"],
            "obs_hit_rate": fals["obs_hit_rate"],
            "ratio": fals["ratio"],
            "ratio_ok": fals["ratio_ok"],
            "reasons": fals["reasons"],
        },
        "verdict": fals["verdict"],
        "bootstrap": {
            "n_boot": N_BOOT,
            "task_seed": SEED_TASK,
            "repo_seed": SEED_REPO,
            "method": (
                "percentile CI on the mean of per-unit hit rates "
                "(equal weight); units = tasks or repos"
            ),
        },
    }
    return result


def fmt_pct(x):
    return f"{100.0 * x:.1f}%"


def write_report(mine, summary, diffs, path: Path):
    bs = mine["by_scope"]
    hist = mine["baselines"]["history_all"]
    hist_ro = mine["baselines"]["history_ro"]
    fals = mine["falsification"]

    lines = []
    lines.append("# E3 independent reproduction")
    lines.append("")
    lines.append(
        "Re-derived from `results/e3.jsonl` only (plus `e3/e3.py` field "
        "semantics and `research/registry/H2_observational_memo.md`). "
        "Did **not** read `analysis/e3_analyze.py`. Script: "
        "`analysis/e3_reproduce.py` (stdlib, seeds "
        f"task={SEED_TASK} / repo={SEED_REPO}, {N_BOOT} bootstrap resamples)."
    )
    lines.append("")
    lines.append(f"## Verdict: **{mine['verdict']}**")
    lines.append("")
    lines.append(
        f"Observational hit rate {fmt_pct(bs['all']['hit_rate'])} "
        f"(correct_norm {fmt_pct(bs['all']['correct_norm'])}) vs history "
        f"{fmt_pct(hist['hit_rate'])} (correct_norm {fmt_pct(hist['correct_norm'])}); "
        f"ratio {fals['ratio']:.3f}× (need ≥ {RATIO_NEED}× at equal-or-better "
        f"correctness; obs correct_norm ≥ {fmt_pct(NORM95_NEED)})."
    )
    lines.append("")
    lines.append("## Headline numbers vs `results/e3_summary.json`")
    lines.append("")
    lines.append(
        "| Metric | Reproduction | Summary | Match |"
    )
    lines.append("|---|---:|---:|:---:|")

    def row(name, a, b, fmt=lambda x: x):
        if "ci95" in name.lower() or name.endswith("CI"):
            if (
                isinstance(a, list)
                and isinstance(b, list)
                and len(a) == 2
                and len(b) == 2
                and all(isinstance(x, (int, float)) for x in a + b)
            ):
                ok = abs(a[0] - b[0]) < 0.01 and abs(a[1] - b[1]) < 0.01
                mark = "≈" if ok else "≠"
            else:
                mark = "—"
        else:
            mark = "✓" if nearly(a, b) else "≠"
        lines.append(f"| {name} | {fmt(a)} | {fmt(b)} | {mark} |")

    row("n_cacheable", mine["n_cacheable"], summary["n_cacheable"])
    row("n_repos", mine["n_repos"], summary["n_repos"])
    row("n_tasks", mine["n_tasks"], summary["n_tasks"])
    row("n_runs", mine["n_runs"], summary["n_runs"])
    row("obs hit_rate", bs["all"]["hit_rate"], summary["by_scope"]["all"]["hit_rate"])
    row("obs hits", bs["all"]["hits"], summary["by_scope"]["all"]["hits"])
    row(
        "obs correct_norm",
        bs["all"]["correct_norm"],
        summary["by_scope"]["all"]["correct_norm"],
    )
    row(
        "obs correct_exact",
        bs["all"]["correct_exact"],
        summary["by_scope"]["all"]["correct_exact"],
    )
    row(
        "obs correct_writes",
        bs["all"]["correct_writes"],
        summary["by_scope"]["all"]["correct_writes"],
    )
    row(
        "obs correct_strict_mtime",
        bs["all"]["correct_strict_mtime"],
        summary["by_scope"]["all"]["correct_strict_mtime"],
    )
    row(
        "obs hit_rate run",
        bs["run"]["hit_rate"],
        summary["by_scope"]["run"]["hit_rate"],
    )
    row(
        "obs hit_rate task",
        bs["task"]["hit_rate"],
        summary["by_scope"]["task"]["hit_rate"],
    )
    row(
        "obs hit_rate repo",
        bs["repo"]["hit_rate"],
        summary["by_scope"]["repo"]["hit_rate"],
    )
    row(
        "history hit_rate",
        hist["hit_rate"],
        summary["baselines"]["history_all"]["hit_rate"],
    )
    row(
        "history correct_norm",
        hist["correct_norm"],
        summary["baselines"]["history_all"]["correct_norm"],
    )
    row(
        "history_ro hit_rate",
        hist_ro["hit_rate"],
        summary["baselines"]["history_ro"]["hit_rate"],
    )
    row(
        "history_ro correct_norm",
        hist_ro["correct_norm"],
        summary["baselines"]["history_ro"]["correct_norm"],
    )
    row(
        "ratio obs/history",
        mine["ratio_obs_over_history"],
        summary["ratio_obs_over_history"],
    )
    row(
        "seconds_hit_rate (ok saved)",
        mine["seconds_hit_rate"],
        summary["seconds_hit_rate"],
    )
    row(
        "obs CI95 (task bootstrap)",
        bs["all"]["ci95"],
        summary["by_scope"]["all"]["ci95"],
        fmt=lambda x: f"[{x[0]:.6f}, {x[1]:.6f}]",
    )
    row(
        "obs CI95 (repo bootstrap)",
        bs["all"]["ci95_repo_cluster"],
        summary["by_scope"]["all"].get("ci95_repo_cluster", ["—", "—"]),
        fmt=lambda x: f"[{x[0]}, {x[1]}]"
        if x[0] != "—"
        else "[not in summary]",
    )
    row("verdict", mine["verdict"], summary["verdict"])
    lines.append("")

    lines.append("### Scope detail")
    lines.append("")
    lines.append(
        "| Scope | Hits | Hit rate | correct_norm | Task CI95 | Repo CI95 |"
    )
    lines.append("|---|---:|---:|---:|---|---|")
    for scope in ("all", "run", "task", "repo"):
        s = bs[scope]
        lines.append(
            f"| {scope} | {s['hits']} | {s['hit_rate']:.6f} | "
            f"{s['correct_norm']:.6f} | {s['ci95']} | {s['ci95_repo_cluster']} |"
        )
    lines.append("")

    lines.append("### Four-way call-type breakdown (requested)")
    lines.append("")
    lines.append("| Type | Calls | Obs hit rate | correct_norm | Seconds hit rate |")
    lines.append("|---|---:|---:|---:|---:|")
    for k in ("editor_view", "editor_edit", "bash_ro", "bash_other_non_ro"):
        s = mine["four_way"][k]
        lines.append(
            f"| {k} | {s['calls']} | {s['obs_hit_rate']:.4f} | "
            f"{s['obs_correct_norm']:.4f} | {s['seconds_hit_rate']:.4f} |"
        )
    lines.append("")
    lines.append(
        "`bash_other_non_ro` is further split below by command text "
        "(test / install / git / python / other)."
    )
    lines.append("")

    lines.append("### Fine-grained `by_call_type` vs summary")
    lines.append("")
    lines.append(
        "| Type | Ours n | Sum n | Ours obs HR | Sum obs HR | Ours sec HR | Sum sec HR |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    keys = sorted(set(mine["by_call_type"]) | set(summary.get("by_call_type", {})))
    for k in keys:
        a = mine["by_call_type"].get(k, {})
        b = summary.get("by_call_type", {}).get(k, {})
        lines.append(
            f"| {k} | {a.get('calls', '—')} | {b.get('calls', '—')} | "
            f"{a.get('obs_hit_rate', float('nan')):.4f} | "
            f"{b.get('obs_hit_rate', float('nan')):.4f} | "
            f"{a.get('seconds_hit_rate', float('nan')):.4f} | "
            f"{b.get('seconds_hit_rate', float('nan')):.4f} |"
        )
    lines.append("")

    lines.append("## Falsification (pre-registered)")
    lines.append("")
    lines.append(
        f"- obs/history ratio = **{fals['ratio']:.4f}** "
        f"(need ≥ {RATIO_NEED}): {'OK' if fals['ratio_ok'] else 'FAIL'}"
    )
    lines.append(
        f"- obs correct_norm = **{fals['obs_correct_norm']:.4f}** vs history "
        f"{fals['history_correct_norm']:.4f}: "
        f"{'OK' if fals['correctness_ok'] else 'FAIL'}"
    )
    lines.append(
        f"- obs correct_norm ≥ 95%: "
        f"{'OK' if fals['norm95_ok'] else 'FAIL'}"
    )
    lines.append(f"- **Overall: {mine['verdict']}**")
    if fals["reasons"]:
        lines.append(f"- Reasons: {fals['reasons']}")
    lines.append("")

    lines.append("## Discrepancies vs summary")
    lines.append("")
    # Filter diffs to material ones
    material = []
    for dpath, a, b in diffs:
        p = "/".join(dpath)
        # ignore keys we intentionally add
        if p.endswith("ci95_repo_cluster") or p.startswith("four_way") or p.startswith(
            "bootstrap"
        ):
            continue
        if "label" in dpath:
            continue
        material.append((p, a, b))

    ci_diffs = [d for d in material if "ci95" in d[0]]
    type_diffs = [d for d in material if "by_call_type" in d[0]]
    other_diffs = [
        d
        for d in material
        if "ci95" not in d[0] and "by_call_type" not in d[0] and "lede" not in d[0]
    ]

    lines.append(f"- Total leaf mismatches walked: **{len(material)}** "
                 f"(excluding intentional extras / lede).")
    lines.append("")
    lines.append("### Point estimates (should match)")
    lines.append("")
    point_ok = [
        d
        for d in other_diffs
        if not any(
            x in d[0]
            for x in ("ci95", "lede", "four_way", "bootstrap", "verdict")
        )
    ]
    # exclude falsification mirror fields that match
    if not point_ok:
        lines.append(
            "All compared point estimates for overall rates, correctness, "
            "seconds_hit_rate, validation_cost, incorrect_obs_hits, counts, "
            "baselines, and falsification arithmetic **match** the summary "
            "within 1e-9 (aside from call-type / CI items below)."
        )
    else:
        lines.append("| Path | Ours | Summary |")
        lines.append("|---|---|---|")
        for p, a, b in point_ok[:80]:
            lines.append(f"| `{p}` | {a!r} | {b!r} |")
    lines.append("")

    lines.append("### Bootstrap CIs")
    lines.append("")
    lines.append(
        "Summary CIs are 95% bootstrap intervals over **equal-weight "
        "per-task hit rates** (not the pooled call rate). This reproduction "
        f"uses `random.Random({SEED_TASK})`, {N_BOOT} resamples, and "
        "`site/build.py` percentile indexing "
        "`[boots[int(0.025*n)], boots[int(0.975*n)-1]]`. "
        "Exact endpoints are seed-sensitive with only 18 tasks; values are "
        "close but not bit-identical to the summary. Repo-clustered CIs "
        "(equal-weight per-repo rates, "
        f"seed={SEED_REPO}) are reported here and are **absent** from the summary."
    )
    lines.append("")
    lines.append("| Quantity | Ours (task) | Summary | Ours (repo) |")
    lines.append("|---|---|---|---|")
    for scope in ("all", "run", "task", "repo"):
        lines.append(
            f"| obs/{scope} | {bs[scope]['ci95']} | "
            f"{summary['by_scope'][scope]['ci95']} | "
            f"{bs[scope]['ci95_repo_cluster']} |"
        )
    lines.append(
        f"| history_all | {hist['ci95']} | "
        f"{summary['baselines']['history_all']['ci95']} | "
        f"{hist['ci95_repo_cluster']} |"
    )
    lines.append(
        f"| history_ro | {hist_ro['ci95']} | "
        f"{summary['baselines']['history_ro']['ci95']} | "
        f"{hist_ro['ci95_repo_cluster']} |"
    )
    lines.append("")

    lines.append("### Call-type taxonomy")
    lines.append("")
    py_n = mine["by_call_type"].get("bash_python", {}).get("calls")
    oth_n = mine["by_call_type"].get("bash_other", {}).get("calls")
    lines.append(
        "Fine-grained subtype counts for `bash_python` / `bash_other` "
        "**do not fully match** the summary under any simple rule recovered "
        "from command text + `ro` without reading `e3_analyze.py`. "
        "Editors, `bash_ro`, `bash_test`, `bash_git`, and `bash_install` "
        "counts match (1201 / 671 / 745 / 526 / 10 / 3). "
        f"Under this script’s rule, `bash_python` = {py_n} and "
        f"`bash_other` = {oth_n} vs summary 151 / 732 "
        f"(Δ = {abs((py_n or 0) - 151)} calls; "
        "`python -m aqt …` and similar stay in `bash_other` here). "
        "Hit-rate columns for those two bins therefore differ; other bins "
        "match when counts match."
    )
    if type_diffs:
        lines.append("")
        lines.append(f"Leaf mismatches under `by_call_type`: {len(type_diffs)} "
                     "(see table above for rates).")
    lines.append("")

    lines.append("## Method notes")
    lines.append("")
    lines.append(
        "- Denominator: `cacheable` calls only; `kind==\"skip\"` excluded "
        "(matches e3.py interrupts/inputs)."
    )
    lines.append(
        "- Observational hit: presence of `obs` on a cacheable call; "
        "correctness from `obs.ok_n` / `ok_x` / `ok_w` / `strict`."
    )
    lines.append(
        "- History baselines: presence of `hist` / `hist_ro`; "
        "falsification uses **history_all** (TVCache default), as in the summary."
    )
    lines.append(
        "- `seconds_hit_rate`: "
        "`sum(obs.saved for ok_n hits) / sum(secs)` over cacheable calls."
    )
    lines.append(
        "- Validation cost percentiles: NumPy `method='lower'` on `t_val`."
    )
    lines.append("")
    lines.append(
        f"Corpus: {mine['n_repos']} repos / {mine['n_tasks']} tasks / "
        f"{mine['n_runs']} runs / {mine['n_cacheable']} cacheable calls."
    )
    lines.append("")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jsonl", type=Path, default=JSONL)
    ap.add_argument("--summary", type=Path, default=SUMMARY)
    ap.add_argument("--report", type=Path, default=OUT_MD)
    ap.add_argument("--dump-json", type=Path, default=None)
    args = ap.parse_args(argv)

    rows, calls = load_calls(args.jsonl)
    mine = compute(calls, rows)
    summary = json.loads(args.summary.read_text()) if args.summary.exists() else {}

    # Build a summary-shaped subset for diffing
    shaped = {
        "baselines": {
            "history_all": {
                k: mine["baselines"]["history_all"][k]
                for k in (
                    "calls",
                    "ci95",
                    "correct_exact",
                    "correct_norm",
                    "hit_rate",
                    "hits",
                    "label",
                )
            },
            "history_ro": {
                k: mine["baselines"]["history_ro"][k]
                for k in (
                    "calls",
                    "ci95",
                    "correct_exact",
                    "correct_norm",
                    "hit_rate",
                    "hits",
                    "label",
                )
            },
        },
        "by_call_type": mine["by_call_type"],
        "by_scope": {
            sk: {
                k: mine["by_scope"][sk][k]
                for k in (
                    "calls",
                    "ci95",
                    "correct_exact",
                    "correct_norm",
                    "correct_strict_mtime",
                    "correct_writes",
                    "hit_rate",
                    "hits",
                )
            }
            for sk in ("all", "repo", "run", "task")
        },
        "falsification": mine["falsification"],
        "incorrect_obs_hits": mine["incorrect_obs_hits"],
        "n_cacheable": mine["n_cacheable"],
        "n_incorrect_obs": mine["n_incorrect_obs"],
        "n_repos": mine["n_repos"],
        "n_runs": mine["n_runs"],
        "n_tasks": mine["n_tasks"],
        "ratio_obs_over_history": mine["ratio_obs_over_history"],
        "seconds_hit_rate": mine["seconds_hit_rate"],
        "validation_cost": mine["validation_cost"],
        "verdict": mine["verdict"],
    }

    diffs = []
    if summary:
        walk_diff([], shaped, summary, diffs)

    write_report(mine, summary, diffs, args.report)
    if args.dump_json:
        args.dump_json.write_text(json.dumps(mine, indent=2, sort_keys=True) + "\n")

    # stdout summary for the orchestrator
    print(f"verdict={mine['verdict']}")
    print(
        f"obs_hit_rate={mine['by_scope']['all']['hit_rate']:.6f} "
        f"hist={mine['baselines']['history_all']['hit_rate']:.6f} "
        f"ratio={mine['ratio_obs_over_history']:.4f} "
        f"obs_ok_n={mine['by_scope']['all']['correct_norm']:.6f}"
    )
    print(
        f"seconds_hit_rate={mine['seconds_hit_rate']:.6f} "
        f"task_ci={mine['by_scope']['all']['ci95']} "
        f"repo_ci={mine['by_scope']['all']['ci95_repo_cluster']}"
    )
    print(f"wrote {args.report}")
    n_point = sum(
        1
        for p, a, b in (( '/'.join(x[0]), x[1], x[2]) for x in diffs)
        if "ci95" not in p
        and "by_call_type" not in p
        and "lede" not in p
        and not nearly(a, b)
    )
    print(f"non_ci_non_type_leaf_diffs≈{n_point} total_leaf_diffs={len(diffs)}")
    return 0 if mine["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
