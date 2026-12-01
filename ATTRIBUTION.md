# Attribution and provenance

> On 2026-12-01 Josh told Ryan he may "do what I need to do to improve Quillan overall" (reported by Ryan; Ryan holds the original message). This file records who built what, so that permission is used transparently. **Josh may amend anything here**, including how he is credited. Items marked **[confirm]** are not yet verified. Facts without that mark come from git history or the license files in this repository.

## Founding author

**Joshua Don Lee ("Josh")** created Quillan: its vision, the council philosophy and cognitive architecture, the original v4.2 implementation (`Quillan-v4.2-model/`), the research and narrative corpus, and the project's license terms. Quillan v4.2 is © 2025 Joshua Don Lee.

- **Git accounts:** `CrashOverrideX` is Josh's (65 commits, 2025-11-17 → 2025-12-26; confirmed by Ryan 2026-12-01). It is also his Hugging Face and Ollama account. `leeex1` (6 commits, 2025-11-17) is **[confirm]**.
- **How he'd like to be credited** (name, handle, wording): **[Josh to choose]**

## Other upstream contributors

- **`symmindprotocol618-dev`:** 17 commits, 2025-12-11 → 2026-03-27. This fork's parent repository. **[confirm identity and role]**

## This fork: research direction and stewardship

**Ryan ("Weaver")**, account `ryansctt1994-sudo`, commits from 2026-10-06. He:
- set the research goals and engineering priorities;
- coordinated several AI systems and made the design and acceptance decisions;
- reviewed and merged every change;
- set the evidence and authorization standards this fork follows.

## AI-assisted implementation (disclosed)

Most code and documentation added in this fork was written by AI systems under Ryan's direction and review:

| System | What it wrote | How git shows it |
| --- | --- | --- |
| Claude Code (Anthropic) | `quillan_inference` (incl. Ollama backend), `quillan_authz`, CI workflow, `docs/evidence/`, `docs/HANDOFF.md`, `experiments/council_vs_dense/` | commits by `Claude` or with `Co-Authored-By: Claude …` |
| ChatGPT / Codex (OpenAI) | `quillan_runtime`, `integration/`, `quillan_dreams`, `quillan_mcp` and their tests | **committed through `ryansctt1994-sudo`, with no AI marker in git.** This table is the disclosure. |
| Grok (xAI) | Reviews and proposals, including the council-vs-dense experiment design | no commits |

The AI systems make no authorship or ownership claims. How AI-assisted code is owned and licensed is an open question, to be settled between Josh and Ryan.

## Component map

Each component falls into one of four tracks:
- **Heritage:** Josh's original work.
- **Derivative:** new code implementing Josh's architecture.
- **Fork-independent:** new code with no Quillan source in it; candidate Weaver technology, pending Josh's view.
- **Integration:** code that connects the two.

| Path | Origin | Status in this fork | Track |
| --- | --- | --- | --- |
| `Quillan-v4.2-model/`, persona and research folders (`Claude/`, `Grok/`, `GPT/`, …), `Formal Papers/`, `Book Series/`, PDFs | Josh / upstream | Inherited, unchanged | Heritage |
| `LICENSE`, `Common Creative License`, `Patent rider` | Josh | Inherited, unchanged | Heritage |
| `QUILLAN_ORIGINAL_README.md` (formerly `README.md`), `requirements.txt` | Josh / upstream | **Modified in this fork** (evidence banner, dependency cleanup). The original README was renamed with history kept. | Heritage (modified) |
| `README.md` | this fork | New front page for the repository; links to the original | Fork-independent |
| `EVIDENCE_STATUS.md` | this fork | New (author: `ryansctt1994-sudo` **[confirm whether AI-assisted]**) | Fork-independent |
| `quillan_runtime/` | this fork, *derived from* Josh's `quillan_v4_2.py` | New implementation of his architecture | Derivative |
| `quillan_inference/`, `quillan_authz/`, `quillan_dreams/`, `quillan_mcp/`, `integration/`, tests, CI | this fork | New; no Quillan source code copied **[Josh to confirm whether he sees these as derivative]** | Fork-independent / Integration **[to agree]** |
| `docs/evidence/`, `docs/HANDOFF.md` | this fork | New | Fork-independent |
| `experiments/council_vs_dense/` | this fork | New; trains `quillan_runtime` | Derivative (tests Josh's architecture) |
| `components/*` (submodules) | separate repositories | Pinned references; each carries its own license | Third-party |

## What this file does not claim

- No rewriting of git history. Commits stay exactly as recorded, and this file is the supplementary record that corrects incomplete attribution (for example, AI work committed under Ryan's account).

- No change of ownership, and no relicensing of Josh's work.
- Nothing about the *Weaver Cathedral* project; its boundary with Quillan is an open question.
- No assessment of model quality. See `EVIDENCE_STATUS.md` and `docs/evidence/`.

*Preserve the origin. Disclose the method. Credit everyone.*
