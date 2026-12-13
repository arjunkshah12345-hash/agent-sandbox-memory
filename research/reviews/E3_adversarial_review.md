# E3 / H2 adversarial review — observational tool-call memoization

**Reviewer stance:** hostile OSDI/SOSP PC member trying to falsify the claim.  
**Claim (H2, `research/registry/H2_observational_memo.md`):** observational (strace read-set–validated) keys hit **24.9%** of cacheable calls (95% CI 22.9–28.4%) with **99.1%** normalized output correctness vs **4.0%** for TVCache-style history keys — **6.17×** — over 72 replayed OpenHands runs (6 repos, 18 tasks, 4,039 cacheable calls).  
**Artifacts reviewed:** `e3/e3.py`, `analysis/e3_analyze.py`, `results/e3.jsonl`, `results/e3_summary.json`, `research/lit/tvcache_bunshin_notes.md`, TVCache HTML (arXiv:2602.10986v1).  
**Constraint:** no edits to existing files; numbers recomputed from `results/e3.jsonl` (stdlib analysis, seed-aligned where noted).

---

## Summary verdict

| Venue bar | Verdict | One-line reason |
|-----------|---------|-----------------|
| Top systems / ML venue (OSDI, SOSP, NSDI, ICML oral) | **Reject** | Headline ratio is baseline-gamed; impact on the measured workload is ~1.5 s/run after paying validation; mechanism is classical forward-build memoization with incomplete tracing; evaluation is offline shadow replay of frozen trajectories, not served agents. |
| Serious workshop / short paper (e.g. HotOS, MLSys workshop, agent-infra workshop) | **Weak accept** | Real execution + pre-registered falsification is useful measurement; task-scope reuse over history is real (~3–4× under fairer defs); needs a fair TVCache baseline, online serving study, and soundness fixes before any stronger claim. |

**Pre-registered falsification (H2):** technically **PASS** as written (≥1.5× vs `history_all`, ≥95% norm-correct). That bar is too weak to salvage the paper: a 1.5× threshold against the *worst* TVCache configuration is not a scientific win.

---

## Attack 1 — Baseline fairness

### What the harness implements

History baseline (`e3/e3.py`):

- Key = `(task_id,)` + full sequence of callkeys; `HIST.setdefault` stores first `(norm_hash, exact_hash)`.
- Lookup is **exact** full-prefix match for the current call, not TVCache’s full tool-call **graph** with sandbox fork on partial LPM.
- `history_all`: every call advances the prefix (TVCache’s **default** “everything mutates”).
- `history_ro`: RO classifier skips advancing on `editor:view` and allowlisted bash RO programs (TVCache’s `will_mutate_state()==false` optimization — a **first-class** feature in Appendix B of TVCache, not an obscure variant).

Observational cache is **global across tasks of a repo** (and within a run). History is **per-task** (`iid` in the key). The claimed comparison folds observational **same-run + same-task + cross-task** into one numerator against a history baseline that structurally cannot score cross-task and, in this data, scores **zero same-run hits**.

### Recomputed fairness table (denominator = 4,039 cacheable calls)

| Definition | Hits | Rate | Ratio vs `history_all` (163 / 4.0%) | Ratio vs `history_ro` (236 / 5.8%) |
|------------|------|------|--------------------------------------|-------------------------------------|
| Obs **all** (claimed) | 1006 | **24.9%** | **6.17×** | 4.26× |
| Obs run+task (no cross-task) | 905 | 22.4% | 5.55× | 3.83× |
| Obs **task-scope only** | 714 | **17.7%** | **4.38×** | **3.03×** |
| Obs same-run only | 191 | 4.7% | 1.17× | 0.81× |

**History never hits on run index 0** (0/955). Observational gets **42 same-run hits on run 0 alone**. Comparing “all observational scopes” to history therefore attributes same-run and cross-task reuse to a “vs TVCache” story TVCache never claimed to cover the same way.

### Is it “TVCache as published”?

**Partially, and the gap is material.**

