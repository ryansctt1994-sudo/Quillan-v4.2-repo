# Status: paused at 2 of 9 runs. No verdict.

**Paused on 2026-12-01 at the owner's request**, during run 3 (`dense_narrow`, seed 0). That run was stopped before it wrote any output, so no partial result exists.

| Run | Variant | Seed | Status | Held-out loss (nats/char) | Median step (s) |
| --- | --- | --- | --- | --- | --- |
| 1 | `council` | 0 | complete | 2.1985 | 0.347 |
| 2 | `dense_wide` | 0 | complete | 2.1209 | 0.438 |
| 3–9 | all variants | 0–2 | not run | — | — |

## What this does and doesn't show

- **No conclusion can be drawn yet.** `PLAN.md` decides the question only on three seeds per variant: same-sign differences at every seed, and a mean difference of at least 0.01 nats/char. A single seed can't satisfy that rule, so these two numbers are **not** a result, in either direction.
- `analyze.py` refuses to run until all nine result files exist. That is intended.

## Deviation to disclose

While runs 1 and 2 trained, other CPU-heavy work ran on the same 4-core machine (test suites, a headless browser render and mutation checks). The held-out losses are unaffected: training is deterministic and doesn't depend on load. **The step times of runs 1–2 are not clean**, and the speed comparison would need them re-measured on an idle machine.

## How to resume

```bash
python experiments/council_vs_dense/fetch_data.py
python experiments/council_vs_dense/run_all.py   # skips runs whose result file exists
python experiments/council_vs_dense/analyze.py   # applies PLAN.md's rules once all 9 exist
```

The plan, data, seeds and settings stay unchanged. To get clean step times, keep the machine idle during the runs, and re-run runs 1–2 by deleting `council_seed0.json` and `dense_wide_seed0.json` first. With the same PyTorch version on the same kind of CPU, their losses should reproduce, because the runs use deterministic algorithms.
