"""Use the host authorization contract whenever it is present."""
try:
    from quillan_authz import canonical_json, canonical_sha256
except ModuleNotFoundError as exc:
    if exc.name != 'quillan_authz':
        raise
    from ._canonical_fallback import canonical_json, canonical_sha256