1. TVCache LPM + **sandbox fork** on partial prefix is not implemented; only exact-prefix **output** reuse is. That understates TVCache’s systems value (and can understate its hit/reuse surface on branching rollouts).
2. The paper’s **default** conservative baseline (`history_all`) is what TVCache uses when tools are unannotated. For OpenHands coding tools, TVCache explicitly expects `will_mutate_state` annotations; the authors already report `history_ro` at **5.8%** but headline the **6.17×** against **4.0%**.
3. Same denominator (cacheable calls): **yes** — fair on that axis.
4. Same-run inclusion: observational **yes**; history **effectively no** in this trace set.

**Severity: major (fatal to the 6.17× headline).** Under the fairest single number that still matches “reuse across rollouts of the same task,” observational is **~17.7% vs 5.8% ≈ 3.0×**, not 6.17×. Still passes the weak 1.5× bar; does not support the abstract’s rhetoric.

---

## Attack 2 — Leakage / trivial hits / seconds weighting

### Call-type composition of the 1,006 observational hits

| Type | Calls | Obs hit rate | Share of hits | Seconds-weighted hit rate (type) | Share of **saved** seconds |
|------|------:|-------------:|--------------:|---------------------------------:|---------------------------:|
| `editor_view` | 1201 | 42.3% | **50.5%** | ~41% of ~0.1 s | **~0%** |
| `bash_test` | 526 | 43.0% | 22.5% | 24.7% | 27.8% |
| `bash_ro` | 745 | 16.6% | 12.3% | 14.4% | 6.1% |
| `bash_other` | 732 | 16.5% | 12.0% | 23.7% | **59.5%** |
| `bash_python` | 151 | 15.9% | 2.4% | 14.3% | 3.3% |
| `bash_install` | 3 | 33.3% | 0.1% | 34.0% | 3.2% |
| `editor_edit` | 671 | 0.3% | 0.2% | 0 | 0 |
| `bash_git` | 10 | 0 | 0 | 0 | 0 |

- **Trivial / near-free hits** (`editor_view` + `bash_ro`): **632 / 1006 = 62.8%** of hits.
- **“Valuable”** (`bash_test` + `bash_python` + `bash_install`): **251 / 1006 = 25.0%** of hits → **6.2% of all cacheable calls**.
- Among valuable calls only, obs hit rate is **36.9%** (hist **2.5%**) — the interesting signal, buried under editor views in the headline count rate.
- **Median `nread` among hits = 1**; **50.7% of hits have `nread ≤ 2`**. That is almost entirely single-file `editor_view` — content-addressed file memoization, not deep dependency tracking.

### Seconds concentration (fatal to “25% reusable work” narrative)

- Claimed seconds-weighted rate **22.7%** (recomputed: saved 104.5 s / 460.4 s cacheable) — **confirmed**.
- **Top 14 hit instances = 50% of all saved seconds**; top 20 = **58%**.
- **`find … -exec grep` style hits: 17 hits → 38.5 s = 36.8% of all savings.**
- Top 5 **tasks** = 50% of savings; two repos (keras-cv, Sceptre) = **62%** of savings.
- Mean **cacheable** exec time per run: **6.4 s** (median 3.8 s). Mean **saved** per run if served: **1.45 s** (median 0.65 s).

So the seconds-weighted 22.7% is **not** “a quarter of agent work is reusable” in a robust sense; it is “a handful of expensive `find|grep` / pytest invocations dominate a short wall-clock budget.”

**Severity: major** for count-based 24.9%; **major** for interpreting 22.7% seconds as broadly valuable.

---

## Attack 3 — Correctness definition

### Metrics (recomputed; matches summary)

| Criterion | Rate among 1006 obs hits |
|-----------|--------------------------|
| `ok_n` (normalized output) | **99.11%** (997/1006) |
| `ok_x` (exact output) | **98.81%** (994/1006) |
| `ok_w` (write-effect snap) | **99.80%** (1004/1006) |
| `strict` mtime meta | **98.61%** (992/1006) |

Norm-pass / exact-fail: **3** (all same-run Sceptre pytest / python helpers — timing noise swallowed by `NORM`).  
Exact-pass / norm-fail: **0**.

### Normalizer leniency (`e3.py` `NORM`)

