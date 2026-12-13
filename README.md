# Agent sandboxes rarely need their memory

**Claim.** Between tool calls, an AI coding agent's sandbox almost never holds state that lives only in memory. In 147,110 public agent runs (6.4M tool calls), at most 0.24% of steps could leave a process running. When 300 runs (17,272 steps) were replayed, 9 steps (0.05%) actually did. At 1,200 random checkpoints, a sandbox rebuilt from *base image + gzipped file diff (median 11 KB) + shell cwd/env* gave the agent's next command byte-identical normalized output **1,194 times (99.5%)**. None of the 6 mismatches is a failure of the method: 4 come from the test environment, 1 was a checkpoint the detector correctly flagged as live, and 1 is inconclusive. On a KVM host running Firecracker microVMs ([Jasmine](https://tryjasmine.dev)), the file diff is 4.5–1,500× smaller than the dirty memory a diff snapshot stores, and restores a typical checkpoint about as fast as a snapshot resume (55 vs 65 ms median).

📄 **Paper:** [PDF](docs/agent-sandboxes-rarely-need-their-memory.pdf) · 🌐 **Site:** https://arjunkshah12345-hash.github.io/agent-sandbox-memory/

**Why it matters.** Recent agent-sandbox systems such as DeltaBox, Crab, AgentZip and TideSand work to make **memory** checkpoints, compression and sharing cheaper. The data says the common case doesn't need a memory snapshot at all. An agent sandbox can be checkpointed as a file diff plus shell state and resumed on *any* warm sandbox from a pool. Memory snapshots then become a rare fallback for the small share of steps that leave a process running. That changes the economics:

- An idle sandbox costs only its diff in storage, not RAM held while the model thinks.
- Moving a sandbox to another host means copying a ~11 KB diff, not GBs of guest memory.
- Forking for tree search or RL rollouts means copying a diff.
- Pool density is limited by *active* tool calls, not open sessions.

## Method

| Phase | What | Data |
|---|---|---|
| p1 | Static scan of every tool call for state that outlives the step: background `&`, daemons/servers, commands still running at timeout, input typed into a running process, interpreter cells | `nebius/SWE-rebench-openhands-trajectories` (67,074 runs, 4.32M calls); `nebius/SWE-agent-trajectories` (80,036 runs, 2.11M calls) |
| p2 | Replay real runs at their SWE-rebench base commit in a persistent shell. After every step, record files changed (count/bytes) and surviving descendant processes | 10 runs, 483 steps |
| p3 | Fidelity test: at 4 random steps per run, checkpoint as (gzip tar of files differing from the base image) + shell cwd/env. Restore into a fresh copy of the base image. Run the agent's *next real command* in both sandboxes and compare normalized output | 60 runs, 3,617 steps, 240 checkpoints |
| p4 | Same as p3, scaled up, with full output capture and stricter normalization | 300 runs, 17,272 steps, 1,200 checkpoints |
| p5 | p4 rerun on the same 300 runs after fixing two capture bugs found by p4 (empty directories, stale git index stat cache) | 300 runs, 1,200 checkpoints |
| p6 | p5 rerun after fixing the last capture bug (directory mtimes) | 300 runs, 1,200 checkpoints |
| p7 | Same-host comparison against Firecracker diff snapshots (Jasmine pause/resume) on a KVM GitHub Actions runner | 4 workloads × 20 trials |

The runs are executed on Kaggle CPU containers (no `/dev/kvm`). The base image is the repo at its base commit plus its installed virtualenv, which stands in for the pooled VM image.

## Results

### p1: how often does a step leave a process running? (upper bound)

| | OpenHands | SWE-agent |
|---|---|---|
| Steps that may leave a process running | 0.24% (10,565 / 4.32M) | 0.05% (1,075 / 2.11M) |
| Runs that never do | 91.8% | 99.8% |
| Steps that change shell state (`cd`, `export`, `source`, …) | 49% | 1% |

Most of the remaining "live" steps are a test still running when the step timed out, and the agent usually interrupts it on the next step. The rest are short `curl … &` or `timeout 10 python repro.py &` calls and the occasional `service postgresql start`. Shell state is common but tiny, and it's captured directly.

### p2: how much does a step write?

- 79.7% of steps change no files.
- Bytes written per step: p90 5.7 KB, p95 14 KB, p99 342 KB. The largest are mostly regenerable `__pycache__` files.
- A whole run writes 0.14–1.8 MB in total.
- Processes left running after a step: 0 of 483.

### p3: does restoring from the diff reproduce the sandbox?

| | p50 | p90 | p99 | max |
|---|---|---|---|---|
| Checkpoint (gzip) | 17 KB | 1.4 MB | 95 MB | 95 MB |
| Files in checkpoint | 7 | 64 | 248 | 248 |
| Save time | 13 ms | 94 ms | 3.8 s | 3.9 s |
| Restore (apply) time | 4 ms | 29 ms | 0.52 s | 0.54 s |
| Shell env | 2.6 KB | 2.6 KB | 2.6 KB | 2.6 KB |

- 231/240 next-command outputs matched exactly after normalizing timings, addresses, temp paths and dates.
- 5 of the 9 mismatches are measurement noise:
  - 2 millisecond timestamps the normalizer missed.
  - 1 bash `line N` counter that differs because the restored shell is fresh.
  - 2 harness artifacts: stale output after a stray `C-c`.
- The other 4 (3 `pip install -e .`, 1 pytest) differ after the 400 characters we kept, so they're inconclusive. p4 keeps full output to settle them (it did; see below).
- None of the 240 checkpoints had a process still running.
- The 95 MB tail is one run where the agent `pip install`ed large packages. Package-cache dedup across sandboxes would cut it sharply.

### p4 → p5: the same test at 5× scale

| p5 (300 runs) | p50 | p90 | p99 | max |
|---|---|---|---|---|
| Checkpoint (gzip) | 11 KB | 229 KB | 12.4 MB | 54 MB |
| Files in checkpoint | 6 | 31 | 135 | 1,227 |
| Save time | 25 ms | 67 ms | 0.84 s | 13.8 s |
| Restore (apply) time | 3 ms | 15 ms | 0.15 s | 1.34 s |

- p4 matched 1,187/1,200. Its 13 mismatches included 4 real capture bugs: empty directories weren't saved, and git's cached file timestamps (the index stat cache) went stale after restore, so `git status` reported phantom changes. p5 fixes both (record directories; run `git update-index --refresh` after applying) and matches **1,193/1,200 (99.42%)**.
- The 7 p5 mismatches:
  - **2 shared system packages:** `pip install X` where both copies share the container's system `dist-packages`, so the first copy's install changes what the second sees. That's an artifact of running both copies in one container. In VMs each copy has its own disk.
  - **2 bytecode-cache warnings:** a `SyntaxWarning` printed when Python first compiles a system library. Whichever copy runs second finds the shared `.pyc` cache. It's on stderr only; the rest of the output is identical.
  - **1 live process, correctly flagged:** an `apt-get install` the agent backgrounded was still writing to the terminal at the checkpoint. The detector marked it live, so the design takes the memory-snapshot fallback here. This is the only flagged checkpoint of the 1,200.
  - **1 fixable restore bug:** directory mtimes aren't preserved, so `ls -la` shows times one minute later. The fix is to restore directory mtimes after extracting, deepest first.
  - **1 inconclusive:** the reference copy's captured output was stale (it printed the previous command's error), so there's nothing valid to compare against.
- Live steps over the 17,272 replayed steps: 12 (0.07%), consistent with p1's static upper bound of 0.24%.

### p6: final fidelity run

p6 records and restores directory mtimes (the one fixable bug left in p5) and matches **1,194/1,200 (99.5%)**. The 6 left:
- 2 × shared system `dist-packages` between the two copies (`pip install` in one changes what the other sees).
- 2 × one-time `SyntaxWarning` from compiling a shared system library (stderr only).
- 1 × backgrounded `apt-get install` still running, correctly flagged live, so it takes the memory fallback.
- 1 × inconclusive: the reference copy's captured output was stale.

Tracking directory mtimes raises the median save from 25 ms to 78 ms, because the prototype now stats every directory. Filesystem-level change tracking would remove the walk.

### p7: memory snapshots vs file diffs on the same KVM host

Medians of 20 trials; GitHub Actions ubuntu-24.04 (AMD EPYC 9V74, 4 vCPU, 16 GB); Jasmine at commit `6dcc60d`; `python:3.12-slim` template.

| Workload | Dirty memory | File diff | Pause | Diff save | Resume + exec | Diff → fresh VM | Diff → warm VM | Files identical |
|---|---|---|---|---|---|---|---|---|
| p50 (6 files, 11 KB) | 17.3 MB | 11 KB | 245 ms | 301 ms | 65 ms | 107 ms | 55 ms | 20/20 |
| p90 (31 files, 229 KB) | 17.9 MB | 230 KB | 234 ms | 314 ms | 66 ms | 131 ms | 76 ms | 20/20 |
| p99 (135 files, 12 MB) | 55.3 MB | 12.4 MB | 532 ms | 698 ms | 114 ms | 374 ms | 314 ms | 20/20 |
| pip install requests | 103.0 MB | 3.7 MB | 688 ms | 486 ms | 108 ms | 438 ms | 342 ms | 20/20 |

- **State size:** the diff is 4.5–1,500× smaller than the dirty memory a Firecracker diff snapshot stores.
- **Restore:** parity for typical checkpoints (55–76 ms into a warm VM vs 65–66 ms resume). The 12 MB and `pip install` workloads are 200–230 ms slower.
- **Save:** the prototype's diff save is slower than pause, because of a full-filesystem `find` walk (about 290 ms). This walk is an artifact of the prototype, not of the method.

## Design implied: diff-first checkpoints with a memory fallback

1. **Pool:** warm sandboxes booted from a small set of base images (repo + deps).
2. **After each tool call:**
   - If the sandbox has no live descendants of the agent shell (true in ≥99.76% of steps in p1 and 1,199 of 1,200 replayed checkpoints), checkpoint = changed-file diff vs the base image + cwd + env. Release the sandbox back to the pool.
   - Otherwise, keep it resident, or take a memory snapshot as today (Firecracker/CRIU).
3. **On the next tool call:** take any warm sandbox with the right base image, apply the diff (ms), restore cwd/env, run.

How this differs from prior work:

- **Crab, DeltaBox:** make memory and FS checkpoints cheaper, or overlap them with model inference.
- **AgentZip:** compresses idle sandbox memory.
- **TideSand:** multiplexes agent sandboxes.
- **Crab** also reports that up to 87% of turns need no checkpoint; we go further and show the state that does change is portable file state.
- **SpecBox:** pre-warms sandboxes during decoding.
- **DSec:** a production sandbox platform for agentic training that reclaims idle resources.

All of these keep the memory image as the unit of state. This study measures how rarely it's needed and shows a file diff alone reproduces the sandbox.

## Limitations (honest)

- **Agents studied:** OpenHands and SWE-agent on Python repos (SWE-rebench / SWE-bench style). Agents that keep a REPL or Jupyter kernel alive, browser agents and long-running dev servers are the fallback case. Their rate in other workloads is unmeasured.
- **Fidelity test scope:** each check covers only the *next* command. Longer-horizon divergence isn't tested, though the diff is cumulative from the base image, so it's re-checked at every later checkpoint.
- **Replay in containers:** p1–p6 ran in Kaggle containers, not VMs. p7 measures VMs, but with synthetic writes sized to the p5 distribution plus one real `pip install`, not replayed runs.
- **Detection:** "Live state" is found by listing descendant processes of the agent's shell. Daemons that detach and re-parent to init would be missed by this method (p1's static scan covers them).

## Reproduce

Each `pN/` folder is a Kaggle script kernel: set `id` in its `kernel-metadata.json` to your Kaggle username, then run `kaggle kernels push -p pN`. `kvm/` runs on GitHub Actions (`.github/workflows/kvm.yml`). Raw outputs are in `results/`.
