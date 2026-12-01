# Phase 2: v4.2 CPU reference

New supported reference entry point, derived from the dense council transformer in Quillan-v4.2-model/quillan_v4_2.py (upstream CrashOverrideX / Quillan research project). This is a new implementation with a distinct state dict and format, not a drop-in legacy checkpoint adapter. Uses learned dense expert aggregation, causal attention and character vocabulary, not sparse HNMoE, BitNet, v5.1 or v5.4 ONI. Historical model, training and service files remain untouched and are not supported entry points.

## Run from repository root

With Python 3.10+ and PyTorch CPU (tested on 2.10.0 and 2.15.0; `pip install -r requirements-runtime.txt`, or install using the official PyTorch instructions for your platform):

    python -m unittest discover -s runtime_tests -v
    python -m quillan_runtime smoke

No network, model download, or submodule initialization required for these commands. Smoke uses seeded random weights, marks the temporary checkpoint synthetic and deletes it on completion.

For an explicitly supplied trusted checkpoint conforming to quillan-v4.2-dense-reference-v1:

    python -m quillan_runtime generate --checkpoint /path/to/trained.pt --prompt "hello" --max-new-tokens 8

The checkpoint binds model configuration, ordered character vocabulary, artifact kind and tensor state. CLI refuses synthetic checkpoints. Artifact kind is a declaration, not independently verified training provenance. Only load trusted local files; weights_only=True is not a full sandbox or denial-of-service defense. The conservative configuration and file size limits are not a guarantee of memory safety. No tokenizer guessing, legacy pickle loading, random-weight fallback, or network fetching. Unknown characters and context overflow fail closed. Greedy generation returns prompt plus continuation.

## Evidence receipt: 2026-12-01

Executed locally on PyTorch 2.10.0+cpu with Python 3.11-compatible syntax. Four unittest cases passed in 0.239 seconds. Smoke: 140796 parameters, logits [1,5,28], generated [1,8], checkpoint exact equality and tokenizer roundtrip true. Causal-prefix and repeat-logit equality passed on a tiny CPU fixture. No trained quality, speedup, external API, CUDA, or native parity claim.

## Remaining gates

- Existing tokenizer.json has only seven special-token entries with conflicting IDs. The two tracked .pt files (identical, 1751 bytes) contain no tensors: `model_state` is the placeholder string `'ace_v4.2_trained_weights'`, and their config describes a LoRA adapter on Llama-3.2-3B, not this architecture. adapter_model.bin (50 bytes) is a comment line. Legacy conversion is blocked until real weights are recovered or trained. See docs/evidence/2026-12-01-phase2-reproduction-and-checkpoints.md.
- Legacy model.py missing layers and v5.1 multimodal source are separate architectures. No silent conversion or architecture substitution. Reference cap excludes the historical 768-wide 33-layer dense configuration. Establish shape and numeric parity before any converter.
- Add real training/evaluation receipts, independent artifact hashes and provenance, device-specific parity, sparse routing, and MCP adapters. API and legacy serving code are not repaired by this package; do not deploy them.
- Reproducible environment lock and CI remain pending. Tests cover bounded synthetic execution, not all malformed inputs or supported hosts.
