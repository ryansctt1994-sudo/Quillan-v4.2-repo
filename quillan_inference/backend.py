"""Backend protocol, the enforcing gateway, and a no-fallback registry."""
from __future__ import annotations

import time
from dataclasses import replace
from typing import Protocol, runtime_checkable

from .contracts import (BackendCapabilities, ErrorCode, InferenceError, InferenceRequest,
                        InferenceResponse, ModelIdentity)


class Deadline:
    """Monotonic deadline that backends poll between units of work."""

    def __init__(self, timeout_s, clock=time.monotonic):
        self._clock = clock
        self.start = clock()
        self.expires_at = self.start + timeout_s

    def remaining(self):
        return self.expires_at - self._clock()

    def elapsed(self):
        return self._clock() - self.start

    def check(self):
        if self.remaining() <= 0:
            raise InferenceError(ErrorCode.TIMEOUT, 'deadline exceeded', retryable=True,
                                 details={'elapsed_s': round(self.elapsed(), 6)})


@runtime_checkable
class InferenceBackend(Protocol):
    """Implement these three methods to plug a model into Quillan.

    ``generate`` receives a request the gateway has already validated against
    ``capabilities()``; it must call ``deadline.check()`` between units of work,
    count tokens in its own units, and return its own ``identity()``.
    """

    def identity(self) -> ModelIdentity: ...

    def capabilities(self) -> BackendCapabilities: ...

    def generate(self, request: InferenceRequest, deadline: Deadline) -> InferenceResponse: ...


def _metadata(backend):
    """Fetch identity and capabilities; raw exceptions and wrong types never escape."""
    try:
        identity, caps = backend.identity(), backend.capabilities()
    except InferenceError:
        raise
    except Exception as exc:
        raise InferenceError(ErrorCode.BACKEND_FAILURE, f'{type(exc).__name__} reading backend metadata') from None
    if not isinstance(identity, ModelIdentity) or not isinstance(caps, BackendCapabilities):
        raise InferenceError(ErrorCode.BACKEND_FAILURE, 'backend metadata has the wrong type')
    return identity, caps


def run_inference(backend, request, *, allow_synthetic=False, clock=time.monotonic):
    """The single supported call path. Fails closed; never substitutes a backend."""
    if not isinstance(request, InferenceRequest):
        raise InferenceError(ErrorCode.INVALID_REQUEST, 'expected InferenceRequest')
    if not isinstance(backend, InferenceBackend):
        raise InferenceError(ErrorCode.BACKEND_UNAVAILABLE, 'object does not implement InferenceBackend')
    identity, caps = _metadata(backend)
    if identity.artifact_kind == 'synthetic' and not allow_synthetic:
        raise InferenceError(ErrorCode.ARTIFACT_REJECTED, 'synthetic backend refused; pass allow_synthetic=True only in tests',
                             details={'model_id': identity.model_id})
    if request.decoding not in caps.decoding_modes:
        raise InferenceError(ErrorCode.UNSUPPORTED, f'decoding {request.decoding!r} not supported',
                             details={'supported': list(caps.decoding_modes)})
    if request.stop and not caps.stop_sequences:
        raise InferenceError(ErrorCode.UNSUPPORTED, 'stop sequences not supported by this backend')
    if request.max_new_tokens > caps.max_new_tokens:
        raise InferenceError(ErrorCode.CONTEXT_OVERFLOW, 'max_new_tokens exceeds backend limit',
                             details={'requested': request.max_new_tokens, 'limit': caps.max_new_tokens})
    deadline = Deadline(request.timeout_s, clock)
    try:
        response = backend.generate(request, deadline)
    except InferenceError:
        raise
    except Exception as exc:  # never leak raw backend exceptions to orchestration
        raise InferenceError(ErrorCode.BACKEND_FAILURE, f'{type(exc).__name__} in backend',
                             details={'model_id': identity.model_id}) from exc
    if not isinstance(response, InferenceResponse):
        raise InferenceError(ErrorCode.BACKEND_FAILURE, 'backend returned a non-InferenceResponse')
    if response.request_id != request.request_id or response.identity != identity:
        raise InferenceError(ErrorCode.BACKEND_FAILURE, 'response request_id or identity does not match backend')
    if response.completion_tokens > request.max_new_tokens:
        raise InferenceError(ErrorCode.BACKEND_FAILURE, 'backend exceeded max_new_tokens')
    if response.prompt_tokens + response.completion_tokens > caps.max_context_tokens:
        raise InferenceError(ErrorCode.BACKEND_FAILURE, 'backend reported usage beyond its own context limit')
    if response.finish_reason == 'stop' and not request.stop:
        raise InferenceError(ErrorCode.BACKEND_FAILURE, 'finish_reason stop without requested stop sequences')
    deadline.check()  # a backend that ignored the deadline still cannot report success late
    return replace(response, latency_s=round(deadline.elapsed(), 6))


class BackendRegistry:
    """Named backends with capability discovery. Lookups never fall back."""

    def __init__(self):
        self._backends = {}

    def register(self, name, backend):
        if not isinstance(name, str) or not name or name in self._backends:
            raise InferenceError(ErrorCode.INVALID_REQUEST, f'invalid or duplicate backend name {name!r}')
        if not isinstance(backend, InferenceBackend):
            raise InferenceError(ErrorCode.INVALID_REQUEST, 'object does not implement InferenceBackend')
        self._backends[name] = backend

    def get(self, name):
        try:
            return self._backends[name]
        except KeyError:
            raise InferenceError(ErrorCode.BACKEND_UNAVAILABLE, f'no backend named {name!r}',
                                 details={'available': sorted(self._backends)}) from None

    def describe(self):
        entries = []
        for name, backend in sorted(self._backends.items()):
            identity, caps = _metadata(backend)
            entries.append({'name': name, 'identity': identity.to_dict(), 'capabilities': caps.to_dict()})
        return entries

    def run(self, name, request, **kwargs):
        return run_inference(self.get(name), request, **kwargs)
