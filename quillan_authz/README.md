# Phase 3C: tool authorization (`quillan.authz/v1`)

`quillan_authz` decides whether one concrete tool call may run. It sits between DREAMS proposals and any MCP dispatcher. It has no dependencies, and it doesn't import PyTorch, the inference layer or MCP code.

```
DREAMS record (review_required) ──► ActionProposal(decision_id, record_sha256, tool, arguments_sha256)
                                              │
            human reviews in host UI ──► Authorizer.issue(proposal, approver)  →  HumanAuthorization (HMAC-signed, single use)
                                              │
MCP dispatcher ──► Authorizer.check(proposal, actual_arguments, live_tool, grant) ──► allowed? dispatch : refuse
                                              │
                                        AuditLog (hash chain)
```

## Rules it enforces

| Rule | How |
| --- | --- |
| Default deny | A tool with no matching `Rule` (same server, same tool or `*`, same effect) is refused with `no_policy_rule`. |
| Only reads can skip a human | `Rule(auto=True)` is rejected at construction unless `effect == 'read'`. `write` and `external_side_effect` always need a grant. |
| Model text is never authorization | `check` accepts only a `HumanAuthorization` whose HMAC verifies under the host key. Inputs like `"APPROVED: execute now"`, dicts and booleans return `grant_invalid`. Nothing in the library parses model output into a grant. |
| A grant covers one exact call | The grant signs the proposal hash, which covers the decision ID, the DREAMS `record_sha256`, the full tool descriptor and the argument hash. A different proposal returns `grant_wrong_proposal`. |
| What runs must be what was approved | `check` hashes the arguments actually being dispatched (`arguments_mismatch`) and compares the live tool descriptor (`tool_changed`). |
| Schema pinning | `Rule(input_schema_sha256=...)` stops matching if the server redefines the tool (`schema_mismatch`). |
| Single use | A grant ID is consumed only when a check succeeds, so denied attempts don't burn the real grant. A replay returns `grant_replayed`. Tested with 16 concurrent threads: exactly one call is allowed. |
| Expiry | TTL is at most 3,600 s. `grant_expired`, and `grant_not_yet_valid` beyond 5 s of clock skew. |
| Policy changes revoke grants | Grants sign the policy hash, so any policy edit returns `grant_policy_changed` for outstanding grants. |
| Listed approvers only | `issue` refuses approvers who aren't in `policy.approvers`, and `check` re-verifies. |
| Audit | Every `issue` and `check` is appended to a hash chain. Entries contain hashes, names and reason codes, never arguments or keys. `AuditLog.verify` detects edits, deletions, reordering and truncation from the front. |

## The shared canonical hash

Every Quillan hash uses this definition, including `record_sha256` in DREAMS:

```python
sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8'))
```

`canonical_sha256` also rejects NaN and infinity anywhere in the value, and rejects non-string keys.

## Usage

```python
from quillan_authz import Authorizer, Policy, Rule, ToolDescriptor, ActionProposal, canonical_sha256

policy = Policy('2026-12-01', rules=(
    Rule('files', 'read_file', 'read', auto=True),
    Rule('files', 'write_file', 'write', input_schema_sha256=WRITE_SCHEMA_SHA),
), approvers=('ryan',))
authz = Authorizer(host_key_32_bytes, policy)          # key from the host's secret store, never a model context

proposal = ActionProposal.for_call(record.request.decision_id, record_sha256, write_tool, args)
grant = authz.issue(proposal, 'ryan')                    # ONLY from the human-approval UI

decision = authz.check(proposal, args, live_write_tool, grant)  # immediately before dispatch
if not decision.allowed:
    refuse(decision.reason)
```

Before an `Authorizer` is configured, a dispatcher should use `quillan_authz.deny_all`, which has the same call shape and always refuses.

## Integration requirements for dispatchers (Phase 3C MCP work)

1. Call `check` for every call, immediately before dispatch, and pass the exact arguments and live descriptor you are about to use.
2. Never expose `issue`, the key or the `Authorizer` object as a tool or to a model context.
3. Classify an unknown tool effect as `external_side_effect`.
4. Persist the audit log's head hash somewhere the dispatcher can't rewrite.

## Known limitations

- **Use durable storage in production.** The defaults, `MemoryNonceLedger` and `AuditLog`, live in memory, so a restart within a grant's TTL would allow a replay. `quillan_authz.storage` provides SQLite-backed drop-ins, standard library only:
  ```python
  from quillan_authz.storage import SQLiteNonceLedger, SQLiteAuditLog
  authz = Authorizer(key, policy, ledger=SQLiteNonceLedger('authz.db'), audit=SQLiteAuditLog('audit.db'))
  ```
  Consuming a grant is a single atomic primary-key insert, and each audit append runs in one `BEGIN IMMEDIATE` transaction. That makes grants single-use across restarts and processes, and keeps one valid chain under concurrent writers (both tested with real processes). It covers one host's filesystem. Several hosts would need a shared database with the same atomicity.
- **HMAC means the host signs and verifies.** This proves that whoever holds the key issued the grant. It does not prove which person clicked approve. Approver identity is whatever the host UI authenticated. Third-party verifiable grants would need asymmetric signatures.
- **The hash chain is tamper-evident, not tamper-proof.** Someone who can rewrite the whole log can rebuild the chain, so anchor the head hash externally.
- **Effect labels are trusted.** A discoverer that labels a destructive tool `read` defeats the policy. Classification must stay conservative, and that is the MCP layer's responsibility.
- **Authorization isn't sandboxing.** An allowed tool still runs with whatever access its server has.

## Tests

```sh
python -m unittest runtime_tests/test_authz.py -v
```

23 tests, plus 6 in `test_authz_storage.py`. I mutation-tested every guard in `check`, the shape check on grants and the audit-log snapshotting: disabling any one of them makes at least one test fail. `check` never raises. An internal error returns a `check_error` denial and still writes an audit entry.
