# q1 findings — workload characterization & history-keyed memoization

Empirical characterization only. H1-as-mechanism was anticipated by TVCache
(see `research/negative/N1_history_memoization_anticipated.md`).
Pre-registration: `research/registry/H1_memoization.md`.

## Lede

Across 147,110 public agent trajectories on 9,897 tasks (openhands + sweagent), history-keyed cross-run memoization was measured as an empirical characterization only (H1 abandoned as a contribution; see N1 / TVCache). openhands: 67,074 runs / 6,306 tasks, 94.4% of calls touch the sandbox, of which 68.0% are editor view/edit or read-only shell; sweagent: 80,036 runs / 3,591 tasks, 100.0% of calls touch the sandbox, of which 77.1% are editor view/edit or read-only shell. Held-out eval: openhands eval hit rate 9.8% (197,670/2,011,551), 94.9% correct under normalization / 90.4% exact; sweagent eval hit rate 14.9% (150,306/1,010,991), 85.5% correct under normalization / 85.3% exact. Scaling: openhands k=8 on 5 tasks with ≥32 runs: hit 11.9% (95% CI 6.9%–17.0%), correct_norm 95.2%; sweagent k=8 on 963 tasks with ≥32 runs: hit 14.4% (95% CI 13.9%–14.9%), correct_norm 91.7%. Determinism among hits: openhands: 9.6% of hits disagree exactly (5.1% after normalization); sweagent: 14.7% of hits disagree exactly (14.5% after normalization).

## Taxonomy (per framework)

| framework | runs | tasks | sandbox/VM share | light (view/edit/ro) of sandbox | heavy shell of sandbox |
|---|---:|---:|---:|---:|---:|
| openhands | 67,074 | 6,306 | 94.4% | 68.0% | 32.0% |
| sweagent | 80,036 | 3,591 | 100.0% | 77.1% | 22.9% |

Call-kind shares of all calls:

| framework | file_r | file_w | sh_ro | sh_mut | none |
|---|---:|---:|---:|---:|---:|
| openhands | 26.1% | 16.7% | 21.4% | 30.2% | 5.6% |
| sweagent | 35.1% | 34.2% | 7.7% | 22.9% | 0.0% |

Category counts (from q1 `categories`):

- **openhands**: view=1,107,607 (26.1%), ro=911,183 (21.4%), edit=711,417 (16.7%), python=611,930 (14.4%), test=478,322 (11.3%), meta=236,977 (5.6%), other=91,210 (2.1%), fs=56,030 (1.3%), install=23,966 (0.6%), git=12,344 (0.3%), input=8,711 (0.2%), interrupt=10 (0.0%)
- **sweagent**: view=714,741 (35.1%), edit=695,988 (34.2%), python=266,667 (13.1%), ro=156,818 (7.7%), other=117,012 (5.8%), fs=58,287 (2.9%), test=10,213 (0.5%), install=8,185 (0.4%), git=5,649 (0.3%), meta=924 (0.0%)

## Runs per task

| framework | mean | p50 | max |
|---|---:|---:|---:|
| openhands | 10.64 | 10 | 34 |
| sweagent | 22.29 | 16 | 125 |

Full per-task multiplicity is not in `q1.json` (only mean/p50/max), so
power-law / lognormal GOF on runs-per-task is **not possible** from this artifact.

## Steps / mutating fraction / states

- **openhands**: mut_frac p10/p50/p90 = 0.36619718309859156/0.5/0.632183908045977; states_per_run p50/p90 = 29/46
- **sweagent**: mut_frac p10/p50/p90 = 0.14285714285714285/0.5833333333333334/0.9074074074074074; states_per_run p50/p90 = 9/34

## History-keyed hit rates (DEV vs EVAL)

