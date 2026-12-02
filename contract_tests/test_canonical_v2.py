"""Opt-in contract suite; missing pinned reference fails instead of skipping."""
import hashlib
import importlib.resources
import json
import unittest

from quillan_authz import canonical_json, canonical_sha256
from quillan_authz.canonical_v2 import (canonical_bytes, encode_payload, matches_payload_digest,
                                       payload_digest, read_payload, strict_parse)
from weaver_contracts.canonical import CanonicalizationError

ROOT = importlib.resources.files("weaver_contracts")
RAW = ROOT.joinpath("vectors", "wx_cjson_1.json").read_bytes()
VECTORS = json.loads(RAW)
SCHEMA = "quillan.authz/v2"


def git_blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


class CanonicalV2Tests(unittest.TestCase):
    def test_reference_identity(self):
        self.assertEqual(git_blob_sha(RAW), "138f4e2ea7b7c51ce828736f1b940e0fc109c2d0")
        self.assertEqual(git_blob_sha(ROOT.joinpath("canonical.py").read_bytes()),
                         "3c0355fe0a89cd08d962d41b5d2a8c716039eac9")
        self.assertEqual(len(VECTORS["valid"]), 19)
        self.assertEqual(len(VECTORS["reject"]), 14)

    def test_valid_vectors(self):
        for v in VECTORS["valid"]:
            with self.subTest(vector=v["id"]):
                actual = canonical_bytes(strict_parse(v["input"].encode("utf-8")))
                self.assertEqual(actual, v["canonical"].encode("utf-8"))
                self.assertEqual(hashlib.sha256(actual).hexdigest(), v["sha256"])

    def test_reject_vectors(self):
        for v in VECTORS["reject"]:
            with self.subTest(vector=v["id"]):
                with self.assertRaises(CanonicalizationError):
                    strict_parse(bytes.fromhex(v["input_hex"]))

    def test_v1_legacy_behavior_preserved(self):
        value = {"schema": "quillan.authz/v1", "issued_at": 1.5}
        expected = '{"issued_at":1.5,"schema":"quillan.authz/v1"}'
        self.assertEqual(canonical_json(value), expected)
        self.assertEqual(canonical_sha256(value), hashlib.sha256(expected.encode()).hexdigest())
        with self.assertRaises(ValueError):
            encode_payload(value, expected_schema=SCHEMA)

    def test_v2_integrity_is_schema_bound(self):
        value = {"schema": SCHEMA, "issued_at_ms": 1000}
        data = encode_payload(value, expected_schema=SCHEMA)
        digest = payload_digest(value, expected_schema=SCHEMA)
        self.assertEqual(read_payload(data, expected_schema=SCHEMA), value)
        self.assertTrue(matches_payload_digest(data, digest, expected_schema=SCHEMA))
        self.assertFalse(matches_payload_digest(data, "0" * 64, expected_schema=SCHEMA))
        self.assertFalse(matches_payload_digest(data, digest, expected_schema="quillan.dreams/v2"))
        self.assertFalse(matches_payload_digest(data, digest, expected_schema="quillan.authz/v1"))
        self.assertFalse(matches_payload_digest(b" " + data, digest, expected_schema=SCHEMA))

    def test_float_and_unknown_schema_fail(self):
        with self.assertRaises(ValueError):
            encode_payload({"schema": SCHEMA, "issued_at_ms": 1.0}, expected_schema=SCHEMA)
        with self.assertRaises(ValueError):
            encode_payload({"schema": "unknown"}, expected_schema="unknown")
        with self.assertRaises(ValueError):
            read_payload(b'{"schema":"quillan.authz/v2","schema":"quillan.authz/v2"}',
                         expected_schema=SCHEMA)
