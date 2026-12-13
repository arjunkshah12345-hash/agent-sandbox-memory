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


def derive_p1() -> dict[str, str]:
    p1 = json.loads((RES / "p1_static_scan.json").read_text())
    oh, sa = p1["openhands"], p1["sweagent"]
    runs = oh["traj"] + sa["traj"]
    calls = oh["steps"] + sa["steps"]
    return {
        "pOneRuns": f"{runs:,}",
        "pOneCalls": f"{calls / 1e6:.1f}M",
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
    for name, block in data.items():
        rows = block["rows"]
        trials = len(rows)
        creates.extend(float(r["create_ms"]) for r in rows)

        def med(key: str) -> float:
            vals = [float(r[key]) for r in rows if r.get(key) is not None]
            return float(statistics.median(vals))

        dirty_vals = [float(r["mem_dirty_bytes"]) for r in rows if r.get("mem_dirty_bytes")]
        dirty = fmt_bytes(med("mem_dirty_bytes")) if dirty_vals else "n/a"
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
    return {
        "pSevenTrials": str(trials),
        "pSevenCreate": f"{statistics.median(creates):.0f}",
        "pSevenRows": " ".join(row_parts),
    }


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

    macros = parse_macros(NUMBERS)
    derived: dict[str, str] = {}
    derived.update(derive_p1())
    derived.update(derive_fidelity("p4", "Four"))
    derived.update(derive_fidelity("p5", "Five"))
    derived.update(derive_fidelity("p6", "Six"))
    derived.update(derive_p7())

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
        if key not in covered:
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
