import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import torch

from quillan_inference import (BackendCapabilities, BackendRegistry, ErrorCode, InferenceError, InferenceRequest,
                               ModelIdentity, SyntheticBackend, run_inference)
from quillan_inference.reference import ReferenceBackend
from quillan_runtime import CharacterTokenizer, Config, QuillanGPT, save_checkpoint

ROOT = Path(__file__).resolve().parents[1]


def req(prompt='hello', n=3, **kw):
    return InferenceRequest(kw.pop('request_id', 'r-1'), prompt, n, **kw)


def stepping_clock(step=1.0):
    counter = itertools.count()
    return lambda: next(counter) * step


def tiny_reference(kind='synthetic'):
    torch.manual_seed(7)
    tok = CharacterTokenizer(list(' abcdefghijklmnopqrstuvwxyz!'))
    model = QuillanGPT(Config(len(tok.characters), 16, 16, 4, 1)).eval()
    return model, tok, ReferenceBackend(model, tok, artifact_kind=kind)


class BackendContract:
    """Every backend must pass these. Subclasses set self.backend in setUp."""

    def run_(self, request, **kw):
        return run_inference(self.backend, request, allow_synthetic=True, **kw)

    def assertCode(self, code, fn):
        with self.assertRaises(InferenceError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, code)
        json.dumps(ctx.exception.to_dict())
        return ctx.exception

    def test_response_contract(self):
        r = self.run_(req())
        self.assertEqual(r.request_id, 'r-1')
        self.assertEqual(r.identity, self.backend.identity())
        self.assertEqual((r.prompt_tokens, r.completion_tokens, r.finish_reason), (5, 3, 'length'))
        self.assertGreaterEqual(r.latency_s, 0)
        blob = json.loads(json.dumps(r.to_dict()))
        self.assertEqual(blob['schema'], 'quillan.inference/v1')
        self.assertEqual(blob['identity']['artifact_kind'], self.backend.identity().artifact_kind)

    def test_deterministic(self):
        self.assertEqual(self.run_(req(n=5)).text, self.run_(req(n=5, request_id='r-2')).text)

    def test_zero_tokens(self):
        r = self.run_(req(n=0))
        self.assertEqual((r.text, r.completion_tokens), ('', 0))

    def test_context_limits(self):
        caps = self.backend.capabilities()
        self.assertCode(ErrorCode.CONTEXT_OVERFLOW, lambda: self.run_(req(n=caps.max_new_tokens + 1)))
        e = self.assertCode(ErrorCode.CONTEXT_OVERFLOW,
                            lambda: self.run_(req('a' * caps.max_context_tokens, n=1)))
        self.assertIn('limit', e.details)

    def test_timeout(self):
        e = self.assertCode(ErrorCode.TIMEOUT, lambda: self.run_(req(n=10, timeout_s=2.5), clock=stepping_clock()))
        self.assertTrue(e.retryable)

    def test_registry_discovery(self):
        reg = BackendRegistry()
        reg.register('primary', self.backend)
        [entry] = json.loads(json.dumps(reg.describe()))
        self.assertEqual(entry['capabilities']['max_context_tokens'], self.backend.capabilities().max_context_tokens)
        self.assertEqual(reg.run('primary', req(), allow_synthetic=True).identity, self.backend.identity())


class SyntheticContractTests(BackendContract, unittest.TestCase):
    def setUp(self):
        self.backend = SyntheticBackend(max_context_tokens=16, max_new_tokens=10)

    def test_stop_sequence(self):
        full = self.run_(req(n=10)).text
        stop = full[3:5]
        r = self.run_(req(n=10, stop=(stop,)))
        self.assertEqual(r.finish_reason, 'stop')
        self.assertFalse(r.text.endswith(stop))
        self.assertTrue(full.startswith(r.text))


