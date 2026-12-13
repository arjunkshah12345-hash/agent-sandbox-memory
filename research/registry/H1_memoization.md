# H1 — Cross-agent execution memoization (pre-registered 2026-12-13, before any q1 run)

## Hypothesis
When multiple agent runs attempt the same task from the same base image, a substantial
fraction of their sandbox-requiring tool calls are issued at a sandbox state some other
run has already reached. For those calls the result is already known, so the call can be
answered without executing it (no VM, no exec).

## Definitions (fixed before running)
- **Sandbox call:** any tool call that touches the sandbox (OpenHands: execute_bash,
  str_replace_editor; SWE-agent: every parsed action except submit). think/finish/task_tracker excluded.
- **State key:** (instance_id, ordered list of every preceding *potentially-mutating* call, cwd token).
  Potentially-mutating = every file write, and every shell command that is NOT fully composed of
  allow-listed read-only programs with no output redirection. This is conservative: a python
  script that writes nothing still changes the key.
- **Call key:** (state key, exact call arguments).
- **Hit:** the call key was produced earlier by a *different* run of the same instance.
- **Correct hit:** the recorded tool output equals the first recorded output for that call key,
  after a fixed normalizer (timings, hex addresses, /tmp paths, dates, PIDs, durations).
- **Exact-correct hit:** recorded outputs are byte-identical with no normalization.

## Splits
Instances are split by sha1(instance_id) parity into DEV (even) and EVAL (odd). The normalizer
and classifier are only inspected on DEV. EVAL numbers are reported once.

## Metrics
1. Hit rate over sandbox calls, overall and per category (file read / file write / read-only shell / other shell).
2. Correctness of hits (normalized and exact) — the empirical determinism of agent tool calls.
3. Scaling: hit rate vs. number of concurrent rollouts k per task (k = 2,4,8,16,32), averaged
   over instances with >= 32 runs, 10 random draws each; bootstrap 95% CIs over instances.

## Falsification
H1 is rejected if, at k = 8, fewer than 10% of sandbox calls hit, or if fewer than 90% of
hits are correct under normalization (memoization would be unsafe).

## Known threats
- Trajectories in a dataset may be generated with temperature > 0 from one model, which favours
  shared prefixes; we report per-framework and per-model where available.
- Output equality in logs is necessary, not sufficient, for state equivalence after a mutating call.
