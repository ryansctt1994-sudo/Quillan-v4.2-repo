# Phase 3C MCP gateway

The gateway accepts initialized async MCP Python SDK sessions from the host.
The host configures the server name and deployment version, owns the sessions,
and handles transport timeouts and server authentication. `list_servers()`
returns those configured names and `await list_tools()` pages through MCP
`tools/list`. Discovery returns a `ToolDescriptor` per tool without invoking it.

Host-verified `read` and `write` classifications are pinned to the server name,
tool name, deployment version and canonical input schema digest. Every other
tool is classified as `external_side_effect`, including tools whose own
annotations claim they are read-only. Verify the deployment and tool behavior
before pinning an effect. Use a new version when tool behavior changes.
A live descriptor can detect changes in the listed schema and selected tool.
A server that changes its behavior while keeping the same descriptor remains
outside that check.

## Host call flow

1. Run DREAMS and retain a `review_required` record with a visible proposal.
2. In trusted host code, select a discovered descriptor and explicit JSON
   arguments, then call `prepare_action(record, descriptor, arguments)`. The
   proposal binds the record hash, the descriptor and the canonical argument hash.
3. If the policy requires a grant, have the authenticated human review the
   exact proposal and arguments through the host approval UI.
4. Call `await gateway.dispatch(record, proposal, arguments, grant=grant)`.
   The gateway takes an argument snapshot, refreshes the live descriptor and
   calls `Authorizer.check` before invoking the tool. Only an explicit allow
   permits a call. The gateway never retries calls. A grant consumed before a
   transport error is still single-use.

The standalone branch stays fail-closed using a deny-all check. With
`quillan_authz` installed, the host must explicitly supply an `Authorizer` to
enable dispatch. Keep the gateway, sessions and authorizer in trusted host
code. The host should expose discovery only to callers who can see the catalog.

## Feed evidence back into DREAMS

For a verified read tool, use
`await collect_evidence(gateway, request, record, proposal, arguments, grant=grant)`
to get an updated request for a follow-up run with the same decision ID.
Collection uses the same dispatch gate. Structured results or text blocks
become untrusted `SensitiveText` evidence and must fit the existing DREAMS
input limits. To share the evidence with a role, name it explicitly in
`RunPolicy.sensitive_roles`. This includes provider disclosure when an external
backend is used. A diagnostic or blocked DREAMS result cannot supply the
review-required binding for this flow.

## Verification

`python -m unittest discover -s mcp_tests` exercises discovery and default
denials. The cross-branch tests also exercise exact grants, argument and
schema changes, replay and redaction with PR #10 on the import path. The
in-memory MCP test additionally needs the optional Python SDK (`mcp<2`).

Install the supported SDK with `pip install -r requirements-mcp.txt`.
A server can redefine a tool between discovery and `call_tool`. Host verification
and the authorization check cannot make those two protocol operations atomic.
Tool results are untrusted prompt-injection sources even for verified reads.
Oversized evidence uses bounded chunks. The first chunk records the original
Unicode character count and SHA-256 of the UTF-8 text. Multiple text blocks
are joined with a newline. A truncated prefix carries a `[truncated]` marker.
