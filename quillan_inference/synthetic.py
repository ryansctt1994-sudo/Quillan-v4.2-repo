"""Deterministic synthetic backend for contract and orchestration tests.

Output is a pure function of the prompt (SHA-256 keyed); it carries no
language ability and always identifies itself as ``synthetic``.
"""
import hashlib

from .contracts import BackendCapabilities, ErrorCode, InferenceError, InferenceResponse, ModelIdentity

_ALPHABET = 'abcdefghijklmnopqrstuvwxyz '


class SyntheticBackend:
    def __init__(self, *, max_context_tokens=256, max_new_tokens=64, model_id='synthetic-sha256-v1', tick=None):
        self._caps = BackendCapabilities(max_context_tokens, max_new_tokens, tokenizer='unicode-codepoint',
                                         stop_sequences=True)
        self._identity = ModelIdentity(backend='synthetic', model_id=model_id, architecture='none',
                                       artifact_kind='synthetic', provenance='generated in-process; no weights')
        self._tick = tick  # test hook called once per generated token

    def identity(self):
        return self._identity

    def capabilities(self):
        return self._caps

    def generate(self, request, deadline):
        prompt_tokens = len(request.prompt)  # one token per Unicode code point
        if prompt_tokens + request.max_new_tokens > self._caps.max_context_tokens:
            raise InferenceError(ErrorCode.CONTEXT_OVERFLOW, 'prompt plus completion exceeds context',
                                 details={'prompt_tokens': prompt_tokens, 'limit': self._caps.max_context_tokens})
        stream = hashlib.sha256(request.prompt.encode('utf-8')).digest()
        out, finish = [], 'length'
        for i in range(request.max_new_tokens):
            deadline.check()
            if self._tick:
                self._tick()
            if i and i % len(stream) == 0:
                stream = hashlib.sha256(stream).digest()
            out.append(_ALPHABET[stream[i % len(stream)] % len(_ALPHABET)])
            text = ''.join(out)
            hit = next((s for s in request.stop if text.endswith(s)), None)
            if hit:
                out, finish = list(text[:-len(hit)]), 'stop'
                break
        return InferenceResponse(request.request_id, ''.join(out), self._identity, prompt_tokens,
                                 len(out) if finish == 'length' else i + 1, finish)
