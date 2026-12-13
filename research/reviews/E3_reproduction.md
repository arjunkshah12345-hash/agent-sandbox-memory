# E3 independent reproduction

Re-derived from `results/e3.jsonl` only (plus `e3/e3.py` field semantics and `research/registry/H2_observational_memo.md`). Did **not** read `analysis/e3_analyze.py`. Script: `analysis/e3_reproduce.py` (stdlib, seeds task=0 / repo=1, 1000 bootstrap resamples).

## Verdict: **PASS**

Observational hit rate 24.9% (correct_norm 99.1%) vs history 4.0% (correct_norm 98.8%); ratio 6.172× (need ≥ 1.5× at equal-or-better correctness; obs correct_norm ≥ 95.0%).

## Headline numbers vs `results/e3_summary.json`

| Metric | Reproduction | Summary | Match |
|---|---:|---:|:---:|
| n_cacheable | 4039 | 4039 | ✓ |
| n_repos | 6 | 6 | ✓ |
| n_tasks | 18 | 18 | ✓ |
| n_runs | 72 | 72 | ✓ |
| obs hit_rate | 0.24907155236444664 | 0.24907155236444664 | ✓ |
| obs hits | 1006 | 1006 | ✓ |
| obs correct_norm | 0.9910536779324056 | 0.9910536779324056 | ✓ |
| obs correct_exact | 0.9880715705765407 | 0.9880715705765407 | ✓ |
| obs correct_writes | 0.9980119284294234 | 0.9980119284294234 | ✓ |
| obs correct_strict_mtime | 0.9860834990059643 | 0.9860834990059643 | ✓ |
| obs hit_rate run | 0.047288932904184205 | 0.047288932904184205 | ✓ |
| obs hit_rate task | 0.17677642980935876 | 0.17677642980935876 | ✓ |
| obs hit_rate repo | 0.02500618965090369 | 0.02500618965090369 | ✓ |
| history hit_rate | 0.040356523892052486 | 0.040356523892052486 | ✓ |
| history correct_norm | 0.9877300613496932 | 0.9877300613496932 | ✓ |
| history_ro hit_rate | 0.05843030453082446 | 0.05843030453082446 | ✓ |
| history_ro correct_norm | 0.9915254237288136 | 0.9915254237288136 | ✓ |
| ratio obs/history | 6.171779141104294 | 6.171779141104294 | ✓ |
| seconds_hit_rate (ok saved) | 0.22709322582466995 | 0.22709322582467006 | ✓ |
| obs CI95 (task bootstrap) | [0.228308, 0.287429] | [0.228947, 0.284102] | ≈ |
| obs CI95 (repo bootstrap) | [0.221731, 0.285342] | [not in summary] | — |
| verdict | PASS | PASS | ✓ |

### Scope detail

| Scope | Hits | Hit rate | correct_norm | Task CI95 | Repo CI95 |
|---|---:|---:|---:|---|---|
| all | 1006 | 0.249072 | 0.991054 | [0.228308, 0.287429] | [0.221731, 0.285342] |
| run | 191 | 0.047289 | 0.989529 | [0.03788, 0.055304] | [0.038966, 0.054887] |
| task | 714 | 0.176776 | 1.000000 | [0.161355, 0.204477] | [0.158677, 0.205483] |
| repo | 101 | 0.025006 | 0.930693 | [0.016077, 0.038331] | [0.017109, 0.036791] |

### Four-way call-type breakdown (requested)

| Type | Calls | Obs hit rate | correct_norm | Seconds hit rate |
|---|---:|---:|---:|---:|
| editor_view | 1201 | 0.4230 | 1.0000 | 0.4095 |
| editor_edit | 671 | 0.0030 | 1.0000 | 0.0000 |
| bash_ro | 745 | 0.1664 | 0.9435 | 0.1445 |
| bash_other_non_ro | 1422 | 0.2616 | 0.9946 | 0.2359 |

`bash_other_non_ro` is further split below by command text (test / install / git / python / other).

### Fine-grained `by_call_type` vs summary

