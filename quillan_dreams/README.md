# DREAMS orchestration: Phase 3B

Advisory-only orchestration on the Phase 3A inference contract at commit ae0707f575b35e1706ebaf321770cf968d4b9e3c (PR #8). No model weights or MCP tools are required. No automatic execution or authorization is implemented.

## Quick start

From the repository root, Python 3.10+:

    python -m unittest discover -s dreams_tests -v
    python -m quillan_dreams --synthetic-demo

The demo requires explicit synthetic opt-in and yields diagnostic_only, seven stage receipts (three human-input stages and four model calls), and a null proposal. This is plumbing verification, not a demonstration of model intelligence.

Library interface:

    from quillan_inference import BackendRegistry, SyntheticBackend
    from quillan_dreams import DecisionRequest, RunPolicy, run_decision

    registry = BackendRegistry()
    registry.register("test", SyntheticBackend(max_context_tokens=8192))
    request = DecisionRequest("example", "Compare build options", ("Reproducible",))
    result = run_decision(registry, request, RunPolicy("test", max_new_tokens=32, allow_synthetic=True))
    print(result.to_dict())

## Contract and boundaries

quillan.dreams/v1: immutable input and run policy, ordered stage receipts and a decision record. Define, Refine and Examine record caller-supplied inputs (not model analysis). Activate produces alternatives. Manage uses evidence and risk roles. Select synthesizes a proposal. All model outputs are unverified; same-backend sequential roles are not independent agents or validators. No automatic re-planning, retrieval, tool execution, authorization, or MCP connectivity yet.

Policy requires a named backend; there is no fallback. Synthetic and declared external backends are denied by default. External opt-in explicitly permits sending decision inputs and prior advice to the registered backend; it is not network sandboxing. Registered backend implementations must be trusted; self-declared identity does not establish provenance or confinement. Prompts treat supplied evidence and earlier model text as untrusted, but this is not a prompt-injection guarantee. Records may contain sensitive inputs and outputs; the library does not persist or transmit records independently of inference. Hosts must govern disclosure, storage and redaction.

Limits: four calls, one overall monotonic cooperative deadline (at most 300 seconds), bounded per-role completion budget, bounded input/prompt/output sizes. The inference gateway handles backend-specific tokenization and context rejection. A malformed response, identity drift, timeout or backend error blocks the decision and retains prior successful receipts. No fallback to a different backend. A hung or malicious backend cannot be forcibly stopped by this in-process mechanism; process isolation is a future gate.

Statuses: blocked (no proposal), diagnostic_only (synthetic, no proposal), review_required (non-synthetic unverified proposal). A model claiming approval cannot change authorization state because no authorization API exists. A trusted human host must separately assess and authorize consequential actions. Receipts include request ID, prompt hash, model identity, generated advisory output, token counts, finish reason and latency; hashes are not signatures or tamper-proof logs.

## Verification receipt

Local Python 3.13.5; all 16 new tests passed against hash-matched copies of the four Phase 3A interface modules (__init__, contracts, backend, synthetic) at the pinned parent commit. Explicit synthetic CLI smoke returned diagnostic_only, seven receipts, no proposal. External path exercised by a scripted test double only. No actual remote inference, trained model, Phase 3A full-suite rerun, MCP or hardware validation was performed in this phase. Local environment cannot resolve GitHub, so source copies were obtained through the connector and compared by Git blob hash.

Next: review the Phase 3A contract, add constrained MCP tool discovery and read-only evidence adapters, design separate human authorization and execution contracts, run combined CI, add real backend evaluation and process isolation. Preserve the native model and tokenizer recovery/training track separately.
