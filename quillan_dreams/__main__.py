"""Explicit synthetic demonstration; never loads weights or runs tools."""
import argparse
import json
from quillan_inference import BackendRegistry, SyntheticBackend
from .engine import DecisionRequest, RunPolicy, run_decision


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--synthetic-demo', action='store_true', required=True)
    parser.parse_args()
    registry = BackendRegistry()
    registry.register('demo', SyntheticBackend(max_context_tokens=8192))
    request = DecisionRequest('demo', 'Compare two local build approaches.', ('Reproducible build',),
                              constraints=('No network access',), values=('Human review',))
    record = run_decision(registry, request, RunPolicy('demo', max_new_tokens=32, allow_synthetic=True))
    print(json.dumps(record.to_dict(), indent=2, ensure_ascii=False))
    return 0 if record.status == 'diagnostic_only' else 1


if __name__ == '__main__':
    raise SystemExit(main())
