"""Host-side authorizer: issues signed human grants and checks every tool call."""
import hmac
import math
import re
import secrets
import threading
import time
from hashlib import sha256

from .audit import AuditLog
from .contracts import (ActionProposal, AuthzDecision, HumanAuthorization, Policy, Reason, ToolDescriptor,
                        canonical_json, canonical_sha256)

MAX_GRANT_TTL_S = 3600
CLOCK_SKEW_S = 5
_GRANT_ID = re.compile(r'^[0-9a-f]{32}$')
_HEX64 = re.compile(r'^[0-9a-f]{64}$')
_NAME = re.compile(r'^[A-Za-z0-9._:/@-]{1,128}$')


def _well_formed(grant):
    """Strict shape check before any field is hashed, compared or logged."""
    def ts(v):
        return type(v) in (int, float) and math.isfinite(v)
    return (isinstance(grant, HumanAuthorization)
            and isinstance(grant.grant_id, str) and _GRANT_ID.fullmatch(grant.grant_id) is not None
            and isinstance(grant.signature, str) and _HEX64.fullmatch(grant.signature) is not None
            and isinstance(grant.proposal_sha256, str) and _HEX64.fullmatch(grant.proposal_sha256) is not None
            and isinstance(grant.policy_sha256, str) and _HEX64.fullmatch(grant.policy_sha256) is not None
            and isinstance(grant.approver, str) and _NAME.fullmatch(grant.approver) is not None
            and isinstance(grant.key_id, str) and _NAME.fullmatch(grant.key_id) is not None
            and ts(grant.issued_at) and ts(grant.expires_at) and grant.schema == 'quillan.authz/v1')


class MemoryNonceLedger:
    """Single-use grant IDs for one process. Multi-process hosts need a shared atomic store."""

    def __init__(self):
        self._used = set()
        self._lock = threading.Lock()

    def consume(self, grant_id):
        with self._lock:
            if grant_id in self._used:
                return False
            self._used.add(grant_id)
            return True


