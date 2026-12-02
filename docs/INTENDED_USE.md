# Quillan — intended use and deployment boundaries

**Status:** proposed research scope, maintainer review required. Not a deployment authorization.
**Baseline:** Quillan main at `de2ec1e2ced56736134bb42ed8c7008899b6e9ed`. The proposed operating profiles below are design requirements, not implemented profile presets or certification.

## 1. The case

Quillan is being developed as a model-agnostic, human-supervised cognitive and decision-support layer for technical research and engineering. It helps an adult researcher or developer frame a decision, compare alternatives, evaluate supplied evidence, identify risks, and propose a next action for a person to assess. It is not a replacement for expert judgment, a general-purpose autonomous executor, or an assurance that a model's answer is correct.

Initial deployment target: a trusted developer workstation or a research environment isolated by the host (e.g., restricted container or VM). Begin with synthetic or non-sensitive data, a named local inference backend, and no external tools. A later pilot may enable specifically verified MCP tools and a disposable workspace. External model calls require explicit opt-in; local inference alone does not establish isolation or confidentiality.

## 2. Context-specific governance

| Context | Expected controls | Qualification |
| --- | --- | --- |
| Advisory conversation / research | No action tools; bounded calls; evidence and uncertainty labels; data minimization | Initial research target; advisory orchestration exists |
| Read-only technical investigation | Host-pinned read tools, least privilege, verified data destinations, bounded retrieval, untrusted results, audit | Controlled pilot target; MCP and authorization primitives exist; deployment validation pending |
| Sandboxed coding / engineering | Disposable checkout, no production credentials, restricted network, human review of exact mutations, scoped grants, tests and rollback | Proposed pilot; host isolation and UI integration required |
| Production coding / operations | Independent deployment controls, separation of duties, change approval, incident response, monitored rollback | Not qualified; separate evaluation required |
| Child-facing education | Age-appropriate behavior, safeguarding, privacy, accessibility, institutional oversight | Outside current scope |
| Healthcare, public infrastructure, safety-critical systems | Domain-specific safety case, regulatory assessment, independent assurance, operational resilience | Outside current scope; no deployment authorization |

These are operating contexts, not a universal risk ladder or safety claim. Read-only operations can disclose sensitive data or induce downstream actions; classify actual behavior and data destinations, not just a tool's name. Policy should default to deny and only allow the least privilege required. A human grant is necessary for permitted writes and external side effects, but is not sufficient to establish safety. Some actions must remain prohibited regardless of approval.

## 3. Concrete pilot: research-to-reviewed-code workflow

A developer wants to compare two approaches to correcting a numerical regression in an experimental repository.

1. The human supplies problem, success criteria, constraints, values and permitted evidence (DREAMS Define, Refine, Examine).
2. Advisory model roles propose alternatives, examine supplied evidence, assess risk and synthesize a recommendation (Activate, Manage, Select). Outputs remain unverified; sequential roles on the same backend are not independent witnesses.
3. If a verified read is necessary, trusted host code prepares the precise tool call and checks policy. Unknown tools, changed descriptors and disallowed data access are refused.
4. The human reviews a proposed patch and the exact tool call. The trusted host checks the current tool and arguments, policy, grant signature, expiry and replay state before dispatch. If permitted, changes are made only in a disposable checkout by a host-confined tool.
5. A separate test runner checks the proposed change against fixed acceptance criteria. The human reviews results and decides whether to accept or reject the patch. No deployment or automatic merge.

The full pilot above is a proposed integration demonstration. Existing primitives support parts of the flow; a real sandbox, trusted approval UI, test runner and end-to-end qualification must be supplied and verified.

## 4. Current implementation and limits

- [DREAMS](../quillan_dreams/README.md): bounded advisory orchestration and structured records. No model output can directly authorize an action. Outputs are unverified.
- [Inference](../quillan_inference/): named local or explicitly enabled backend; identity and artifact checks do not prove model quality or safety.
- [Authorization](../quillan_authz/README.md): default-deny, verified reads can be policy-auto-allowed, exact-proposal HMAC grants for writes/external side effects, expiry, replay controls and audit chain. HMAC attests to the host key holder, not independently to the human identity. Durable SQLite supports a single host; external anchoring and multi-host coordination remain deployment concerns.
- [MCP gateway](../quillan_mcp/README.md): trusted host configures sessions and effect pins, refreshes descriptors before dispatch and treats tool results as untrusted. A server can still change behavior without changing its descriptor; check and dispatch are not atomic at the remote server.
- [Runtime](../quillan_runtime/README.md): CPU reference implementation and synthetic smoke tests; no qualified trained native council model or production serving claim.

Authorization is not sandboxing, receipt integrity is not truth, and successful tests are not a safety certification. The host must supply operating-system isolation, resource limits, network and secret restrictions, authenticated approval, durable storage and monitoring appropriate to the context. Treat untrusted input, model output and tool results as data, not privileged instructions.

## 5. Proposed pilot acceptance criteria

| Gate | Testable criterion |
| --- | --- |
| Advisory-only | All attempted tool dispatch is refused with no authorizer or policy. No external backend without explicit opt-in. |
| Tool boundaries | Unknown or changed descriptors, altered arguments, expired, replayed or invalid grants are denied before invocation; test server records zero invocations on denied attempts. |
| Isolation | A disposable tool cannot read a host secret, access a disallowed path or connect to a disallowed destination; tests run against the actual OS isolation, not just a mock. |
| Evidence and privacy | No marked sensitive input appears in unauthorized role prompts or exported records; injection test fixtures cannot bypass dispatch policy. Review any residual output disclosure risk. |
| Audit and recovery | An externally anchored audit head detects rewriting; restart preserves nonce consumption; failed or refused actions remain reviewable. |
| Decision quality | Compare advisory-only and DREAMS-assisted tasks on a preregistered held-out technical task set using correctness, evidence citation accuracy, human review time, failure rate and cost. Report negative findings. |
| Human authority | No direct model access to signing keys or grant issuance, no auto-merge, no deployment, explicit human review of the final change. |

All gates are required for the proposed tool-enabled pilot. No claim that they are satisfied by current unit tests. The first acceptance demonstration should remain non-production and use non-sensitive test artifacts.

## 6. Non-goals

No autonomous production operation, AGI claim, high-stakes decision delegation, universal compliance claim, child-facing deployment or independent assurance claim. Preserve founder attribution, historical receipts, existing licenses and review requirements. Any expansion of scope requires an explicit use-case statement, stakeholder and threat analysis, appropriate evidence, and human authorization.
