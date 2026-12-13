# Analysis

Quantitative checks for the measurement study live at the repository root:

- [`../../analysis/verify_numbers.py`](../../analysis/verify_numbers.py) — independent
  re-derivation of every `paper/numbers.tex` headline macro from `results/`
  (stdlib only; nonzero exit on mismatch).

```bash
python3 analysis/verify_numbers.py
```