| Type | Ours n | Sum n | Ours obs HR | Sum obs HR | Ours sec HR | Sum sec HR |
|---|---:|---:|---:|---:|---:|---:|
| bash_git | 10 | 10 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| bash_install | 3 | 3 | 0.3333 | 0.3333 | 0.3401 | 0.3401 |
| bash_other | 739 | 732 | 0.1705 | 0.1653 | 0.2388 | 0.2368 |
| bash_python | 144 | 151 | 0.1319 | 0.1589 | 0.1038 | 0.1429 |
| bash_ro | 745 | 745 | 0.1664 | 0.1664 | 0.1445 | 0.1445 |
| bash_test | 526 | 526 | 0.4297 | 0.4297 | 0.2472 | 0.2472 |
| editor_edit | 671 | 671 | 0.0030 | 0.0030 | 0.0000 | 0.0000 |
| editor_view | 1201 | 1201 | 0.4230 | 0.4230 | 0.4095 | 0.4095 |

## Falsification (pre-registered)

- obs/history ratio = **6.1718** (need ≥ 1.5): OK
- obs correct_norm = **0.9911** vs history 0.9877: OK
- obs correct_norm ≥ 95%: OK
- **Overall: PASS**

## Discrepancies vs summary

- Total leaf mismatches walked: **24** (excluding intentional extras / lede).

### Point estimates (should match)

All compared point estimates for overall rates, correctness, seconds_hit_rate, validation_cost, incorrect_obs_hits, counts, baselines, and falsification arithmetic **match** the summary within 1e-9 (aside from call-type / CI items below).

### Bootstrap CIs

Summary CIs are 95% bootstrap intervals over **equal-weight per-task hit rates** (not the pooled call rate). This reproduction uses `random.Random(0)`, 1000 resamples, and `site/build.py` percentile indexing `[boots[int(0.025*n)], boots[int(0.975*n)-1]]`. Exact endpoints are seed-sensitive with only 18 tasks; values are close but not bit-identical to the summary. Repo-clustered CIs (equal-weight per-repo rates, seed=1) are reported here and are **absent** from the summary.

| Quantity | Ours (task) | Summary | Ours (repo) |
|---|---|---|---|
| obs/all | [0.228308, 0.287429] | [0.228947, 0.284102] | [0.221731, 0.285342] |
| obs/run | [0.03788, 0.055304] | [0.038374, 0.056137] | [0.038966, 0.054887] |
| obs/task | [0.161355, 0.204477] | [0.161828, 0.205909] | [0.158677, 0.205483] |
| obs/repo | [0.016077, 0.038331] | [0.015538, 0.039146] | [0.017109, 0.036791] |
| history_all | [0.036065, 0.047936] | [0.035785, 0.047859] | [0.03436, 0.04694] |
| history_ro | [0.052818, 0.068755] | [0.052289, 0.069378] | [0.051468, 0.068032] |

### Call-type taxonomy

Fine-grained subtype counts for `bash_python` / `bash_other` **do not fully match** the summary under any simple rule recovered from command text + `ro` without reading `e3_analyze.py`. Editors, `bash_ro`, `bash_test`, `bash_git`, and `bash_install` counts match (1201 / 671 / 745 / 526 / 10 / 3). Under this script’s rule, `bash_python` = 144 and `bash_other` = 739 vs summary 151 / 732 (Δ = 7 calls; `python -m aqt …` and similar stay in `bash_other` here). Hit-rate columns for those two bins therefore differ; other bins match when counts match.

Leaf mismatches under `by_call_type`: 11 (see table above for rates).

## Method notes

- Denominator: `cacheable` calls only; `kind=="skip"` excluded (matches e3.py interrupts/inputs).
- Observational hit: presence of `obs` on a cacheable call; correctness from `obs.ok_n` / `ok_x` / `ok_w` / `strict`.
- History baselines: presence of `hist` / `hist_ro`; falsification uses **history_all** (TVCache default), as in the summary.
- `seconds_hit_rate`: `sum(obs.saved for ok_n hits) / sum(secs)` over cacheable calls.
- Validation cost percentiles: NumPy `method='lower'` on `t_val`.

Corpus: 6 repos / 18 tasks / 72 runs / 4039 cacheable calls.

