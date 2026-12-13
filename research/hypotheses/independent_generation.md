# Independent hypothesis generation: execution infrastructure for AI coding agents

Author role: independent architect / mathematical researcher. Generated without a literature survey; "likely known" flags are from background knowledge and should be checked by the survey track.
Date: 2026-12-13. Inputs read: `README.md`, `paper/paper.tex`, `results/*` (schemas below), `p1/p1.py`, `p6/p6.py`, `schema/schema.py`.

---

## 0. What the existing data already tells us (anchors for priors)

Computed locally from `results/` (no downloads):

| Anchor | Value | Source |
|---|---|---|
| Sandbox exec seconds per run (replay, bash only) | 0.2–21.9 s, median ~1 s for 10 runs of 33–63 steps | `p2_replay_deltas.jsonl` `steps[].secs` |
| Bash step latency p50 / p90 / p99 / max | 16 ms / 43 ms / 1.6 s / 21.7 s | p2 |
| Share of bash exec time in the slowest 5% of steps | **89%** (n=266, small) | p2 |
| Environment setup per run (pip install of repo) | p50 5 s, p90 22.7 s, max 155 s; 0.81 h total over 300 runs | `p6_fidelity.jsonl` `setup_secs` |
| Setup vs exec | setup is ~2–20x the whole run's exec time | p2 |
| Distinct repos in 300 sampled runs | 239 (Zipf-ish: top repo 8 runs) | p6 `repo` |
| Checkpoints with zero changed files | 252/1200 (21%) | p6 `fidelity[].delta_files` |
| Command class at the 1,200 checkpoints | python 519, pytest 282, grep/find 279, other 50, git 38, cat/ls 17, pip 15 | p6 `fidelity[].cmd` |
| Dominant written paths | `__pycache__/*.pyc` (repo and interpreter), `*.egg-info`, `.git/index`, agent repro scripts | p2 `changed_sample` |
| OpenHands tool mix | 2.20M bash, 1.82M editor, 180k think, 61k finish, 57k task_tracker | `p1_static_scan.json` |
| Timeouts ("still running") | 9,361 OH steps; interrupts 7,882; `is_input` 8,711 | p1 |

Two implications that shape everything below:
1. **Sandbox duty cycle is tiny.** If an LLM turn takes ~3–10 s, a 50-step run spends ~150–500 s in the model and ~1 s executing (plus ~5 s of setup). Duty cycle on the order of 0.2–1%. The cost of agent sandboxes is residency and setup, not exec CPU. Hypotheses that speed up exec (e.g., zygotes) matter for latency tails and RL throughput only.
2. **The trajectory logs do not contain wall-clock timestamps** (as far as the p1/p6 code reveals; columns used are `instance_id, repo, trajectory, resolved`, messages with `role, content, tool_calls, tool_call_id`). Any "think time" claim must use proxies (output token counts x decode rate) or new runs. Verify on Kaggle by printing the full arrow schema (`schema/schema.py` already does this) before committing to time-based hypotheses.

Data inventory used in experiment specs:
- **OH** = `nebius/SWE-rebench-openhands-trajectories` `trajectories.parquet`: `instance_id`, `repo`, `resolved`, `trajectory` (OpenAI-style messages; assistant `tool_calls[].function.{name,arguments}`; tool messages with `tool_call_id`, `content`). Tools: `execute_bash{command,is_input,timeout?}`, `str_replace_editor{command∈view|create|str_replace|insert|undo_edit, path, file_text, old_str, new_str, view_range}`, `think`, `task_tracker`, `finish`.
- **SWEA** = `nebius/SWE-agent-trajectories`: `trajectory` with `role∈{system,user,ai}`, `text`; actions parsed by regex (`ACT` in p1.py).
- **SWE-rebench meta**: `instance_id, repo, base_commit, install_config` (used by p6 to rebuild the base image).
- **Replay harness**: `p6/p6.py` (persistent bash, editor emulation, diff checkpoint, restore, compare). Reusable for every replay experiment below.
- **KVM**: GitHub Actions `ubuntu-24.04` with `/dev/kvm`, Jasmine (`kvm/kvm_bench.py`): create ~34 ms, pause, diff snapshot, resume ~42 ms.

---

## 1. Formal section: minimum sufficient resume state (MSRS)

### 1.1 Model

- A **base image** `B` is a finite map `path -> inode record`, where an inode record is `(type, content, mode, uid, gid, size, mtime, xattrs, link target)`. Attributes not in this tuple (inode number, atime, ctime, device id, block layout) are called *incidental*.
- The **sandbox state** after step `t` is `S_t = (F_t, Σ_t, Π_t, X_t)`:
  - `F_t`: the filesystem map, same shape as `B`;
  - `Σ_t`: shell state: cwd, exported and unexported variables, functions, aliases, shell options, umask, `$?`, history counter / `LINENO`, ulimits;
  - `Π_t`: the set of live processes (descendants of the agent shell plus re-parented daemons) with their memory, fds, and pending I/O;
  - `X_t`: external and kernel state: clock, entropy, network peers, page cache, PID counter, kernel caches.
- A **tool call** `a` is executed as `(o, S') = Exec(a, S; ξ)`, with `ξ` the nondeterminism (scheduling, time, randomness, network).
- An **output normalizer** `ν` maps outputs to equivalence classes (timings, addresses, temp paths, PIDs, hashes, dates removed, as in p4–p6).
- A trajectory is `τ = (a_1, o_1, ..., a_T, o_T)`. The **remaining trajectory** at `t` is `A_{>t} = (a_{t+1}, ..., a_T)`, plus a terminal **harness read** `a_{T+1}` (SWE-rebench evaluation: `git diff` of tracked files, then the hidden tests).
- The **diff** `Δ_t = F_t ⊖ B`: the set of `(path, record)` for paths whose non-incidental record differs from `B`, plus tombstones for deleted paths. The p6 checkpoint is `C_t = (Δ_t, Σ_t)` (with only `cwd` and `env` for `Σ_t`).
- A **projection** `P` is a set of *(path, attribute-class)* pairs, where the attribute-class is one of `name` (existence as a directory entry), `meta` (stat-visible fields), `content`. Restoring `P` means building `S' = (B ⊕ Δ_t|_P ⊕ filler(Δ_t \ P), Σ'_t, ∅, X_fresh)`, where `filler` puts arbitrary values in the unprojected parts. The resumer only has to be right on `P`.

### 1.2 Three notions of sufficiency

**(D1) Policy-agnostic sufficiency (resume for any future).** `P` is *agnostic-sufficient* at `t` if for every finite action sequence `A` drawn from the agent's action language `𝔸`:
`ν(Exec*(A, S_t)) =_d ν(Exec*(A, S'))` (equality in distribution over `ξ`).

*Claim 1.* If `Π_t = ∅` and `𝔸` contains `cat`, `stat` (or `ls -la`) and `ls`, the minimal agnostic-sufficient state is exactly `Δ_t / ≡_ν` together with the observable part of `Σ_t`. The incidental attributes are excluded only to the extent that `ν` normalizes them away.
*Proof sketch.* (⊇) Take any `(p, c) ∈ Δ_t` whose class is not covered by `P`. Then `cat p`, `stat p` or `ls dir(p)` tells `S_t` apart from some filler. (⊆) Every action's output is a function of the observable state plus `ξ`. Pieces are measurable separately: names are observable without content, but content (via `cat`) is not observable without the name. So the minimum is a lattice: `content ⇒ meta ⇒ name`.
*Consequence.* The p6 checkpoint is already the agnostic minimum, up to incidental attributes. Note that `ls -i` (inode numbers) and `stat` ctime/atime are **not** reproduced by p6. They are "sufficient" only because `ν` and the empirical action distribution never compare them. That is a hidden assumption worth stating in the paper.

**(D2) Trajectory-relative sufficiency (open loop).** `P` is *τ-sufficient* at `t` if replaying the realized `A_{>t}` (plus the harness read) from `S'` gives ν-equal outputs at every remaining step, and the same final harness result. **MSRS_τ(t)** is the minimal such `P` under set inclusion. It is unique when liveness is decided per (path, attribute-class) (Claim 2).

