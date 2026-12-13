# Reproduce

Exact steps to regenerate every committed result, the paper macros, and the site.
Committed `kernel-metadata.json` files use the placeholder id `KAGGLE_USER/...`;
replace that with your own Kaggle username before pushing kernels. Do not commit
your username back into the tree.

## Prerequisites

| Tool | Role |
|---|---|
| [Kaggle CLI](https://github.com/Kaggle/kaggle-cli) + API token | p1–p6, q1, e3 |
| Hugging Face Hub access | Nebius trajectory datasets downloaded inside kernels |
| GitHub Actions (workflow_dispatch) | p7 KVM / Firecracker |
| Python 3.11+ | `paper/gen_numbers.py`, `site/build.py`, `analysis/verify_numbers.py` |
| [Tectonic](https://tectonic-typesetting.github.io/) | paper PDF |

### Hardware used for the committed results

| Phase | Host | Notes / wall time (from kernel logs) |
|---|---|---|
| p1–p6, q1, e3 | Kaggle CPU script kernels (no `/dev/kvm`) | p1 ~17 min; p2 ~15 min; p3 ~22 min; p4 ~1.5 h; p5 ~1.6 h; p6 ~1.4 h |
| p7 | GitHub Actions `ubuntu-24.04` (AMD EPYC 9V74, 4 vCPU, 16 GB, `/dev/kvm`) | Actions run [49134687277](https://github.com/arjunkshah12345-hash/agent-sandbox-memory/actions/runs/49134687277); Jasmine at commit `6dcc60d` (`6dcc60de9ebb77b42b2e52ad3fa9eac04e0ba499`) |

### Data licenses

Upstream trajectories are Nebius datasets under **CC BY 4.0**:

- [`nebius/SWE-rebench-openhands-trajectories`](https://huggingface.co/datasets/nebius/SWE-rebench-openhands-trajectories)
- [`nebius/SWE-agent-trajectories`](https://huggingface.co/datasets/nebius/SWE-agent-trajectories)

Derived files in `results/` are also **CC BY 4.0** (see `LICENSE`). Code is **MIT**.

---

## 1. Kaggle kernels (p1–p6, q1, e3)

For each directory `p1` … `p6`, `q1`, `e3`:

```bash
# once
export KAGGLE_USERNAME=YOUR_KAGGLE_USER   # not committed
# edit kernel-metadata.json: set "id" to "$KAGGLE_USERNAME/agentvm-<name>"
# (committed files say KAGGLE_USER/agentvm-<name>)

kaggle kernels push -p p1
kaggle kernels push -p p2
kaggle kernels push -p p3
kaggle kernels push -p p4
kaggle kernels push -p p5
kaggle kernels push -p p6
kaggle kernels push -p q1   # H1 history-keyed hit-rate characterisation
kaggle kernels push -p e3   # H2 observational memoization (in progress)
```

After each kernel finishes, download outputs and place them under `results/` with the
names below (or copy from the kernel’s working directory artifact).

| Kernel | Script | Output → committed path | Provenance of committed file |
|---|---|---|---|
| `agentvm-p1` | `p1/p1.py` | `results/p1_static_scan.json` | Static scan of 147,110 trajectories / 6.4M tool calls |
| `agentvm-p2` | `p2/p2.py` | `results/p2_replay_deltas.jsonl` | 10 runs, 483 steps; per-step write deltas |
| `agentvm-p3` | `p3/p3.py` | `results/p3_fidelity.jsonl` | 60 runs, 240 checkpoints (pilot fidelity) |
| `agentvm-p4` | `p4/p4.py` | `results/p4_fidelity.jsonl` | 300 runs, 1,200 checkpoints |
| `agentvm-p5` | `p5/p5.py` | `results/p5_fidelity.jsonl` | Same 300 runs; empty-dir + git index fixes |
| `agentvm-p6` | `p6/p6.py` | `results/p6_fidelity.jsonl`, `results/p6_mismatch.json` | Same 300 runs; directory mtime fix; mismatch taxonomy |
| `agentvm-q1` | `q1/q1.py` | (measurement only; see `research/negative/`) | History-keyed memoization rates on the public corpus |
| `agentvm-e3` | `e3/e3.py` | (work in progress) | Observational memoization; see `research/registry/H2_observational_memo.md` |

p4–p6 sample the same 300 SWE-rebench OpenHands runs (4 random checkpoints each).
The base “image” in each container is the repo at its SWE-rebench base commit plus
its installed virtualenv.

---

## 2. GitHub Actions (p7)

Workflow: [`.github/workflows/kvm.yml`](.github/workflows/kvm.yml).

1. Open **Actions → kvm (p7, …) → Run workflow**.
2. Optional input: `trials` (default `20`).
3. The job checks out Jasmine at pinned commit `6dcc60de9ebb77b42b2e52ad3fa9eac04e0ba499`,
   builds `jasmined` / `jasmine-agent`, sets up Firecracker + XFS reflink, runs
   `kvm/kvm_bench.py`, and uploads artifact `p7` (`p7_kvm.json`).
4. Copy the artifact to `results/p7_kvm.json`.

Committed `results/p7_kvm.json` was produced by Actions run **49134687277** on
`ubuntu-24.04` (AMD EPYC 9V74, 4 vCPU, 16 GB) with template `python:3.12-slim`,
4 workloads × 20 trials.

---

## 3. Paper numbers and PDF

```bash
python3 paper/gen_numbers.py          # writes paper/numbers.tex (+ paper/data/*)
python3 analysis/verify_numbers.py    # independent check; exit 0 iff macros match results/
tectonic -X compile paper/paper.tex   # writes paper/paper.pdf
```

`analysis/verify_numbers.py` re-derives every headline macro from `results/` with
stdlib only (does not import `paper/gen_numbers.py`) and prints a PASS/FAIL table.

---

## 4. Site

```bash
python3 site/build.py                 # writes docs/ (GitHub Pages)
```

---

## 5. Quick verification without re-running kernels

If you only want to confirm that the committed `results/` match `paper/numbers.tex`:

```bash
python3 analysis/verify_numbers.py
```

Expected: all checks `PASS`, exit code `0`.
