"""Ollama backend: serve a local GGUF model behind the Phase 3A contract.

Standard library only. The model's identity is bound to the SHA-256 of its
weights blob as Ollama stores it; that digest is re-checked on every call, so
re-pulling a tag cannot silently swap the model.
"""
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

from .contracts import BackendCapabilities, ErrorCode, InferenceError, InferenceResponse, ModelIdentity

_BLOB = re.compile(r'^FROM\s+\S*sha256[-:]([0-9a-f]{64})\s*$', re.MULTILINE)
_SHA = re.compile(r'^[0-9a-f]{64}$')
MAX_BODY = 8 * 1024 * 1024
TEMPLATE_SLACK_BYTES = 64


def _is_loopback(host):
    name = urllib.parse.urlsplit(host).hostname or ''
    if name == 'localhost':
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


class OllamaBackend:
    """A model served by a local Ollama daemon.

    ``expected_sha256`` pins the exact weights (use a digest you verified, e.g. from
    docs/evidence). ``provenance`` must say what the weights really are; it is
    copied verbatim into every response identity.

    Context safety: Ollama silently drops the start of over-long prompts. To make
    that impossible, the adapter refuses any request whose UTF-8 byte length
    (system + template + prompt) plus ``max_new_tokens`` could exceed ``num_ctx``.
    Byte-level BPE tokenizers never produce more tokens than bytes, so this bound is
    safe but conservative (often about 3-4x).
    """

    def __init__(self, model, *, expected_sha256, provenance, num_ctx=8192, max_new_tokens=512,
                 host='http://127.0.0.1:11434', system='', allow_remote=False, opener=None):
        if not isinstance(model, str) or not model.strip():
            raise InferenceError(ErrorCode.INVALID_REQUEST, 'model name required')
        if not isinstance(expected_sha256, str) or not _SHA.match(expected_sha256):
            raise InferenceError(ErrorCode.INVALID_REQUEST, 'expected_sha256 must be the 64-hex weights digest')
        if not isinstance(provenance, str) or len(provenance.strip()) < 8:
            raise InferenceError(ErrorCode.INVALID_REQUEST, 'provenance must describe the real underlying weights')
        if system is not None and not isinstance(system, str):
            raise InferenceError(ErrorCode.INVALID_REQUEST, 'system must be a string or None')
        if not allow_remote and not _is_loopback(host):
            raise InferenceError(ErrorCode.INVALID_REQUEST, 'non-loopback Ollama host requires allow_remote=True',
                                 details={'reason': 'prompts would leave this machine'})
        self._model, self._host, self._system = model, host.rstrip('/'), system
        self._open = opener or urllib.request.build_opener(urllib.request.ProxyHandler({})).open
        self._expected = expected_sha256
        show = self._show(timeout=30)
        arch = show['model_info'].get('general.architecture', 'unknown')
        trained_ctx = show['model_info'].get(f'{arch}.context_length')
        if type(num_ctx) is not int or num_ctx < 256 or (isinstance(trained_ctx, int) and num_ctx > trained_ctx):
            raise InferenceError(ErrorCode.INVALID_REQUEST, 'num_ctx must be 256..the model trained context length',
                                 details={'trained_context': trained_ctx})
        if type(max_new_tokens) is not int or not 1 <= max_new_tokens < num_ctx:
            raise InferenceError(ErrorCode.INVALID_REQUEST, 'max_new_tokens must be 1..num_ctx-1')
        self._num_ctx = num_ctx
        overhead = self._overhead_bytes(show)
        if overhead + 1 + max_new_tokens > num_ctx:
            raise InferenceError(ErrorCode.CONTEXT_OVERFLOW, 'system prompt and template leave no room in num_ctx',
                                 details={'overhead_bytes': overhead, 'limit': num_ctx})
        details = show.get('details', {})
        self._identity = ModelIdentity(
            backend='ollama', model_id=f'{model}@{expected_sha256[:12]}',
            architecture=f"{arch}/{details.get('parameter_size', '?')}/{details.get('quantization_level', '?')}",
            artifact_kind='trained', artifact_sha256=expected_sha256, artifact_format='gguf', provenance=provenance)
        self._caps = BackendCapabilities(max_context_tokens=num_ctx, max_new_tokens=max_new_tokens,
                                         tokenizer=f'ollama:{arch}')

    def _overhead_bytes(self, show):
        """Template + system prompt bytes, from the metadata Ollama is serving right now."""
        def text(key):
            value = show.get(key, '')
            if not isinstance(value, str):
                raise InferenceError(ErrorCode.BACKEND_FAILURE, f'ollama show {key} is not a string')
            return value
        system = text('system') if self._system is None else self._system  # None: inherit the Modelfile's
        return len(text('template').encode('utf-8')) + len(system.encode('utf-8')) + TEMPLATE_SLACK_BYTES

    # -- transport -------------------------------------------------------
    def _post(self, path, payload, timeout):
        req = urllib.request.Request(self._host + path, data=json.dumps(payload).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'}, method='POST')
        try:
            with self._open(req, timeout=max(0.001, timeout)) as resp:
                body = resp.read(MAX_BODY + 1)
        except urllib.error.HTTPError as exc:
            code = ErrorCode.BACKEND_UNAVAILABLE if exc.code == 404 else ErrorCode.BACKEND_FAILURE
            raise InferenceError(code, f'ollama HTTP {exc.code} on {path}', retryable=exc.code >= 500) from None
        except (socket.timeout, TimeoutError):
            raise InferenceError(ErrorCode.TIMEOUT, f'ollama {path} timed out', retryable=True) from None
        except (urllib.error.URLError, ConnectionError, OSError) as exc:
            if isinstance(getattr(exc, 'reason', None), (socket.timeout, TimeoutError)):
                raise InferenceError(ErrorCode.TIMEOUT, f'ollama {path} timed out', retryable=True) from None
            raise InferenceError(ErrorCode.BACKEND_UNAVAILABLE, 'ollama daemon unreachable', retryable=True) from None
        if len(body) > MAX_BODY:
            raise InferenceError(ErrorCode.BACKEND_FAILURE, 'ollama response exceeds size limit')
        try:
            data = json.loads(body)
        except ValueError:
            raise InferenceError(ErrorCode.BACKEND_FAILURE, 'ollama returned malformed JSON') from None
        if not isinstance(data, dict):
            raise InferenceError(ErrorCode.BACKEND_FAILURE, 'ollama returned a non-object')
        return data

    def _show(self, timeout):
        show = self._post('/api/show', {'model': self._model}, timeout)
        digests = _BLOB.findall(show.get('modelfile', '') if isinstance(show.get('modelfile'), str) else '')
        if len(set(digests)) != 1:
            raise InferenceError(ErrorCode.ARTIFACT_REJECTED, 'could not identify a single weights blob for model')
        if digests[0] != self._expected:
            raise InferenceError(ErrorCode.ARTIFACT_REJECTED, 'served weights do not match expected_sha256',
                                 details={'served_sha256': digests[0]})
        if not isinstance(show.get('model_info'), dict):
            raise InferenceError(ErrorCode.BACKEND_FAILURE, 'ollama show lacks model_info')
        return show

    # -- InferenceBackend ------------------------------------------------
    def identity(self):
        return self._identity

    def capabilities(self):
        return self._caps

    def generate(self, request, deadline):
        deadline.check()
        # Re-read what Ollama serves now: the weights may have been re-pulled, and the template or
        # system prompt can change even when the weights do not. The budget uses this fresh metadata.
        show = self._show(timeout=deadline.remaining())
        deadline.check()
        bound = self._overhead_bytes(show) + len(request.prompt.encode('utf-8')) + request.max_new_tokens
        if bound > self._num_ctx:
            raise InferenceError(ErrorCode.CONTEXT_OVERFLOW, 'request may exceed num_ctx (byte upper bound)',
                                 details={'upper_bound_tokens': bound, 'limit': self._num_ctx})
        if request.max_new_tokens == 0:
            return InferenceResponse(request.request_id, '', self._identity, 0, 0, 'length')
        payload = {'model': self._model, 'prompt': request.prompt, 'stream': False,
                   'options': {'temperature': 0, 'top_k': 1, 'top_p': 1, 'seed': 0,
                               'num_predict': request.max_new_tokens, 'num_ctx': self._num_ctx}}
        if self._system is not None:
            payload['system'] = self._system
        data = self._post('/api/generate', payload, deadline.remaining())
        deadline.check()
        text, done, reason = data.get('response'), data.get('done'), data.get('done_reason')
        p_tok, c_tok = data.get('prompt_eval_count', 0), data.get('eval_count', 0)
        if not isinstance(text, str) or done is not True or type(p_tok) is not int or type(c_tok) is not int:
            raise InferenceError(ErrorCode.BACKEND_FAILURE, 'unexpected ollama generate response')
        finish = {'length': 'length', 'stop': 'end'}.get(reason)
        if finish is None:
            raise InferenceError(ErrorCode.BACKEND_FAILURE, f'unexpected done_reason {reason!r}')
        return InferenceResponse(request.request_id, text, self._identity, p_tok, c_tok, finish)
