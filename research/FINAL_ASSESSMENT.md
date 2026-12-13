# Final assessment — agentvm-research

Date: 2026-12-13. Honesty standard: top-systems-venue (SOSP/OSDI/EuroSys).  
**Breakthrough found: no.**

This repository’s validated results are a **measurement + application** package:
large-scale confirmation of filesystem-first agent sandbox state, a same-host
Firecracker size/latency comparison, and an application of classical observational
memoization to agent tool calls with fair baselines and an important **negative
economic** finding on SWE-style workloads. Nothing here is a new systems
principle or a substantial scientific breakthrough.

---

## Classification of every finding

Legend: **C** Confirmed existing knowledge · **I** Incremental engineering improvement ·
**N** Novel empirical observation · **A** Novel algorithm or architecture ·
**B** Potentially substantial scientific breakthrough.

| ID | Finding | Class | Evidence (paths + numbers) | Closest prior art | Limitations | Why it may look novel / what is unverified |
|---|---|---|---|---|---|---|
| F1 | Live process state after tool steps is rare for SWE-style coding agents | **C** (scale is **N**) | `results/p1_static_scan.json`: OpenHands 0.24% / SWE-agent 0.05% of steps may leave a process; 147,110 runs / 6.4M calls. `results/p6_fidelity.jsonl`: 9 / 17,272 (0.05%) live in replay | Crab arXiv:2604.28138 (>75% turns stateless; SWE-bench “almost none” full); DeltaBox arXiv:2605.22781 (77% read-only ckpts) | Python OpenHands/SWE-agent only; Terminal-Bench / REPL / servers excluded | Novelty is **public scale + upper-bound method**, not the qualitative claim. Unverified on non-SWE agents |
| F2 | Base image + gzip file diff + cwd/env reproduces next command at high fidelity | **N** (metric) / **C** (design) | `p6_fidelity.jsonl`: 1,194 / 1,200 (99.5%); mismatch taxonomy in `p6_mismatch.json` | Crab recovery correctness; Modal/E2B/Cloudflare FS snapshots; TenonAgent rematerialization | Next-command only; container shared packages; not full-horizon single trial | Byte-identity + failure taxonomy not found published; design itself is known |
| F3 | Median checkpoint ~11 KB; 90% under 229 KB | **C** / mild **N** | p6 `delta_gz` percentiles via `paper/gen_numbers.py` | DeltaBox fs delta ≪ memory delta; Modal “diff from base image” | Tail = pip installs; prototype walks FS | Distribution on public replays is useful engineering data |
| F4 | File diff ≪ Firecracker dirty memory; warm restore ≈ resume at median | **N** (this baseline) | `results/p7_kvm.json`: 4.5–1,531× size; p50 warm restore 55 ms vs resume 65 ms | DeltaBox size ratios vs process delta; Crab ZFS vs CRIU latency | Synthetic workloads sized to p5 + one pip; not full trajectory VMs | New **same-host Firecracker Diff** comparison, not a new insight |
| F5 | Diff-first + memory fallback / resume on warm pool | **C** | Design § in paper; products: E2B FS mode, Modal FS snapshots, Cloudflare idle FS, Crab adaptive, TenonAgent teardown rule | Same list | Not implemented as production scheduler here | Must not be claimed as invention |
| F6 | Observational (read-set) keys beat history keys on same-task reuse | **N** (agent measurement) / **C** (mechanism) | `results/e3_summary.json`: task-scope 17.7% vs history_ro 5.8% ≈ **3.0×**; all-scope 24.9% vs history_all 4.0% = 6.2× (**secondary**, baseline-sensitive). Correctness: 99.1% norm / 98.8% exact / 99.8% writes; cross-task 93.1%. `research/reviews/E3_reproduction.md` PASS | Vesta PLDI’00; Rattle OOPSLA’20; Bazel remote cache; TVCache arXiv:2602.10986; BunshinRL arXiv:2611.10453 | Shadow replay; 6 repos; no mmap; `/proc` ignored; order-sensitive cmds; 9 wrong hits; 2 same-run strict-matched wrong | **Not** a new caching theory. Residual novelty = measured delta vs TVCache-style history on SWE agent traces |
| F7 | Trivial hits dominate counts; seconds mass is skewed | **N** | E3: editor_view = 50.5% of hits; trivial RO share 62.8%; sec-weighted 22.7%; adversarial review | Build-cache folklore (cheap deps) | Taxonomy heuristic | Important for interpreting 24.9% |
| F8 | Validation cost ≈ tool-time savings on this corpus | **N** (negative result) | From `e3.jsonl`: saved 104.5 s vs validation 104.3 s; ~1.45 s/run | TVCache assumes expensive tools / GPU idle | Workload-specific; full rehash every call | **Important negative:** SWE tool time is not the bottleneck |
| F9 | Tracer unsound for “guaranteed” correctness | **C** (expected) / documented **N** empirically | 9 incorrect hits; categories in `e3_summary.json`; 2 same-run strict=true wrong | Classical: incomplete dependency tracking | — | Shows observational ≠ sound without complete tracing |
| F10 | History-keyed memoization anticipated; H1 abandoned | **C** | `research/negative/N1_history_memoization_anticipated.md`; TVCache; BunshinRL | Same | q1 full 147k measurement may still be pending | Mechanism not ours |
| F11 | E2 history pilot ~1% hit rate | **N** (small pilot) | `results/pilots/e2_pilot_K3.jsonl`: 3 / 255 = 1.2% | TVCache reports higher on other benches | Tiny N; different workload | Consistent with divergent trajectories; not a venue result alone |
| F12 | Capture bugs (empty dirs, git index, dir mtimes) matter for fidelity | **I** | p4→p5→p6: 98.9% → 99.4% → 99.5% | Engineering | Prototype-specific | Incremental |
| F13 | Q1 workload characterization / history hit rates at 147k | **C** / pending **N** if file appears | Conditional: `results/q1_summary.json` (absent at assessment time); harness `q1/`, `analysis/q1_report.py` | TVCache / H1 measurement | Not yet in `results/` | Paper/site omit cleanly until present |