class Authorizer:
    """Owned by the trusted host. Never expose ``issue`` as a model-callable tool.

    ``key`` signs grants and must stay outside any model context, MCP server or log.
    """

    def __init__(self, key, policy, *, key_id='host-1', ledger=None, audit=None, clock=time.time):
        if not isinstance(key, (bytes, bytearray)) or len(key) < 32:
            raise ValueError('signing key must be at least 32 random bytes')
        if not isinstance(policy, Policy):
            raise TypeError('policy must be a Policy')
        self._key = bytes(key)
        self.key_id = key_id
        self.policy = policy
        self._policy_sha = policy.sha256()
        self.ledger = ledger or MemoryNonceLedger()
        self.audit = audit or AuditLog()
        self._clock = clock

    # -- policy ---------------------------------------------------------
    def _rule_for(self, tool):
        matches = [r for r in self.policy.rules if r.matches(tool)]
        if not matches:
            return None, Reason.NO_POLICY_RULE
        pinned_ok = [r for r in matches if r.input_schema_sha256 in (None, tool.input_schema_sha256)]
        if not pinned_ok:
            return None, Reason.SCHEMA_NOT_PINNED_MATCH
        # Prefer a rule that needs no grant only if one exists; otherwise any matching rule.
        return next((r for r in pinned_ok if r.auto), pinned_ok[0]), None

    def requires_grant(self, proposal):
        rule, reason = self._rule_for(proposal.tool)
        return rule is not None and not rule.auto

    # -- grants ---------------------------------------------------------
    def _sign(self, fields):
        return hmac.new(self._key, canonical_json(fields).encode('utf-8'), sha256).hexdigest()

    def issue(self, proposal, approver, *, ttl_s=300):
        """Call only from the host's human-approval UI, after a person reviewed the proposal."""
        if not isinstance(proposal, ActionProposal):
            raise TypeError('proposal must be an ActionProposal')
        if approver not in self.policy.approvers:
            raise PermissionError('approver is not listed in policy.approvers')
        rule, reason = self._rule_for(proposal.tool)
        if rule is None:
            raise PermissionError(f'policy does not permit this tool ({reason.value})')
        if type(ttl_s) not in (int, float) or not 0 < ttl_s <= MAX_GRANT_TTL_S:
            raise ValueError(f'ttl_s must be in (0, {MAX_GRANT_TTL_S}]')
        now = self._clock()
        unsigned = HumanAuthorization(secrets.token_hex(16), proposal.sha256(), self._policy_sha, approver,
                                      now, now + ttl_s, self.key_id, '')
        grant = HumanAuthorization(**dict(unsigned.signed_fields(), signature=self._sign(unsigned.signed_fields())))
        self.audit.append({'type': 'grant_issued', 'grant_id': grant.grant_id, 'approver': approver,
                           'proposal_sha256': grant.proposal_sha256, 'expires_at': grant.expires_at}, now)
        return grant

    # -- check ----------------------------------------------------------
    def check(self, proposal, arguments, live_tool, grant=None):
        """Decide one concrete call. ``arguments`` and ``live_tool`` are what will actually be dispatched."""
        now = self._clock()
        try:
            decision = self._decide(proposal, arguments, live_tool, grant, now)
        except Exception:  # last line of defense: check() never raises and never allows on error
            decision = AuthzDecision(False, Reason.CHECK_ERROR, None)
        try:
            self.audit.append({'type': 'check', **decision.to_dict()}, now)
        except Exception:
            # No dispatch authorization without a successfully recorded decision.
            # A grant consumed before an audit failure stays consumed: never retry it.
            return AuthzDecision(False, Reason.CHECK_ERROR, None)
        return decision

    def _decide(self, proposal, arguments, live_tool, grant, now):
        if not isinstance(proposal, ActionProposal) or not isinstance(live_tool, ToolDescriptor):
            return AuthzDecision(False, Reason.INVALID_PROPOSAL, None)
        psha = proposal.sha256()
        deny = lambda reason, g=None: AuthzDecision(False, reason, psha, getattr(g, 'grant_id', None))
        try:
            if canonical_sha256(arguments) != proposal.arguments_sha256:
                return deny(Reason.ARGUMENTS_MISMATCH)
        except (TypeError, ValueError):
            return deny(Reason.ARGUMENTS_MISMATCH)
        if live_tool != proposal.tool:
            return deny(Reason.TOOL_CHANGED)
        rule, reason = self._rule_for(proposal.tool)
        if rule is None:
            return deny(reason)
        if rule.auto:
            return AuthzDecision(True, Reason.ALLOWED_BY_POLICY, psha)
        if grant is None:
            return deny(Reason.GRANT_REQUIRED)
        if not _well_formed(grant):
            return deny(Reason.GRANT_INVALID)  # malformed grant IDs are never echoed into the audit log
        if grant.key_id != self.key_id:
            return deny(Reason.GRANT_INVALID, grant)
        expected = self._sign(grant.signed_fields())
        if not hmac.compare_digest(expected, grant.signature):
            return deny(Reason.GRANT_SIGNATURE, grant)
        if grant.proposal_sha256 != psha:
            return deny(Reason.GRANT_WRONG_PROPOSAL, grant)
        if grant.policy_sha256 != self._policy_sha:
            return deny(Reason.GRANT_POLICY_CHANGED, grant)
        if grant.approver not in self.policy.approvers:
            return deny(Reason.APPROVER_NOT_AUTHORIZED, grant)
        if grant.issued_at > now + CLOCK_SKEW_S:
            return deny(Reason.GRANT_NOT_YET_VALID, grant)
        if now >= grant.expires_at:
            return deny(Reason.GRANT_EXPIRED, grant)
        if not self.ledger.consume(grant.grant_id):  # consumed last: a denied check never burns a grant
            return deny(Reason.GRANT_REPLAYED, grant)
        return AuthzDecision(True, Reason.ALLOWED_BY_GRANT, psha, grant.grant_id, grant.approver)
