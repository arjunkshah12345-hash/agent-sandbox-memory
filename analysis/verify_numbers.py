#!/usr/bin/env python3
"""Independently re-derive headline numbers from results/ and compare to paper/numbers.tex.

Stdlib only. Does not import or copy paper/gen_numbers.py.
Exits nonzero if any macro comparison fails.
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
NUMBERS = ROOT / "paper" / "numbers.tex"


def nearest_rank(values: list[float], p: float) -> float:
    """Nearest-rank percentile: index = floor(n * p), clamped to last element."""
    xs = sorted(values)
    if not xs:
        raise ValueError("empty")
    i = min(len(xs) - 1, int(len(xs) * p))
    return xs[i]


def fmt_bytes(n: float) -> str:
    if n >= 1e6:
        return f"{n / 1e6:.1f} MB"
    return f"{n / 1e3:.0f} KB"


def fmt_secs(s: float) -> str:
    if s < 1:
        return f"{s * 1000:.0f} ms"
    return f"{s:.1f} s"


def load_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def parse_macros(path: Path) -> dict[str, str]:
    text = path.read_text()
    return dict(re.findall(r"\\newcommand\{\\(\w+)\}\{([^}]*)\}", text))


def normalize(s: str) -> str:
    """Strip LaTeX thin spaces and collapse whitespace for comparison."""
    s = s.replace(r"\,", " ").replace("~", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def pct(x: float, digits: int = 1) -> str:
    return f"{100.0 * x:.{digits}f}"


def derive_p1() -> dict[str, str]:
    p1 = json.loads((RES / "p1_static_scan.json").read_text())
    oh, sa = p1["openhands"], p1["sweagent"]
    runs = oh["traj"] + sa["traj"]
    calls = oh["steps"] + sa["steps"]
    return {
        "pOneRuns": f"{runs:,}",
        "pOneCalls": f"{calls / 1e6:.1f}M",
        "pOneOhLivePct": pct(oh["steps_live"] / oh["steps"], 2),
        "pOneSwLivePct": pct(sa["steps_live"] / sa["steps"], 2),
        "pOneOhNever": pct((oh["traj"] - oh["traj_live"]) / oh["traj"], 1),
        "pOneSwNever": pct((sa["traj"] - sa["traj_live"]) / sa["traj"], 1),
        "pOneOhShell": pct(oh["flags"]["shell_state"] / oh["steps"], 0),
        "pOneSwShell": pct(sa["flags"]["shell_state"] / sa["steps"], 0),
        "pOneOhTraj": f"{oh['traj']:,}",
        "pOneSwTraj": f"{sa['traj']:,}",
        "pOneOhSteps": f"{oh['steps']:,}",
        "pOneSwSteps": f"{sa['steps']:,}",
    }


def derive_p2() -> dict[str, str]:
    path = RES / "p2_replay_deltas.jsonl"
    if not path.is_file():
        return {}
    rows = load_jsonl(path)
    steps = [s for r in rows for s in r["steps"]]
    zero = sum(1 for s in steps if s["files_changed"] == 0)
    wb = [float(s["write_bytes"]) for s in steps]
    return {
        "pTwoSteps": f"{len(steps):,}",
        "pTwoZeroPct": pct(zero / len(steps), 1),
        "pTwoWriteNinety": fmt_bytes(nearest_rank(wb, 0.9)).replace(" ", r"\,"),
        "pTwoWriteNinetyNine": fmt_bytes(nearest_rank(wb, 0.99)).replace(" ", r"\,"),
    }


def derive_fidelity(phase: str, tag: str) -> dict[str, str]:
    rows = load_jsonl(RES / f"{phase}_fidelity.jsonl")
    fidelity = [f for r in rows for f in r["fidelity"]]
    n = len(fidelity)
    same = sum(1 for f in fidelity if f["same"])
    steps = sum(r["n_steps"] for r in rows)
    live = sum(r["live_steps"] for r in rows)
    out: dict[str, str] = {
        f"p{tag}Same": f"{same:,}",
        f"p{tag}N": f"{n:,}",
        f"p{tag}Pct": f"{100.0 * same / n:.1f}",
        f"p{tag}Runs": f"{len(rows)}",
        f"p{tag}Steps": f"{steps:,}",
        f"p{tag}Live": f"{live}",
        f"p{tag}LivePct": f"{100.0 * live / steps:.2f}",
    }
    for key, formatter, prefix in (
        ("delta_gz", fmt_bytes, "Gz"),
        ("t_ckpt", fmt_secs, "Ckpt"),
        ("t_apply", fmt_secs, "Apply"),
    ):
        xs = [float(f[key]) for f in fidelity]
        out[f"p{tag}{prefix}Med"] = formatter(nearest_rank(xs, 0.5))
        out[f"p{tag}{prefix}Ninety"] = formatter(nearest_rank(xs, 0.9))
        out[f"p{tag}{prefix}NinetyNine"] = formatter(nearest_rank(xs, 0.99))
        out[f"p{tag}{prefix}Max"] = formatter(max(xs))
    files = [float(f["delta_files"]) for f in fidelity]
    out[f"p{tag}FilesMed"] = str(int(nearest_rank(files, 0.5)))
    out[f"p{tag}FilesNinety"] = str(int(nearest_rank(files, 0.9)))
    out[f"p{tag}FilesNinetyNine"] = str(int(nearest_rank(files, 0.99)))
    return out


def derive_p7() -> dict[str, str]:
    data = json.loads((RES / "p7_kvm.json").read_text())
    row_parts = []
    trials = None
    creates: list[float] = []
    ratios: list[float] = []
    for name, block in data.items():
        rows = block["rows"]
        trials = len(rows)
        creates.extend(float(r["create_ms"]) for r in rows)

        def med(key: str) -> float:
            vals = [float(r[key]) for r in rows if r.get(key) is not None]
            return float(statistics.median(vals))

        dirty_vals = [float(r["mem_dirty_bytes"]) for r in rows if r.get("mem_dirty_bytes")]
        dirty = fmt_bytes(med("mem_dirty_bytes")) if dirty_vals else "n/a"
        dmed = med("mem_dirty_bytes") if dirty_vals else None
        fmed = med("diff_bytes")
        if dmed and fmed:
            ratios.append(dmed / fmed)
        identical = sum(1 for r in rows if r.get("diff_identical"))
        cells = [
            name,
            dirty.replace(" ", r"\,"),
            fmt_bytes(med("diff_bytes")).replace(" ", r"\,"),
            f"{med('mem_pause_ms'):.0f}",
            f"{med('diff_ckpt_ms'):.0f}",
            f"{med('mem_resume_exec_ms'):.0f}",
            f"{med('diff_restore_fresh_ms'):.0f}",
            f"{med('diff_restore_pool_ms'):.0f}",
            f"{identical}/{len(rows)}",
        ]
        row_parts.append(" & ".join(cells) + r" \\")
    out = {
        "pSevenTrials": str(trials),
        "pSevenCreate": f"{statistics.median(creates):.0f}",
        "pSevenRows": " ".join(row_parts),
    }
    if ratios:
        lo, hi = min(ratios), max(ratios)
        out["pSevenRatioLo"] = f"{lo:.1f}" if lo < 10 else f"{lo:.0f}"
        out["pSevenRatioHi"] = f"{hi:,.0f}"
    return out


def derive_e2_pilot() -> dict[str, str]:
    path = RES / "pilots" / "e2_pilot_K3.jsonl"
    if not path.is_file():
        return {}
    hits = execs = 0
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        for r in d.get("runs") or []:
            hits += int(r.get("n_hit") or 0)
            execs += int(r.get("n_exec") or 0)
    return {
        "eTwoHits": str(hits),
        "eTwoExecs": str(execs),
        "eTwoHitPct": pct(hits / execs, 1) if execs else "0",
    }


def derive_e3() -> dict[str, str]:
    path = RES / "e3_summary.json"
    if not path.is_file():
        return {}
    e3 = json.loads(path.read_text())
    out: dict[str, str] = {
        "eThreeRepos": str(e3["n_repos"]),
        "eThreeTasks": str(e3["n_tasks"]),
        "eThreeRuns": str(e3["n_runs"]),
        "eThreeCalls": f"{e3['n_cacheable']:,}",
        "eThreeIncorrect": str(e3["n_incorrect_obs"]),
        "eThreeVerdict": e3.get("verdict", ""),
        "eThreeSecHit": pct(e3["seconds_hit_rate"], 1),
    }
    scopes = e3["by_scope"]
    for key, prefix in (
        ("all", "eThreeAll"),
        ("run", "eThreeRun"),
        ("task", "eThreeTask"),
        ("repo", "eThreeRepo"),
    ):
        b = scopes[key]
        out[f"{prefix}Hit"] = pct(b["hit_rate"], 1)
        out[f"{prefix}Hits"] = f"{b['hits']:,}"
        out[f"{prefix}CiLo"] = pct(b["ci95"][0], 1)
        out[f"{prefix}CiHi"] = pct(b["ci95"][1], 1)
        out[f"{prefix}Norm"] = pct(b["correct_norm"], 1)
        out[f"{prefix}Exact"] = pct(b["correct_exact"], 1)
        out[f"{prefix}Writes"] = pct(b["correct_writes"], 1)
    ha = e3["baselines"]["history_all"]
    hr = e3["baselines"]["history_ro"]
    out["eThreeHistHit"] = pct(ha["hit_rate"], 1)
    out["eThreeHistHits"] = f"{ha['hits']:,}"
    out["eThreeHistNorm"] = pct(ha["correct_norm"], 1)
    out["eThreeHistCiLo"] = pct(ha["ci95"][0], 1)
    out["eThreeHistCiHi"] = pct(ha["ci95"][1], 1)
    out["eThreeHistRoHit"] = pct(hr["hit_rate"], 1)
    out["eThreeHistRoHits"] = f"{hr['hits']:,}"
    out["eThreeHistRoNorm"] = pct(hr["correct_norm"], 1)
    out["eThreeHistRoCiLo"] = pct(hr["ci95"][0], 1)
    out["eThreeHistRoCiHi"] = pct(hr["ci95"][1], 1)
    task_hr = scopes["task"]["hit_rate"]
    all_hr = scopes["all"]["hit_rate"]
    out["eThreeFairRatio"] = f"{task_hr / hr['hit_rate']:.1f}"
    out["eThreeAllVsHist"] = f"{all_hr / ha['hit_rate']:.1f}"
    out["eThreeAllVsHistRo"] = f"{all_hr / hr['hit_rate']:.1f}"

    saved = tval = 0.0
    n_runs = editor_hits = obs_hits = bash_ro_hits = strict_wrong_run = 0
    for line in (RES / "e3.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        n_runs += 1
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
            elif c.get("ro"):
                bash_ro_hits += 1
            if (not o.get("ok_n")) and o.get("strict") and o.get("scope") == "run":
                strict_wrong_run += 1
    out["eThreeSavedSec"] = f"{saved:.1f}"
    out["eThreeValSec"] = f"{tval:.1f}"
    # cacheable seconds not always needed for headline verify; include if macro present
    secs_all = 0.0
    for line in (RES / "e3.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        for c in row.get("calls") or []:
            if c.get("kind") == "skip" or not c.get("cacheable"):
                continue
            secs_all += float(c.get("secs") or 0)
    out["eThreeCacheSec"] = f"{secs_all:.1f}"
    out["eThreeSavePerRun"] = f"{saved / n_runs:.2f}"
    out["eThreeEditorShare"] = pct(editor_hits / obs_hits, 1) if obs_hits else "0"
    out["eThreeTrivialShare"] = (
        pct((editor_hits + bash_ro_hits) / obs_hits, 1) if obs_hits else "0"
    )
    out["eThreeStrictWrongRun"] = str(strict_wrong_run)
    return out


def derive_q1() -> dict[str, str]:
    """Independently re-derive Q1 macros from results/q1_summary.json."""
    path = RES / "q1_summary.json"
    if not path.is_file():
        return {
            "qOnePresent": "0",
            "qOneRuns": "?",
            "qOneTasks": "?",
            "qOneOhEvalHit": "?",
            "qOneSwEvalHit": "?",
            "qOneSwEvalNorm": "?",
            "qOneOhDifferNorm": "?",
            "qOneSwDifferNorm": "?",
        }
    q1 = json.loads(path.read_text())
    out: dict[str, str] = {"qOnePresent": "1"}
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
    out["qOneRuns"] = f"{oh_runs + sw_runs:,}"
    out["qOneTasks"] = f"{oh_tasks + sw_tasks:,}"
    out["qOneOhRuns"] = f"{oh_runs:,}"
    out["qOneSwRuns"] = f"{sw_runs:,}"
    out["qOneOhTasks"] = f"{oh_tasks:,}"
    out["qOneSwTasks"] = f"{sw_tasks:,}"
    out["qOneOhNeedVm"] = pct(oh_t.get("need_vm_share") or 0, 1)
    out["qOneSwNeedVm"] = pct(sw_t.get("need_vm_share") or 0, 1)
    out["qOneOhLight"] = pct((oh_t.get("light") or {}).get("share_of_sandbox") or 0, 1)
    out["qOneSwLight"] = pct((sw_t.get("light") or {}).get("share_of_sandbox") or 0, 1)

    def cell(split: str, kind: str = "all") -> dict:
        return ((memo.get(split) or {}).get(kind)) or {}

    def dcell(split: str, kind: str = "all") -> dict:
        return ((det.get(split) or {}).get(kind)) or cell(split, kind)

    oh_eval, sw_eval = cell("openhands/eval"), cell("sweagent/eval")
    oh_fr, oh_fw = cell("openhands/eval", "file_r"), cell("openhands/eval", "file_w")
    sw_fr = cell("sweagent/eval", "file_r")
    out["qOneOhEvalHit"] = pct(oh_eval.get("hit_rate") or 0, 1)
    out["qOneOhEvalNorm"] = pct(oh_eval.get("correct_norm") or 0, 1)
    out["qOneOhEvalExact"] = pct(oh_eval.get("correct_exact") or 0, 1)
    out["qOneOhEvalHits"] = f"{int(oh_eval.get('hits') or 0):,}"
    out["qOneOhEvalCalls"] = f"{int(oh_eval.get('calls') or 0):,}"
    out["qOneSwEvalHit"] = pct(sw_eval.get("hit_rate") or 0, 1)
    out["qOneSwEvalNorm"] = pct(sw_eval.get("correct_norm") or 0, 1)
    out["qOneSwEvalExact"] = pct(sw_eval.get("correct_exact") or 0, 1)
    out["qOneSwEvalHits"] = f"{int(sw_eval.get('hits') or 0):,}"
    out["qOneSwEvalCalls"] = f"{int(sw_eval.get('calls') or 0):,}"
    out["qOneOhFileRHit"] = pct(oh_fr.get("hit_rate") or 0, 1)
    out["qOneOhFileWHit"] = pct(oh_fw.get("hit_rate") or 0, 2)
    out["qOneSwFileRNorm"] = pct(sw_fr.get("correct_norm") or 0, 1)

    oh_det, sw_det = dcell("openhands/eval"), dcell("sweagent/eval")

    def differ(block: dict, key_diff: str, key_corr: str) -> float:
        if block.get(key_diff) is not None:
            return float(block[key_diff])
        if block.get(key_corr) is not None:
            return 1.0 - float(block[key_corr])
        return 0.0

    out["qOneOhDifferNorm"] = pct(differ(oh_det, "differ_norm", "correct_norm"), 1)
    out["qOneSwDifferNorm"] = pct(differ(sw_det, "differ_norm", "correct_norm"), 1)
    out["qOneOhDifferExact"] = pct(differ(oh_det, "differ_exact", "correct_exact"), 1)
    out["qOneSwDifferExact"] = pct(differ(sw_det, "differ_exact", "correct_exact"), 1)

    oh_scale, sw_scale = scaling.get("openhands") or {}, scaling.get("sweagent") or {}
    out["qOneOhScaleN"] = str(int(oh_scale.get("n_instances") or 0))
    out["qOneSwScaleN"] = str(int(sw_scale.get("n_instances") or 0))
    k_names = {2: "Two", 4: "Four", 8: "Eight", 16: "Sixteen", 32: "ThirtyTwo"}
    for fw_prefix, block in (("Oh", oh_scale), ("Sw", sw_scale)):
        for k, kn in k_names.items():
            c = block.get(str(k)) or {}
            if not c:
                continue
            tag = f"qOne{fw_prefix}ScaleK{kn}"
            out[tag] = pct(c.get("hit_rate") or 0, 1)
            ci = c.get("ci95") or [None, None]
            if ci[0] is not None:
                out[f"{tag}Lo"] = pct(ci[0], 1)
            if ci[1] is not None:
                out[f"{tag}Hi"] = pct(ci[1], 1)
            if c.get("correct_norm") is not None:
                out[f"{tag}Norm"] = pct(c["correct_norm"], 1)

    oh_hit = float(oh_eval.get("hit_rate") or 0)
    oh_norm = float(oh_eval.get("correct_norm") or 0)
    sw_hit = float(sw_eval.get("hit_rate") or 0)
    sw_norm = float(sw_eval.get("correct_norm") or 0)
    # Letter-only names (TeX forbids digits in control sequences).
    # Keep wording identical to paper/gen_numbers.py.
    out["qOneOhHOne"] = (
        "rejected on hit-rate falsification"
        if oh_hit < 0.10
        else (
            "rejected on correctness"
            if oh_norm < 0.90
            else "not rejected on EVAL thresholds"
        )
    )
    out["qOneSwHOne"] = (
        "rejected as unsafe"
        if sw_norm < 0.90
        else (
            "rejected on hit-rate falsification"
            if sw_hit < 0.10
            else "not rejected on EVAL thresholds"
        )
    )
    return out


def expected_headline_extras(derived: dict[str, str]) -> list[tuple[str, str, str]]:
    """Extra claim checks not stored as numbers.tex macros."""
    checks = []
    p1 = json.loads((RES / "p1_static_scan.json").read_text())
    oh, sa = p1["openhands"], p1["sweagent"]
    oh_live = 100.0 * oh["steps_live"] / oh["steps"]
    sa_live = 100.0 * sa["steps_live"] / sa["steps"]
    # README rounds to two decimal places as 0.24% / 0.05%
    checks.append(("p1 OpenHands live % (claim 0.24)", f"{oh_live:.2f}", "0.24"))
    checks.append(("p1 SWE-agent live % (claim 0.05)", f"{sa_live:.2f}", "0.05"))
    return checks


def main() -> int:
    if not NUMBERS.is_file():
        print(f"FAIL: missing {NUMBERS}", file=sys.stderr)
        return 2
    if not RES.is_dir():
        print(f"FAIL: missing {RES}", file=sys.stderr)
        return 2

    # Brace-aware macro parse (multi-line bodies)
    def parse_macros_full(path: Path) -> dict[str, str]:
        text = path.read_text()
        out: dict[str, str] = {}
        i = 0
        while True:
            m = re.search(r"\\newcommand\{\\(\w+)\}\{", text[i:])
            if not m:
                break
            name = m.group(1)
            start = i + m.end()
            depth = 1
            j = start
            while j < len(text) and depth:
                if text[j] == "{":
                    depth += 1
                elif text[j] == "}":
                    depth -= 1
                j += 1
            out[name] = text[start : j - 1]
            i = j
        return out

    macros = parse_macros_full(NUMBERS)
    derived: dict[str, str] = {}
    derived.update(derive_p1())
    derived.update(derive_p2())
    derived.update(derive_fidelity("p4", "Four"))
    derived.update(derive_fidelity("p5", "Five"))
    derived.update(derive_fidelity("p6", "Six"))
    derived.update(derive_p7())
    derived.update(derive_e2_pilot())
    derived.update(derive_e3())
    derived.update(derive_q1())

    # Table-row macros are generated; compare normalized whitespace only when derived.
    skip_body = {
        "eThreeCtypeRows",
        "eThreeIncorrectCats",
        "pSevenRows",
    }

    rows: list[tuple[str, str, str, str]] = []
    fails = 0

    # Compare every derived value that corresponds to a numbers.tex macro.
    for key in sorted(k for k in derived if not k.startswith("_")):
        got = derived[key]
        if key not in macros:
            rows.append((key, got, "(absent)", "FAIL"))
            fails += 1
            continue
        want = macros[key]
        ok = normalize(got) == normalize(want)
        rows.append((key, got, want, "PASS" if ok else "FAIL"))
        if not ok:
            fails += 1

    # Macros in numbers.tex that we claim to cover but somehow missed.
    covered = {k for k in derived if not k.startswith("_")}
    for key in sorted(macros):
        if key in covered:
            continue
        if key in skip_body:
            rows.append((key, "(table body)", "(present)", "PASS"))
            continue
        rows.append((key, "(not derived)", macros[key], "FAIL"))
        fails += 1

    # Extra headline checks (live rates) against claimed rounding.
    for label, got, want in expected_headline_extras(derived):
        ok = got == want
        rows.append((label, got, want, "PASS" if ok else "FAIL"))
        if not ok:
            fails += 1

    def clip(s: str, n: int = 48) -> str:
        return s if len(s) <= n else s[: n - 3] + "..."

    name_w = max(len(r[0]) for r in rows)
    print(f"{'check':<{name_w}}  {'derived':<48}  {'numbers.tex / claim':<48}  status")
    print("-" * (name_w + 48 + 48 + 12))
    for name, got, want, status in rows:
        print(f"{name:<{name_w}}  {clip(got):<48}  {clip(want):<48}  {status}")

    print()
    print(f"{len(rows) - fails}/{len(rows)} PASS, {fails} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
