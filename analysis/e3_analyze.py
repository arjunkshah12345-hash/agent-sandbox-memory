#!/usr/bin/env python3
"""Deterministic analysis of results/e3.jsonl → results/e3_summary.json (stdlib only).

Pre-registration: research/registry/H2_observational_memo.md
Falsification: reject H2 if observational hit rate is not ≥ 1.5× history (equal-or-better
correctness), or if observational hits are < 95% output-correct after normalization.
"""
from __future__ import annotations

import json
import os
import random
import statistics
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
INP = os.path.join(ROOT, "results", "e3.jsonl")
OUT = os.path.join(ROOT, "results", "e3_summary.json")
SEED = 0
N_BOOT = 1000


def load_rows(path: str) -> list[dict]:
    rows = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def ctype(c: dict) -> str:
    """editor view | editor edit | bash_ro | bash_test | bash_python | bash_install | bash_git | bash_other"""
    tool = c.get("tool")
    cmd = c.get("cmd") or ""
    if tool == "str_replace_editor":
        if c.get("ro") or cmd.startswith("editor:view"):
            return "editor_view"
        return "editor_edit"
    if c.get("ro"):
        return "bash_ro"
    low = cmd.lower()
    if "pytest" in low or "unittest" in low or "nosetests" in low or "tox" in low:
        return "bash_test"
    if low.startswith("python") or "python -" in low or "python3" in low.split()[:1]:
        return "bash_python"
    if "pip install" in low or "uv pip" in low or "conda install" in low:
        return "bash_install"
    if low.startswith("git ") or " git " in low:
        return "bash_git"
    return "bash_other"


def rate(n: int, d: int) -> float:
    return (n / d) if d else 0.0


def bootstrap_mean(xs: list[float], n_boot: int = N_BOOT, seed: int = SEED) -> list[float]:
    if not xs:
        return [0.0, 0.0]
    rnd = random.Random(seed)
    n = len(xs)
    boots = []
    for _ in range(n_boot):
        s = [xs[rnd.randrange(n)] for _ in range(n)]
        boots.append(sum(s) / n)
    boots.sort()
    lo = boots[int(0.025 * n_boot)]
    hi = boots[int(0.975 * n_boot) - 1] if n_boot >= 2 else boots[0]
    return [lo, hi]


def task_rates(per_task: dict[str, tuple[int, int]]) -> list[float]:
    return [rate(h, n) for h, n in per_task.values() if n]


