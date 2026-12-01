"""Canonical JSON contract shared with the authorization proposal format."""
from hashlib import sha256
import json


def _validate_keys(value):
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise ValueError('Canonical JSON keys must be strings')
        for item in value.values():
            _validate_keys(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _validate_keys(item)


def canonical_json(value):
    _validate_keys(value)
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def canonical_sha256(value):
    return sha256(canonical_json(value).encode('utf-8')).hexdigest()