*Claim 2 (liveness characterization).* Define, for each future step `k > t`, a use-set `U(a_k)` and a must-kill set `K(a_k)` over (path, class) pairs. `K` is the set of pairs that `a_k` overwrites completely without reading first: `create`, `>` redirect, `rm`, `mv` onto the path, `pip` reinstall of a file. Run backward dataflow:
```
L_{T+1} = U(harness)                      # tracked files (content), test files
L_{k-1} = (L_k \ K(a_k)) ∪ U(a_k)        for k = T+1 ... t+1
MSRS_τ(t) = { (p, cls) ∈ L_t : (p, cls) touched by Δ_t }   ∪ Σ_t|_{vars read by A_{>t}}
```
Then `MSRS_τ(t)` is τ-sufficient and minimal, provided that `U` and `K` are exact and the outputs of `A_{>t}` depend on the state only through `U`. This is classic live-variable analysis applied to files, with three attribute classes:
- **content-live**: some future read sees the bytes (`cat`, `import`, `pytest` collection, `git diff`);
- **meta-live**: some future `stat` sees size, mtime or mode (`ls -la`, `make`, `pytest` cache invalidation, *Python's pyc validation reads the source mtime*);
- **name-live**: some future `readdir` sees the name (`ls`, `find`, `git status` lists untracked files, glob-based test collection).

A file the agent created and never reads again (a repro script) is typically name-live but content-dead. It still shows up in `git status`, but its bytes could be replaced by a lazily fetched stub.

**(D3) Policy-relative ε-sufficiency (closed loop, what a real resume needs).** The agent's future is random: the next action depends on outputs, and the policy is stochastic. `P` is *(π, ε)-sufficient* if `Pr_{τ' ~ π | history_t}[ ∃k>t: U(a'_k) ⊄ P ∪ K-before ] ≤ ε`.
- `MSRS_τ ⊆ MSRS_{π,ε} ⊆ Δ_t` for every `ε`, and `MSRS_{π,0} = Δ_t` whenever `π` puts positive mass on `cat p` for every `p` (Claim 1).
- **Architectural corollary:** with *lazy fallback* (fetch any `(p, cls) ∉ P` on first access from the stored `Δ_t`), `ε` controls only *performance*: it is the probability of a demand fetch. Correctness is unaffected. MSRS therefore turns from a correctness object into a **prefetch-set prediction problem**, and the useful quantity is the curve `ε(|P|)`.
- **Empirical estimator for `π`:** OH has several runs per `instance_id` (67,074 runs over SWE-rebench instances; verify the multiplicity), from the same or different models, all starting from the same `B`. The read sets of sibling trajectories estimate the closed-loop distribution of future reads. This is the key reason D3 is measurable.

### 1.3 What can be computed from logs alone vs what needs replay

| Quantity | Logs alone | Needs replay (and with what) |
|---|---|---|
| Editor read/write sets | **Exact**: `view` (file → content read; directory → readdir), `create` (content kill), `str_replace`/`insert` (content use+def), `undo_edit` (use+def) | — |
| Bash explicit operands | **Lower bound** via a shell parser (bashlex): `cat/head/tail/sed -n/wc/grep path/ls/find/diff`, redirections `>`/`>>`/`tee`, heredoc `cat > f <<EOF` (content known exactly), `rm/mv/cp/mkdir/touch`, `sed -i` (path exact) | Exact sets: `strace -f -e trace=%file,getdents64,execve` or fanotify/eBPF on GH Actions; LD_PRELOAD shim if ptrace is blocked on Kaggle |
| Implicit reads (imports, conftest, setup.cfg, pyproject, `.pytest_cache`, pyc validation stats) | **Upper bound only**: treat `python`/`pytest`/`pip`/unknown commands as reading ⊤ (whole repo + venv) | Replay with tracing |
| Write contents of opaque commands (pip, python scripts, pytest caches) | Unknown (path is sometimes visible in the output) | Replay |
| Metadata (mtimes, sizes) | Unknown | Replay |
| Shell state `Σ_t` | **Mostly exact** from `cd`, `export`, `source`, `unset`, `alias` parsing; OH commands usually start with `cd /workspace/...` | Exact env from `/proc/pid/environ` (p6 already does this) |
| Live processes `Π_t` | **Sound upper bound** (p1 flags) | Exact via process tree (p6) |
| Output determinism (`ν(o)` as a function of `(cmd, readset state)`) | **Testable** when two logged runs issue the same command from a provably identical state (e.g., before any write). Outputs may be truncated by OH, so compare on the common prefix | Re-execute k times for the remaining cases |
| `Δ_t` itself | **Exact** whenever every write so far is editor or parsed-shell with known content ("known-state prefix"); otherwise unknown | Replay |
| Harness use-set `U(a_{T+1})` | Tracked files from the final patch (in SWE-rebench meta / OH `git_patch` if present) | — |

**Bottom line:** logs alone give (i) an exact MSRS for every step inside a *known-state prefix*, (ii) sound upper and lower bounds everywhere else, and (iii) closed-loop read-set distributions from sibling runs. Replay with syscall tracing is needed for exact implicit read sets, metadata liveness and the bytes of opaque writes.

---

## 2. Hypotheses

Scoring (1–5): **N**ovelty, **S**ignificance, **C**ommercial impact, **F**easibility with our compute in ~1 day, **Fa**lsifiability, **D**ata availability.
Flags: **[KNOWN: technique]** = a named technique likely already covers this; the agent-specific measurement may still be new. **[LIKELY FALSE]** = my prior is below 40%. **[QUICK]** = Kaggle, logs only, under 2 h.

### A. Predicting future sandbox resource needs from conversation state

**H1. Next-step resource class is predictable from conversation state.**
- *Statement:* From the history up to and including assistant turn `t` (excluding the tool call itself, i.e., before decoding finishes), a lightweight model predicts the class of step `t+1` ∈ {no-sandbox (think/finish/task_tracker), read-only, edit, short-exec (<0.5 s), heavy-exec (pytest/pip/long python), will-timeout}. Targets: macro-AUROC ≥ 0.85; heavy-exec AUROC ≥ 0.9.
- *Why:* agents follow scripted loops (explore → reproduce → edit → test). The previous action and its output (a traceback means a rerun is coming) are strong signals.
- *Falsify:* heavy-exec AUROC < 0.75 with GroupKFold by repo.
- *Experiment:* OH logs. Label `a_{t+1}` from the tool name and a bashlex command class, `timeout` from p1's STILL regex on the tool output. Features: last 3 tool classes, exit code / traceback in `o_t`, `o_t` length, step index, task_tracker status, n edits so far. Gradient boosting on Kaggle CPU, 1M sampled steps.
- *Magnitude:* AUROC 0.85–0.93 for heavy-exec; timeouts harder (~0.8).
- **[KNOWN: speculative sandbox scheduling / SpecBox-style prediction]**. Scores N2 S3 C3 F5 Fa5 D5 **[QUICK]**

**H2. Most tool calls are pure reads and never need a mutable sandbox.**
- *Statement:* ≥ 60% of OH tool calls (and ≥ 50% of `execute_bash` calls) are *provably read-only* under a conservative whitelist (editor `view`, `grep/rg/find/ls/cat/head/tail/wc/git log|diff|show|status` without `-i`/redirect/exec flags).
- *Why:* p2 shows 79.7% of steps change no files, and agents explore heavily.
- *Falsify:* whitelist-provable read-only < 40%.
- *Experiment:* OH + SWEA logs, bashlex classifier with an adversarial audit: replay 300 runs in the p6 harness, check `files_changed==0` for every step classified read-only, and require precision ≥ 99.9%.
- *Magnitude:* 55–70% of calls.
- Scores N3 S4 C4 F5 Fa5 D5 **[QUICK]**

**H3. The next command is often an exact repeat.**
- *Statement:* ≥ 25% of bash commands are, after normalization, string-identical to an earlier command in the same run (mostly test or repro reruns). Of these, ≥ 50% immediately follow an edit.
- *Why:* the edit-test loop.
- *Falsify:* repeat rate < 10%.
- *Experiment:* OH logs, normalized-command multiset per run.
- *Magnitude:* 20–35%.
- **[KNOWN: speculative tool execution]**. Scores N2 S3 C3 F5 Fa5 D5 **[QUICK]**

**H4. The whole-run resource envelope is predictable at t=0.**
- *Statement:* From `(repo, install_config, problem statement length, repo size)` known before the first step, `log(total exec s)`, `pip installs > 0`, and `peak Δ bytes` are predictable with R² ≥ 0.4 / AUROC ≥ 0.75, which supports admission control and bin-packing.
- *Falsify:* R² < 0.15.
- *Experiment:* labels from p4–p6 (300 runs: `setup_secs`, Δ sizes) plus OH logs (pip-install presence, timeout counts); features from SWE-rebench meta.
- *Magnitude:* modest. Repo identity explains most of it.
- **[LIKELY FALSE]** for exec seconds at R² ≥ 0.4, because the tail is driven by agent choices. Scores N2 S2 C3 F4 Fa5 D4

### B. Resuming without memory or the full filesystem

**H5. Most diff bytes are dead: the trajectory-relative MSRS is a small fraction of Δ.** (see §1)
- *Statement:* At random checkpoints, median `|MSRS_τ(t)|_bytes / |Δ_t|_bytes ≤ 0.2` and p90 ≤ 0.5. The dead mass is pyc files, egg-info, pip caches, and repro scripts that are never re-read.
- *Why:* p2 `changed_sample` is dominated by `__pycache__`. Agents write throwaway scripts.
- *Falsify:* median ratio ≥ 0.6. Pyc files may be content-live because Python re-reads them, in which case only a regenerable/pyc split (H5b) survives.
- *Experiment:* top-5 #2.
- *Magnitude:* 5–30%. By *file count* even smaller.
- Scores N4 S4 C3 F4 Fa5 D4

**H6. The transcript is the checkpoint.**
- *Statement:* For ≥ 90% of checkpoints, `Δ_t` (modulo regenerable pyc/egg-info/caches) is **exactly reconstructible** from `B`, the logged editor actions, and the parsed shell writes with known content. Opaque write-bearing commands (`pip install`, `python setup.py`, scripts writing files) occur in < 10% of runs before `t`. Checkpoint storage beyond the conversation log is then **zero bytes**.
- *Why:* agents mostly edit through the editor tool, whose arguments carry the full content.
- *Falsify:* exact-reconstruction rate < 70%, or reconstruction time > p7 diff-restore time at p50.
- *Experiment:* top-5 #5.
- *Magnitude:* 80–95% exact; the remainder needs a small opaque-write diff.
- **[KNOWN: event sourcing / redo logging / deterministic record-replay]**. Scores N3 S4 C4 F5 Fa5 D5

**H7. Diff restore stays faithful over the full horizon, not just the next command.**
- *Statement:* Restore from `C_t` and replay *all* of `A_{>t}`. ≥ 98% of checkpoints give ν-identical outputs on every remaining step.
- *Falsify:* < 95%, or divergence growing with horizon.
- *Experiment:* modify p6 to replay the whole tail in both copies (2 checkpoints per run, 300 runs, Kaggle 10 h).
- *Magnitude:* ~98–99%. Mismatches come from the same shared-dist-packages artifact.
- A validation of the paper's limitation, low novelty. Scores N1 S3 C2 F4 Fa5 D5

**H8. Shell state is a ≤ 256-byte delta.**
- *Statement:* `Σ_t ⊖ Σ_0` (cwd + changed env vars + defined functions/aliases) is ≤ 256 bytes in 99.9% of OH steps, and ~100% of it is inferable from logs. Env is 2.6 KB in absolute terms but nearly constant (p6 `env_bytes`).
- *Experiment:* logs (parse `cd/export/source/alias`) plus p6 `/proc/environ` diffs.
- Near-certain true and trivial; include only as a design constant. Scores N1 S1 C1 F5 Fa5 D5

### C. Lazy or on-demand state reconstruction

**H9. Lazy diff restore removes the restore tail.**
- *Statement:* For checkpoints at p90 and above in size, the bytes of `Δ_t` touched before the next step's output completes are ≤ 10% of `Δ_t`. Lazy restore (FUSE or overlay with on-demand fetch) cuts p99 time-to-resume from ~314 ms (p7 p99 workload) to ≤ 80 ms with no fidelity loss.
- *Falsify:* touched fraction ≥ 50% at the tail. This could happen because the tail is `pip install` site-packages, which the next `python -c 'import X'` reads in large part.
- *Experiment:* replay with an access trace for the next command (strace on GH Actions). Then a Jasmine prototype: block-device or virtiofs lazy fetch.
- *Magnitude:* 3–5x tail improvement.
- **[KNOWN: lazy snapshot restore — REAP, FaaSnap, Firecracker UFFD, eStargz/Nydus, Slacker]**. Scores N2 S3 C3 F3 Fa5 D4

**H10. The base image working set is tiny for the venv but not for the repo.**
- *Statement:* Over a whole run, an agent touches ≤ 10% of venv bytes but ≥ 50% of repo source files, because pytest collection, grep -r and find walk the repo. Lazily streamed base images therefore help mainly through the venv.
- *Falsify:* repo touched < 20% (all lazy) or venv > 40%.
- *Experiment:* strace replay of 30 runs on GH Actions; count bytes opened under the repo vs the venv.
- *Magnitude:* venv 3–15%.
- **[KNOWN: Slacker (FAST'16) ~6% of image data read]**. Scores N2 S3 C3 F4 Fa5 D4

**H11. Agent task environments deduplicate sublinearly (Heaps' law).**
- *Statement:* The number of unique wheel files (by sha256) needed by N SWE-rebench task environments grows as `N^β` with β ≤ 0.5. A CAS-backed shared page cache can host 10k environments in under 100x the storage of one.
- *Falsify:* β ≥ 0.8.
- *Experiment:* logs/meta only. Resolve `install_config` requirements with `uv pip compile --dry-run` (or pip `--report`) against PyPI metadata on Kaggle without installing, collect wheel hashes, fit β with bootstrap.
- *Magnitude:* β ≈ 0.3–0.5. numpy/pytest/etc. are near-universal, but version pinning per commit fragments the set.
- **[KNOWN: container image dedup studies]**. The agent-task-specific β is new. Scores N3 S3 C4 F4 Fa5 D4

### D. Thousands of agents sharing immutable state safely

**H12. The venv is effectively immutable across a run.**
- *Statement:* ≥ 97% of runs never write to site-packages except via the repo's own editable install. Writes to the shared immutable layers (interpreter, site-packages) other than `.pyc` happen only in `pip install` steps, and those are statically detectable with ≥ 99.9% recall. A read-only shared venv layer plus a per-agent upper layer is therefore safe without copy-up in ≥ 97% of runs.
- *Falsify:* undetected writes to shared layers in > 0.5% of runs.
- *Experiment:* p2/p6 changed paths (already show pyc writes into the *uv interpreter* tree, which must be redirected with `PYTHONPYCACHEPREFIX` or precompiled); OH log scan for `pip install`/`uv add`/`conda`.
- *Magnitude:* ~95–98% of runs.
- Scores N2 S4 C4 F5 Fa5 D4 **[QUICK]**

**H13. Sibling runs on the same instance converge on the same edits.**
- *Statement:* For runs on the same `instance_id`, the Jaccard similarity of edited tracked-file *sets* is ≥ 0.6. The content of the final patches, however, differs (normalized line-level Jaccard ≤ 0.3). Fork trees therefore share almost all *paths* but few *bytes* beyond `B`, so per-sibling state ≈ `B` + small residuals.
- *Falsify:* path Jaccard < 0.3.
- *Experiment:* OH logs, editor targets grouped by instance.
- *Magnitude:* path Jaccard 0.5–0.8.
- Scores N2 S2 C2 F5 Fa5 D5 **[QUICK]**

**H14. Memo-cache poisoning is preventable at low cost.**
- *Statement:* A cross-tenant tool-output cache keyed by a trusted tracer's read-set hash (not by agent-declared inputs) adds ≤ 5% exec overhead with eBPF/fanotify tracing (vs ~2–5x for strace). Zero poisoned hits are achievable in an adversarial test where agents try to make cached outputs depend on unhashed inputs: env, time, network, `/proc`.
- *Falsify:* overhead > 20%, or any red-team bypass not closed by "uncacheable if it touches clock/network/proc".
- *Experiment:* GH Actions runner with bpftrace; run 100 pytest commands traced and untraced; red-team script set.
- **[KNOWN: Bazel/remote-execution hermeticity, Nix]**. Scores N3 S3 C4 F3 Fa4 D3

### E. Eliminating infrastructure operations before they happen

**H15. Same-run test reruns are often redundant.**
- *Statement:* ≥ 20% of pytest invocations in a run repeat an earlier identical invocation with **no change to its read set** since then: the agent re-runs to "confirm", or edits a file the tests don't import. Their output is predictable exactly from the earlier output.
- *Falsify:* < 5%.
- *Experiment:* logs for a lower bound (identical command, no editor or shell write in between: no change at all). Replay with import tracing for the read-set-aware version.
- *Magnitude:* 10–25% of pytest runs, 5–15% of exec seconds.
- **[KNOWN: test impact analysis, pytest --lf/testmon, build memoization]**. Scores N2 S3 C3 F5 Fa5 D5 **[QUICK]**

**H16. Checkpoints can be skipped by static prediction.**
- *Statement:* A static classifier on the tool call alone (no execution) predicts "this step writes no files" with precision ≥ 99.95%, covering ≥ 65% of steps. Those steps skip both checkpointing and change tracking.
- *Experiment:* label from p2/p4–p6 replay, classifier from H2.
- **[KNOWN: Crab reports up to 87% of turns need no checkpoint]**. Scores N1 S2 C2 F5 Fa5 D4

**H17. Environment setup dominates sandbox compute and is fully shareable.**
- *Statement:* Per run, setup CPU-seconds (clone + install) ≥ 3x exec CPU-seconds in ≥ 70% of runs. A shared per-`(repo, base_commit)` image removes ≥ 75% of all sandbox CPU over the dataset, but with 239 repos per 300 runs the hit rate depends on reuse multiplicity across runs (H18).
- *Falsify:* setup < exec in most runs.
- *Experiment:* p6 `setup_secs` vs replayed exec seconds (already have both for 300 runs: rerun p2-style timing over p6 runs).
- *Magnitude:* 3–20x.
- **[KNOWN: SWE-bench prebuilt Docker images]**. Scores N1 S3 C3 F5 Fa5 D5 **[QUICK]**

**H18. Timeouts are a large hidden share of sandbox time.**
- *Statement:* In OH, steps that hit the soft timeout ("still running" / no new output) and later interrupts account for ≥ 30% of total sandbox wall-time, although they are 0.2% of steps. A predictor (H1) plus "run tests with an explicit bound" policy saves most of it.
- *Falsify:* < 10%.
- *Experiment:* logs give counts (9,361 still-running) and the timeout value from the tool output text. Time for other steps comes from the p2/p6 replay class-conditional distribution. Report a sensitivity analysis over the per-class timing assumption.
- *Magnitude:* 20–60%, which is plausible given p2's 89% top-5% share.
- Scores N3 S3 C3 F5 Fa4 D4 **[QUICK]**

### F. Reusing equivalent intermediate results across independent agents

**H19. Cross-agent tool-call memoization: a large fraction of tool calls are answerable from a global cache.**
- *Statement:* Across all OH runs on the same `instance_id` (identical base image), ≥ 30% of bash calls and ≥ 20% of exec seconds are issued from a state *provably identical on their read set* to some earlier run's call with the same normalized command. Their logged outputs are ν-identical in ≥ 97% of such pairs (determinism). A global `(B, readset-hash, cmd)` cache would serve them without a sandbox.
- *Why:* every run starts by exploring the same repo with the same greps, finds and reproduction scripts, and runs the same failing test before editing. RL (GRPO-style 8–64 rollouts per prompt) makes this multiplicity extreme.
- *Falsify:* reusable fraction < 10%, or determinism < 90% (outputs not a function of state).
- *Experiment:* top-5 #1.
- *Magnitude:* 25–50% of calls in the pre-edit prefix. Lower overall.
- **[KNOWN in spirit: Bazel remote cache, ccache, CDN-style dedup]**. Applying it to *agent tool calls across tenants with read-set keys* appears new. Scores N4 S5 C5 F5 Fa5 D5

**H20. Exploration prefixes are shared across sibling runs.**
- *Statement:* For sibling runs of the same instance, the longest common prefix of normalized *actions* is ≥ 3 steps in ≥ 50% of pairs from the *same model*, and ≥ 1 step across models. A shared "trunk" can be executed once and forked. Weaker than H19, which allows reordering.
- *Experiment:* OH logs.
- *Magnitude:* same-model 2–6 steps.
- Scores N2 S2 C2 F5 Fa5 D5 **[QUICK]**

**H21. Agent-initiated package installs follow a Zipf law.**
- *Statement:* `pip install X` targets across 147k runs follow a Zipf distribution with exponent ≥ 1. The top 50 packages cover ≥ 80% of installs, so a shared read-only wheel/CAS mirror inside the pool eliminates most network and install work. It also shrinks the p99 checkpoint (95 MB pip tail) through dedup.
- *Experiment:* logs (p1-style regex) plus p6 Δ paths under site-packages.
- **[KNOWN: package caching / devpi]**. The checkpoint-tail effect is new. Scores N2 S2 C3 F5 Fa5 D5 **[QUICK]**

### G. Semantic task information replacing infrastructure state

**H22. Dropping untracked scratch files is safe.**
- *Statement:* Resuming from `B ⊕ (tracked-file patch)` + Σ, dropping every untracked file, preserves next-k-step fidelity in ≥ 90% of checkpoints.
- *Why it might be true:* the patch is all the harness needs.
- *Why I expect it to be false:* agents re-run the repro scripts they created (`python reproduce_issue.py` is ubiquitous in OH).
- *Falsify:* logs only. The fraction of checkpoints where some later step reads an untracked file created before `t` (editor-created path, then a later `python <path>` / `view <path>`). If ≥ 30%, it is false.
- **[LIKELY FALSE]**. Worth running because it bounds how far "semantic" resume can go. Scores N3 S2 C2 F5 Fa5 D5 **[QUICK]**

**H23. Agent-declared intent predicts read sets.**
- *Statement:* The union of paths named in the assistant text, think/task_tracker content and prior outputs up to `t` covers ≥ 80% of the content-live set `MSRS_τ(t)` (explicit part). Semantic state can then drive the prefetch set `P` in D3 with ε ≤ 0.2.
- *Experiment:* logs (path-mention extraction vs bashlex/editor read sets of future steps). Replay traces for implicit reads.
- *Magnitude:* 60–85% of explicit reads, low for implicit (imports).
- Scores N4 S3 C3 F4 Fa5 D4

### H. Statistical laws of agent workloads

**H24. Exec time is extremely heavy-tailed.**
- *Statement:* Per-step exec time is lognormal or Pareto, with the top 5% of steps ≥ 80% of exec seconds and the top 1% ≥ 50%. Per-run total exec has a Pareto tail α < 1.5.
- *Experiment:* re-time all 17,272 steps of the p6 runs (the p6 harness already measures `secs` per step; dump it) on Kaggle. Fit with the Clauset–Shalizi–Newman method and compare against lognormal by likelihood ratio.
- *Magnitude:* top 5% ≈ 85–90% (p2 says 89%).
- **[KNOWN pattern: serverless traces (Shahrad et al.)]**. New for agent tool calls. Scores N2 S3 C3 F5 Fa5 D4 **[QUICK on existing harness]**

**H25. Sandbox duty cycle is below 2%.**
- *Statement:* Sandbox-busy time / session wall time < 2% for the median run, with think time taken from output-token count x a nominal decode rate (sensitivity 30–150 tok/s, plus 1–3 s TTFT).
- *Experiment:* OH logs (assistant content plus tool-call argument length, and a tokenizer) plus replay exec time.
- *Magnitude:* 0.2–1%.
- **[KNOWN: motivation of TideSand/AgentZip/DSec]**. Mostly a quantified confirmation. Scores N1 S3 C3 F5 Fa3 D3 (no timestamps)

**H26. File-access locality: a run lives in about 5 files.**
- *Statement:* ≥ 80% of editor views/edits in a run hit ≤ 5 distinct files. The reuse-distance distribution has median ≤ 3 steps.
- *Experiment:* logs.
- *Implication:* a 5-entry per-agent hot set prefetches most explicit reads.
- **[KNOWN: working-set theory]**. Scores N1 S2 C2 F5 Fa5 D5 **[QUICK]**

**H27. Agent sessions follow a small phase grammar.**
- *Statement:* A 4-state HMM (explore, reproduce, edit, verify) over action classes beats an order-1 Markov chain in held-out log-likelihood by ≥ 10%. The inferred phase predicts the next 5 steps' write probability with AUROC ≥ 0.85.
- *Experiment:* logs (hmmlearn).
- Partly overlaps H1. Scores N2 S2 C2 F5 Fa5 D5

**H28. State reversal is rare but state re-derivation is common.**
- *Statement:* Explicit undo (`undo_edit`, `git checkout --`, `git stash`, `rm` of earlier created files) is < 2% of steps, while recomputation of something already computed (H3/H15) is ≥ 20%. Rollback infrastructure (snapshot trees) is therefore less valuable than result caching for *single* agents. RL tree search is different.
- *Experiment:* logs.
- Scores N3 S3 C3 F5 Fa5 D5 **[QUICK]**

### I. New execution architectures

**H29. VM-less read path: serve read-only calls from storage.**
- *Statement:* A storage-side read service holds a CAS snapshot of `B ⊕ Δ_t` and implements the whitelisted read commands in-process (ripgrep library, find/ls/cat/head/tail/wc, git plumbing via libgit2). It returns byte-identical normalized output for ≥ 99.5% of read-only calls, at p50 ≤ 5 ms and with no VM. Combined with H2, ≥ 55% of all tool calls never touch a sandbox.
- *Falsify:* fidelity < 98% (GNU tool quirks: sort order, color, locale, error messages), or latency worse than a warm VM exec (~10–20 ms).
- *Experiment:* top-5 #3.
- **[KNOWN adjacent: storage pushdown, Sourcegraph/zoekt code search]**. New as a sandbox-bypass for agents. Scores N4 S4 C5 F4 Fa5 D5

**H30. Generic multiplexed pools: density is bounded by base-image fragmentation, not duty cycle.**
- *Statement:* Take N concurrent agents over K distinct base images (Zipf) and a pool of *generic* microVMs that mount any base image lazily (block-level CAS), loading state as `B` (lazy) + Δ + Σ per call. This pool needs ≤ 1/20 of the VMs of per-session residency at p99 added latency ≤ 100 ms. Per-base warm pools need ≥ 5x more VMs than generic ones at K ≥ 1,000.
- *Falsify:* lazy base mount adds > 200 ms p50 (cold page cache), or simulation density gain < 5x at realistic K.
- *Experiment:* top-5 #4.
- **[KNOWN adjacent: TideSand multiplexing, serverless keep-alive policies, Firecracker snapshot pools]**. Scores N3 S5 C5 F4 Fa4 D4

**H31. A zygote / fork-server per immutable venv speeds up python and pytest steps.**
- *Statement:* A per-base-image fork server that pre-imports *only* site-packages modules (immutable per H12, so it cannot go stale on repo edits) cuts median latency of `python`/`pytest` steps by ≥ 2x, with ν-identical output in ≥ 99%.
- *Falsify:* speedup < 1.3x, or fork-unsafe imports (threads, CUDA, seeded RNG at import) break > 2%.
- *Experiment:* replay p6 python/pytest commands cold vs. fork-server on Kaggle.
- *Caveat:* duty cycle < 1% means end-to-end impact is small, except for RL throughput and latency tails.
- **[KNOWN: Android Zygote, Nailgun, multiprocessing forkserver, pytest daemons]**. Scores N2 S2 C3 F4 Fa5 D5

**H32. Speculative execution during model think time hides tests.**
- *Statement:* After every edit, speculatively run "the last test command" in a forked sandbox during decoding. The hit rate (next bash equals the speculated command) is ≥ 40%, and all speculative work is discarded on a miss with zero visible side effects, because forks are diffs.
- *Experiment:* logs for hit rate. Cost from the replay timing distribution.
- **[KNOWN: speculative actions / SpecBox]**. Scores N1 S2 C2 F5 Fa5 D5 **[QUICK]**

**H33. The checkpoint can be lagged arbitrarily without loss.**
- *Statement:* The gap between tool-call return and the next tool call (≥ 1 s of LLM time) exceeds the p99.9 diff-save time (0.84 s p99 in p5, up to 13.8 s max). Asynchronous checkpointing is therefore never on the critical path except at < 0.1% of steps. Combined with H6, "save" is a log append.
- **[KNOWN: Crab overlaps checkpoint with inference]**. Scores N1 S2 C2 F5 Fa4 D3

### J. More original / speculative

**H34. Infra-only signals predict task failure early.**
- *Statement:* Using *only* infrastructure signals (timeouts, test-rerun count, Δ growth, edit churn on the same file, interrupts), a classifier predicts `resolved=0` by step 20 with AUROC ≥ 0.75 on held-out repos. Early termination of predicted-failing RL rollouts at a 90%-precision threshold saves ≥ 25% of sandbox-hours and LLM tokens.
- *Falsify:* AUROC < 0.65.
- *Experiment:* OH logs (`resolved` present), GroupKFold by repo.
- **[KNOWN adjacent: value models / early stopping for agents]**. The infra-signal angle is new. Scores N3 S4 C5 F5 Fa5 D5 **[QUICK]**

**H35. Output-equivalence collapse of fork trees.**
- *Statement:* In multi-run groups for an instance, the number of distinct `MSRS_τ` classes at step `t` is ≤ 0.5x the number of distinct `Δ_t` (many states differ only in dead bytes). Deduplicating sandbox states by MSRS hash rather than Δ hash halves the state count in tree search.
- *Experiment:* requires H5 machinery. Approximate from logs in known-state prefixes.
- Scores N5 S3 C3 F3 Fa4 D3

**H36. Agents rarely need the network after setup.**
- *Statement:* < 1.5% of OH steps need outbound network (pip/uv install, curl/wget to external hosts, git fetch/clone). With a pool-local package mirror (H21), sandboxes can run default-deny egress with ≤ 0.3% of steps failing. That is both a security and a reuse win.
- *Experiment:* logs. Verify on 300 replays with a network namespace that denies egress except to the mirror.
- Scores N2 S3 C4 F5 Fa5 D5 **[QUICK]**

**H37. Memory is needed in proportion to *interaction*, not computation.**
- *Statement:* Live-state steps (p1 flags) are explained ≥ 70% by three syntactic patterns: test timeouts, `&`-servers followed by `curl`, and `is_input`. A *structured* tool (run-server-with-probe, bounded test runner) turns ≥ 90% of memory-fallback events into diff-checkpointable steps. Process state becomes, in effect, a tool-API design problem.
- *Experiment:* logs (p1 examples) plus replay of the 12 live steps.
- Scores N3 S2 C3 F5 Fa4 D4

---

## 3. Score table

| # | Hypothesis (short) | N | S | C | F | Fa | D | Sum | Flags |
|---|---|---|---|---|---|---|---|---|---|
| H19 | Cross-agent tool-call memoization | 4 | 5 | 5 | 5 | 5 | 5 | **29** | partly known (build caches) |
| H29 | VM-less read path | 4 | 4 | 5 | 4 | 5 | 5 | **27** | adjacent known |
| H6 | Transcript is the checkpoint | 3 | 4 | 4 | 5 | 5 | 5 | **26** | known (event sourcing) |
| H34 | Infra signals predict failure | 3 | 4 | 5 | 5 | 5 | 5 | **27** | adjacent known |
| H30 | Generic multiplexed pool density | 3 | 5 | 5 | 4 | 4 | 4 | **25** | adjacent known |
| H5 | Dead diff bytes / MSRS_τ ≪ Δ | 4 | 4 | 3 | 4 | 5 | 4 | **24** | new formalism |
| H2 | Most calls are pure reads | 3 | 4 | 4 | 5 | 5 | 5 | **26** | — |
| H23 | Intent predicts read set | 4 | 3 | 3 | 4 | 5 | 4 | 23 | — |
| H11 | Heaps' law env dedup | 3 | 3 | 4 | 4 | 5 | 4 | 23 | known category |
| H12 | Venv immutability | 2 | 4 | 4 | 5 | 5 | 4 | 24 | — |
| H18 | Timeouts' hidden share | 3 | 3 | 3 | 5 | 4 | 4 | 22 | — |
| H28 | Reversal rare, re-derivation common | 3 | 3 | 3 | 5 | 5 | 5 | 24 | — |
| H35 | MSRS collapse of fork trees | 5 | 3 | 3 | 3 | 4 | 3 | 21 | speculative |
| H36 | Network-off by default | 2 | 3 | 4 | 5 | 5 | 5 | 24 | — |
| H1 | Next-step class predictable | 2 | 3 | 3 | 5 | 5 | 5 | 23 | known (SpecBox) |
| H15 | Same-run test memo | 2 | 3 | 3 | 5 | 5 | 5 | 23 | known (TIA) |
| H24 | Heavy-tailed exec | 2 | 3 | 3 | 5 | 5 | 4 | 22 | known pattern |
| H37 | Memory ∝ interaction; tool API fix | 3 | 2 | 3 | 5 | 4 | 4 | 21 | — |
| H14 | Poisoning-safe memo cache | 3 | 3 | 4 | 3 | 4 | 3 | 20 | known (Bazel) |
| H9 | Lazy diff restore | 2 | 3 | 3 | 3 | 5 | 4 | 20 | known (REAP etc.) |
| H10 | Base working set | 2 | 3 | 3 | 4 | 5 | 4 | 21 | known (Slacker) |
| H21 | Zipf of pip installs | 2 | 2 | 3 | 5 | 5 | 5 | 22 | known |
| H31 | Zygote per venv | 2 | 2 | 3 | 4 | 5 | 5 | 21 | known |
| H3 | Exact repeats | 2 | 3 | 3 | 5 | 5 | 5 | 23 | known |
| H17 | Setup dominates | 1 | 3 | 3 | 5 | 5 | 5 | 22 | known |
| H22 | Drop untracked files | 3 | 2 | 2 | 5 | 5 | 5 | 22 | **likely false** |
| H13 | Sibling edit convergence | 2 | 2 | 2 | 5 | 5 | 5 | 21 | — |
| H20 | Shared exploration prefix | 2 | 2 | 2 | 5 | 5 | 5 | 21 | — |
| H27 | Phase grammar | 2 | 2 | 2 | 5 | 5 | 5 | 21 | — |
| H4 | Envelope at t=0 | 2 | 2 | 3 | 4 | 5 | 4 | 20 | **likely false** |
| H32 | Speculative test execution | 1 | 2 | 2 | 5 | 5 | 5 | 20 | known |
| H25 | Duty cycle < 2% | 1 | 3 | 3 | 5 | 3 | 3 | 18 | known; no timestamps |
| H33 | Lagged checkpoint | 1 | 2 | 2 | 5 | 4 | 3 | 17 | known (Crab) |
| H7 | Full-horizon fidelity | 1 | 3 | 2 | 4 | 5 | 5 | 20 | validation |
| H16 | Static checkpoint skip | 1 | 2 | 2 | 5 | 5 | 4 | 19 | known (Crab) |
| H8 | Shell delta ≤ 256 B | 1 | 1 | 1 | 5 | 5 | 5 | 18 | trivial |

The sum is not the ranking. The top 5 is chosen for *joint* novelty × significance, and for forming a coherent second paper: "the sandbox is mostly unnecessary: read path, cache, log, and a generic pool".
**Ranked top 5:** H19, H5, H29, H30, H6. Runners-up: H34 (strong but not infrastructure per se), H2 (folded into H29), H23 (folded into H5's D3 analysis).

---

## 4. Top-5 detailed experimental designs

Common conventions:
- **Splits:** grouping is always by `repo` (GroupKFold / held-out repos) for anything learned, because runs on the same repo leak structure. Stratify by model where the OH model id is available.
- **Statistics:** CIs are cluster bootstraps over instances (10,000 resamples). Rates near 0 or 1 use the Wilson interval on cluster-collapsed counts. Thresholds below are pre-registered: write them into the repo before running.
- **Compute:** Kaggle (logs, replay) and GH Actions KVM (latency, tracing). No local downloads.

### Top 1 — H19: Cross-agent tool-call memoization (logs only, ~4 h Kaggle)

**Question.** What fraction of tool calls, across independent runs of the same task, could be served from a shared cache keyed by state? And are logged outputs actually a function of that state?

**Step 0 (gate, 15 min).** Read only `instance_id` and `resolved`, plus the model id column if present, from OH. Report the run-multiplicity histogram per instance. If the median multiplicity is 1, H19 is restricted to instances with ≥ 2 runs, and the answer is reported per multiplicity bucket (this is also the RL-relevant extrapolation: the reusable fraction as a function of k rollouts).

**Known-state tracking.** For each run, walk the messages and maintain a *state token* `σ`:
- `σ_0 = H(B_instance)` (the instance id stands in for the base image).
- An editor `create/str_replace/insert/undo_edit` sets `σ ← H(σ, path, args)`. This is exact and deterministic given the same prior state, and the editor's output confirms success: if the output shows an error, `σ` is unchanged.
- A bash command classified **read-only** (whitelist from H2, audited) leaves `σ` unchanged.
- A bash command with **parsed known writes** (heredoc `cat > f`, `echo ... > f`, `mkdir`, `rm`, `mv`, `cp` within the repo) sets `σ ← H(σ, normalized cmd)`.
- Any other bash command (python, pytest, pip, unknown) is **opaque**. Two policies are reported:
  - *strict*: `σ ← fresh unique` (no reuse is possible after it);
  - *pyc-tolerant*: python/pytest are treated as writing only regenerable caches (pyc, .pytest_cache), so `σ` is unchanged. This assumption is validated by the replay in Top 2.
- Paths are normalized: `/workspace/<repo>__<ver>` is identical across runs of an instance, so mostly a no-op.

This is exact *state equality by construction*, not read-set equality. It is a **lower bound** on reusability, since read-set keys would match more. The read-set-aware upper bound comes from Top 2's traces on a 300-run subset.

**Cache simulation.** Process runs of each instance in a random order (5 permutations, report the mean). Cache key `= (instance, σ, ν_cmd(cmd))`, where `ν_cmd` normalizes whitespace, `cd <ws> &&` prefixes and quoting. A call is a **hit** if the key was seen in an *earlier* run (cross-agent) or earlier in the same run (intra-agent: reported separately).

**Determinism check (the falsifier).** For each hit, compare the logged output to the cached output under `ν` (p6 normalizer), on the common prefix if either is truncated. Exclude outputs containing "still running"/timeouts.
- Metric `det = Pr[ν(o) = ν(o_cached) | hit]`.
- Mismatches are categorized automatically (timestamps, ordering, random seeds, network, path) plus a manual sample of 100.

**Metrics.**
1. Cross-agent hit rate over bash calls and over editor `view` calls: views are reads too, and are trivially memoizable when `σ` matches.
2. Hit rate weighted by estimated exec seconds (class-conditional timing from the replay in Top 2 / p2).
3. Hit rate vs multiplicity k (1..max): the curve that tells RL operators what they save at k = 8, 16, 64.
4. `det` with Wilson CI, overall and per command class.
5. Prefix vs post-edit split: the share of hits after the first edit.

**Baselines.** (a) Intra-run memo only (H15-like). (b) An exact-string cache ignoring state: an upper bound that is unsafe; report its `det` to show why state keys are needed. (c) A read-set-keyed cache (upper bound, from the traced subset).

**Pre-registered outcomes.**
- *Supported* if, at the observed median multiplicity, cross-agent hit rate ≥ 20% of bash calls under the strict policy and `det` ≥ 0.97.
- *Falsified* if hit rate < 10% under the pyc-tolerant policy, or `det` < 0.90.

**Threats.**
- Same-model runs inflate hits: report within-model and across-model separately.
- Truncation: compare only on the prefix.
- Hits may be concentrated in trivial cheap commands (`ls`, `pwd`): that is why metric 2 exists.

**Expected.** 25–45% of bash calls before the first edit, 10–20% overall, `det` ≈ 0.95–0.99.

### Top 2 — H5: The trajectory-relative MSRS is a small fraction of the diff (replay + tracing, ~1 day)

**Question.** How many checkpointed bytes are ever observed again?

**Phase A (logs only, Kaggle, 2 h): bounds on 20k runs.**
- Implement §1.2 Claim 2 with `U`/`K` from the editor plus bashlex.
- Opaque commands get lower-bound `U = explicit operands` and upper-bound `U = ⊤_repo ∪ ⊤_venv`. The harness use-set is the tracked files in the final patch, `content`.
- Δ is unknown from logs, so Phase A reports *path-level* liveness only for paths written by editor or parsed shell. Output: the fraction of agent-written paths that are dead at random `t` (lower and upper bound).

**Phase B (replay, GH Actions KVM runner or Kaggle if strace works; probe first with `strace -f true`).**
- Take the same 300 runs and seeds as p6 (`random.seed(11)`). Rebuild each base exactly as p6 does.
- Run the agent shell under `strace -f -qq -e trace=openat,open,stat,lstat,newfstatat,statx,access,getdents64,readlink,execve,unlink,unlinkat,rename,renameat2,mkdir,mkdirat,rmdir,truncate,chmod,utimensat -o trace.%p`.
  - The editor emulation runs in the harness's own Python process; log its accesses directly (exact, as above).
  - Each step's syscalls give exact `U` (open-for-read → content; stat-family → meta; getdents64 → name of the directory's children) and `K` (O_TRUNC/O_CREAT without read, unlink, rename target).
- At the 4 p6 checkpoint steps (plus 4 more random ones), compute `Δ_t` exactly (p6 code) and `MSRS_τ(t)` by backward pass over the traced tail plus the harness use-set.
- **Validation of sufficiency (the falsifier for the definition):** build `S' = B ⊕ Δ_t|_{MSRS} ⊕ filler`, where filler deletes content-dead files but keeps name/meta-live stubs with the right size, mode and mtime and random content. Replay the full tail in both copies (as H7) and require ν-identical outputs and an identical final `git diff`. Any mismatch means the tracing missed an access. Report it and treat it as a definition-validity failure rate.

**Metrics.**
- `r_bytes = |MSRS_τ|/|Δ|` and `r_files` per checkpoint: median, p90, and CDF.
- Decomposition of the dead mass by path class (pyc, egg-info, pip cache, agent scratch, other).
- Fraction content-live / meta-live-only / name-live-only.
- **D3 curve:** for instances with ≥ 2 runs in the 300-run sample, add 2 sibling runs (same instance, from OH). Compute `ε(P)` = the share of sibling-future accesses missing from `P`, for `P` ∈ {`MSRS_τ` of the realized run, ∪ siblings, `Δ` minus pyc}.

**Baselines.** Full Δ (p6). Δ minus regenerable pyc/egg-info (a "simple heuristic" baseline: if it captures ~all the gain, report that honestly; the formal result then just justifies the heuristic).

**Statistics.** Cluster bootstrap over runs. Paired Wilcoxon of `|MSRS|` vs `|Δ minus pyc|`.

**Pre-registered outcomes.**
- *Supported* if median `r_bytes ≤ 0.2` **and** `MSRS` is ≥ 2x smaller than `Δ minus pyc` at p90.
- If only the first condition holds, the finding is "pyc is the dead mass".
- *Falsified* if median `r_bytes ≥ 0.6`.

**Expected.** Median r_bytes 0.05–0.3. The pyc-heuristic captures most of the median; the formal MSRS wins at the tail (pip installs with large unread package subtrees).

### Top 3 — H29 (+H2): VM-less read path (Kaggle + GH Actions, ~1 day)

**Question.** Can most tool calls be answered without any sandbox, byte-identically?

**Step 1: classifier (logs, Kaggle).**
- A bashlex-based classifier R(cmd) ∈ {read-only-servable, other}. Servable: editor `view`; pipelines composed only of `cat, head, tail, wc, grep/egrep/rg, find (no -exec/-delete), ls, tree, sort, uniq, cut, awk (no system/redirect), sed -n (no w), git {log, show, diff, status, grep, blame, ls-files}`, with `cd` prefixes. No redirections to files, no command substitution containing non-whitelisted commands.
- Metric: coverage of all tool calls and of bash calls in OH and SWEA (SWEA `open/search_file/search_dir/find_file/goto/scroll` are read-only by construction).

**Step 2: safety audit (replay).**
- Over the 300 p6 runs (17,272 steps), every step with R = servable must have `files_changed == 0` and no live processes.
- Precision target ≥ 99.95%; Wilson CI lower bound ≥ 99.9%.

**Step 3: prototype.**
- `readsvc`: a Python/Rust service that materializes `B ⊕ Δ_t` as an immutable CAS tree (or simply an overlay mount read-only), and executes the whitelisted commands.
- Variant (a): real coreutils in a seccomp-restricted, read-only, no-network process. No VM, just a namespace jail with `O_RDONLY`. Isolation story: read-only data plus a whitelisted binary set.
- Variant (b): in-process reimplementation (ripgrep crate, libgit2), for latency.
- Locale/env: copy `Σ_t` (cwd, env, LANG) so outputs match.

**Step 4: fidelity and latency.**
- For every servable step in the 300 runs, run it in the p6 sandbox (reference) and in `readsvc` from the same `Δ_t`. Compare under ν; report exact-byte match too.
- Latency: on the GH Actions runner, `readsvc` vs Jasmine warm-VM exec of the same command, and vs p7 diff-restore + exec (the cost of the alternative when the agent's sandbox was released). 20 trials per command class.

**Metrics.** Coverage %, precision of the read-only label, fidelity %, latency p50/p99 per class, and the projected fraction of calls and sandbox-seconds avoided.

**Baselines.** Warm resident VM (today), diff-first pool (paper), `readsvc`.

**Pre-registered outcomes.**
- *Supported* if coverage ≥ 50% of tool calls, fidelity ≥ 99.5%, and p50 latency ≤ warm-VM exec.
- *Falsified* if fidelity < 98% after one round of fixing GNU-quirk bugs, or coverage < 35%.

**Expected.** Coverage 55–70% (OH editor views alone are ~1.2M of the 1.82M editor calls, a guess), fidelity ~99.7% with variant (a), latency 2–10 ms vs 15–60 ms.

### Top 4 — H30: Generic multiplexed pool under base-image fragmentation (simulation + KVM microbench, ~1 day)

**Question.** Once state is a diff, how many VMs does a fleet actually need? Is the binding constraint the diversity of base images rather than the duty cycle?

**Inputs.**
- (i) Per-step service-time distributions by class, from replay (Top 2 traces or p2 timing). Read-only steps go to `readsvc` if H29 holds.
- (ii) Think-time model: output tokens per assistant turn (OH logs, tokenizer) ÷ decode rate ∈ {30, 60, 150} tok/s + TTFT ∈ {0.5, 2} s.
- (iii) Base-image popularity: the empirical repo/instance Zipf from OH and SWE-rebench meta. Synthetic K ∈ {10, 100, 1k, 10k}.
- (iv) Restore costs from p7 (diff→warm VM 55/76/314 ms by size) plus new microbench values for a lazily attached base.

**KVM microbench (GH Actions).** In Jasmine, measure:
- (a) a warm VM *already on base B* applying Δ: p7;
- (b) a generic warm VM attaching base B' as a read-only block device or virtiofs share from the host page cache (hot), then applying Δ;
- (c) same with a cold host page cache (drop_caches);
- (d) full VM create from B' snapshot (~34 ms create + restore).
- 20 trials each, three base images (small/medium/large venv).

**Simulator.** Discrete-event, trace-driven: replay 10k sampled OH sessions with their step sequences, compress or stretch arrivals to N ∈ {1k, 10k, 100k} concurrent sessions. Policies:
1. *Resident*: one VM per session (today).
2. *Snapshot-idle*: pause/resume memory snapshots; RAM is freed but the snapshot is stored. Same VM count while active; count memory and storage.
3. *Per-base diff pools*: warm VMs per base image, sized by an autoscaler (keep-alive TTL sweep).
4. *Generic diff pool*: any VM serves any session; cost is (b)/(c) on base switch, with affinity scheduling (prefer a VM that already has B attached).
5. Policy 4 + `readsvc` + the memo cache (H19 hit rates applied).

**Metrics.** VM-seconds and GB-RAM-seconds per session-hour; p50/p99 added latency per tool call; density gain vs policy 1; sensitivity to K, think-time and decode rate.

**Validation.** Calibrate the simulator against a real 1-hour run on the GH runner: replay 200 sessions with compressed think time (÷10) through a real Jasmine generic pool of 8 VMs, compare the measured p99 to the simulated p99 within 20%.

**Pre-registered outcomes.**
- *Supported* if at K = 1k policy 4 achieves ≥ 20x fewer VM-seconds than policy 1, with p99 added latency ≤ 100 ms, **and** policy 3 needs ≥ 3x more VMs than policy 4.
- *Falsified* if the hot-attach cost (b) > 150 ms p50, or the gain < 5x.

**Expected.** 30–100x VM reduction vs resident (duty cycle ~1%). Generic beats per-base by 3–10x at K ≥ 1k. p99 dominated by the heavy-tail exec steps, not restores.

### Top 5 — H6: The transcript is the checkpoint (replay, ~6 h Kaggle)

**Question.** Is a separate file-diff checkpoint even necessary, given that the conversation log, which must be stored anyway, already encodes the edits?

**Reconstruction procedure `Rebuild(B, log_{≤t})`.** Replay into a fresh copy of `B`:
- editor actions, re-applied with the harness's editor emulation;
- parsed known-content shell writes (heredoc, echo-redirect, mkdir/rm/mv/cp/touch);
- an *opaque write-bearing* command (pip/uv install, `python setup.py`, scripts that write, `git apply/checkout/stash`, `sed -i`) is handled by one of three policies:
  - (P0) skip it;
  - (P1) re-execute it (pip install is idempotent given a package mirror);
  - (P2) store only its Δ: the *opaque residual*;
- pure reads and python/pytest runs are skipped (their writes are regenerable caches).

**Measurement.** For the 300 p6 runs × 4 checkpoints (same steps as p6):
- (i) Compare `Rebuild` against the reference `F_t` on non-regenerable paths: exact equality of content, mode and type; mtimes excluded and restored lazily as the "replay timestamp".
- (ii) Run the next command in both and compare under ν, as in p6.
- (iii) Rebuild time vs p6 diff restore time.
- (iv) Bytes stored: the log is already stored, so zero; plus the opaque residual under P2.

**Metrics.** Exact-reconstruction rate under P0/P1/P2; next-command fidelity; residual bytes (CDF) vs p6 Δ bytes; rebuild latency p50/p99 (editor replay should be ms; P1 pip re-exec is seconds, hence P2 for those).

**Logs-only companion (all 67k OH runs).** The fraction of checkpoints whose prefix contains no opaque write-bearing command. This is a strict lower bound on the P0 exact rate and needs no replay.

**Baselines.** p6 full diff. Note that "zero stored bytes" is only meaningful if the log is retained; for RL rollouts it is.

**Pre-registered outcomes.**
- *Supported* if P2 achieves ≥ 99% next-command fidelity with median residual = 0 bytes and p90 residual ≤ 10% of p6 Δ.
- *Falsified* if P0 exact reconstruction < 70%, or P2 fidelity < p6 fidelity − 1 pp.

**Expected.** The logs-only lower bound is 70–85% of checkpoints with no opaque writes. P2 fidelity ≈ p6. The residual is dominated by `pip install -e .` egg-info (regenerable) and genuine pip installs (which dedup against a mirror, H21).

**Why this matters despite being "event sourcing".** It reframes the paper's result. The minimal persistent state of a coding agent beyond its conversation is a tiny residual of opaque writes, plus a live-process flag. Fork, migrate and resume all become log operations. It also means the *LLM provider* (which already stores the conversation) could offer resumable sandboxes with no storage service at all.

---

## 5. Skeptic's notes (cross-cutting)

- **Likely already known by name:** speculative scheduling (H1, H32: SpecBox); checkpoint elision (H16, H33: Crab); lazy restore (H9, H10: REAP/FaaSnap/Slacker/eStargz); prebuilt env images (H17: SWE-bench Docker); test impact analysis (H15: testmon, Bazel); zygotes (H31); duty-cycle motivation (H25: TideSand, AgentZip, DSec); event sourcing (H6); Bazel-style remote caching (H19, H14). In each case, the *agent-trace measurement* or the *cross-tenant / state-keyed application* may still be publishable, but the survey track should check for "agent tool call cache", "sandbox-free tool execution" and "trajectory replay checkpoint".
- **Likely false:** H22 (dropping untracked files: repro scripts are re-run); H4 (exec envelope from t=0 metadata at R² ≥ 0.4). H13's content-level convergence is likely low even if path-level is high. H9 may fail at exactly the tail it targets, because pip-installed packages are imported right away.
- **Data caveats:**
  1. No timestamps, so H25 and parts of H18/H30 depend on proxies. Report a sensitivity analysis rather than point claims.
  2. OH truncates long tool outputs, so determinism checks compare on prefixes.
  3. Logged outputs come from the original infra (different hosts, Docker images) while replay uses uv venvs on Kaggle. Cross-checking logged vs replayed outputs is itself an experiment worth reporting (replay fidelity vs the original).
  4. The SWE-rebench Python-only sample biases everything toward small, pip-installable repos. Node/Rust/C++ build caches would change H5/H17/H19 drastically, probably *in favor* of memoization.
- **The biggest single risk to the "sandbox is unnecessary" story:** RL and evaluation workloads at scale run many concurrent rollouts per instance, which *helps* H19/H30. Interactive product use (one user, one agent) has multiplicity 1, which kills H19 and leaves H29/H30/H6. Present results under both regimes.

## 6. One-day execution plan (if picked up)

1. Kaggle job A, logs only (~4 h):
   - H19 (Top 1);
   - H2 coverage;
   - H6 logs-only lower bound;
   - H3/H15/H18/H22/H28/H34/H36 quick stats (all share one pass over OH plus SWEA).
2. Kaggle job B, replay (~10 h, reuses p6):
   - H6 full (Top 5);
   - H24 timing dump;
   - read-only precision audit for H29;
   - strace probe. If ptrace works, also Top 2 Phase B; else move it to GH Actions.
3. GH Actions KVM (2–3 jobs × ≤ 6 h):
   - Top 2 Phase B traces (if Kaggle can't trace);
   - Top 3 latency;
   - Top 4 microbench and calibration run.
4. Local: Top 4 simulator (pure Python, small inputs) and analysis notebooks. No large downloads.
