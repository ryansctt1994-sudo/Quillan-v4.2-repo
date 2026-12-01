"""Run every (seed, variant) pair in the order fixed by PLAN.md. Each run is its own process."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEEDS, VARIANTS, STEPS = (0, 1, 2), ('council', 'dense_wide', 'dense_narrow'), 1500


def main():
    out_dir = HERE / 'results'
    out_dir.mkdir(exist_ok=True)
    for seed in SEEDS:
        for variant in VARIANTS:
            out = out_dir / f'{variant}_seed{seed}.json'
            if out.exists():
                print(f'skip {out.name} (exists)', flush=True)
                continue
            print(f'start {variant} seed={seed}', flush=True)
            subprocess.run([sys.executable, str(HERE / 'train.py'), '--variant', variant, '--seed', str(seed),
                            '--steps', str(STEPS), '--out', str(out)], check=True)
    print('ALL DONE', flush=True)


if __name__ == '__main__':
    main()
