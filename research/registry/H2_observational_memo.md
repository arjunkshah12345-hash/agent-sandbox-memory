# H2 — Observational (read-set-validated) memoization of agent tool calls
Pre-registered 2026-12-13, after H1 was found to be anticipated by TVCache (ICML'26, arXiv 2602.10986)
and BunshinRL (arXiv 2611.10453), both of which key results on exact tool-call history.

## Hypothesis
A tool call's output (and file effects) is determined by the *contents of what it observes*
(files read, directories listed, paths probed, binaries executed) plus its command, cwd and env,
not by the agent's history. Validating a cached entry against the current values of its recorded
read set ("observational key", the technique of forward/dependency-tracking build systems such
as Vesta and Rattle) will:
  (a) find substantially more reusable results than history-prefix keys (TVCache), because hits
      survive unrelated edits, reordering, and divergent histories;
  (b) enable reuse within a single run and across different tasks of the same repository, which
      history keys structurally cannot;
  (c) remain correct (output equality) at a rate no worse than history keys.

## Method (E3, real execution, Kaggle CPU containers)
- Tasks from SWE-rebench with OpenHands trajectories; repositories with >= 3 eligible tasks, >= 4 runs
  per task. Each run's recorded tool calls are executed for real in a fresh copy of its task's base
  environment, every bash call under strace (file, dir, exec, connect syscalls).
- Shadow evaluation: before executing each call, look up cached entries with the same
  (command, cwd, env) and validate each entry's read set against the live filesystem. The call is
  then executed regardless, giving ground truth for every would-be hit.
- Scopes reported separately: same run, other runs of the same task, other tasks of the same repo.
- Baselines on the same calls: TVCache-style history key (all calls treated as mutating, its default)
  and history key with provably read-only calls skipped.
- Correctness: output equal after the p6 normalizer, exact output equal, and file-effect equality
  (contents of every path the call wrote).
- Calls that open a non-loopback network connection, time out, or leave processes are uncacheable.

## Metrics
Hit rate over sandbox calls and over execution seconds; correctness of hits; validation cost;
95% bootstrap CIs over tasks.

## Falsification
H2 is rejected if the observational key's hit rate is not at least 1.5x the history key's at equal or
better correctness, or if observational hits are < 95% output-correct after normalization.
