# What Does an AI Agent's Sandbox Need?

**Live State, File Diffs, and Observational Memoization in 147k Runs**

**Claim.** Between tool calls, an AI coding agent's sandbox almost never holds state that lives only in memory. In **147,110** public agent runs (**6.4M** tool calls), at most **0.24%** of steps could leave a process running (`results/p1_static_scan.json`). When **300** runs (**17,272** steps) were replayed, **9** steps (**0.05%**) actually did (`results/p6_fidelity.jsonl`). At **1,200** random checkpoints, a sandbox rebuilt from *base image + gzipped file diff (median 11 KB) + shell cwd/env* gave the agent's next command byte-identical normalized output **1,194** times (**99.5%**). None of the 6 mismatches is a failure of the method: 4 come from the test environment, 1 was a checkpoint the detector correctly flagged as live, and 1 is inconclusive. On a KVM host running Firecracker microVMs ([Jasmine](https://tryjasmine.dev)), the file diff is 4.5–1,500× smaller than the dirty memory a diff snapshot stores, and restores a typical checkpoint about as fast as a snapshot resume (55 vs 65 ms median) (`results/p7_kvm.json`). Observational memoization (E3) beats fair history baselines on same-task reuse (17.7% vs 5.8%) with 99.1% normalized-correct hits, but validation ≈ savings (~104 s); Q1 falsifies pre-registered H1 on the full corpus.

📄 **Paper:** [PDF](docs/agent-sandboxes-rarely-need-their-memory.pdf) · 🌐 **Site:** https://arjunkshah12345-hash.github.io/agent-sandbox-memory/

**Why it matters.** An agent sandbox can be checkpointed as a file diff plus shell state and resumed on *any* warm sandbox from a pool. Memory snapshots become a rare fallback for the small share of steps that leave a process running. That changes the economics of idle residency, cross-host migration, and forking for tree search / RL.

## Key results

| Result | Value | Source |
|---|---|---|
| Public runs / tool calls scanned | 147,110 / 6.4M | `results/p1_static_scan.json` |
| Steps that *may* leave a live process (OpenHands / SWE-agent) | 0.24% / 0.05% | p1 `steps_live` / `steps` |
| Replay live steps (p6) | 9 / 17,272 (0.05%) | `results/p6_fidelity.jsonl` |
| Next-command fidelity (p4 → p5 → p6) | 1,187 → 1,193 → **1,194** / 1,200 | `results/p{4,5,6}_fidelity.jsonl` |
| Checkpoint size (p6, gzip) | p50 11 KB · p90 229 KB · p99 12.4 MB | p6 `delta_gz` |
| Checkpoint save / apply (p6) | med 78 ms / 2 ms | p6 `t_ckpt` / `t_apply` |
| Dirty memory vs file diff (p7, p50 workload) | 17.3 MB vs 11 KB | `results/p7_kvm.json` |
| Resume vs warm-pool restore (p7, p50) | 65 ms vs 55 ms median | p7 |

Independent check: `python3 analysis/verify_numbers.py` re-derives every `paper/numbers.tex` macro from `results/` and prints a PASS/FAIL table.

## Method (p1–p7)

| Phase | What | Data |
|---|---|---|
| p1 | Static scan for state that outlives the step (`&`, daemons, still-running, input into a live process, …) | Nebius OpenHands (67,074 runs, 4.32M calls) + SWE-agent (80,036 runs, 2.11M calls) |
| p2 | Replay in a persistent shell; record file deltas and surviving processes | 10 runs, 483 steps |
| p3 | Fidelity pilot: gzip file diff + cwd/env → restore → compare next command | 60 runs, 240 checkpoints |
| p4 | Same test at scale, full output, stricter normalization | 300 runs, 1,200 checkpoints |
| p5 | p4 after fixing empty-directory + stale git index capture bugs | 300 runs, 1,200 checkpoints |
| p6 | p5 after restoring directory mtimes | 300 runs, 1,200 checkpoints |
| p7 | Same-host Firecracker diff-snapshot vs file diff (Jasmine) | 4 workloads × 20 trials |

p1–p6 ran on Kaggle CPU containers (no `/dev/kvm`). The base image is the repo at its SWE-rebench base commit plus its installed virtualenv. Diagrams: [`research/diagrams/measurement_pipeline.svg`](research/diagrams/measurement_pipeline.svg), [`research/diagrams/diff_first_checkpoint.svg`](research/diagrams/diff_first_checkpoint.svg).

## Repository map

| Path | Role |
|---|---|
| `p1/` … `p6/`, `q1/`, `e3/` | Kaggle script kernels (`kernel-metadata.json` uses placeholder `KAGGLE_USER`) |
| `kvm/` | p7 bench against Jasmine / Firecracker |
| `.github/workflows/kvm.yml` | KVM runner workflow (Jasmine pin `6dcc60d`) |
| `results/` | Committed raw outputs (CC BY 4.0) |
| `paper/` | LaTeX + `gen_numbers.py` → `numbers.tex` |
| `site/`, `docs/` | GitHub Pages source / published site |
| `analysis/verify_numbers.py` | Independent number verification |
| `research/` | Lit survey, pre-registration, negative results, diagrams |
| `REPRODUCE.md` | Exact regeneration steps, hardware, provenance |

## Reproduce

See **[REPRODUCE.md](REPRODUCE.md)** for kernel push commands, the p7 Actions workflow, paper/site builds, hardware, runtimes, and per-file provenance.

```bash
python3 analysis/verify_numbers.py   # confirm results/ ↔ paper/numbers.tex
python3 paper/gen_numbers.py && tectonic -X compile paper/paper.tex
python3 site/build.py
```

## Research process

This repo keeps an explicit research trail under [`research/`](research/):

- **Pre-registration:** [`research/registry/`](research/registry/) (`H1`, `H2`)
- **Negative / abandoned claims:** [`research/negative/`](research/negative/) (H1 anticipated by TVCache / BunshinRL)
- **Literature:** [`research/lit/`](research/lit/) (especially [`agent_infra.md`](research/lit/agent_infra.md))
- **Hypotheses:** [`research/hypotheses/`](research/hypotheses/)
- **Diagrams:** [`research/diagrams/`](research/diagrams/)

New work in progress is **H2 — observational (read-set-validated) memoization**:
[`research/registry/H2_observational_memo.md`](research/registry/H2_observational_memo.md),
diagram [`research/diagrams/observational_memoization.svg`](research/diagrams/observational_memoization.svg),
harness `e3/`.

## Relation to prior work

Our earlier findings **overlap** substantial prior work; we do not claim the diff-first idea or the rarity of live memory-only state as discoveries.

- **Crab** (arXiv [2604.28138](https://arxiv.org/abs/2604.28138)): adaptive fs (ZFS) vs process (CRIU) checkpoints; reports >75% of turns stateless and that SWE-bench trajectories rarely need full process checkpoints.
- **DeltaBox** (arXiv [2605.22781](https://arxiv.org/abs/2605.22781)): filesystem + process deltas; large share of checkpoints classified read-only; fs delta ≪ memory delta per step.
- **Shipped filesystem snapshots:** E2B (`mode: filesystem`), Modal filesystem snapshots (diff from base image), Cloudflare Sandbox idle fs snapshots — see [`research/lit/agent_infra.md`](research/lit/agent_infra.md).
- **History-keyed tool-call memoization** is published as **TVCache** (arXiv [2602.10986](https://arxiv.org/abs/2602.10986)) and related systems; that is why H1 was abandoned ([`research/negative/N1_history_memoization_anticipated.md`](research/negative/N1_history_memoization_anticipated.md)).

What this repository still contributes as measurement: a **public, large-scale** live-state upper bound (147k trajectories), a **next-command byte-identity** fidelity test at 1,200 checkpoints with a failure taxonomy, and a **same-host** size/latency comparison against Firecracker dirty-memory snapshots. The open research direction here is **H2** (observational keys), not another history-prefix cache.

## Citation

```bibtex
@misc{shah2026agentsandboxneed,
  title        = {What Does an AI Agent's Sandbox Need?
                  Live State, File Diffs, and Observational Memoization in 147k Runs},
  author       = {Shah, Arjun},
  year         = {2026},
  howpublished = {\url{https://github.com/arjunkshah12345-hash/agent-sandbox-memory}},
  note         = {See also CITATION.cff}
}
```

Or cite via [`CITATION.cff`](CITATION.cff).

## License

- **Code** (kernels, analysis, site/paper build scripts): [MIT](LICENSE)
- **Results data** (`results/`): [CC BY 4.0](LICENSE), derived from Nebius trajectory datasets (also CC BY 4.0)

## Limitations (honest)

- Agents studied: OpenHands and SWE-agent on Python repos (SWE-rebench / SWE-bench style). REPL/Jupyter, browser agents, and long-running servers are the fallback case; their rate elsewhere is unmeasured.
- Fidelity checks cover the *next* command only; longer-horizon divergence is not tested (the diff is cumulative and re-checked at later checkpoints).
- p1–p6 ran in containers, not VMs. p7 measures VMs with synthetic writes sized to the p5 distribution plus one real `pip install`, not full replayed runs.
- “Live state” detection lists descendant processes of the agent shell; daemons that detach to init would be missed by that method (p1’s static scan covers many of them in text).