**No row is classified B.** Closest to “surprising” is F8 (negative economics) and F6’s fair 3× (useful, not foundational).

---

## Strongest validated results

1. **Public live-state bound + replay rate** (F1): 0.24% / 0.05% static; 0.05% replay live — confirms Crab/DeltaBox at unprecedented public scale.
2. **Next-command fidelity 1,194/1,200** (F2) with explicit mismatch taxonomy.
3. **Firecracker same-host size win** (F4): up to ~1,500× smaller than dirty memory; median restore parity on warm pool.
4. **Fair E3 comparison** (F6): task-scope observational 17.7% vs history_ro 5.8% (3.0×), independently reproduced (`E3_reproduction.md`).
5. **Negative economic result** (F8): validation ≈ savings; ~1.45 s/run — tool memoization is not a win on this SWE corpus.

---

## Most promising next research directions

| Direction | Why | Concrete experiment |
|---|---|---|
| Online serving on expensive-tool / GPU-blocked workloads | F8 says SWE shell time is noise; TVCache’s regime may still win | Terminal-Bench or RL rollouts; return cached outputs to live policy; measure wall time + reward/KL |
| Sound, cheap dependency tracking | F9 blocks correctness claims; rehash kills net savings | mmap/eBPF; forbid or sort order-sensitive cmds; overlay gen counters / Merkle; pin PYTHONHASHSEED |
| VM-less read path | High editor_view share; least covered in lit survey | Allowlisted cat/grep/view from CAS snapshot; fidelity vs warm VM; eligible fraction on 147k logs |
| Fair TVCache full suite | 6.2× headline was baseline-sensitive | history_all, history_ro, LPM+fork; always report task-scope primary |
| Cross-task keyed by base_commit | Repo-scope only 93.1% correct | Disable or key by commit+image; target ≥99.9% under strengthened tracing |

---

## Unverified / still open

- Full-horizon (multi-step) fidelity after a single restore.
- Live-state rates outside Python SWE agents.
- End-to-end density/cost of diff-rebind session pools vs TideSand/TenonAgent.
- Q1 147k history-memo characterization (`q1_summary.json` not present at write time).
- Whether observational reuse helps when fingerprinting is incremental and tools are multi-second.

---

## Bottom line

**No breakthrough.** Ship as an honest measurement paper: confirm filesystem-first state at scale, quantify Firecracker tradeoffs, show observational keys beat fair history baselines on same-task reuse, and report that on SWE-style agents the memoization win is economically null after validation. That package is workshop-credible and, with fair framing, potentially a short systems/measurement contribution—not a new architecture.
