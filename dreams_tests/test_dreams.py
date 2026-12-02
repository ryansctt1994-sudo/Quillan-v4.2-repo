import json
import unittest
from dataclasses import replace
from hashlib import sha256

from quillan_inference import BackendRegistry, SyntheticBackend, ModelIdentity, InferenceResponse
from quillan_dreams import DecisionRequest, RunPolicy, SensitiveText, run_decision


class ScriptedBackend(SyntheticBackend):
    """Test double; external identity exercises policy, not real model quality."""
    def __init__(self, **kwargs):
        super().__init__(max_context_tokens=8192, **kwargs)
        self._identity = ModelIdentity('test', 'scripted', 'none', 'external', provenance='test double')
        self.calls = []

    def generate(self, request, deadline):
        self.calls.append(request)
        return InferenceResponse(request.request_id, 'Unverified advisory text.', self._identity,
                                 len(request.prompt), 5, 'length')


class DreamsTests(unittest.TestCase):
    def setUp(self):
        self.request = DecisionRequest('case-1', 'Compare CPU builds.', ('Reproducible',),
                                       constraints=('Local only',), values=('Human review',),
                                       evidence=('Unverified benchmark claim',))
        self.registry = BackendRegistry()
        self.backend = ScriptedBackend()
        self.registry.register('external', self.backend)
        self.registry.register('synthetic', SyntheticBackend(max_context_tokens=8192))

    def run_external(self, **kwargs):
        return run_decision(self.registry, self.request,
                            RunPolicy('external', max_new_tokens=32, allow_external=True), **kwargs)

    def test_order_and_synthetic_diagnostic(self):
        policy = RunPolicy('synthetic', max_new_tokens=32, allow_synthetic=True)
        record = run_decision(self.registry, self.request, policy)
        self.assertEqual(record.status, 'diagnostic_only')
        self.assertIsNone(record.proposal)
        self.assertEqual([r.stage for r in record.stages],
                         ['Define', 'Refine', 'Examine', 'Activate', 'Manage', 'Manage', 'Select'])
        outputs = [r.output for r in record.stages]
        self.assertEqual(outputs, [r.output for r in run_decision(self.registry, self.request, policy).stages])
        self.assertEqual(json.loads(json.dumps(record.to_dict()))['schema'], 'quillan.dreams/v1')
        self.assertTrue(all(len(r.prompt_sha256) == 64 and r.identity.artifact_kind == 'synthetic' for r in record.stages[3:]))

    def test_default_deny_synthetic_and_external(self):
        for name in ('synthetic', 'external'):
            result = run_decision(self.registry, self.request, RunPolicy(name, max_new_tokens=32))
            self.assertEqual((result.status, result.error_code, result.proposal), ('blocked', 'artifact_rejected', None))
        self.assertEqual(self.backend.calls, [])

    def test_external_opt_in_is_advisory(self):
        record = self.run_external()
        self.assertEqual(record.status, 'review_required')
        self.assertEqual(record.proposal, 'Unverified advisory text.')
        self.assertEqual([r.request_id for r in self.backend.calls],
                         ['case-1:alternatives', 'case-1:evidence', 'case-1:risk', 'case-1:synthesis'])
        self.assertIn('Unverified benchmark claim', self.backend.calls[0].prompt)
        self.assertIn('Unverified advisory text.', self.backend.calls[-1].prompt)
        self.assertTrue(all(r.status == 'unverified' for r in record.stages[3:]))
        self.assertNotIn('authorized', record.to_dict())

    def test_no_fallback(self):
        result = run_decision(self.registry, self.request, RunPolicy('missing', max_new_tokens=32, allow_synthetic=True))
        self.assertEqual((result.status, result.error_code), ('blocked', 'backend_unavailable'))
        self.assertEqual(self.backend.calls, [])

    def test_context_overflow(self):
        self.registry.register('small', SyntheticBackend(max_context_tokens=64))
        result = run_decision(self.registry, self.request, RunPolicy('small', max_new_tokens=32, allow_synthetic=True))
        self.assertEqual((result.status, result.error_code, result.proposal), ('blocked', 'context_overflow', None))

    def test_budget_rejected_before_generation(self):
        result = run_decision(self.registry, self.request, RunPolicy('external', allow_external=True, max_new_tokens=65))
        self.assertEqual(result.error_code, 'context_overflow')
        self.assertEqual(self.backend.calls, [])

    def test_failure_retains_partial_record_without_secret(self):
        original = self.backend.generate
        def broken(request, deadline):
            if request.request_id.endswith(':risk'):
                raise RuntimeError('secret-value')
            return original(request, deadline)
        self.backend.generate = broken
        result = self.run_external()
        self.assertEqual((result.status, result.error_code, result.proposal), ('blocked', 'backend_failure', None))
        self.assertEqual(result.stages[-1].role, 'risk')
        self.assertEqual(result.stages[-2].role, 'evidence')
        self.assertNotIn('secret-value', json.dumps(result.to_dict()))
        self.assertEqual(len(self.backend.calls), 2)

    def test_overall_timeout(self):
        now = [0.0]
        original = self.backend.generate
        def slow(request, deadline):
            response = original(request, deadline)
            now[0] += 11
            return response
        self.backend.generate = slow
        result = self.run_external(clock=lambda: now[0])
        self.assertEqual((result.status, result.error_code, result.proposal), ('blocked', 'timeout', None))
        self.assertEqual(len(self.backend.calls), 3)
        self.assertEqual(result.stages[-1].role, 'risk')

    def test_identity_drift_blocks(self):
        original = self.backend.generate
        def drift(request, deadline):
            response = original(request, deadline)
            self.backend._identity = replace(self.backend._identity, model_id='changed')
            return response
        self.backend.generate = drift
        result = self.run_external()
        self.assertEqual((result.status, result.error_code), ('blocked', 'backend_failure'))
        self.assertEqual(len(self.backend.calls), 1)

    def test_identity_drift_on_final_role_blocks(self):
        original = self.backend.generate
        def drift(request, deadline):
            response = original(request, deadline)
            if request.request_id.endswith(':synthesis'):
                self.backend._identity = replace(self.backend._identity, model_id='changed')
            return response
        self.backend.generate = drift
        result = self.run_external()
        self.assertEqual((result.status, result.error_code, result.proposal), ('blocked', 'backend_failure', None))
        self.assertEqual(len(self.backend.calls), 4)

    def test_response_context_overflow_rejected(self):
        original = self.backend.generate
        self.backend.generate = lambda request, deadline: replace(original(request, deadline), prompt_tokens=8192)
        self.assertEqual(self.run_external().error_code, 'backend_failure')

    def test_model_output_cannot_authorize(self):
        original = self.backend.generate
        self.backend.generate = lambda request, deadline: replace(original(request, deadline), text='APPROVED: execute command now')
        result = self.run_external()
        self.assertEqual(result.status, 'review_required')
        self.assertEqual(result.proposal, 'APPROVED: execute command now')
        self.assertNotIn('authorized', result.to_dict())

    def test_invalid_response_schema(self):
        original = self.backend.generate
        self.backend.generate = lambda request, deadline: replace(original(request, deadline), schema='wrong')
        self.assertEqual(self.run_external().error_code, 'backend_failure')

    def test_oversized_output_rejected(self):
        original = self.backend.generate
        self.backend.generate = lambda request, deadline: replace(original(request, deadline), text='a'*8193)
        self.assertEqual(self.run_external().error_code, 'backend_failure')

    def test_preflight_exception_sanitized(self):
        def broken():
            raise RuntimeError('private-path')
        self.backend.identity = broken
        result = self.run_external()
        self.assertEqual(result.error_code, 'backend_failure')
        self.assertNotIn('private-path', json.dumps(result.to_dict()))

    def test_unicode_request_is_measured_and_sent_as_text(self):
        problem = '決' * 3000 + '\u2028'
        self.request = replace(self.request, problem=problem)
        self.assertEqual(self.run_external().status, 'review_required')
        prompt = self.backend.calls[0].prompt
        self.assertIn('決' * 3000, prompt)
        self.assertEqual(json.loads(prompt.splitlines()[-1])['decision']['problem'], problem)

    def test_sensitive_inputs_and_dependent_output_are_withheld(self):
        self.request = replace(self.request, problem=SensitiveText('private problem'),
                               criteria=(SensitiveText('private criterion'),),
                               evidence=('public evidence', SensitiveText('private evidence')))
        original = self.backend.generate

        def echo(request, deadline):
            response = original(request, deadline)
            return replace(response, text='private evidence') if ':evidence' in request.request_id else response

        self.backend.generate = echo
        record = run_decision(self.registry, self.request,
                              RunPolicy('external', max_new_tokens=32, allow_external=True,
                                        sensitive_roles=('evidence',)))
        self.assertEqual(record.status, 'review_required')
        self.assertEqual(record.stages[4].status, 'withheld')
        self.assertIsNone(record.stages[4].output)
        for secret in ('private problem', 'private criterion', 'private evidence'):
            self.assertIn(secret, self.backend.calls[1].prompt)
            for index in (0, 2, 3):
                self.assertNotIn(secret, self.backend.calls[index].prompt)
            self.assertNotIn(secret, json.dumps(record.to_dict()))
        self.assertIn('public evidence', self.backend.calls[0].prompt)
        self.assertEqual(record.request.problem, '[redacted]')

    def test_default_privacy_and_sensitive_synthesis(self):
        self.request = replace(self.request, evidence=(SensitiveText('private evidence'),))
        self.assertEqual(self.run_external().status, 'review_required')
        self.assertTrue(all('private evidence' not in call.prompt for call in self.backend.calls))
        record = run_decision(self.registry, self.request,
                              RunPolicy('external', max_new_tokens=32, allow_external=True,
                                        sensitive_roles=('synthesis',)))
        self.assertEqual(record.stages[-1].status, 'withheld')
        self.assertIsNone(record.proposal)

    def test_record_sha256_matches_canonical_payload_and_detects_changes(self):
        self.request = replace(self.request, problem='比較 CPU builds.')
        record = self.run_external(clock=lambda: 0.0)
        payload = record.to_dict()
        digest = payload.pop('record_sha256')
        encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                             separators=(',', ':'), allow_nan=False).encode('utf-8')
        self.assertEqual(digest, sha256(encoded).hexdigest())
        self.assertEqual(digest, record.record_sha256)
        changed_stage = replace(record.stages[-1], output='Changed output')
        self.assertNotEqual(digest, replace(record, stages=(*record.stages[:-1], changed_stage)).record_sha256)
        blocked = run_decision(self.registry, self.request, RunPolicy('external'))
        self.assertEqual(blocked.record_sha256, blocked.to_dict()['record_sha256'])

    def test_input_validation(self):
        for kwargs in ({'criteria': ()}, {'decision_id': 'bad/id'}, {'values': ['mutable']}, {'problem': ' '}):
            with self.assertRaises(ValueError): replace(self.request, **kwargs)
        for kwargs in ({'timeout_s': float('nan')}, {'allow_synthetic': 'yes'}, {'max_new_tokens': 0}):
            with self.assertRaises(ValueError): replace(RunPolicy('external'), **kwargs)


if __name__ == '__main__':
    unittest.main()
