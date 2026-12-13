# Full-text notes: TVCache and BunshinRL (read 2026-12-13)

TVCache (arXiv 2602.10986v1, ICML 2026). Verbatim sections read through §4.3; later sections via extracted summary.
- Key: tool-call history; node = (tool+args, result, optional snapshot); longest-prefix match.
- "A naive hashtable-based cache could include the full sandbox state in each cache key... the memory
  overhead ... is prohibitive." Stateless (args-only) keys rejected as returning stale values.
- No read-set / dependency tracking; reuse scoped per task (shared across rollouts and iterations).
- Assumes outputs depend only on state + args; no determinism measurement.
- Hit rates: terminal-bench 14.2–25.3% avg; SkyRL-SQL 33.1% avg; EgoSchema up to 73.9%. Median per-call speedup up to 6.9x.

BunshinRL (arXiv 2611.10453v2). Verbatim §1–§5.2.
- Key: task + workspace + tool-call signature prefix ("identical arguments alone are insufficient").
- Whole-workspace forking (CRIU, btrfs, overlayfs); memory dedup across workspaces; speculation.
- No dependency keys; no cross-task reuse; nondeterminism acknowledged, not measured.
- Workloads: OSWorld, WebArena. Peak memory -43%, rollout latency -23% (abstract).