The normalizer erases: hex addresses, many timings (`ms|sec|seconds|s`), `/tmp/…`, datetimes, PIDs, 32–64 hex “HASH”, pip build dirs, localhost ports, etc.

- **Too lenient for benchmarks / pytest verbose timing** — the three norm-only successes are exactly this.
- **Not lenient enough to hide the 9 incorrect hits** (short git hashes are &lt;32 chars, so `git log --oneline` still fails `ok_n`).
- Primary falsification metric is **`ok_n`**, so write-mismatched hits that still match normalized stdout count as “correct.”

### Every incorrect observational hit (n=9) — root-cause categories

| # | Task / run / ci | Scope | Command | Category |
|---|-----------------|-------|---------|----------|
| 1–2 | anchore-cli-101 r2 c23; -107 r0 c16 | **repo** | `git log --oneline -10` | **Incomplete `.git` observation** (mmap’d packs not in `SYSCALLS`) + **cross-task base_commit** — lucky validation, wrong history text |
| 3 | anchore-cli-107 r1 c8 | repo | `grep -r "delete" … \| grep -i image` | Cross-task content drift with incomplete / order-sensitive pipeline deps |
| 4–5 | sceptre-1249 r0 c58, c64 | **run** | `python reproduce_issue.py` / `debug_issue.py` | **Read set matched including strict mtimes** (`strict=true`) but output differed — **nondeterminism or missed inputs** (`/proc` ignored; no `PYTHONHASHSEED`; env/time). Smoking gun against “observational ⇒ sound.” |
| 6–9 | sceptre / optimade / aqtinstall | repo | `find tests … \| head -10` / `ls tests/` | **Dir fingerprint = sorted listing**, but **command output depends on readdir / find visit order** (esp. `head -10`) — semantic mismatch between validation predicate and program I/O |

**Write-effect failures counted as norm-correct:**

1. `pytest tests/test_resolvers/ -v` (sceptre-1249 r0 c7): `ok_n=True`, `ok_x=False`, `ok_w=False`, `nwrite=3`.
2. `pip install requests-mock hvac` (chaostoolkit-lib-93 r3 c5): `ok_n=True`, `ok_x=True`, `ok_w=False`, `nwrite=6`.

Serving either would skip real FS mutations while reporting “correct” under the headline metric.

### Would incorrect hits change agent behavior?

- **Yes for git log / grep / ls / find|head:** agents condition next edits on these listings; wrong tree listings or commit SHAs are classic failure modes.
- **Yes for reproduce/debug scripts** when outputs disagree under a matched read set — that is exactly silent corruption.
- Absolute incorrect seconds are tiny (**0.89 s** total), but **corruption severity ≠ duration**.

**Severity: major** for soundness/correctness claims; **minor** for the numerical 99.1% (the rate is high; the definition and the 9 failures are the issue).

---

## Attack 4 — Read-set soundness

Documented / coded gaps in `e3/e3.py`:

