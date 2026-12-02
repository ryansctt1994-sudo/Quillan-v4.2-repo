# Evidence receipt — Phase 2 reproduction and historical checkpoint inspection

**Date:** 2026-12-01
**Scope:** PR #7 (`integration/v4.2-finalization` at `dab97ea`) and the tracked artifacts under `Quillan-v4.2-model/`
**Who ran it:** a second assistant session (Claude Code), separate from the one that wrote the Phase 2 code. That makes it a second run, not an independent human or third-party audit.

## 1. Phase 2 runtime reproduction

| Item | Value |
| --- | --- |
| Platform | Linux x86_64, CPU only |
| Python | 3.13.18 |
| PyTorch | 2.15.0+cpu (the original receipt used 2.10.0+cpu) |
| Command | `python -m unittest discover -s runtime_tests -v` |
| Result | 4/4 Phase 2 tests passed (2.17 s; the 0.239 s figure in the original receipt depends on the machine) |
| Command | `python -m quillan_runtime smoke` |
| Result | `parameters 140796`, logits `[1,5,28]`, generated `[1,8]`, checkpoint exact, tokenizer round trip true. Identical to the original receipt |
| Additional probes | Loading a checkpoint marked `synthetic` without opting in is refused. Calling `generate()` in training mode is refused |

This confirms that the execution path and serialization contract work on a second PyTorch version. It says nothing about language quality, since every weight was randomly initialized.

## 2. Historical checkpoint inspection

Each file was opened with `torch.load(..., weights_only=True)`, which does not run arbitrary pickled code.

| File | Bytes | SHA-256 | Git blob |
| --- | --- | --- | --- |
| `ace-v4.2-model.pt` | 1751 | `d9bb9736…7139` | `d9049fc1` |
| `ace-v4.2-model copy.pt` | 1751 | `d9bb9736…7139` (identical) | `d9049fc1` (identical) |
| `adapter_model.bin` | 50 | `3e5d1900…4c36` | `43274b06` |

Contents of both `.pt` files:

```
model_state:        'ace_v4.2_trained_weights'      <- a string, not a tensor or state dict
config:             {model_name: 'ace-v4.2-mini-3b',
                     base_model: 'meta-llama/Llama-3.2-3B-Chat-hf',
                     lora_config: {r: 16, lora_alpha: 32, ...},
                     identity: 'Ace v4.2 Advanced Cognitive Engine',
                     training_status: 'complete'}
training_complete:  True
```

`adapter_model.bin` holds one text line: `# Quillan v4.2 model component: adapter_model.bin`.

### Findings

1. **Neither file contains any weights.** `model_state` is a placeholder string. The `training_complete: True` and `training_status: 'complete'` flags are not backed by any tensor data.
2. **These files describe a different architecture.** Their config is a LoRA adapter on Llama-3.2-3B. It is not the 32-expert dense council transformer in `quillan_v4_2.py`. Even with real tensors present, they could not be converted into the Phase 2 reference format without first resolving which architecture "v4.2" refers to.
3. **Legacy checkpoint conversion is blocked, not pending.** There is nothing to convert. A trained v4.2 model requires either recovering real weights from outside this repository or training a new one (Track B).
4. Both the Phase 2 loader and the Phase 3A reference adapter reject these files (`Unsupported checkpoint format`). The test `test_historical_placeholder_checkpoints_rejected` covers this.

## 3. What this receipt does not establish

- That trained Quillan weights exist anywhere.
- Training provenance for any checkpoint. `artifact_kind` is still the checkpoint's own declaration.
- Any result on GPU, native (`quillan.cpp`) or CUDA hardware.
