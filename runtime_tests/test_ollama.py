import io
import json
import os
import unittest
import urllib.error

from quillan_inference import ErrorCode, InferenceError, InferenceRequest, run_inference
from quillan_inference.ollama import OllamaBackend

from test_inference import BackendContract

SHA = 'a' * 64
OTHER = 'b' * 64
PROV = 'Qwen2.5-0.5B-Instruct with late-layer weight edits (docs/evidence)'


class FakeOllama:
    """Scripted stand-in for the Ollama HTTP API (show + generate)."""

    def __init__(self, sha=SHA, system='', template='{{ .Prompt }}', ctx=32768):
        self.sha, self.system, self.template, self.ctx = sha, system, template, ctx
        self.calls, self.generate_override, self.raise_on = [], None, None

    def __call__(self, req, timeout):
        path = req.full_url.split('11434', 1)[-1]
        body = json.loads(req.data)
        self.calls.append((path, body, timeout))
        if self.raise_on == path:
            raise urllib.error.URLError(ConnectionRefusedError())
        if path == '/api/show':
            out = {'modelfile': f'# x\nFROM /root/.ollama/models/blobs/sha256-{self.sha}\nTEMPLATE x\n',
                   'template': self.template, 'system': self.system,
                   'details': {'parameter_size': '494.03M', 'quantization_level': 'Q8_0'},
                   'model_info': {'general.architecture': 'qwen2', 'qwen2.context_length': self.ctx}}
        elif path == '/api/generate':
            if self.generate_override is not None:
                out = self.generate_override
            else:
                n, p = body['options']['num_predict'], body['prompt']
                text = ''.join('xyz'[(ord(c) + i) % 3] for i, c in enumerate((p * 9)[:n]))
                out = {'response': text, 'done': True, 'done_reason': 'length',
                       'prompt_eval_count': len(p), 'eval_count': n}
        else:
            raise urllib.error.HTTPError(req.full_url, 404, 'nf', {}, None)
        raw = out if isinstance(out, bytes) else json.dumps(out).encode()
        return io.BytesIO(raw)


def make(fake=None, **kw):
    fake = fake or FakeOllama()
    kw.setdefault('num_ctx', 512)
    kw.setdefault('max_new_tokens', 16)
    return OllamaBackend('quillan-ronin-mini', expected_sha256=SHA, provenance=PROV, opener=fake, **kw), fake


class OllamaContractTests(BackendContract, unittest.TestCase):
    def setUp(self):
        self.backend, self.fake = make()