| Gap | Code evidence | Consequence |
|-----|---------------|-------------|
| **No `mmap` / `mmap2` in `SYSCALLS`** | line ~92 | `git` pack access, many native readers invisible → false hits (#1–2) |
| **`/proc`, `/sys`, `/dev` ignored** | `IGNORE_PREFIX` | Python runtime, clocks, meminfo omitted by design |
| **`__pycache__`, `.pytest_cache`, … ignored** | `IGNORE_RE` | Regenerable caches assumed irrelevant; write checks still apply but deps incomplete |
| **Post-exec `observe()` for cache insert** | after `run_bash` / `run_editor` | Values recorded **after** execution; paths under write set dropped — OK for pure readers, fragile for TOCTOU / self-deps (`unsafe_rw` gate helps but is blunt) |
| **Dir kind = sorted `listdir` hash** | `observe()` | Set equality ≠ traversal-order–sensitive tools |
| **Network → uncacheable** | `connect` non-loopback | Only **34** uncacheable/`net` among 4073 executed; almost all “cacheable” — does **not** mean agents lack network in the wild; this corpus is filtered |
| **Empty trace forced uncacheable** | `traced_ok` | Good; does not fix partial traces |

**Lucky agreements:** any hit whose true dependency set is a strict superset of the traced set and whose missing inputs happened to match is observationally lucky. The **strict-matched same-run python failures** show the opposite failure mode (matched set, divergent output). Cross-task `git log` shows matched-enough sets with wrong outputs.

**Severity: fatal** to any claim of “memoization with correctness guarantees”; **major** to the empirical 99.1% as evidence of soundness (it is evidence of **correlation**, not of a proof obligation discharged by the tracer).

---

## Attack 5 — Shadow-mode artifacts

1. **Every call executes regardless** — ground truth for validation is good science; it is **not** a serving experiment. Agent policy never sees cached outputs, so trajectory distribution cannot shift (TVCache’s actual setting).
2. **Cache values are post-execution outputs + post-execution read fingerprints** — for read-only paths this approximates pre-state; for anything that races with writers or reads its own writes, the harness drops write-touched paths and may refuse (`unsafe_rw`). Residual bias: entry reflects FS **after** the producer ran, while lookup validates **before** the consumer runs — correct only if no concurrent mutation (single-threaded replay: OK) and producer didn’t leave soft state outside the file read set (env, mounts, caches: not OK).
3. **Read-after-write within a call:** explicitly dropped from the dependency key (`if q in writes: return` in `rec`). That is necessary to avoid self-keys, but means a call that writes then reads its write contributes **no** dep on that path — fine for purity, wrong if later validation should care about intermediate files another process sees.
4. **Cross-task hits with different `base_commit`:** OBS is not keyed by commit; safety relies entirely on read-set equality. Repo-scope correctness is **93.1%** (94/101) — **the only scope below the 95% falsification line**. Cross-task reuse is both a claimed feature and the **dirtiest** bucket.

**Severity: major** (evaluation design vs deployment claim); cross-task dirtiness **major**.

---

## Attack 6 — Generality & statistics

### External validity

- **6 repos / 18 tasks / 1 agent framework (OpenHands) / Python pip-installable SWE-rebench subset** with `MAX_CALLS=120` truncation.
- Trajectories are **archived**, not live agents under cache feedback.
- Tool times are tiny vs LLM time; TVCache’s motivating regime (multi-second/minute tools idling GPUs) is **barely present** (p99 call ≈ 1.4 s; 13 calls ≥ 5 s).

### Bootstrap CI

Claimed CI **[22.9%, 28.4%]** is bootstrap over **per-task hit rates** (equal task weight). Recomputed: mean task rate **25.5%** (≠ pooled **24.9%**); task bootstrap ≈ **[22.9%, 28.5%]** — matches.

**Repo-clustered:**

| Method | 95% interval |
|--------|--------------|
| Bootstrap of 6 repo rates (equal weight) | **[0.221, 0.285]** |
| Cluster bootstrap resampling repos, pooled rate | **[0.220, 0.281]** |

CI width barely moves — **not** because power is great, but because repo rates are homogeneous (**20.6–31.3%**). With **n_repo=6**, cluster inference is theater: one unusual repo class (e.g. JS monorepo, GPU tests, network-heavy tools) would dominate.

**Severity: major** for generality; **minor** for the reported CI arithmetic (it is what it claims to be, and is the wrong object for deployment claims).

---

## Attack 7 — Novelty

### Classical systems (mechanism twins)

This is **forward / observational build memoization**:

- **Vesta** — Heydon, Levin, Yu, PLDI 2000, “Caching function calls using precise dependencies” — https://dl.acm.org/doi/abs/10.1145/349299.349341  
- **Rattle** — Spall et al., OOPSLA 2020, “Build scripts with perfect dependencies” (syscall-traced deps) — https://dl.acm.org/doi/abs/10.1145/3428237  
- Related: Memoize, Fabricate, **Riker** (ATC 2022), **Bazel remote caching** (action input Merkle trees) — https://bazel.build/remote/caching  

Applying that key to `(command, cwd, env)` agent tool calls is an **application paper**, not a new caching theory.

### Agent-infrastructure search (this review)

Queries: `tool call cache read set`, `dependency-tracked tool caching agents`, `content-addressed tool results agent RL`, `strace agent sandbox cache`, plus arXiv FS-fingerprint / agent cache searches.

**Closest agent-side hits (none are full strace observational memoization of bash, but several puncture “nobody thought about deps”):**

| Work | URL | Relevance |
|------|-----|-----------|
| **TVCache** | https://arxiv.org/abs/2602.10986 | History/LPM tool-value cache; default vs annotated-stateless baselines; the direct baseline |
| **BunshinRL** | https://arxiv.org/abs/2611.10453 | Workspace fork + history signature; no read-set keys |
| **Hierarchical Caching for Agentic Workflows** | https://www.mdpi.com/2504-4990/8/2/30 | Tool-level cache + **declared** `reads_from`/`writes_to` dependency invalidation (static graph, not strace) |
| **S-Bus** | https://arxiv.org/html/2605.17076 | Automatic **read-set reconstruction** for multi-agent coordination (HTTP DeliveryLog) — read sets for agents exist as a published idea |
| **PyPI `readset`** | https://pypi.org/project/readset/ | Snapshot isolation via validating writes against what was read |
| **DSec** (notes in lit) | arXiv:2609.22978 | Earlier pipeline **replayed command logs reusing recorded results**; later abandoned — industry already tried result reuse |
| **tool-result-cache** (crates.io) | https://crates.io/crates/tool-result-cache | Args-only content-addressed tool LRU (unsound for stateful tools; shows commodity demand) |
| **CacheRL** | https://arxiv.org/pdf/2606.14179 | Cached rollouts for RL (different keying problem) |

**Fair novelty residual:** empirically measuring **strace-validated observational keys vs TVCache history keys on real SWE coding-agent traces**, with shadow correctness. That is a **delta over TVCache**, not over Vesta/Rattle. Selling it as a new memoization principle is overclaim.

**Severity: major** for top-venue novelty; **minor** for a workshop “first measurement on agents” framing.

---

## Attack 8 — Practical impact

| Quantity | Value |
|----------|------:|
| Total cacheable exec time | 460.4 s |
| Total setup time | **561.6 s** |
| Obs savings if all `ok_n` hits served | 104.5 s |
| Total validation cost (`t_val`) | **104.3 s** |
| **Naive net (save − validate)** | **≈ +0.2 s** over entire E3 |
| Mean save / run | **1.45 s** |
| Mean cacheable exec / run | 6.4 s |
| Mean all-tool exec / run | 10.8 s |

- **Product coding agents:** tool time here is noise next to model latency; saving ~1–2 s/run of shell does not move UX. Editor views are free already.
- **RL post-training (TVCache’s regime):** task-scope **17.7%** and ordinal warm-up (run0 **11.2%** → run3 **34.7%**) are the plausible win — **if** tools are expensive and GPUs block on them. This corpus does not instantiate that cost model. Validation that costs as much as savings, done on every call by rehashing read sets, needs a cheaper fingerprint (mtime/inode generation, FS watchers, build-style Merkle) before systems impact is credible.
- Mutating hits with `ok_w=False` show serving is not “just return stdout.”

**Severity: fatal** to “systems impact” on this evidence; **major** to RL-cost claims without a GPU-idle end-to-end experiment.

---

## Numbered flaw list

1. **[fatal]** Headline **6.17×** compares multi-scope observational hits to a deliberately weak TVCache configuration (`history_all`) and includes same-run/cross-task reuse history cannot match; fairer ratios are **~3.0–4.4×**. Evidence: §Attack 1 table; TVCache Appendix B `will_mutate_state`.

2. **[fatal]** On this workload, **validation cost ≈ claimed savings** (104.3 vs 104.5 s); mean save **1.45 s/run**; setup **>** tool exec. No demonstrated systems win. Evidence: §Attack 8.

3. **[fatal]** Tracer is **unsound** for the paper’s correctness story: no mmap; `/proc` ignored; dir set-hash vs order-sensitive commands; 2 same-run hits with **`strict=true` and wrong output**. Evidence: incorrect hit table; `SYSCALLS` / `IGNORE_*`.

4. **[major]** **62.8%** of hits are trivial `editor_view`/`bash_ro`; **50.5%** are editor views with **~0 saved seconds**; seconds mass is **14 heavy calls / 2 repos**. Count-based 24.9% overstates reusable *work*. Evidence: §Attack 2.

5. **[major]** Primary correctness metric **`ok_n` counts write-divergent hits as correct**; normalizer erases timings that matter for tests. Evidence: 2 `ok_w=False` & `ok_n=True`; 3 norm-only passes.

6. **[major]** **Shadow offline replay ≠ serving**; no policy feedback, no GPU-blocked RL loop, OpenHands/Python/SWE-rebench only. Evidence: harness design; call-time distribution.

7. **[major]** **Novelty** is Vesta/Rattle/Bazel applied to agent argv; agent lit already has declared-dep caches and history caches. Evidence: §Attack 7 URLs.

8. **[major]** Cross-task scope is **93.1%** norm-correct — fails the paper’s own 95% ethos if reported as a feature. Evidence: `by_scope.repo` in summary / recomputation.

9. **[minor]** CI over tasks equal-weights tasks; pooled rate ≠ mean task rate (24.9 vs 25.5); n=6 repos makes cluster CIs decorative.

10. **[minor]** `MAX_CALLS=120`, pip-only install filter, and RO heuristic (`is_ro`) are unanalyzed selection effects on both arms.

11. **[minor]** History baseline is exact-prefix dict, not full TVCache TCG+fork — residual baseline mismatch in both directions.

12. **[minor]** Pre-registered 1.5× / 95% bar is too weak; PASS does not imply publishable.

---

## Exact additional experiments required

1. **Fair TVCache baseline suite (mandatory):** (a) `history_all`, (b) `history_ro` with TVCache-faithful `will_mutate_state` for OpenHands tools, (c) TCG longest-prefix **with** optional sandbox snapshot/fork on partial match. Report ratios for **task-scope only** and **all-scopes** separately; never headline all-scopes vs (a) alone.

2. **Online serving A/B:** actually return cached outputs to a live agent (and to an RL rollout worker). Measure task success, reward, KL to uncached policy, and end-to-end wall time including model time.

3. **Soundness stress:** (a) add `mmap`/`mmap2` (or eBPF file probes); (b) fix order-sensitive commands (forbid caching `find|head` without sorting, or record traversal); (c) pin `PYTHONHASHSEED`/clock; (d) report exact, write-effect, and “behaviorally served” correctness with mutating hits gated on `ok_w`.

4. **Cost model that matches the claim:** workloads with multi-second/minute tools (Terminal-Bench, GPU tests, heavy installs) + GPU idle accounting like TVCache; compare net save after fingerprinting cost with incremental FS digests, not full rehash every call.

5. **Ablate hit value:** report hit rates excluding `editor_view`; seconds-weighted rates with top-k call jackknife; valuable-only (test/python/install) as a first-class metric.

6. **Broader generality:** ≥1 non-Python ecosystem, ≥1 non-OpenHands scaffold, live (not only SWE-rebench) trajectories; cluster inference by repo with more than 6 repos or hierarchical bootstrap.

7. **Cross-task protocol:** either disable cross-task by default or key by `base_commit` + image digest; publish repo-scope correctness as a **risk**, not a win, until ≥99.9% under strengthened tracing.

---

## Assumptions for the authors to review

- Recomputations used only `results/e3.jsonl` as shipped; Kaggle harness was not re-run.
- TVCache semantics taken from arXiv HTML 2602.10986v1 + authors’ notes file.
- “Valuable” = test/python/install heuristic in `analysis/e3_analyze.py` `ctype()` — same as the paper’s own taxonomy.
- Novelty search is best-effort web/arxiv (2026-12-13); absence of an exact strace-agent-memoization paper is not proof of absence.

---

## Bottom line

H2’s pre-reg **numerically passes**. As a top-venue contribution the result is **not credible as stated**: the 6.17× ratio is an artifact of baseline and scope choices; a large fraction of hits are free file views; the seconds win is jackknifed by a few commands and canceled by validation cost; the tracer does not underwrite the correctness rhetoric; the idea is classical build caching pointed at agent argv. **Workshop measurement paper: weak accept after fair baselines and honesty about scope.** **OSDI/SOSP/ICML: reject.**
