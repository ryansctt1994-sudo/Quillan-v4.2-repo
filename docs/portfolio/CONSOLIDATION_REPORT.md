# Weaver Nexus consolidation report (2026-12-01)

**Goal:** one canonical, modular, reproducible intelligence stack, federated through shared contracts rather than merged into a monorepo, with provenance, history and human authorization preserved.

**Author:** Claude Code, for Ryan (Weaver). It was reviewed against corrections from ChatGPT, which are incorporated below.
**Machine-readable inventory:** [`inventory-2026-12-01.json`](inventory-2026-12-01.json)
**Intended home:** `Weaver_Os` (the registry's canonical verification spine). It is staged here until this session has push access there.

> No claim without a receipt. No authority without authorization. Passing unit tests are bounded local evidence, not independent reproduction or production readiness.

## 1. Inventory (P0)

- **83 repositories** on `ryansctt1994-sudo`: **22 non-fork**, **61 forks**. An earlier figure of "84" in conversation was a miscount. `Weaver_Os/PORTFOLIO_REGISTRY.md` lists 73 and needs reconciling.
- **"Non-fork" is GitHub status, not proof of authorship.** That question is tracked per repository in the registry.
- **Licenses:**
  - Non-fork repos without a root license: `LogOS`, `Symmind-Protocol`, `V.-G.-I-`.
  - 17 forks without one.
- **Fork parents** not in the registry: `quillan.cpp`, `MCP-DevKit`, `Validation-test-kit-`, `muse-open-kernal-research-`, `Labyrinth-OS-Core-T81_WeaverNexus`. They need the GitHub API, which this session can't use for those repos.
- **README-only or placeholder repos:** `V.-G.-I-`, `SynthaMed`, `Weaver-Governed-RSI`, `Angela-Quillan-T81`, `Lumen-Elpis`.
- **`symmindprotocol618-dev`** is the recorded upstream of `Quillan-v4.2-repo`, `OpenMythos`, `Quillan-` and `Lumen`. Whether it is the owner's former account is **unconfirmed**.

### Verified test runs

All runs: Python 3.13.18, torch 2.15.0+cpu, pytest 9.1.1, on each repo's HEAD commit, recorded in the JSON.

| Repository | Result |
| --- | --- |
| `Weaver_Os` | 811 passed |
| `Weaver--Cathedral-` | 389 passed, 1 skipped |
| `Assurance-Lab` | 126 passed |
| `Quillan-v4.2-repo` | 109 run, OK (1 opt-in live test skipped) |
| `SacredGeoCore` | 31 passed |
| `zorel-kernel` | 27 passed |
| `cathedral-verified` | 15 passed |
| `A.G.I-Seed-` | 10 passed |
| `OpenMythos` | 62 passed, **14 failed** (§4) |

**Notes on these runs:**
- **Hand-installed dependencies:** `Weaver_Os` and `Weaver--Cathedral-` pass only after installing their `dev` extras by hand (`rfc8785`, `PyJWT`; `hypothesis`, `jsonschema`), and `OpenMythos` needs `transformers` at import time.
- **Version pin:** Cathedral pins `pytest<9`, but these runs used pytest 9.1.1.
- **Not run here:** the Lean projects (`Alpha-OmegaLeanTeam`, `introspection-twin`), `LogOS` (Rust) and `reson8-Labs` (Bun/TypeScript).

## 2. Dependency graph: the stack exists in documents, not yet in code

Across the 22 non-fork repos plus Quillan, code and config reference sibling repositories in **only two places**:

```
Quillan-v4.2-repo ──submodule──▶ quillan.cpp, muse-open-kernal-research-, MCP-DevKit, Validation-test-kit-
Weaver--Cathedral- ──reference──▶ zorel-kernel
```

Everything else stands alone. That explains the duplication in §3. Proposed layering, with the shared contract foundation applying to every layer. **This is not yet an integrated deployment.**

```
Neural computation   OpenMythos · quillan_runtime
Cognition            quillan_dreams · quillan_inference
Verification         Weaver_Os (WX-CJSON-1, WX-RECEIPT-1) · Assurance-Lab · Lean projects · SacredGeoCore
Governance           Weaver--Cathedral- · quillan_authz · cathedral-verified
Discovery (Forge)    SacredGeoCore · Weavers-Forge-
──────────────────────────────────────────────────────────────────────────────────────
Shared foundation    WX-CJSON-1 serialization · per-kind receipt schemas · pinned integration manifest · acceptance suite
```

## 3. Canonical serialization (P1)

`Weaver_Os` already defines **WX-CJSON-1**: the [spec](https://github.com/ryansctt1994-sudo/Weaver_Os/blob/main/governance/specs/WX-CJSON-1.md), a reference implementation, **19 valid and 14 rejection vectors**, and RFC 8785 divergence notes. **Adopt and extend it; do not rebuild it.**

### Divergence across the five implementations found

Seven configurations were tested on the same inputs: Quillan, Weaver_Os, SacredGeoCore, Cathedral's three profiles, and the `rfc8785` reference library.

| Input | Outcome |
| --- | --- |
| Plain ASCII strings and integers | All agree |
| Float `1.0` | Three outcomes: Python repr (Quillan, Cathedral weaver/zorel profiles), JCS `1` (Cathedral JCS, rfc8785), or rejected (Weaver_Os, SacredGeoCore) |
| Key order, astral vs. BMP characters | Code-point order (Quillan, SacredGeoCore, Cathedral weaver profile) vs. UTF-16 order (Weaver_Os, JCS); zorel's profile differs again |
| Integer 2⁶⁰ | Accepted (Quillan, SacredGeoCore, Cathedral weaver/zorel) vs. rejected (Weaver_Os, JCS) |

### Quillan measured against WX-CJSON-1

- **Valid vectors:** matches 18/19. Fails `V12-key-order-utf16`.
- **Rejection vectors:** wrongly accepts 9/14: X01 and X02 (floats), X03 (exponent), X06 and X14 (duplicate keys), X07 (byte-order mark), X09 (lone surrogate), X10 and X11 (integers outside ±2⁵³).
- **Why it matters:** `quillan_authz` grants and audit entries carry float timestamps, so they can't be expressed in WX-CJSON-1 today.

### Migration plan for Quillan (isolated branch, versioned, nothing silent)

1. **Version the contracts.** Add `quillan.authz/v2` and `quillan.dreams/v2`, serialized with WX-CJSON-1. `v1` stays readable and verifiable under its original profile. Historical hashes are **never recomputed**, and outstanding v1 grants are **not converted**; they expire under v1 rules.
2. **Timestamps become integers:** epoch milliseconds in v2. Scientific floats stay in separately hashed artifacts, with exact decimal strings or scaled integers in receipt metadata.
3. **Strict parsing:** reject duplicate keys, the byte-order mark and lone surrogates, and use UTF-16 key order, by reusing `weaver_contracts` rather than reimplementing it.
4. **Conformance:** Quillan's CI runs the Weaver_Os vector file, pinned by commit and SHA-256. Every implementation in §3 should do the same, or declare itself a legacy profile.
5. **Distinct schemas, shared serialization.** Decision records, inference receipts, verification results and authorization grants keep separate schemas. `WX-RECEIPT-1` covers ledger commits only. **A valid hash never confers authority.**

## 4. OpenMythos numerical repair reconciliation (P3)

The base was `6515866` for both the October 24 report ("numerical_correctness.md", Drive) and this run.

| Item | October report | Reproduced here | Status |
| --- | --- | --- | --- |
| ACT probability mass | Halting p = 0.1 with states 1, 2, 3 should give 2.7, not 0.6 | Base returns **0.600** | **Real defect.** An unhalted token gets no remainder on the last step |
| LTI diagonal in (0,1) | Rounds to 1 or underflows to 0; float16 and gradient issues | Base returns **A = 1.0** and **A = 0.0** at extreme parameters | **Real defect.** Breaks the documented guarantee |
| Invalid loop budgets | `n_loops=0` silently selects the default | Visible in code (`n_loops or default`) | Real defect |
| Large-gradient LTI test | Fixed by the candidate | Fails in the full suite, passes alone | **Real defect** exposed by random state, **not** harmless flakiness. An earlier remark in this session wrongly called it flaky |
| 13 RoPE failures | Fixtures pass a 32-position table for shorter inputs | Same. The full model slices correctly and runs | Test-fixture defect |

**Repairs to recover, not re-implement:** `OpenMythos_LTI_ACT_Fixes_2026-10-24.zip`, `…_v2_2026-10-24.zip` and `OpenMythos_RoPE_Fixture_Repair_2026-10-25.zip`, in Drive folder *OpenMythos-Repairs-2026-10*. The report says the candidate passes 35/35 new numerical tests. **This has not been re-verified here:** the archives haven't been unpacked in this session yet. The twelve-run training experiment named in the review was not inspected either.

**Next steps:**
1. Apply the v2 candidate and the RoPE fixture repair on a branch at `6515866`.
2. Re-run the 35 numerical tests and the 76 existing ones.
3. Add CI. Make `transformers` an optional import.
4. Note: corrected ACT aggregation changes outputs at the same shapes, so **historical checkpoints and results don't transfer**.

## 5. Roadmap

| P | Workstream | Acceptance condition | State |
| --- | --- | --- | --- |
| P0 | Inventory | Every repo classified by commit, provenance, license, dependencies, purpose, evidence | **Draft done** (this report and the JSON). Registry reconciliation and 5 fork parents pending |
| P1 | Canonical serialization | Every participating implementation passes the WX-CJSON-1 vectors, or declares a legacy profile | Gap measured (§3); Quillan plan ready |
| P2 | Receipt interoperability | Cross-repo verification with no authority escalation | Needs per-kind schemas on WX-CJSON-1 |
| P3 | OpenMythos recovery | Numerical repairs, fixed fixtures, CI | Defects reproduced; archives to recover |
| P4 | Quillan integration | Versioned inference and authorization contracts | Plan in §3 |
| P5 | Unified acceptance | End-to-end tests across the neural, cognitive, verification and governance boundaries | Needs the integration manifest (pinned commits of each component) |
| P6 | Reproducible release | Pinned commits, dependency locks, artifact hashes, documented commands | Not started |

## 6. Decisions needed from the owner

1. **Push access** to `Weaver_Os` (to move this report and reconcile the registry) and to `OpenMythos` (to apply the October repairs). This session can only read them.
2. **Quillan v2 migration:** go-ahead for the versioned WX-CJSON-1 migration on an isolated branch.
3. **The October repair archives:** attach them to this session, or have another assistant with Drive file access apply them.
4. **Confirm whether `symmindprotocol618-dev` is your former account.**
5. **License the three unlicensed non-fork repos.**
