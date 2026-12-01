"""Matching proposal types and an always-deny gate while PR #10 is separate."""
from dataclasses import asdict, dataclass

from quillan_dreams.canonical import canonical_sha256


@dataclass(frozen=True)
class ToolDescriptor:
    server: str
    tool: str
    version: str
    effect: str
    input_schema_sha256: str

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class ActionProposal:
    decision_id: str
    record_sha256: str
    tool: ToolDescriptor
    arguments_sha256: str
    schema: str = 'quillan.authz/v1'

    @classmethod
    def for_call(cls, decision_id, record_sha256, tool, arguments):
        return cls(decision_id, record_sha256, tool, canonical_sha256(arguments))

    def to_dict(self):
        return asdict(self)

    def sha256(self):
        return canonical_sha256(self.to_dict())


@dataclass(frozen=True)
class AuthzDecision:
    allowed: bool
    reason: str


def deny_all(proposal, arguments, live_tool, grant=None):
    return AuthzDecision(False, 'authorization_unavailable')