| split | kind | calls | hits | hit_rate | correct_norm | correct_exact |
|---|---|---:|---:|---:|---:|---:|
| openhands/dev | all | 2,001,179 | 196,459 | 9.82% | 95.10% | 90.46% |
| openhands/dev | file_r | 552,594 | 129,038 | 23.35% | 99.81% | 99.81% |
| openhands/dev | file_w | 354,571 | 206 | 0.06% | 100.00% | 100.00% |
| openhands/dev | sh_ro | 456,891 | 33,223 | 7.27% | 91.14% | 88.65% |
| openhands/dev | sh_mut | 637,123 | 33,992 | 5.34% | 81.05% | 56.66% |
| openhands/eval | all | 2,011,551 | 197,670 | 9.83% | 94.90% | 90.37% |
| openhands/eval | file_r | 555,013 | 128,774 | 23.20% | 99.82% | 99.82% |
| openhands/eval | file_w | 356,846 | 209 | 0.06% | 100.00% | 100.00% |
| openhands/eval | sh_ro | 454,292 | 33,498 | 7.37% | 90.63% | 88.26% |
| openhands/eval | sh_mut | 645,400 | 35,189 | 5.45% | 80.93% | 57.76% |
| sweagent/dev | all | 1,022,569 | 157,614 | 15.41% | 83.58% | 83.07% |
| sweagent/dev | file_r | 365,530 | 95,999 | 26.26% | 78.25% | 78.25% |
| sweagent/dev | file_w | 343,583 | 34,371 | 10.00% | 98.88% | 98.88% |
| sweagent/dev | sh_ro | 78,094 | 13,652 | 17.48% | 78.73% | 78.17% |
| sweagent/dev | sh_mut | 235,362 | 13,592 | 5.77% | 87.39% | 82.08% |
| sweagent/eval | all | 1,010,991 | 150,306 | 14.87% | 85.51% | 85.29% |
| sweagent/eval | file_r | 349,211 | 87,447 | 25.04% | 80.62% | 80.62% |
| sweagent/eval | file_w | 352,405 | 36,874 | 10.46% | 98.95% | 98.95% |
| sweagent/eval | sh_ro | 78,724 | 13,019 | 16.54% | 77.33% | 77.32% |
| sweagent/eval | sh_mut | 230,651 | 12,966 | 5.62% | 88.50% | 85.96% |

## Determinism (among hits): outputs that differ

| split | kind | hits | differ_exact | differ_norm |
|---|---|---:|---:|---:|
| openhands/dev | all | 196,459 | 9.54% | 4.90% |
| openhands/dev | file_r | 129,038 | 0.19% | 0.19% |
| openhands/dev | file_w | 206 | 0.00% | 0.00% |
| openhands/dev | sh_mut | 33,992 | 43.34% | 18.95% |
| openhands/dev | sh_ro | 33,223 | 11.35% | 8.86% |
| openhands/eval | all | 197,670 | 9.63% | 5.10% |
| openhands/eval | file_r | 128,774 | 0.18% | 0.18% |
| openhands/eval | file_w | 209 | 0.00% | 0.00% |
| openhands/eval | sh_mut | 35,189 | 42.24% | 19.07% |
| openhands/eval | sh_ro | 33,498 | 11.74% | 9.37% |
| sweagent/dev | all | 157,614 | 16.93% | 16.42% |
| sweagent/dev | file_r | 95,999 | 21.75% | 21.75% |
| sweagent/dev | file_w | 34,371 | 1.12% | 1.12% |
| sweagent/dev | sh_mut | 13,592 | 17.92% | 12.61% |
| sweagent/dev | sh_ro | 13,652 | 21.83% | 21.27% |
| sweagent/eval | all | 150,306 | 14.71% | 14.49% |
| sweagent/eval | file_r | 87,447 | 19.38% | 19.38% |
| sweagent/eval | file_w | 36,874 | 1.05% | 1.05% |
| sweagent/eval | sh_mut | 12,966 | 14.04% | 11.50% |
| sweagent/eval | sh_ro | 13,019 | 22.68% | 22.67% |

## Scaling: hit rate vs k rollouts (instances with ≥32 runs)

| framework | n_instances | k | hit_rate | ci95_lo | ci95_hi | correct_norm |
|---|---:|---:|---:|---:|---:|---:|
| openhands | 5 | 2 | 5.05% | 2.55% | 7.64% | 95.80% |
| openhands | 5 | 4 | 9.14% | 4.95% | 13.34% | 94.37% |
| openhands | 5 | 8 | 11.87% | 6.90% | 17.03% | 95.16% |
| openhands | 5 | 16 | 15.14% | 9.00% | 21.27% | 94.51% |
| openhands | 5 | 32 | 17.76% | 10.98% | 24.54% | 94.15% |
| sweagent | 963 | 2 | 5.65% | 5.42% | 5.91% | 94.81% |
| sweagent | 963 | 4 | 10.43% | 10.00% | 10.80% | 93.30% |
| sweagent | 963 | 8 | 14.40% | 13.94% | 14.89% | 91.70% |
| sweagent | 963 | 16 | 18.02% | 17.43% | 18.60% | 90.25% |
| sweagent | 963 | 32 | 21.27% | 20.60% | 22.01% | 89.26% |

