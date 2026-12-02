<div align="center">

# 🪶 Quillan v4.2

**A council-of-experts cognitive architecture, rebuilt as tested, verifiable software.**

[![tests](https://github.com/ryansctt1994-sudo/Quillan-v4.2-repo/actions/workflows/tests.yml/badge.svg)](https://github.com/ryansctt1994-sudo/Quillan-v4.2-repo/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.11%20%7C%203.13-3776AB?logo=python&logoColor=white)
![pytorch](https://img.shields.io/badge/PyTorch-CPU-EE4C2C?logo=pytorch&logoColor=white)
[![license](https://img.shields.io/badge/license-Apache--2.0%20%2B%20Commons%20Clause-blue)](NOTICE)
[![evidence](https://img.shields.io/badge/claims-evidence--bound-2ea44f)](EVIDENCE_STATUS.md)

*Founded by **Joshua Don Lee** (Josh) · Stewarded by **Ryan** (Weaver) · Built with AI assistance, disclosed in [ATTRIBUTION.md](ATTRIBUTION.md)*

</div>

---

> [!NOTE]
> **No claim without a receipt.** Every capability below links to code, a test or an evidence file. Architecture descriptions, persona material and target metrics in the original Quillan corpus are **design ideas** until a reproducible measurement says otherwise. See [EVIDENCE_STATUS.md](EVIDENCE_STATUS.md).

## ✨ What Quillan is

Quillan began as Josh's vision of a **cognitive layer for language models**: a council of specialised experts that deliberate, check each other and reach a decision together, instead of one model answering alone.

This repository turns that idea into software you can run and audit:

<table>
<tr>
<td width="50%" valign="top">

### 🧠 The idea
- A **council** of 32 experts per layer, combined by learned routing
- **DREAMS**, a staged decision process (Define → Refine → Examine → Activate → Manage → Select)
- **Ethics and safety** as hard gates, not suggestions

</td>
<td width="50%" valign="top">

### 🔧 The engineering
- A runnable **council transformer** with strict, hash-checked checkpoints
- **One inference interface** for any model: local reference, Ollama, or others
- **Default-deny tool permissions**, so a model can never approve its own actions

</td>
</tr>
</table>

<div align="center">
<img src="Main images/Anatomy.png" alt="Anatomy of Quillan: a multi-persona cognitive architecture" width="88%">
<br><sub><i>Concept illustration from the original Quillan design. The performance figures in it are design targets, not measured results.</i></sub>
</div>

## 🎯 Who Quillan is for

**Proposed initial use case:** a human-supervised research and engineering decision-support assistant for adult researchers, developers and technical teams in a controlled workspace.

Quillan helps a person compare approaches, assess evidence, review technical decisions and propose concrete actions. Its initial operating environment is a trusted local host or an externally isolated research sandbox, not an autonomous production agent. Start with advisory-only use; enable specifically verified tools only under host policy. The framework is not itself a sandbox.

Governance should be proportionate to the consequences: conversation and analysis do not need the same action-approval gates as modifying files, calling external services or operating critical systems. Production, child-facing education, clinical decision-making and public infrastructure are outside the current qualified scope.

See [intended use, deployment profiles and pilot acceptance criteria](docs/INTENDED_USE.md) for the proposed scope, threat model, concrete example and remaining gates. This proposal is subject to maintainer review and is not a deployment authorization.

## 🏗️ Architecture

```mermaid
flowchart TD
    H([👤 Human decision-maker]) --> D
    subgraph Q[Quillan runtime stack]
        D[quillan_dreams<br/>DREAMS advisory orchestration] --> G
        G[quillan_inference<br/>versioned inference gateway] --> R[quillan_runtime<br/>council transformer · CPU]
        G --> O[Ollama backend<br/>hash-pinned GGUF weights]
        D -. proposes actions .-> M[quillan_mcp<br/>tool discovery & dispatch]
        M --> A{quillan_authz<br/>default-deny check}
    end
    A -- signed, single-use human grant --> T[(MCP tool)]
    A -- anything else --> X[❌ refused & audited]
    D -- review_required --> H
```

Models **advise**. People **decide**. Every tool dispatch must pass host authorization: only explicitly policy-permitted reads may be allowed automatically; writes and external side effects require a signed, single-use, host-issued grant representing human approval. Unknown or disallowed calls are refused. The audit chain is tamper-evident, not tamper-proof.

## 📦 Packages

| Package | What it does | Tests |
| --- | --- | --- |
| [`quillan_runtime`](quillan_runtime/) | The 32-expert council transformer (CPU reference), strict versioned checkpoints, and refusal to load synthetic or placeholder weights | `runtime_tests/test_runtime.py` |
| [`quillan_inference`](quillan_inference/) | The `quillan.inference/v1` contract. A fail-closed gateway with backends for the reference model, **Ollama** (pinned to the weights' SHA-256) and a deterministic synthetic test model | `test_inference.py`, `test_ollama.py` |
| [`quillan_dreams`](quillan_dreams/) | DREAMS: three human stages and four advisory model roles. Results are `blocked`, `diagnostic_only` or `review_required`, and it never authorises anything itself | `dreams_tests/` |
| [`quillan_authz`](quillan_authz/) | Tool authorisation: default-deny policy, HMAC-signed single-use grants, a hash-chained audit log, and durable SQLite storage | `test_authz.py`, `test_authz_storage.py` |
| [`quillan_mcp`](quillan_mcp/) | Read-only MCP tool discovery, with tool effects taken from host-verified pins; every dispatch goes through `quillan_authz` | `mcp_tests/` |

## 🚀 Quick start

```bash
git clone https://github.com/ryansctt1994-sudo/Quillan-v4.2-repo.git
cd Quillan-v4.2-repo
pip install -r requirements-runtime.txt          # CPU PyTorch is all the core needs
pip install -r requirements-mcp.txt              # optional: MCP SDK for the tool gateway

python -m quillan_runtime smoke                  # build, checkpoint and reload a council model
python -m quillan_dreams --synthetic-demo        # run a full DREAMS decision on a synthetic backend
python -m unittest discover -s runtime_tests     # runtime, inference, Ollama, authz tests
python -m unittest discover -s dreams_tests
python -m unittest discover -s mcp_tests
```

<details>
<summary><b>🦙 Serve a real local model through Ollama</b></summary>

```python
from quillan_inference import InferenceRequest, run_inference
from quillan_inference.ollama import OllamaBackend

model = OllamaBackend(
    'crashoverridex/quillan-ronin-mini',
    expected_sha256='7ae047fb2b5e7ef1fbc8b42cfae31443a46c317bddf867c15c410f2404ca8559',
    provenance='Qwen2.5-0.5B-Instruct with late-layer weight edits',
    num_ctx=8192)
print(run_inference(model, InferenceRequest('demo-1', 'Hello, Quillan.', 64)).text)
```

The adapter refuses to run if the served weights don't match the pinned hash, and it refuses any prompt that Ollama would silently truncate.

</details>

## 📊 Project status

| Area | Status |
| --- | --- |
| Runtime, inference, DREAMS, authorisation, MCP | ✅ Implemented · tested · CI green on Python 3.11 & 3.13 |
| Provenance of published Quillan models | ✅ Verified at tensor level: [evidence](docs/evidence/2026-12-01-published-model-provenance.md) |
| Council vs. dense experiment | ⏸️ Paused at 2 of 9 runs, so there's **no verdict yet**. The plan was fixed before any run: [plan](experiments/council_vs_dense/PLAN.md) · [status](experiments/council_vs_dense/results/STATUS.md) |
| Trained native council model | ⏳ Not yet. The original ONI checkpoints record 2–100 training steps |
| Sparse (top-k) routing, BitNet, CUDA | ⏳ Research track |
| Production use | 🚫 Not authorised. This is a research repository |

## 🔬 Evidence and experiments

- 📑 [**EVIDENCE_STATUS.md**](EVIDENCE_STATUS.md): which claims are established and which are design narrative
- 🧾 [**Model provenance**](docs/evidence/2026-12-01-published-model-provenance.md): what the published Quillan models actually are, with SHA-256 hashes
- 🧾 [**Runtime reproduction**](docs/evidence/2026-12-01-phase2-reproduction-and-checkpoints.md): an independent re-run of the reference runtime
- 🧪 [**Council vs. dense**](experiments/council_vs_dense/PLAN.md): does the council's learned gating beat an equally sized plain layer? Plan, data and decision rules were committed before any training run. Currently **paused at 2 of 9 runs** ([status](experiments/council_vs_dense/results/STATUS.md))
- 🗺️ [**Roadmap and handoff**](docs/HANDOFF.md): what's next, in priority order

## 📜 The original Quillan

Josh's original README is preserved in full in **[QUILLAN_ORIGINAL_README.md](QUILLAN_ORIGINAL_README.md)**, with its history intact. The only change is the evidence-boundary banner added in October 2026. It holds the vision, the council and persona system, the reasoning engine, platform setup guides for running Quillan as a system prompt, simulations, books and songs. The research corpus lives in [`Quillan-v4.2-model/`](Quillan-v4.2-model/), [`Formal Papers/`](Formal%20Papers/) and the per-platform folders.

## 🤝 Credits

- **Joshua Don Lee (Josh, [CrashOverrideX](https://huggingface.co/CrashOverrideX))**: founder. Original vision, council architecture and the Quillan corpus.
- **Ryan (Weaver)**: research direction, coordination, review and stewardship of this fork.
- **AI-assisted implementation**: Claude Code, ChatGPT/Codex and Grok, all under Ryan's direction. Exactly who wrote what is disclosed in [ATTRIBUTION.md](ATTRIBUTION.md).

## ⚖️ License

Quillan v4.2 © 2025 Joshua Don Lee. Licensed under the [Apache License 2.0](LICENSE), with the [Commons Clause License Condition v1.0](Common%20Creative%20License) and the [Quillan Patent Prohibition Rider](Patent%20rider). See [NOTICE](NOTICE). Read all three before any commercial use.

<div align="center">
<br>
<sub><i>Preserve the origin. Advance the science. Share the credit.</i></sub>
</div>

The [claim registry](CLAIMS.yaml) links the enhanced-council structural tests to
their [retained receipts](evidence/README.md). [Limitations](LIMITATIONS.md)
describes the scope of those measurements.
