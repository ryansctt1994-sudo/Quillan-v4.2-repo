# DREAMS orchestration: Phase 3B

Advisory-only orchestration on the Phase 3A inference contract at commit 637cb93794d5a0024c4bab72c541ad43dfb4c341 (PR #8). No model weights or MCP tools are required. No automatic execution or authorization is implemented.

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

Policy requires a named backend; there is no fallback. Synthetic and declared external backends are denied by default. External opt-in permits sending the role-specific decision view and eligible prior advice to the registered backend; it is not network sandboxing. Registered backend implementations must be trusted; self-declared identity does not establish provenance or confinement. Prompts treat supplied evidence and earlier model text as untrusted, but this is not a prompt-injection guarantee. The library does not persist or transmit records independently of inference. Hosts govern record storage and mark any inputs that require redaction.

Limits: the problem permits 4,096 Unicode characters and each list item permits 1,024. Serialized input is capped at 16,000 characters, including JSON syntax and control-character escapes. Prompts and CLI records preserve ordinary Unicode text. The workflow has four calls, one overall monotonic cooperative deadline (at most 300 seconds), bounded per-role completion budget, bounded input/prompt/output sizes. The inference gateway handles backend-specific tokenization and context rejection. A malformed response, identity drift, timeout or backend error blocks the decision and retains prior successful receipts. No fallback to a different backend. A hung or malicious backend cannot be forcibly stopped by this in-process mechanism; process isolation is a future gate.

Statuses: blocked (no proposal), diagnostic_only (synthetic, no proposal), review_required (non-synthetic unverified proposal). A model claiming approval cannot change authorization state because no authorization API exists. A trusted human host must separately assess and authorize consequential actions. Receipts include request ID, prompt hash, model identity, generated advisory output, token counts, finish reason and latency; the decision record also exposes `record_sha256`. It hashes the exported JSON payload excluding the hash field itself, using sorted keys, compact separators, unescaped Unicode, finite numbers and UTF-8. This digest binds to the exported receipt.

## Sensitive inputs

Wrap the problem or any individual criteria, constraint, value, stakeholder or
evidence item in `SensitiveText` to replace it with `[redacted]` in the receipt
and all advisory prompts by default. A trusted caller may set
`RunPolicy(..., sensitive_roles=('evidence',))` to let that role see the original
marked text. If the selected backend is external, this explicitly discloses the
marked text to that provider. A role that sees marked text has a `withheld`
receipt. Its output is omitted from the record and from all subsequent prompts
because it may repeat or paraphrase the marked input. If synthesis sees marked
text, the `review_required` result has no exported proposal.

## Verification receipt

Local Python 3.13.5; all 16 new tests passed against hash-matched copies of the four Phase 3A interface modules (__init__, contracts, backend, synthetic) at the pinned parent commit. Explicit synthetic CLI smoke returned diagnostic_only, seven receipts, no proposal. External path exercised by a scripted test double only. No actual remote inference, trained model, Phase 3A full-suite rerun, MCP or hardware validation was performed in this phase. Local environment cannot resolve GitHub, so source copies were obtained through the connector and compared by Git blob hash.

Next: review the Phase 3A contract, add constrained MCP tool discovery and read-only evidence adapters, design separate human authorization and execution contracts, run combined CI, add real backend evaluation and process isolation. Preserve the native model and tokenizer recovery/training track separately.
