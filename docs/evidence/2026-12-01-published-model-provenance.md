# Evidence receipt: provenance of published Quillan model artifacts

**Date:** 2026-12-01
**Scope:** every model artifact published under the project's Hugging Face account (`CrashOverrideX`) and Ollama namespace (`crashoverridex`) as of this date, plus the native checkpoints on the Hugging Face backup branch.
**Who ran it:** Claude Code (remote session). The behavioral comparison in §4 was run separately by ChatGPT. This is an engineering verification, not an independent third-party audit.

## 1. Summary

| Published as | Underlying model | Weights modified? |
| --- | --- | --- |
| **Quillan-Ronin** (Ollama `crashoverridex/quillan-ronin`) | Meta **Llama-3.2-1B-Instruct** | **Lightly.** Attention-output and MLP down-projection matrices in layers 13–15 of 16 differ. All other sampled matrices match. |
| **Quillan-Ronin-Mini** (HF + Ollama, same file) | Alibaba **Qwen2.5-0.5B-Instruct** | **Lightly.** 5 of 168 matrices differ: `ffn_down` in layers 20–23 and `attn_output` in layer 23. |
| **Quillan-Dragon** (HF + Ollama, same file) | TII **Falcon3-1B-Instruct** | **No.** Every sampled tensor is byte-identical to TII's official Q8_0 GGUF. |
| **Ace_v4.2_Mini** (HF) | Meta **Llama-3.2-3B-Instruct** | **No.** Both safetensors shards have the SHA-256 of the public release. `adapter_model.bin` is a 46-byte comment. |
| Native "ONI" checkpoints (HF `Quillan-Ronin@backup-hf-main-20261119` only) | **Original Quillan architecture** | Exists, but every checkpoint records only 2–100 optimizer steps (§3). |

None of the served models is a trained instance of the council/MoE architecture. The native architecture exists as code and early checkpoints only.

## 2. Served models: method and digests

**How I checked:**
1. Read GGUF headers through HTTP range requests (architecture, shapes, tokenizer, metadata name).
2. Fetched tensor byte ranges and compared them with the official base release.
3. Where bytes differed, requantized the original bf16 safetensors to Q8_0 and compared again, measuring each deviation in quantization steps. A deviation of 0.75 step or less is rounding; above that counts as modified.
4. Sampled the first 64k values of every `attn_v`/`attn_output`/`ffn_*` matrix (and `attn_q`/`attn_k` for Qwen) in every layer.

**Not checked:** Llama `attn_q`/`attn_k`, because llama.cpp reorders them during conversion, so a byte comparison would mislead.

| Artifact | SHA-256 | Reference compared against |
| --- | --- | --- |
| Ollama `quillan-ronin` model layer = HF backup `quillan-1b-sovereign-wsp-v11-q8_0.gguf` | `68f87c511f3eea0e8178ae73f0767ad90e0980774f09b0a6f24bfa7fc535156e` | `unsloth/Llama-3.2-1B-Instruct` `model.safetensors` `1ff795ff…538f` |
| `Quillan-Ronin-Mini/quillan-mini-0.5b-wsp-v11-q8_0.gguf` = Ollama `quillan-ronin-mini` | `7ae047fb2b5e7ef1fbc8b42cfae31443a46c317bddf867c15c410f2404ca8559` | `Qwen/Qwen2.5-0.5B-Instruct` `model.safetensors` `fdf756fa…b7fe` |
| `Quillan-Dragon/quillan-dragon-1b-wsp-v11-q8_0.gguf` = Ollama `quillan-dragon` | `4f04a04907c690e785433c25f2e20b833b098a91426b47913e688f1720ce333c` | `tiiuae/Falcon3-1B-Instruct-GGUF` q8_0 `dda44709…f57a` |
| `Quillan-Dragon/Quillan-Dragon-Q8_0.gguf` | `89056211c7c712d163f68242223aaf2fee22bef5c6388d0971c131142f25bc01` | same as above, tensors identical |
| `Ace_v4.2_Mini/model-00001-of-00002.safetensors` | `13cbd6d16e927a0c5bad54102514e6e18b4a47b3a6eb911e39d678d328d19f55` | identical to `unsloth/Llama-3.2-3B-Instruct` |
| `Ace_v4.2_Mini/model-00002-of-00002.safetensors` | `7b770216613ac5c34d7c54bdff1fa616bc4e338a9d0b20af6303e48c295ee23c` | identical to `unsloth/Llama-3.2-3B-Instruct` |

**Duplicate files.** The `wsp-v3` and `wsp-v8` Q4_K_M files in each repository are byte-identical to each other (Dragon `ac54631e…`, Mini `c389f70c…`, Ronin `c847285d…`).

**Edit pattern.** Both edited models change only output-side matrices (attention output, MLP down-projection) in their final 3–4 layers. That matches targeted weight editing; fine-tuning would leave changes spread across all layers.

## 3. Native checkpoints (backup branch only)

Branch `backup-hf-main-20261119` (head `b0d1ac31a500`) of `CrashOverrideX/Quillan-Ronin`. `main` (head `6f3f1efd474b`) holds no weight files: its 38 GB is media.

