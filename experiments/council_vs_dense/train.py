"""Train one variant with one seed and write a JSON receipt. Settings come from PLAN.md (fixed)."""
import argparse
import hashlib
import json
import math
import platform
import statistics
import sys
import time
from pathlib import Path

import torch
from torch.nn import functional as F

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # repository root

from models import VARIANTS, build, ffn_parameters, gate_statistics  # noqa: E402
from diagnostics import collect  # noqa: E402
from quillan_runtime.model import Config  # noqa: E402

DATA_SHA256 = '86c4e6aa9db7c042ec79f339dcb96d42b0075e16b8fc2e86bf0ca57e2dc565ed'
# --- fixed by PLAN.md --------------------------------------------------------
CFG = dict(block_size=128, n_embd=64, n_head=4, n_layer=2, n_council_experts=32, dropout=0.0)
BATCH, LR, MIN_LR_FRAC, WARMUP, WEIGHT_DECAY, BETAS, CLIP = 32, 1e-3, 0.1, 100, 0.01, (0.9, 0.95), 1.0
VAL_FRACTION, EVAL_POINTS, THREADS, TIMING_SKIP = 0.1, 5, 4, 20
# ------------------------------------------------------------------------------


def load_data(path):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != DATA_SHA256:
        raise SystemExit('dataset SHA-256 mismatch; run fetch_data.py')
    text = raw.decode('utf-8')
    chars = sorted(set(text))
    lookup = {c: i for i, c in enumerate(chars)}
    ids = torch.tensor([lookup[c] for c in text], dtype=torch.long)
    split = int(len(ids) * (1 - VAL_FRACTION))
    return ids[:split], ids[split:], len(chars)


def lr_at(step, steps):
    if step < WARMUP:
        return LR * (step + 1) / WARMUP
    progress = (step - WARMUP) / max(1, steps - WARMUP)
    return LR * (MIN_LR_FRAC + (1 - MIN_LR_FRAC) * 0.5 * (1 + math.cos(math.pi * progress)))


@torch.no_grad()
def evaluate(model, val, t):
    """Mean next-character loss over every non-overlapping window of the held-out split."""
    model.eval()
    n = (len(val) - 1) // t
    x = val[: n * t].view(n, t)
    y = val[1: n * t + 1].view(n, t)
    total = 0.0
    for i in range(0, n, 64):
        logits = model(x[i:i + 64])
        total += F.cross_entropy(logits.reshape(-1, logits.shape[-1]), y[i:i + 64].reshape(-1), reduction='sum').item()
    model.train()
    return total / (n * t)


def run(variant, seed, steps, data, plan_sha, *, exploratory=False):
    torch.set_num_threads(THREADS)
    torch.use_deterministic_algorithms(True)
    train, val, vocab = load_data(data)
    cfg = Config(vocab_size=vocab, **CFG)
    torch.manual_seed(seed)
    model = build(variant, cfg).train()
    opt = torch.optim.AdamW(model.parameters(), lr=LR, betas=BETAS, weight_decay=WEIGHT_DECAY)
    batches = torch.Generator().manual_seed(10_000 + seed)  # same data order for every variant at a seed
    t = cfg.block_size
    eval_at = {round(steps * k / EVAL_POINTS) for k in range(1, EVAL_POINTS + 1)}
    curve, train_losses, step_times = [], [], []
    diagnostics = []
    if exploratory and variant == 'council':
        probe = val[: 8 * t].view(8, t)
        diagnostics.append({'step': 0, 'layers': collect(model, probe)})
    started = time.perf_counter()
    for step in range(steps):
        for group in opt.param_groups:
            group['lr'] = lr_at(step, steps)
        idx = torch.randint(len(train) - t - 1, (BATCH,), generator=batches)
        x = torch.stack([train[i:i + t] for i in idx.tolist()])
        y = torch.stack([train[i + 1:i + t + 1] for i in idx.tolist()])
        t0 = time.perf_counter()
        logits = model(x)
        loss = F.cross_entropy(logits.reshape(-1, vocab), y.reshape(-1))
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), CLIP)
        opt.step()
        step_times.append(time.perf_counter() - t0)
        train_losses.append(loss.item())
        if not math.isfinite(train_losses[-1]):
            raise SystemExit(f'non-finite loss at step {step}')
        if step + 1 in eval_at:
            curve.append({'step': step + 1, 'val_loss': evaluate(model, val, t)})
            if exploratory and variant == 'council':
                diagnostics.append({'step': step + 1, 'layers': collect(model, probe)})
    timed = step_times[TIMING_SKIP:]
    val_loss = curve[-1]['val_loss']
    model.eval()
    return {
        'variant': variant, 'seed': seed, 'steps': steps, 'tokens_trained': steps * BATCH * t,
        'val_loss_nats': val_loss, 'val_bits_per_char': val_loss / math.log(2),
        'train_loss_last100': statistics.fmean(train_losses[-100:]), 'curve': curve,
        'params_total': sum(p.numel() for p in model.parameters()), 'params_ffn': ffn_parameters(model),
        'step_seconds_median': statistics.median(timed), 'step_seconds_mean': statistics.fmean(timed),
        'train_seconds_total': time.perf_counter() - started,
        'gate_stats': gate_statistics(model, val[: 8 * t].view(8, t)),
        **({'exploratory_diagnostics': diagnostics, 'exploratory_plan_sha256': hashlib.sha256(
            (HERE / 'OCT_EXPLORATORY.md').read_bytes()).hexdigest(),
            'timing_comparable_to_original_plan': False} if exploratory else {}),
        'config': {**CFG, 'vocab_size': vocab, 'batch': BATCH, 'lr': LR, 'warmup': WARMUP,
                   'min_lr_frac': MIN_LR_FRAC, 'weight_decay': WEIGHT_DECAY, 'betas': BETAS, 'clip': CLIP,
                   'threads': THREADS},
        'environment': {'torch': torch.__version__, 'python': platform.python_version(),
                        'machine': platform.machine(), 'processor_count': torch.get_num_threads()},
        'data_sha256': DATA_SHA256, 'plan_sha256': plan_sha,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--variant', choices=VARIANTS, required=True)
    p.add_argument('--seed', type=int, required=True)
    p.add_argument('--steps', type=int, required=True)
    p.add_argument('--data', default=str(HERE / 'data' / 'input.txt'))
    p.add_argument('--out', required=True)
    p.add_argument('--exploratory-diagnostics', action='store_true',
                   help='Record exploratory metrics in a new output outside results/')
    a = p.parse_args()
    plan_sha = hashlib.sha256((HERE / 'PLAN.md').read_bytes()).hexdigest() if (HERE / 'PLAN.md').exists() else None
    out = Path(a.out)
    if a.exploratory_diagnostics and ((HERE / 'results').resolve() in out.resolve().parents or out.exists()):
        p.error('exploratory output must be new and outside the original results directory')
    result = run(a.variant, a.seed, a.steps, a.data, plan_sha, exploratory=a.exploratory_diagnostics)
    if a.exploratory_diagnostics:
        with out.open('x') as f:
            f.write(json.dumps(result, indent=2, allow_nan=False) + '\n')
    else:
        out.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: result[k] for k in ('variant', 'seed', 'val_loss_nats', 'step_seconds_median')}))


if __name__ == '__main__':
    main()