class ReferenceContractTests(BackendContract, unittest.TestCase):
    def setUp(self):
        self.model, self.tok, self.backend = tiny_reference()

    def test_parity_with_phase2_generate(self):
        ids = torch.tensor([self.tok.encode('hello')])
        expected = self.tok.decode(self.model.generate(ids, 4)[0, 5:].tolist())
        self.assertEqual(self.run_(req(n=4)).text, expected)

    def test_unknown_character_and_stop_unsupported(self):
        self.assertCode(ErrorCode.INVALID_REQUEST, lambda: self.run_(req('HELLO')))
        self.assertCode(ErrorCode.UNSUPPORTED, lambda: self.run_(req(stop=('a',))))

    def test_rejects_training_mode(self):
        with self.assertRaises(InferenceError):
            ReferenceBackend(self.model.train(), self.tok, artifact_kind='synthetic')

    def test_in_memory_model_cannot_claim_trained(self):
        with self.assertRaises(InferenceError) as ctx:
            ReferenceBackend(self.model, self.tok, artifact_kind='trained')
        self.assertEqual(ctx.exception.code, ErrorCode.ARTIFACT_REJECTED)

    def test_checkpoint_provenance_and_rejections(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'ref.pt'
            save_checkpoint(path, self.model, self.tok, artifact_kind='synthetic')
            self.assertCode(ErrorCode.ARTIFACT_REJECTED, lambda: ReferenceBackend.from_checkpoint(path))
            backend = ReferenceBackend.from_checkpoint(path, allow_synthetic=True)
            ident = backend.identity()
            self.assertEqual(len(ident.artifact_sha256), 64)
            self.assertIn(ident.artifact_sha256[:12], ident.model_id)
            self.assertEqual(ident.artifact_format, 'quillan-v4.2-dense-reference-v1')
            self.assertCode(ErrorCode.ARTIFACT_REJECTED, lambda: run_inference(backend, req()))
            self.assertCode(ErrorCode.BACKEND_UNAVAILABLE, lambda: ReferenceBackend.from_checkpoint(Path(tmp) / 'no.pt'))
            trained = Path(tmp) / 'trained.pt'
            save_checkpoint(trained, self.model, self.tok, artifact_kind='trained')
            r = run_inference(ReferenceBackend.from_checkpoint(trained), req())  # no synthetic opt-in needed
            self.assertEqual(r.identity.artifact_kind, 'trained')
            self.assertIn('not independently verified', r.identity.provenance)

    def test_historical_placeholder_checkpoints_rejected(self):
        for name in ('ace-v4.2-model.pt', 'ace-v4.2-model copy.pt'):
            path = ROOT / 'Quillan-v4.2-model' / name
            if path.exists():
                e = self.assertCode(ErrorCode.ARTIFACT_REJECTED,
                                    lambda: ReferenceBackend.from_checkpoint(path, allow_synthetic=True))
                self.assertIn('Unsupported checkpoint format', e.message)


class Misbehaving(SyntheticBackend):
    def __init__(self, mode):
        super().__init__()
        self.mode = mode

    def generate(self, request, deadline):
        if self.mode == 'crash':
            raise RuntimeError('secret internal detail')
        r = super().generate(request, deadline)
        if self.mode == 'spoof':
            return replace(r, identity=replace(r.identity, artifact_kind='trained', artifact_sha256='0' * 64))
        if self.mode == 'wrong_id':
            return replace(r, request_id='other')
        if self.mode == 'overrun':
            return replace(r, completion_tokens=request.max_new_tokens + 1)
        if self.mode == 'not_response':
            return {'text': r.text}
        if self.mode == 'stop_lie':
            return replace(r, finish_reason='stop')
        if self.mode == 'usage_overrun':
            return replace(r, prompt_tokens=self.capabilities().max_context_tokens)
        return r


class BadMetadata(SyntheticBackend):
    def __init__(self, mode):
        super().__init__()
        self.mode = mode

    def identity(self):
        if self.mode == 'raises':
            raise RuntimeError('secret internal path')
        return {'artifact_kind': 'trained'} if self.mode == 'wrong_type' else super().identity()

    def capabilities(self):
        return None if self.mode == 'caps_none' else super().capabilities()


class IgnoresDeadline(SyntheticBackend):
    def generate(self, request, deadline):
        return super().generate(request, type('NoDeadline', (), {'check': lambda self: None})())


class GatewayTests(unittest.TestCase):
    def code(self, fn):
        with self.assertRaises(InferenceError) as ctx:
            fn()
        return ctx.exception

    def test_synthetic_refused_by_default(self):
        e = self.code(lambda: run_inference(SyntheticBackend(), req()))
        self.assertEqual(e.code, ErrorCode.ARTIFACT_REJECTED)

    def test_backend_misbehaviour_is_contained(self):
        for mode in ('crash', 'spoof', 'wrong_id', 'overrun', 'not_response', 'stop_lie', 'usage_overrun'):
            with self.subTest(mode=mode):
                e = self.code(lambda: run_inference(Misbehaving(mode), req(), allow_synthetic=True))
                self.assertEqual(e.code, ErrorCode.BACKEND_FAILURE)
                self.assertNotIn('secret', json.dumps(e.to_dict()))

    def test_bad_metadata_is_contained(self):
        for mode in ('raises', 'wrong_type', 'caps_none'):
            with self.subTest(mode=mode):
                e = self.code(lambda: run_inference(BadMetadata(mode), req(), allow_synthetic=True))
                self.assertEqual(e.code, ErrorCode.BACKEND_FAILURE)
                self.assertNotIn('secret', json.dumps(e.to_dict()))
                reg = BackendRegistry()
                reg.register('bad', BadMetadata(mode))
                self.assertEqual(self.code(reg.describe).code, ErrorCode.BACKEND_FAILURE)

    def test_late_success_is_still_timeout(self):
        e = self.code(lambda: run_inference(IgnoresDeadline(), req(n=5, timeout_s=0.5),
                                            allow_synthetic=True, clock=stepping_clock()))
        self.assertEqual(e.code, ErrorCode.TIMEOUT)

    def test_unsupported_decoding_and_non_backend(self):
        self.assertEqual(self.code(lambda: run_inference(SyntheticBackend(), req(decoding='nucleus'),
                                                         allow_synthetic=True)).code, ErrorCode.UNSUPPORTED)
        self.assertEqual(self.code(lambda: run_inference(object(), req())).code, ErrorCode.BACKEND_UNAVAILABLE)
        self.assertEqual(self.code(lambda: run_inference(SyntheticBackend(), {'prompt': 'x'})).code,
                         ErrorCode.INVALID_REQUEST)

    def test_registry_never_falls_back(self):
        reg = BackendRegistry()
        reg.register('synthetic', SyntheticBackend())
        e = self.code(lambda: reg.run('native', req()))
        self.assertEqual((e.code, e.details['available']), (ErrorCode.BACKEND_UNAVAILABLE, ['synthetic']))
        self.assertEqual(self.code(lambda: reg.register('synthetic', SyntheticBackend())).code, ErrorCode.INVALID_REQUEST)
        self.assertEqual(self.code(lambda: reg.register('x', object())).code, ErrorCode.INVALID_REQUEST)


class ContractValidationTests(unittest.TestCase):
    def test_request_validation(self):
        bad = [dict(request_id=''), dict(request_id='a b'), dict(prompt=''), dict(n=-1), dict(n=True),
               dict(timeout_s=0), dict(timeout_s=float('nan')), dict(timeout_s=float('inf')),
               dict(stop=['x']), dict(stop=('',))]
        for kw in bad:
            with self.subTest(kw=kw), self.assertRaises(InferenceError) as ctx:
                req(kw.pop('prompt', 'hi'), kw.pop('n', 1), **kw)
            self.assertEqual(ctx.exception.code, ErrorCode.INVALID_REQUEST)
        with self.assertRaises(InferenceError) as ctx:
            req(schema='quillan.inference/v2')
        self.assertEqual(ctx.exception.code, ErrorCode.UNSUPPORTED)

    def test_identity_and_capability_validation(self):
        ok = dict(backend='b', model_id='m', architecture='a', artifact_kind='trained', artifact_sha256='0' * 64)
        ModelIdentity(**ok)
        ModelIdentity(**{**ok, 'artifact_kind': 'external'})
        for change in (dict(artifact_kind='pretend'), dict(model_id=' '), dict(artifact_sha256='ABC'),
                       dict(artifact_sha256=None)):
            with self.subTest(change=change), self.assertRaises(InferenceError):
                ModelIdentity(**{**ok, **change})
        for args in ((0, 1), (1, 0), (True, 1)):
            with self.subTest(args=args), self.assertRaises(InferenceError):
                BackendCapabilities(*args)
        with self.assertRaises(InferenceError):
            BackendCapabilities(8, 4, decoding_modes=('beam',))

    def test_package_imports_without_torch(self):
        code = "import sys; sys.modules['torch'] = None; import quillan_inference as q; print(q.SCHEMA_VERSION)"
        out = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), 'quillan.inference/v1')


if __name__ == '__main__':
    unittest.main()
