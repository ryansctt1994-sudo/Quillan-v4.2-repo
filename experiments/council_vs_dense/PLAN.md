# Pre-registered plan: council vs. dense feed-forward

**Status:** fixed before any training run. Committed to git before `run_all.py` was executed; every result file records this file's SHA-256 (`plan_sha256`).
**Author:** Claude Code. Proposed by Grok, refined by ChatGPT (compute matching), 2026-12-01.

## Question

The `quillan_runtime` council block evaluates all 32 experts (each d→4d→d) for every token and sums them with softmax gates. Algebraically, that is one dense FFN of width 32·4d = 128d whose 32 output slices are scaled by input-dependent gates. `runtime_tests/test_council_equivalence.py` proves this.

**Does learned, input-dependent gating of the expert slices improve held-out loss over an ungated dense FFN with the same parameters and compute?** This tests gating only. It is not a test of "32 cognitive experts", and it is not a sparse-efficiency test (the runtime has no top-k routing).

## Variants

Only the feed-forward path differs. Attention, norms, embeddings and head are the runtime's own code.

| Variant | Feed-forward per block | FFN params (2 blocks) |
| --- | --- | --- |
| `council` | runtime `Block`: 32 experts d→4d→d plus gate d→32 | 2,121,792 |
| `dense_wide` (primary control) | one dense d→128d→d | 2,113,664 |
| `dense_narrow` (secondary control) | one dense d→4d→d | 66,176 |

## Fixed settings

- **Data:** Tiny Shakespeare, 1,115,394 characters, SHA-256 `86c4e6aa…65ed`, Hugging Face `Trelis/tiny-shakespeare@2225a567`. Character-level, vocabulary 65 (sorted unique characters).
- **Split:** first 90% train, last 10% held out (contiguous). The held-out text is never trained on.
- **Model:** `n_embd=64`, `n_head=4`, `n_layer=2`, `block_size=128`, `dropout=0`, 32 experts.
- **Training:**
  - Steps and data: **1,500 steps**, batch 32 × 128 = 4,096 characters per step (6.1M characters, about 6 passes over the training text).
  - Optimizer: AdamW (lr 1e-3, betas 0.9/0.95, weight decay 0.01).
  - Learning-rate schedule: 100-step linear warmup, then cosine decay to 10% of the peak.
  - Gradient clipping: global norm 1.0.
- **Seeds:** 0, 1 and 2. A seed sets the initialization (`torch.manual_seed(seed)`) and the batch order (`Generator(10000+seed)`). Within a seed, every variant sees the identical sequence of batches.
- **Run order:** for each seed in turn, council, then dense_wide, then dense_narrow, run one after another on 4 CPU threads.
- **Environment:** `torch.use_deterministic_algorithms(True)`.
- **Pilot disclosure:** before this plan, a throughput-only pilot timed 25 steps per variant on random tokens, to size the step budget. No held-out or training loss was examined.

## Measurements

- **Primary:** final held-out loss (nats per character), the mean cross-entropy over every non-overlapping 128-character window of the held-out split. Also reported as bits per character.
- **Secondary (descriptive, no decision rule):**
  - held-out loss at 20/40/60/80/100% of training
  - mean training loss over the last 100 steps (the gap to held-out shows overfitting)
  - median wall-clock seconds per training step after 20 warmup steps, with total time
  - council gate entropy and mean maximum gate per block, measured on the first 8 held-out windows (uniform gating = ln 32 ≈ 3.466 nats)

## Decision rules (fixed in advance)

Let Δ = held-out loss(council) − held-out loss(dense_wide), computed per seed.

- **Council better:** mean Δ ≤ −0.01 nats/char **and** Δ < 0 at all 3 seeds.
- **Dense better:** mean Δ ≥ +0.01 nats/char **and** Δ > 0 at all 3 seeds.
- **Otherwise:** no meaningful difference at this scale.

**Speed claim:** council is reported faster or slower than dense_wide only if its median step time differs by at least 10% at all 3 seeds. Otherwise it's "comparable". Timing is specific to this machine and is not a general efficiency claim.

The results are reported whatever they show. Any analysis not listed here will be labeled exploratory.

## Limits of what this can show

- **Scale:** one tiny scale (about 2.2M parameters, 6M training characters), one dataset, character-level. A result here does not transfer automatically to larger models or other data.
- **Seeds:** three seeds detect only consistent effects. The 0.01-nat threshold is a practical-significance floor, not a statistical test.
- **Sparse routing:** none of this says anything about top-k (sparse) routing, which the runtime doesn't implement.
