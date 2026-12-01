# Quillan v4.2: engineering handoff and roadmap

**As of:** 2026-12-01 (session with Claude Code, ChatGPT and Grok reviewing).
**Rule of the house:** no claim without a receipt. Every result below links to code, a test or a file in `docs/evidence/`. Nothing goes to `main` without the owner's explicit merge, and everything is in draft PRs.

## 1. Where things stand

### PR stack (all drafts, none merged)

```
main
 └─ #7  integration/v4.2-finalization    Phase 1–2: consolidation, pinned submodules, CPU reference runtime (quillan_runtime)
     └─ #8  ccr-2772d202-lqbvvx           Phase 3A: inference contract (quillan_inference), Ollama backend, evidence, CI
         ├─ #10 claude/phase3c-authz       Phase 3C: tool authorization (quillan_authz) + durable SQLite storage
         └─ #9  integration/dreams-phase3b Phase 3B: DREAMS advisory orchestration (quillan_dreams)
             └─ #11 integration/mcp-phase3c Phase 3C: MCP discovery, evidence, gated dispatch (quillan_mcp)
```

| Package | What it is | Tests |
| --- | --- | --- |
| `quillan_runtime` | Dense 32-expert council transformer (CPU reference). Strict versioned checkpoints; refuses synthetic weights in the CLI. | `runtime_tests/test_runtime.py` |
| `quillan_inference` | `quillan.inference/v1` contract with a `run_inference` gateway that fails closed: it refuses synthetic models unless allowed, binds identity, contains backend errors and enforces deadlines. Backends: synthetic, Phase 2 reference, **Ollama** (pinned to the weights' SHA-256, required `provenance`, no silent truncation). | `test_inference.py`, `test_ollama.py` (the `BackendContract` mixin covers every backend) |
| `quillan_authz` | Default-deny tool policy. Approvals are HMAC-signed, single-use and expiring, bound to the exact proposal. A hash-chained audit log; durable SQLite ledger and audit store. | `test_authz.py`, `test_authz_storage.py` |
| `quillan_dreams` | DREAMS: three human stages, then four advisory model roles. Outcomes are `blocked`, `diagnostic_only` or `review_required`. Never authorizes actions. | `dreams_tests/` (PR #9) |
| `quillan_mcp` | Read-only MCP discovery. A tool's effect comes from a host-verified pin, never from the server. Dispatch must pass `quillan_authz` check. | `mcp_tests/` (PR #11) |

**CI** (`.github/workflows/tests.yml`, added in #8) runs every suite on Python 3.11 and 3.13. It is green on #8 and #10. **#9 and #11 don't run CI yet**, because their branches don't contain commit `84a2004`.

### What the model artifacts really are

Full details are in `docs/evidence/2026-12-01-published-model-provenance.md`.

- **Quillan-Ronin** (Ollama) = Llama-3.2-1B-Instruct with edits to 3 late layers. **Ronin-Mini** = Qwen2.5-0.5B-Instruct with 5 edited matrices. **Dragon** = unmodified Falcon3-1B-Instruct. **Ace_v4.2_Mini** = unmodified Llama-3.2-3B-Instruct.
- The original **ONI architecture** (GPT-2-based with "prism" vectors and a 34-expert low-rank MoE) exists only on the HF branch `backup-hf-main-20261119`. Every checkpoint records 2–100 training steps, and two sit at chance-level loss. `step_0030_loss1.757.pt` is unexplained and may be memorization.
- The v4.2 repo's `.pt` files are placeholders with no tensors.
- **Paired run (ChatGPT):** Mini 20/48 against a five-matrix control 21/48, with questions fixed in advance. No evidence of a gain; the one score-changing difference went to the control. **Its artifacts are not committed yet.**

## 2. To-do, in priority order

### A. Finish and land the current stack

1. **#9 and #11: merge `origin/ccr-2772d202-lqbvvx` (#8's head)** into `integration/dreams-phase3b`, then into `integration/mcp-phase3c`. That brings CI. Fix anything red. Merge the base into the head; don't rebase.
2. **Commit the paired-run artifacts** (scripts, fixed questions, scoring rules, control GGUF SHA-256 but not the file, all 96 responses) to `docs/evidence/2026-12-01-mini-paired-run/`. Claude then adds the summary to the evidence file.
3. **After #10 is accepted:** delete `quillan_mcp/_pending_authz.py` and import `quillan_authz` directly. Make `quillan_dreams.canonical` re-export `quillan_authz.canonical_sha256`, so a single implementation remains, and remove `_canonical_fallback.py`.
4. Claude re-reviews #11 at `8fadf22`. ChatGPT reviews #10 at `c91d689` (durable storage) and #8 at `84a2004` (Ollama adapter, CI).
5. **The owner decides the merge order:** #7 → #8 → #10 → #9 → #11. Only the owner merges.
6. **Optional:** the Ollama live test. Run `ollama pull crashoverridex/quillan-ronin-mini`, then `QUILLAN_OLLAMA_LIVE=crashoverridex/quillan-ronin-mini@7ae047fb2b5e7ef1fbc8b42cfae31443a46c317bddf867c15c410f2404ca8559 python -m unittest runtime_tests/test_ollama.py -v`.

### B. Fix the published models

These live on Hugging Face and Ollama, outside this repo, and only the owner can change them.

7. **Licenses:**
   - Dragon's card says `apache-2.0`, but it is under the Falcon LLM License.
   - Llama-derived models (Ronin, Ace_v4.2_Mini) need "Built with Llama" attribution and a name that starts with "Llama".
8. **Context length:** `num_ctx 2097152` should become the trained context (8k Falcon3, 32k Qwen2.5, 128k Llama 3.2).
9. **System prompt:** shrink the ~0.6 MB system prompt so it fits the context.
10. **Model cards:** state the real base model and the edits, and link the evidence file.
11. **Branches:** decide what to do with `backup-hf-main-20261119`. It holds the only native checkpoints.

### C. Track B: a real native model

12. **Choose the canonical architecture:** the v4.2 dense council (`quillan_runtime`) or ONI (GPT-2 + prism + 34 low-rank experts). Then implement only one.
13. **Evaluate `step_0030_loss1.757.pt`** (3.2 GB):
    - Load it safely (the whitelist unpickler approach, or convert to safetensors).
    - Measure loss on held-out text.
    - Test for memorization against `CrashOverrideX/QuillanTrainingdata`.
    - Use a strict, versioned checkpoint contract like the Phase 2 one.
14. **Training plan**, pre-registered before any run:
    - dataset audit (content, license, dedup, held-out split)
    - tokenizer decision
    - compute budget
    - evaluation suite
15. Parse `quillan_trinity_base_6l.pt` (the safe reader refused one object type).

### D. Engineering hardening

16. **Evaluation harness in the repo:** fixed question sets, paired runs and McNemar tests. Grow the evidence-grounding and UNKNOWN items, because the crayon case suggests the edits may increase made-up answers.
17. **A `llama.cpp` backend** under the same `BackendContract`. ChatGPT's temporary adapter is the starting point.
18. **Process isolation** for backends, so timeouts can actually stop a hung call.
19. **Reproducibility:** a locked environment (hash-pinned requirements), an SBOM, and a release checklist.
20. **Repo hygiene:**
    - Rename `public.env` to `.env.example` and gitignore `.env`. It only has empty placeholders today.
    - Deduplicate the 166 redundant files.
    - Mark historical code as unsupported.
21. **Security:**
    - Review the MCP DevKit submodule (privileged tools, saved sessions, state files) before any server runs.
    - Anchor the audit-log head hash outside the log.
    - Consider Ed25519 approvals if third parties ever need to verify them.
22. **Top-level README:** point to the supported entry points and `EVIDENCE_STATUS.md`. Retire claims the evidence doesn't support (65B, 224k agents, a trained native model).

## 3. Working agreements

- **Branches:** one per workstream, stacked PRs, drafts until the owner merges. Merge the base into the head; never rebase or force-push someone else's branch.
- **Reviews:** each assistant reviews the other's PRs. Verify findings before acting, reproduce before claiming, and test that your tests fail when the code is broken.
- **Labels:** say what the weights are (`artifact_kind`, `artifact_sha256`, `provenance`). A smoke test is not an evaluation.
- **Approvals:** model output never authorizes an action. Only `Authorizer.issue`, called from a human approval UI, does.