def main() -> int:
    if not os.path.exists(INP):
        print(f"missing {INP}", file=sys.stderr)
        return 1
    rows = load_rows(INP)
    if not rows:
        print("empty e3.jsonl", file=sys.stderr)
        return 1

    # Flatten cacheable sandbox calls; track per-task denominators for bootstrap.
    scopes = ("run", "task", "repo", "all")
    # per_task_obs[scope][task] = [hits, cacheable]
    per_task_obs = {s: {} for s in scopes}
    per_task_obs_ok = {s: {} for s in scopes}  # correct_norm among hits: [ok, hits]
    per_task_hist = {}  # task -> [hits, cacheable]
    per_task_hist_ok = {}
    per_task_hist_ro = {}
    per_task_hist_ro_ok = {}

    n_cacheable = 0
    secs_all = 0.0
    secs_hit = 0.0
    obs_hits = {s: 0 for s in scopes}
    obs_ok_n = {s: 0 for s in scopes}
    obs_ok_x = {s: 0 for s in scopes}
    obs_ok_w = {s: 0 for s in scopes}
    obs_ok_strict = {s: 0 for s in scopes}
    hist_hits = hist_ok_n = hist_ok_x = 0
    hist_ro_hits = hist_ro_ok_n = hist_ro_ok_x = 0
    t_vals = []
    by_type = {}
    incorrect = []
    n_tasks = set()
    n_repos = set()
    n_runs = 0

    for row in rows:
        task = row["task"]
        repo = row["repo"]
        n_tasks.add(task)
        n_repos.add(repo)
        n_runs += 1
        for c in row.get("calls") or []:
            if c.get("kind") == "skip":
                continue
            if not c.get("cacheable"):
                continue
            n_cacheable += 1
            secs_all += float(c.get("secs") or 0)
            t_vals.append(float(c.get("t_val") or 0))
            ct = ctype(c)
            bt = by_type.setdefault(ct, {
                "calls": 0, "obs_hits": 0, "obs_ok_n": 0,
                "hist_hits": 0, "hist_ok_n": 0,
                "hist_ro_hits": 0, "hist_ro_ok_n": 0,
                "secs": 0.0, "secs_hit": 0.0,
            })
            bt["calls"] += 1
            bt["secs"] += float(c.get("secs") or 0)

            # ensure task counters exist
            for s in scopes:
                per_task_obs[s].setdefault(task, [0, 0])
                per_task_obs_ok[s].setdefault(task, [0, 0])
                per_task_obs[s][task][1] += 1
            per_task_hist.setdefault(task, [0, 0])
            per_task_hist_ok.setdefault(task, [0, 0])
            per_task_hist_ro.setdefault(task, [0, 0])
            per_task_hist_ro_ok.setdefault(task, [0, 0])
            per_task_hist[task][1] += 1
            per_task_hist_ro[task][1] += 1

            if "obs" in c:
                o = c["obs"]
                sc = o.get("scope") or "run"
                if sc not in ("run", "task", "repo"):
                    sc = "run"
                for s in (sc, "all"):
                    obs_hits[s] += 1
                    per_task_obs[s][task][0] += 1
                    per_task_obs_ok[s][task][1] += 1
                    if o.get("ok_n"):
                        obs_ok_n[s] += 1
                        per_task_obs_ok[s][task][0] += 1
                    if o.get("ok_x"):
                        obs_ok_x[s] += 1
                    if o.get("ok_w"):
                        obs_ok_w[s] += 1
                    if o.get("strict"):
                        obs_ok_strict[s] += 1
                if o.get("ok_n"):
                    secs_hit += float(o.get("saved") or 0)
                    bt["secs_hit"] += float(o.get("saved") or 0)
                bt["obs_hits"] += 1
                if o.get("ok_n"):
                    bt["obs_ok_n"] += 1
                if not o.get("ok_n"):
                    incorrect.append({
                        "task": task,
                        "run": row.get("run"),
                        "ci": c.get("ci"),
                        "scope": sc,
                        "cmd": (c.get("cmd") or "")[:200],
                        "ok_x": bool(o.get("ok_x")),
                        "ok_w": bool(o.get("ok_w")),
                        "strict": bool(o.get("strict")),
                    })

            if "hist" in c:
                h = c["hist"]
                hist_hits += 1
                per_task_hist[task][0] += 1
                per_task_hist_ok[task][1] += 1
                bt["hist_hits"] += 1
                if h.get("ok_n"):
                    hist_ok_n += 1
                    per_task_hist_ok[task][0] += 1
                    bt["hist_ok_n"] += 1
                if h.get("ok_x"):
                    hist_ok_x += 1

            if "hist_ro" in c:
                h = c["hist_ro"]
                hist_ro_hits += 1
                per_task_hist_ro[task][0] += 1
                per_task_hist_ro_ok[task][1] += 1
                bt["hist_ro_hits"] += 1
                if h.get("ok_n"):
                    hist_ro_ok_n += 1
                    per_task_hist_ro_ok[task][0] += 1
                    bt["hist_ro_ok_n"] += 1
                if h.get("ok_x"):
                    hist_ro_ok_x += 1

    def scope_block(s: str) -> dict:
        hr = rate(obs_hits[s], n_cacheable)
        # bootstrap over per-task hit rates (hits/cacheable in that task)
        xs = task_rates({t: (v[0], v[1]) for t, v in per_task_obs[s].items()})
        ci = bootstrap_mean(xs, seed=SEED + hash(s) % 1000)
        # correct_norm: among hits in this scope
        cn = rate(obs_ok_n[s], obs_hits[s])
        return {
            "hit_rate": hr,
            "ci95": [round(ci[0], 6), round(ci[1], 6)],
            "correct_norm": cn,
            "hits": obs_hits[s],
            "calls": n_cacheable,
            "correct_exact": rate(obs_ok_x[s], obs_hits[s]),
            "correct_writes": rate(obs_ok_w[s], obs_hits[s]),
            "correct_strict_mtime": rate(obs_ok_strict[s], obs_hits[s]),
        }

    by_scope = {s: scope_block(s) for s in scopes}

    hist_hr = rate(hist_hits, n_cacheable)
    hist_cn = rate(hist_ok_n, hist_hits)
    hist_ci = bootstrap_mean(task_rates({t: (v[0], v[1]) for t, v in per_task_hist.items()}), seed=SEED + 11)

    hist_ro_hr = rate(hist_ro_hits, n_cacheable)
    hist_ro_cn = rate(hist_ro_ok_n, hist_ro_hits)
    hist_ro_ci = bootstrap_mean(task_rates({t: (v[0], v[1]) for t, v in per_task_hist_ro.items()}), seed=SEED + 12)

    baselines = {
        "history_all": {
            "hit_rate": hist_hr,
            "ci95": [round(hist_ci[0], 6), round(hist_ci[1], 6)],
            "correct_norm": hist_cn,
            "hits": hist_hits,
            "calls": n_cacheable,
            "correct_exact": rate(hist_ok_x, hist_hits),
            "label": "history_all",
        },
        "history_ro": {
            "hit_rate": hist_ro_hr,
            "ci95": [round(hist_ro_ci[0], 6), round(hist_ro_ci[1], 6)],
            "correct_norm": hist_ro_cn,
            "hits": hist_ro_hits,
            "calls": n_cacheable,
            "correct_exact": rate(hist_ro_ok_x, hist_ro_hits),
            "label": "history_ro",
        },
    }

    seconds_hit_rate = (secs_hit / secs_all) if secs_all else 0.0
    ratio_obs_hist = (by_scope["all"]["hit_rate"] / hist_hr) if hist_hr > 0 else float("inf") if by_scope["all"]["hit_rate"] > 0 else 0.0

    t_vals_sorted = sorted(t_vals)
    def pctile(p: float) -> float:
        if not t_vals_sorted:
            return 0.0
        i = min(len(t_vals_sorted) - 1, max(0, int(p * (len(t_vals_sorted) - 1))))
        return t_vals_sorted[i]

    val_cost = {
        "n": len(t_vals),
        "mean": statistics.mean(t_vals) if t_vals else 0.0,
        "p50": pctile(0.50),
        "p90": pctile(0.90),
        "p99": pctile(0.99),
        "max": t_vals_sorted[-1] if t_vals_sorted else 0.0,
    }

    by_call_type = {}
    for k, v in sorted(by_type.items()):
        by_call_type[k] = {
            "calls": v["calls"],
            "obs_hit_rate": rate(v["obs_hits"], v["calls"]),
            "obs_correct_norm": rate(v["obs_ok_n"], v["obs_hits"]),
            "hist_hit_rate": rate(v["hist_hits"], v["calls"]),
            "hist_correct_norm": rate(v["hist_ok_n"], v["hist_hits"]),
            "hist_ro_hit_rate": rate(v["hist_ro_hits"], v["calls"]),
            "hist_ro_correct_norm": rate(v["hist_ro_ok_n"], v["hist_ro_hits"]),
            "seconds_hit_rate": (v["secs_hit"] / v["secs"]) if v["secs"] else 0.0,
        }

    # Falsification (H2)
    obs_hr = by_scope["all"]["hit_rate"]
    obs_cn = by_scope["all"]["correct_norm"]
    # "equal or better correctness" vs history_all
    corr_ok = (obs_cn >= hist_cn - 1e-12) if hist_hits else True
    ratio_ok = (obs_hr >= 1.5 * hist_hr) if hist_hr > 0 else (obs_hr > 0)
    norm95_ok = obs_cn >= 0.95 if obs_hits["all"] else False
    verdict = "PASS" if (ratio_ok and corr_ok and norm95_ok) else "FAIL"
    fail_reasons = []
    if not ratio_ok:
        fail_reasons.append(
            f"observational hit rate {obs_hr:.4f} is not ≥ 1.5× history {hist_hr:.4f} (ratio={ratio_obs_hist:.3f})"
        )
    if not corr_ok:
        fail_reasons.append(
            f"observational correct_norm {obs_cn:.4f} worse than history {hist_cn:.4f}"
        )
    if not norm95_ok:
        fail_reasons.append(
            f"observational correct_norm {obs_cn:.4f} < 0.95 (hits={obs_hits['all']})"
        )

    lede = (
        f"On {len(n_repos)} repositories / {len(n_tasks)} tasks / {n_runs} runs "
        f"({n_cacheable} cacheable sandbox calls), observational (read-set-validated) memoization "
        f"hit {obs_hr*100:.1f}% of calls "
        f"(95% CI {by_scope['all']['ci95'][0]*100:.1f}–{by_scope['all']['ci95'][1]*100:.1f}% over tasks) "
        f"versus {hist_hr*100:.1f}% for TVCache-style history keys "
        f"(ratio {ratio_obs_hist:.2f}×)"
        f"{'' if hist_hr > 0 else ' (history baseline had zero hits)'}; "
        f"by scope, same-run {by_scope['run']['hit_rate']*100:.1f}%, "
        f"same-task {by_scope['task']['hit_rate']*100:.1f}%, "
        f"cross-task {by_scope['repo']['hit_rate']*100:.1f}%. "
        f"Observational hits were {obs_cn*100:.1f}% correct under the output normalizer "
        f"({by_scope['all']['correct_exact']*100:.1f}% exact, "
        f"{by_scope['all']['correct_writes']*100:.1f}% write-effects). "
        f"Seconds-weighted observational hit rate was {seconds_hit_rate*100:.1f}%. "
        f"Pre-registered falsification: {verdict}"
        f"{(' — ' + '; '.join(fail_reasons)) if fail_reasons else ''}."
    )

    summary = {
        "n_repos": len(n_repos),
        "n_tasks": len(n_tasks),
        "n_runs": n_runs,
        "n_cacheable": n_cacheable,
        "by_scope": by_scope,
        "baselines": baselines,
        "seconds_hit_rate": seconds_hit_rate,
        "ratio_obs_over_history": ratio_obs_hist,
        "validation_cost": {k: (round(v, 6) if isinstance(v, float) else v) for k, v in val_cost.items()},
        "by_call_type": by_call_type,
        "incorrect_obs_hits": incorrect,
        "n_incorrect_obs": len(incorrect),
        "falsification": {
            "need_ratio_ge_1_5": 1.5,
            "obs_hit_rate": obs_hr,
            "history_hit_rate": hist_hr,
            "ratio": ratio_obs_hist,
            "obs_correct_norm": obs_cn,
            "history_correct_norm": hist_cn,
            "ratio_ok": ratio_ok,
            "correctness_ok": corr_ok,
            "norm95_ok": norm95_ok,
            "reasons": fail_reasons,
        },
        "verdict": verdict,
        "lede": lede,
    }

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(summary, f, indent=2, sort_keys=True)
        f.write("\n")

    # Human-readable printout
    print("E3 / H2 observational memoization")
    print(f"  repos={len(n_repos)} tasks={len(n_tasks)} runs={n_runs} cacheable={n_cacheable}")
    print("  by_scope (hit_rate, ci95, correct_norm):")
    for s in scopes:
        b = by_scope[s]
        print(f"    {s:4s}  hit={b['hit_rate']:.4f}  ci95=[{b['ci95'][0]:.4f},{b['ci95'][1]:.4f}]  "
              f"ok_n={b['correct_norm']:.4f}  ok_x={b['correct_exact']:.4f}  "
              f"ok_w={b['correct_writes']:.4f}  strict={b['correct_strict_mtime']:.4f}  "
              f"hits={b['hits']}")
    print("  baselines:")
    for name, b in baselines.items():
        print(f"    {name:12s} hit={b['hit_rate']:.4f}  ci95=[{b['ci95'][0]:.4f},{b['ci95'][1]:.4f}]  "
              f"ok_n={b['correct_norm']:.4f}  hits={b['hits']}")
    print(f"  seconds_hit_rate={seconds_hit_rate:.4f}  ratio_obs/hist={ratio_obs_hist:.3f}")
    print(f"  validation_cost seconds: mean={val_cost['mean']:.4f} p50={val_cost['p50']:.4f} "
          f"p90={val_cost['p90']:.4f} p99={val_cost['p99']:.4f} max={val_cost['max']:.4f}")
    print("  by_call_type:")
    for k, v in by_call_type.items():
        print(f"    {k:14s} n={v['calls']:5d}  obs={v['obs_hit_rate']:.3f}  hist={v['hist_hit_rate']:.3f}  "
              f"hist_ro={v['hist_ro_hit_rate']:.3f}")
    print(f"  incorrect observational hits: {len(incorrect)}")
    for inc in incorrect[:50]:
        print(f"    [{inc['scope']}] {inc['task']} run{inc['run']} ci{inc['ci']}: {inc['cmd']!r}")
    if len(incorrect) > 50:
        print(f"    ... and {len(incorrect) - 50} more")
    print(f"  VERDICT: {verdict}")
    if fail_reasons:
        for r in fail_reasons:
            print(f"    - {r}")
    print(f"  wrote {OUT}")
    print("  LEDE:", lede)
    return 0


if __name__ == "__main__":
    sys.exit(main())
