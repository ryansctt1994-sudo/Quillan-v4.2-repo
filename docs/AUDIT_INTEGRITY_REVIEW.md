# Audit integrity hardening — review candidate

Origin: external collaborator's review of Quillan's callable-only audit verification, shared by the steward 2026-12-01. This is a new implementation, not a claim of adoption of the collaborator's kernel.

## Contract

SQLiteAuditLog verifies the complete stored chain on construction and every read and append. Append uses one BEGIN IMMEDIATE transaction for verification and insertion. Stored row indices and canonical v1 body bytes are checked; no migration of existing receipts is performed. Invalid history raises AuditIntegrityError. Authorizer.check returns CHECK_ERROR if the audit append fails; a grant already consumed before an audit failure stays consumed, even though dispatch must be refused. Issuance raises instead of returning a grant when the audit append fails.

For rollback detection, the host retains log.checkpoint() (entry count, digest) in independent, authenticated custody and supplies it to SQLiteAuditLog(path, checkpoint=trusted_checkpoint) on restart. The checkpoint binds a prefix, not the latest unanchored suffix. A coherent rewrite of unanchored history remains possible. A local checkpoint alongside the database is not independent. Freshness, identity binding, external checkpoint publishing and custody are host responsibilities; this candidate does not implement them. The nonce ledger is not bound to this checkpoint. A hostile host, process isolation, atomic grant consumption plus audit commit, denial-of-service, and cognitive/session drift remain out of scope. Full verification costs O(n) per append, appropriate only to bounded reference logs; measure scalability before operational use.

No change to authz/v1 signature format or policy semantics. No production qualification. Review and negative tests required before merging.
