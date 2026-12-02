"""Explicit opt-in WX-CJSON-1 boundary; does not issue or validate authority.

The v1 authorizer, audit chain, and DREAMS records intentionally remain untouched.
A v2-shaped payload is not a validated grant or a complete receipt.
"""
from __future__ import annotations

import hashlib
import hmac
import re

PROFILE = "WX-CJSON-1"
SCHEMAS = frozenset(("quillan.authz/v2", "quillan.dreams/v2"))
_DIGEST = re.compile(r"[0-9a-f]{64}")


def _reference():
    # Optional dependency: never silently fall back to v1.
    from weaver_contracts import canonical
    if canonical.PROFILE_ID != PROFILE:
        raise RuntimeError("unexpected canonical profile")
    return canonical


def canonical_bytes(value):
    """Strict WX-CJSON-1 bytes, with no authority semantics."""
    return _reference().canonicalize(value)


def strict_parse(data):
    """Read raw bytes before any permissive JSON parser can erase duplicates."""
    return _reference().parse_strict(data)


def _require_schema(value, expected_schema):
    if expected_schema not in SCHEMAS:
        raise ValueError("unsupported v2 schema")
    if type(value) is not dict or value.get("schema") != expected_schema:
        raise ValueError("schema mismatch; no implicit migration")


def encode_payload(value, *, expected_schema):
    """Encode a new v2 payload only. Does not validate kind-specific fields."""
    _require_schema(value, expected_schema)
    return canonical_bytes(value)


def read_payload(data, *, expected_schema):
    """Strictly parse already-canonical bytes for the explicitly selected schema."""
    value = strict_parse(data)
    _require_schema(value, expected_schema)
    if canonical_bytes(value) != bytes(data):
        raise ValueError("non-canonical v2 wire representation")
    return value


def payload_digest(value, *, expected_schema):
    return hashlib.sha256(encode_payload(value, expected_schema=expected_schema)).hexdigest()


def matches_payload_digest(data, digest, *, expected_schema):
    """Integrity check only; never an authorization decision or signature check."""
    if not isinstance(digest, str) or _DIGEST.fullmatch(digest) is None:
        return False
    try:
        read_payload(data, expected_schema=expected_schema)
        return hmac.compare_digest(hashlib.sha256(bytes(data)).hexdigest(), digest)
    except (TypeError, ValueError):
        return False
