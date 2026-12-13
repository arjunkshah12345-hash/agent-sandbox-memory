# N1 — H1 (history-keyed cross-agent memoization) is anticipated by prior work

**Status:** abandoned as a contribution on 2026-12-13, before its experiment finished.

H1 (research/registry/H1_memoization.md) proposed answering an agent's tool call from a cache when
another run of the same task has issued the same call after the same sequence of state-mutating calls.
A targeted adversarial search found this exact mechanism published:

- **TVCache** (Kumar et al., ICML 2026, arXiv 2602.10986): a tree of tool-call histories with
  longest-prefix matching; "a hit occurs only when the agent's full tool history matches a previously
  executed sequence"; per-node sandbox snapshots for partial matches. Hit rates 14–33% on
  terminal-bench / SkyRL-SQL, up to ~70% on EgoSchema; reported reward curves unchanged.
- **BunshinRL** (arXiv 2611.10453): tool-call-prefix caching plus whole-workspace forking for agentic RL.
- **tvcache-rust** (open source) implements the same key.

What remains of H1 is measurement only: q1 still computes the history-keyed hit rate and the
cross-run output agreement on 147k public trajectories. That is reported as an empirical
characterisation (an independent, larger-scale estimate), not as a new mechanism.

**What the search exposed:** TVCache and BunshinRL key on *history*, track no read sets, do not reuse
across tasks, and do not measure output determinism (verified from full text, see
research/lit/tvcache_bunshin_notes.md). That gap became H2.