class OllamaAdapterTests(unittest.TestCase):
    def code(self, fn):
        with self.assertRaises(InferenceError) as ctx:
            fn()
        return ctx.exception

    def test_identity_is_honest_and_pinned(self):
        b, _ = make()
        ident = b.identity()
        self.assertEqual((ident.artifact_kind, ident.artifact_sha256, ident.provenance), ('trained', SHA, PROV))
        self.assertEqual(ident.architecture, 'qwen2/494.03M/Q8_0')
        self.assertIn(SHA[:12], ident.model_id)
        self.assertEqual(self.code(lambda: make(FakeOllama(sha=OTHER))).code, ErrorCode.ARTIFACT_REJECTED)
        for bad in (dict(expected_sha256='abc'), dict(provenance='')):
            with self.subTest(bad=bad):
                self.assertEqual(self.code(lambda: OllamaBackend('m', **{'expected_sha256': SHA, 'provenance': PROV,
                                                                       'opener': FakeOllama(), **bad})).code,
                                 ErrorCode.INVALID_REQUEST)

    def test_repull_after_construction_is_caught(self):
        b, fake = make()
        fake.sha = OTHER
        e = self.code(lambda: run_inference(b, InferenceRequest('r', 'hi', 2)))
        self.assertEqual((e.code, e.details['served_sha256']), (ErrorCode.ARTIFACT_REJECTED, OTHER))
        self.assertNotIn('/api/generate', [c[0] for c in fake.calls])

    def test_request_is_greedy_bounded_and_overrides_system(self):
        b, fake = make(system='')
        run_inference(b, InferenceRequest('r', 'hello', 4))
        path, body, timeout = fake.calls[-1]
        self.assertEqual(path, '/api/generate')
        self.assertEqual(body['options'], {'temperature': 0, 'top_k': 1, 'top_p': 1, 'seed': 0,
                                           'num_predict': 4, 'num_ctx': 512})
        self.assertEqual((body['system'], body['stream']), ('', False))
        self.assertLessEqual(timeout, 30.0)

    def test_context_guard_prevents_silent_truncation(self):
        # The published Mini manifest carries a ~0.6 MB system prompt.
        e = self.code(lambda: make(FakeOllama(system='x' * 600_000), system=None, num_ctx=32768))
        self.assertEqual(e.code, ErrorCode.CONTEXT_OVERFLOW)
        self.assertEqual(self.code(lambda: make(num_ctx=65536)).code, ErrorCode.INVALID_REQUEST)  # > trained ctx
        b, fake = make()
        e = self.code(lambda: run_inference(b, InferenceRequest('r', 'é' * 250, 4)))  # 500 bytes
        self.assertEqual(e.code, ErrorCode.CONTEXT_OVERFLOW)
        self.assertNotIn('/api/generate', [c[0] for c in fake.calls])

    def test_budget_uses_refreshed_template_and_system(self):
        # Same weights, but the served template grows after construction.
        b, fake = make()
        fake.template = 'T' * 1000
        e = self.code(lambda: run_inference(b, InferenceRequest('r', 'hi', 4)))
        self.assertEqual((e.code, e.details['limit']), (ErrorCode.CONTEXT_OVERFLOW, 512))
        self.assertNotIn('/api/generate', [c[0] for c in fake.calls])
        # Inherited system prompt grows after construction.
        b, fake = make(system=None)
        fake.system = 'S' * 1000
        self.assertEqual(self.code(lambda: run_inference(b, InferenceRequest('r', 'hi', 4))).code,
                         ErrorCode.CONTEXT_OVERFLOW)
        # An explicit system override is unaffected by the Modelfile's system prompt.
        b, fake = make(system='')
        fake.system = 'S' * 1000
        self.assertTrue(run_inference(b, InferenceRequest('r', 'hi', 4)).text)
        # Malformed metadata fails closed.
        b, fake = make()
        fake.template = None
        self.assertEqual(self.code(lambda: run_inference(b, InferenceRequest('r', 'hi', 4))).code,
                         ErrorCode.BACKEND_FAILURE)

    def test_remote_hosts_need_explicit_opt_in(self):
        for host in ('http://10.0.0.5:11434', 'http://ollama.example.com:11434'):
            with self.subTest(host=host):
                e = self.code(lambda: make(host=host))
                self.assertEqual(e.code, ErrorCode.INVALID_REQUEST)
        make(host='http://localhost:11434')
        make(host='http://[::1]:11434')

    def test_end_of_sequence_maps_to_end(self):
        b, fake = make()
        fake.generate_override = {'response': 'ok', 'done': True, 'done_reason': 'stop',
                                  'prompt_eval_count': 2, 'eval_count': 1}
        self.assertEqual(run_inference(b, InferenceRequest('r', 'hi', 8)).finish_reason, 'end')

    def test_malformed_and_failed_responses(self):
        cases = [({'response': 'x', 'done': True, 'done_reason': 'load', 'prompt_eval_count': 1, 'eval_count': 1},
                  ErrorCode.BACKEND_FAILURE),
                 ({'response': None, 'done': True}, ErrorCode.BACKEND_FAILURE),
                 ({'response': 'x', 'done': False, 'done_reason': 'length'}, ErrorCode.BACKEND_FAILURE),
                 (b'not json', ErrorCode.BACKEND_FAILURE),
                 ({'response': 'x' * 10, 'done': True, 'done_reason': 'length', 'prompt_eval_count': 1,
                   'eval_count': 99}, ErrorCode.BACKEND_FAILURE)]  # over-generation caught by the gateway
        for payload, code in cases:
            with self.subTest(payload=str(payload)[:40]):
                b, fake = make()
                fake.generate_override = payload
                self.assertEqual(self.code(lambda: run_inference(b, InferenceRequest('r', 'hi', 4))).code, code)

    def test_daemon_down_is_unavailable(self):
        b, fake = make()
        fake.raise_on = '/api/generate'
        e = self.code(lambda: run_inference(b, InferenceRequest('r', 'hi', 4)))
        self.assertEqual((e.code, e.retryable), (ErrorCode.BACKEND_UNAVAILABLE, True))


@unittest.skipUnless(os.environ.get('QUILLAN_OLLAMA_LIVE'), 'set QUILLAN_OLLAMA_LIVE=model@sha256 to run against a real daemon')
class OllamaLiveTests(unittest.TestCase):
    def test_live_model(self):
        model, sha = os.environ['QUILLAN_OLLAMA_LIVE'].split('@')
        b = OllamaBackend(model, expected_sha256=sha, provenance='live test', num_ctx=2048, max_new_tokens=24)
        req = InferenceRequest('live-1', 'Answer with one word: what colour is the sky on a clear day?', 24,
                               timeout_s=300)
        r1, r2 = run_inference(b, req), run_inference(b, req)
        self.assertTrue(r1.text.strip())
        self.assertEqual(r1.text, r2.text)  # greedy + seed: deterministic
        self.assertEqual(r1.identity.artifact_sha256, sha)


if __name__ == '__main__':
    unittest.main()