## Distribution checks (exploratory)

### openhands

- **steps_per_run_lognormal**: `{"accepted": false, "caveat": "KS p-value ignores parameter estimation; exploratory only.", "fit": null, "ks": 0.12828, "n": 67074, "p_approx": 0.0, "params": {"mu": 4.051696, "sigma": 0.306228}}`
- **steps_per_run_powerlaw**: `{"accepted": false, "caveat": "xmin=median (not Clauset); KS ignores estimation; exploratory only.", "fit": null, "ks": 0.338567, "n_all": 67074, "n_tail": 44263, "p_approx": 0.0, "params": {"alpha": 5.540438, "xmin": 55.0}}`
- **runs_per_task**: `{"fit": null, "reason": "q1.json exports only mean/p50/max for runs_per_instance; full multiplicity histogram absent"}`

### sweagent

- **steps_per_run_lognormal**: `{"accepted": false, "caveat": "KS p-value ignores parameter estimation; exploratory only.", "fit": null, "ks": 0.186143, "n": 80036, "p_approx": 0.0, "params": {"mu": 2.841912, "sigma": 0.8916}}`
- **steps_per_run_powerlaw**: `{"accepted": false, "caveat": "xmin=median (not Clauset); KS ignores estimation; exploratory only.", "fit": null, "ks": 0.42979, "n_all": 80036, "n_tail": 59692, "p_approx": 0.0, "params": {"alpha": 2.80535, "xmin": 15.0}}`
- **runs_per_task**: `{"fit": null, "reason": "q1.json exports only mean/p50/max for runs_per_instance; full multiplicity histogram absent"}`

## Exploratory surprises (not pre-registered)

- openhands EVAL: file_w hit_rate 0.06% ≈0 while file_r is 23.20% — edits almost never collide at a shared history key (only 209 hits / 356,846 calls).
- openhands EVAL: sh_mut exact correctness 57.76% vs normalized 80.93% — large normalizer gap on mutating shell.
- openhands EVAL full-corpus hit_rate 9.83% < 10% (pre-registered k=8 falsification threshold); scaling subset may still clear it.
- openhands scaling: only 5 instances with ≥32 runs — bootstrap CIs are wide; treat the k-curve as fragile.
- openhands scaling k=8: 95% CI [6.90%, 17.03%] straddles the 10% falsification threshold (point estimate 11.87%).
- sweagent EVAL: correct_norm 85.51% < 90% pre-registered safety bar (H1 falsification criterion); memoization would be unsafe even when keys hit.
- sweagent EVAL: file_r correct_norm 80.62% < 90% — view/read hits are surprisingly non-deterministic after normalization.

## Limitations

- Log-based only: uses recorded tool outputs; no live sandbox replay. Output equality is necessary but not sufficient for post-mutation state equivalence.
- Model families / temperatures are those of the public Nebius trajectory dumps; shared prefixes may be inflated by low-temperature or repeated sampling of the same policy.
- State key omits a live cwd token update on `cd` in the shipped q1.py (cwd stays ""); keys are therefore coarser than the pre-registered definition whenever agents change directories via read-only shell.
- Normalizer choices (ANSI, dates, PIDs, /tmp paths, hex addresses, hashes, durations) were inspected on DEV only; residual non-determinism after normalization is an upper bound on true semantic disagreement.
- SWE-agent action parsing is regex over fenced code blocks; mis-parses become classification / key noise.
- Scaling curve restricted to instances with ≥32 runs and 10 random draws per k; bootstrap CIs are over those instances only.
- H1-as-mechanism is anticipated (TVCache); numbers here are a larger-scale empirical estimate, not a novelty claim.
- Distribution GOF uses binned steps_hist midpoints (top bin censored) and a non-optimized power-law xmin; runs-per-task full histogram is absent from q1.json.
