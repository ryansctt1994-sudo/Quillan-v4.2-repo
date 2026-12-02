# WX-CJSON-1 migration — stage 1, opt-in boundary

This draft adds a serialization/integrity boundary, not an active v2 authorizer. Existing v1 hashes, signatures, SQLite audit chains, receipt fixtures, authorizers and outstanding grants remain unchanged. No fallback from v2 to v1; no schema guessing or automatic conversion. The external dependency is pinned to the exact Weaver_Os commit and its existing canonical implementation and vector blobs. Install only in an isolated review environment:

```sh
python -m pip install -r requirements-wx-cjson.txt
python -m unittest discover -s contract_tests -v
````

The suite verifies exact reference identities, all 19 valid and 14 rejection vectors, legacy float behavior, explicit schema binding, digest tampering, and duplicate-key rejection. It is not a full receipt schema or a signature test. The new API deliberately returns bytes/data/integrity booleans, not AuthzDecision.

## Required before enabling v2

- Define per-kind schemas for proposal, grant, audit, and DREAMS record, with domain-separated signatures and explicit profile binding. WX-RECEIPT-1 is ledger-only, not a substitute for these schemas.
- Define trusted clock semantics using integer epoch milliseconds for grants (positive bounded TTL, no rounding that extends authority), integer elapsed durations for DREAMS, and a precise representation of scientific values. Keep raw scientific artifacts separately hashed. No silent float coercion.
- Create explicit v2 host issuance and dispatch verification with default-deny unknown profiles, mismatched schemas, tool identity, policy changes, expiry, and replay. Verify atomic nonce use and SQLite chain versioning; preserve v1 verification and expiry rules. Never translate a v1 grant into v2.
- Pin dependency and interpreter locks, run all legacy and v2 security tests, review independently, then opt in via trusted host configuration. No automatic merge or production activation.

Status: draft boundary; actual v2 authorization and DREAMS receipt migration are not implemented.
