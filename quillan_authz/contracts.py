"""Authorization contract types (``quillan.authz/v1``). No model or MCP dependency."""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass
from enum import Enum

SCHEMA_VERSION = 'quillan.authz/v1'
EFFECTS = ('read', 'write', 'external_side_effect')
_NAME = re.compile(r'^[A-Za-z0-9._:/@-]{1,128}$')
_HEX64 = re.compile(r'^[0-9a-f]{64}$')


def canonical_json(obj):
    """The one serialization every Quillan hash is computed over."""
    _reject_non_finite(obj)
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def canonical_sha256(obj):
    """sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',',':'), allow_nan=False))."""
    return hashlib.sha256(canonical_json(obj).encode('utf-8')).hexdigest()


def _reject_non_finite(obj):
    if isinstance(obj, float) and not math.isfinite(obj):
        raise ValueError('non-finite number cannot be hashed canonically')
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str):
                raise ValueError('canonical JSON keys must be strings')
            _reject_non_finite(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _reject_non_finite(v)


def _name(value, field):
    if not isinstance(value, str) or not _NAME.match(value):
        raise ValueError(f'{field} must be 1-128 chars of [A-Za-z0-9._:/@-]')


def _hex64(value, field):
    if not isinstance(value, str) or not _HEX64.match(value):
        raise ValueError(f'{field} must be lowercase hex SHA-256')


class Reason(str, Enum):
    ALLOWED_BY_POLICY = 'allowed_by_policy'
    ALLOWED_BY_GRANT = 'allowed_by_grant'
    INVALID_PROPOSAL = 'invalid_proposal'
    ARGUMENTS_MISMATCH = 'arguments_mismatch'
    TOOL_CHANGED = 'tool_changed'
    NO_POLICY_RULE = 'no_policy_rule'
    SCHEMA_NOT_PINNED_MATCH = 'schema_mismatch'
    GRANT_REQUIRED = 'grant_required'
    GRANT_INVALID = 'grant_invalid'
    GRANT_SIGNATURE = 'grant_bad_signature'
    GRANT_WRONG_PROPOSAL = 'grant_wrong_proposal'
    GRANT_EXPIRED = 'grant_expired'
    GRANT_NOT_YET_VALID = 'grant_not_yet_valid'
    GRANT_POLICY_CHANGED = 'grant_policy_changed'
    GRANT_REPLAYED = 'grant_replayed'
    APPROVER_NOT_AUTHORIZED = 'approver_not_authorized'
    CHECK_ERROR = 'check_error'


@dataclass(frozen=True)
class ToolDescriptor:
    """A tool as discovered. ``effect`` must be classified conservatively by the discoverer."""

    server: str
    tool: str
    version: str
    effect: str
    input_schema_sha256: str

    def __post_init__(self):
        _name(self.server, 'server')
        _name(self.tool, 'tool')
        _name(self.version, 'version')
        if self.effect not in EFFECTS:
            raise ValueError(f'effect must be one of {EFFECTS}')
        _hex64(self.input_schema_sha256, 'input_schema_sha256')

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class ActionProposal:
    """A concrete tool call a DREAMS decision proposes. It authorizes nothing by itself."""

    decision_id: str
    record_sha256: str
    tool: ToolDescriptor
    arguments_sha256: str
    schema: str = SCHEMA_VERSION

    def __post_init__(self):
        _name(self.decision_id, 'decision_id')
        _hex64(self.record_sha256, 'record_sha256')
        _hex64(self.arguments_sha256, 'arguments_sha256')
        if not isinstance(self.tool, ToolDescriptor):
            raise ValueError('tool must be a ToolDescriptor')
        if self.schema != SCHEMA_VERSION:
            raise ValueError(f'unsupported schema {self.schema!r}')

    @classmethod
    def for_call(cls, decision_id, record_sha256, tool, arguments):
        return cls(decision_id, record_sha256, tool, canonical_sha256(arguments))

    def to_dict(self):
        d = asdict(self)
        d['tool'] = self.tool.to_dict()
        return d

    def sha256(self):
        return canonical_sha256(self.to_dict())


@dataclass(frozen=True)
class Rule:
    """Permit ``effect`` on ``server``/``tool`` (``tool='*'`` = every tool on that server).

    ``auto=True`` allows without a human grant and is only legal for ``read``.
    ``input_schema_sha256`` pins the tool's schema so a redefined tool stops matching.
    """

    server: str
    tool: str
    effect: str
    auto: bool = False
    input_schema_sha256: str | None = None

    def __post_init__(self):
        _name(self.server, 'rule.server')
        if self.tool != '*':
            _name(self.tool, 'rule.tool')
        if self.effect not in EFFECTS:
            raise ValueError(f'rule.effect must be one of {EFFECTS}')
        if type(self.auto) is not bool:
            raise ValueError('rule.auto must be bool')
        if self.auto and self.effect != 'read':
            raise ValueError('auto-allow is only permitted for read tools')
        if self.input_schema_sha256 is not None:
            _hex64(self.input_schema_sha256, 'rule.input_schema_sha256')

    def matches(self, tool):
        return self.server == tool.server and self.tool in ('*', tool.tool) and self.effect == tool.effect


@dataclass(frozen=True)
class Policy:
    """Default deny. Anything not matched by a rule is refused."""

    version: str
    rules: tuple
    approvers: tuple

    def __post_init__(self):
        _name(self.version, 'policy.version')
        if not isinstance(self.rules, tuple) or not all(isinstance(r, Rule) for r in self.rules):
            raise ValueError('policy.rules must be a tuple of Rule')
        if not isinstance(self.approvers, tuple) or len(set(self.approvers)) != len(self.approvers):
            raise ValueError('policy.approvers must be a tuple of unique names')
        for a in self.approvers:
            _name(a, 'approver')

    def to_dict(self):
        return {'version': self.version, 'rules': [asdict(r) for r in self.rules], 'approvers': list(self.approvers)}

    def sha256(self):
        return canonical_sha256(self.to_dict())


@dataclass(frozen=True)
class HumanAuthorization:
    """A host-issued, signed, single-use grant for exactly one proposal.

    Only ``Authorizer.issue`` creates valid ones. Text a model produces (for
    example "APPROVED") is never converted into this type by the library.
    """

    grant_id: str
    proposal_sha256: str
    policy_sha256: str
    approver: str
    issued_at: float
    expires_at: float
    key_id: str
    signature: str
    schema: str = SCHEMA_VERSION

    def signed_fields(self):
        d = asdict(self)
        d.pop('signature')
        return d

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        """Transport helper. Structure is checked here; authenticity only in ``Authorizer.check``."""
        if not isinstance(data, dict) or set(data) != {f for f in cls.__dataclass_fields__}:
            raise ValueError('grant fields do not match quillan.authz/v1')
        return cls(**data)


@dataclass(frozen=True)
class AuthzDecision:
    allowed: bool
    reason: Reason
    proposal_sha256: str | None
    grant_id: str | None = None
    approver: str | None = None

    def to_dict(self):
        d = asdict(self)
        d['reason'] = self.reason.value
        return d
