"""Canonical JSON contract shared with the authorization proposal format."""
from hashlib import sha256
import json


def canonical_json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def canonical_sha256(value):
    return sha256(canonical_json(value).encode('utf-8')).hexdigest()
