# OCT-inspired exploratory council diagnostics (not a preregistered result)

Attribution: prompted by an independent collaborator's OCT hypothesis supplied by the steward on 2026-12-01. This instrumentation is original Quillan-side exploratory work; it does not implement the collaborator's unpublished theory or instrument. Obtain their specification and agree on attribution before theory-specific publication.

## Hypothesis and limits

Excess agreement may coincide with declining effective expert multiplicity. Alternatives include optimization difficulty, scaling, initialization, shared representations, and the gate changing output magnitude. The original PLAN.md and its two completed results remain unchanged. The old result has no verdict until all nine runs meet its decision rule. This exploratory extension is not part of that preregistration and cannot retrospectively change it.

## Measurements

On the same fixed first eight held-out windows, record at initialization and each existing evaluation point: mean gate entropy, normalized entropy, mean per-token exp(entropy), exp(entropy of average usage), expert usage fractions, and unweighted pairwise output cosine and absolute cosine. Cosines compare flattened aligned outputs; zero-output experts are excluded and counted separately. Output similarity is a proxy, not a calibrated reasoning/agreement measure. Global balance can coexist with token-level concentration. All experts execute, so effective multiplicity is not sparse compute.

Use identical data, seeds, steps, architecture and optimizer settings as PLAN.md for exploratory comparisons. Do not use probe outcomes to select models or tune the confirmatory evaluation. Keep exploratory outputs separate. Run on an idle machine for clean timing; this instrumented campaign's timing is not interchangeable with original results. No inference of causality from a correlation. Preregister a follow-up intervention (e.g. controlled gate-entropy regularization vs matched control) before training, with matched budgets, seed-level outcomes and held-out data not used to choose intervention. Report nulls and contradictory findings.

Example (not executed):
```sh
python experiments/council_vs_dense/train.py --variant council --seed 0 --steps 1500 --exploratory-diagnostics --out /tmp/council-oct-seed0.json
```

## RCAP and session drift

RCAP remains an external pre-pilot design; request its construct registry, scoring rules, triangulation method, reliability floors and rater protocol. Define held-out tasks, blinded second raters, baseline and missing-data policy before calibration. Do not use 15D numerical scores. Session-drift probes should test behavioral stability under fixed reference tasks, evidence updates and context perturbations, separately from audit-chain integrity. No scoring or model authorization is derived here.

## Corpus triage

Inventory first: pin source tree, record object IDs, path, bytes, ownership/license, duplicate and dependency relations, evidence status, disposition (keep/salvage/quarantine/upstream/superseded), review decision. No deletion or reclassification of collaborator work without provenance review.
