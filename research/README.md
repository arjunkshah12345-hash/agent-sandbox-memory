# Research process

Working notes for this repository. Measurement code and committed numbers live in
`pN/`, `kvm/`, and `results/`; this tree records how claims were formed, checked
against prior work, and revised.

| Path | Contents |
|---|---|
| [`lit/`](lit/) | Literature reviews and novelty attacks (`agent_infra.md`, classical notes, TVCache/Bunshin notes) |
| [`hypotheses/`](hypotheses/) | Independent hypothesis generation (before / alongside the lit survey) |
| [`registry/`](registry/) | Pre-registered hypotheses (`H1_memoization.md`, `H2_observational_memo.md`) |
| [`negative/`](negative/) | Abandoned or anticipated claims (`N1_history_memoization_anticipated.md`) |
| [`reviews/`](reviews/) | External / adversarial review notes (folder reserved) |
| [`analysis/`](analysis/) | Index of quantitative verification (points at repo-root `analysis/`) |
| [`diagrams/`](diagrams/) | Hand-written SVG figures (pipeline, diff-first design, observational memoization) |

## Current status (honest)

- **Measurement study (p1–p7):** complete; numbers verified by `../analysis/verify_numbers.py`.
- **H1 (history-keyed memoization):** anticipated by TVCache / BunshinRL; abandoned as a
  mechanism contribution — see [`negative/N1_history_memoization_anticipated.md`](negative/N1_history_memoization_anticipated.md).
  q1 still measures hit rates as characterisation only.
- **H2 (observational / read-set-validated memoization):** active pre-registration —
  [`registry/H2_observational_memo.md`](registry/H2_observational_memo.md); harness in `e3/`.
