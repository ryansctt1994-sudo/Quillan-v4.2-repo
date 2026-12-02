"""Quillan tool authorization (Phase 3C): default-deny policy, signed single-use human grants, audit chain.

Dependency-free. Dispatchers must call ``Authorizer.check`` before every tool call
and refuse unless ``decision.allowed`` is True.
"""
from .audit import AuditLog
from .authorizer import Authorizer, MemoryNonceLedger
from .contracts import (EFFECTS, SCHEMA_VERSION, ActionProposal, AuthzDecision, HumanAuthorization, Policy, Reason,
                        Rule, ToolDescriptor, canonical_json, canonical_sha256)


def deny_all(*_args, **_kwargs):
    """Stub for dispatchers built before an Authorizer is configured: always refuses."""
    return AuthzDecision(False, Reason.NO_POLICY_RULE, None)


__all__ = ['EFFECTS', 'SCHEMA_VERSION', 'ActionProposal', 'AuditLog', 'AuthzDecision', 'Authorizer',
           'HumanAuthorization', 'MemoryNonceLedger', 'Policy', 'Reason', 'Rule', 'ToolDescriptor',
           'canonical_json', 'canonical_sha256', 'deny_all']
