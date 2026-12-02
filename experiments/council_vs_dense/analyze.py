"""Apply the pre-registered decision rules in PLAN.md to results/*.json and write results/SUMMARY.md."""
import hashlib
import json
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEEDS, VARIANTS = (0, 1, 2), ('council', 'dense_wide', 'dense_narrow')
LOSS_FLOOR, SPEED_FLOOR = 0.01, 0.10


def load():
    plan_sha = hashlib.sha256((HERE / 'PLAN.md').read_bytes()).hexdigest()
    runs = {}
    for v in VARIANTS:
        for s in SEEDS:
            r = json.loads((HERE / 'results' / f'{v}_seed{s}.json').read_text())
            if r['plan_sha256'] != plan_sha:
                raise SystemExit(f'{v} seed {s} was run under a different PLAN.md')
            runs[v, s] = r
    return runs, plan_sha


def loss_verdict(deltas):
    mean = statistics.fmean(deltas)
    if mean <= -LOSS_FLOOR and all(d < 0 for d in deltas):
        return 'council better'
    if mean >= LOSS_FLOOR and all(d > 0 for d in deltas):
        return 'dense_wide better'
    return 'no meaningful difference at this scale'


def speed_verdict(ratios):
    if all(r <= 1 - SPEED_FLOOR for r in ratios):
        return 'council faster'
    if all(r >= 1 + SPEED_FLOOR for r in ratios):
        return 'council slower'
    return 'comparable'


def fmt(xs, nd=4):
    m = statistics.fmean(xs)
    sd = statistics.stdev(xs) if len(xs) > 1 else 0.0
    return f'{m:.{nd}f} ± {sd:.{nd}f}'


def main():
    runs, plan_sha = load()
    col = lambda v, k: [runs[v, s][k] for s in SEEDS]  # noqa: E731
    deltas = [runs['council', s]['val_loss_nats'] - runs['dense_wide', s]['val_loss_nats'] for s in SEEDS]
    ratios = [runs['council', s]['step_seconds_median'] / runs['dense_wide', s]['step_seconds_median'] for s in SEEDS]
    lines = [
        '# Results: council vs. dense feed-forward',
        '',
        f'Plan SHA-256 `{plan_sha}` (every run was checked against it). Mean ± sample SD over seeds 0, 1, 2.',
        '',
        '| Variant | FFN params | Held-out loss (nats/char) | Bits/char | Train loss (last 100) | Step time (s, median) |',
        '| --- | --- | --- | --- | --- | --- |',
    ]
    for v in VARIANTS:
        lines.append(f"| `{v}` | {runs[v, 0]['params_ffn']:,} | {fmt(col(v, 'val_loss_nats'))} | "
                     f"{fmt(col(v, 'val_bits_per_char'))} | {fmt(col(v, 'train_loss_last100'))} | "
                     f"{fmt(col(v, 'step_seconds_median'), 3)} |")
    lines += ['', '## Pre-registered verdicts', '',
              f"- **Held-out loss:** {loss_verdict(deltas)}. Per-seed Δ (council − dense_wide): "
              + ', '.join(f'{d:+.4f}' for d in deltas) + f'; mean {statistics.fmean(deltas):+.4f} '
              f'(threshold ±{LOSS_FLOOR}, same sign at all seeds).',
              f"- **Step time:** {speed_verdict(ratios)}. Council/dense_wide median step-time ratio per seed: "
              + ', '.join(f'{r:.3f}' for r in ratios) + f' (threshold ±{SPEED_FLOOR:.0%}). Machine-specific.',
              '', '## Secondary (descriptive)', '',
              '| Variant | Seed | Held-out loss at 20/40/60/80/100% | Total train s |', '| --- | --- | --- | --- |']
    for v in VARIANTS:
        for s in SEEDS:
            r = runs[v, s]
            curve = ' → '.join(f"{p['val_loss']:.3f}" for p in r['curve'])
            lines.append(f"| `{v}` | {s} | {curve} | {r['train_seconds_total']:.0f} |")
    lines += ['', 'Council gate statistics on the first 8 held-out windows (uniform = 3.466 nats, max gate 0.031):', '']
    for s in SEEDS:
        g = runs['council', s]['gate_stats']
        lines.append(f'- seed {s}: ' + '; '.join(
            f"block {i}: entropy {b['entropy']:.3f}, mean max gate {b['max_gate']:.3f}" for i, b in enumerate(g)))
    env = runs['council', 0]['environment']
    lines += ['', f"Environment: torch {env['torch']}, Python {env['python']}, {env['machine']}, "
              f"{runs['council', 0]['config']['threads']} threads. Data SHA-256 `{runs['council', 0]['data_sha256']}`."]
    (HERE / 'results' / 'SUMMARY.md').write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