**How I read them:** the zip central directory and `data.pkl` were range-fetched, then parsed with a whitelist-only unpickler that records names and shapes and never imports or executes anything else. No tensor data was downloaded.

**The architecture.** It is GPT-2-based: GPT-2 tokenizer (vocab 50,257/50,262) and `c_attn`/`c_proj` naming. Each layer adds:
- 9 "prism" matrices (Language, Sentiment, Context, Intent, Meta, Creativity, Ethics, Strategy, Constraint) plus a gate;
- a 34-expert low-rank MoE (rank-8 adapters, with router, pull gate and `evo_moe`);
- model-level bridge, ingest, finalizer and comm-gate layers.

Chance-level cross-entropy for a 50,262-token vocabulary is ln(50262) ≈ **10.83**.

| File | SHA-256 | Layers | Recorded training | Reading |
| --- | --- | --- | --- | --- |
| `…/checkpoints_oni/quillan_oni_latest.pt` (6.03 GB, `version 5.4.0-oni`) | `d2709a2e…314b` | 2 | step 2, best_val 10.78 | chance level; file includes optimizer and EMA state |
| `quillan_6l_gold_sft_aligned.pt` (2.03 GB) | `9473875f…98aa` | 6 | step 100, loss 10.80 | chance level |
| `quillan_12l_best.pt` (2.59 GB) | `2b207d70…1ffb` | 12 | step 17, loss 4.92 | barely trained |
| `step_0030_loss1.757.pt` (3.25 GB) | `082c6b6e…c11b` | 6 | step 30, loss 1.757 (ppl 5.79) | implausibly low for 30 steps; each layer has a 50,257×1,024 `token_memory` table, so memorization is likely. Needs held-out evaluation. |
| `quillan_mini_0.6b_sovereign.pt` (0.34 GB) | `0509a847…b884` | 6 (d=1152) | none recorded | metadata credits a "WSP Compiler v1.1" and cites "Takehi et al. (MIT CSAIL 2026)"; that citation is unverified |
| `quillan_trinity_base_6l.pt` (2.04 GB) | `3b92d443…ab11` | ? | not parsed | contains an object type the safe reader refuses |

The cited filename `quillan_oni_5.4.0_step660_5.22GB.pt` does not exist on either branch.

## 4. Behavioral comparison (ChatGPT, 2026-12-01; reported, not re-run here)

**Setup:**
- Mini WSP-v11 (`7ae047fb…`) and stock Qwen2.5-0.5B-Instruct Q8_0 (`ca59ca7f…`), both SHA-256 verified.
- Run on CPU through a temporary llama.cpp adapter behind the Phase 3A gateway.
- Same prompts for both, greedy decoding.

**Results:**
- **Exact-answer checks:** both scored 2/5.
- **DREAMS:** all four stages completed with `review_required` at 32 and 96 tokens per stage.
- **Shipping-deadline case:** both models favored the cheaper option that violates the five-day constraint.

This is a five-item smoke test. It establishes that the stack runs on real weights. It does not measure quality.

**The baseline file is confounded.** In the sampled ranges, Mini's *unedited* matrices match a fresh Q8_0 quantization of the official `Qwen/Qwen2.5-0.5B-Instruct` safetensors to within rounding (§2). The published `Qwen2.5-0.5B-Instruct-GGUF` Q8_0 file (`ca59ca7f…`) does not match them: its tensors differ by 1–38% (mean absolute difference relative to mean |w|; layer 0 `attn_q` 0.38, layer 12 `ffn_down` 0.26, layer 23 `attn_output` 0.014). Any output difference between Mini and that file therefore mixes the five edits with a baseline difference.

A clean control is Mini's own GGUF with the five edited matrices replaced by a Q8_0 quantization of the official weights. That file differs from Mini in exactly those five tensors and nothing else.

## 5. Compliance and configuration issues in the published artifacts

1. **Licenses:**
   - Dragon's card declares `apache-2.0`, but Falcon3 is under the TII Falcon LLM License.
   - The Llama 3.2 Community License requires "Built with Llama" attribution, and requires any distributed model derived from Llama Materials to begin its name with "Llama". Quillan-Ronin and Ace_v4.2_Mini currently do neither.
   - Qwen2.5-0.5B is Apache 2.0.
2. **Context length:** the Modelfiles set `num_ctx 2097152`. The models were trained for 8k (Falcon3), 32k (Qwen2.5) and 128k (Llama 3.2) tokens.
3. **System prompt size:** the Dragon and Mini Ollama manifests carry a ~0.6 MB system prompt (~150k tokens), which exceeds the usable context of both models.
4. **Model-card claims:** the 815,396,270-parameter BitNet build and the "four-donor fusion" described on the Mini card are not the published GGUF, which has the 494M-parameter Qwen2.5-0.5B shape.

## 6. What this establishes for the integration branch

- **Real served weights exist** and can sit behind the Phase 3A interface with an honest identity, for example `Qwen2.5-0.5B-Instruct with late-layer weight edits`. The `artifact_sha256` field binds that identity to the exact file.
- **A trained council model does not exist yet.** The native architecture is a Track B starting point.
- **Next verification gate:** a held-out evaluation of `step_0030_loss1.757.pt`, checking for memorization, before any claim about it is made.
