"""Versioned, backend-independent inference contract (no PyTorch dependency).

Every value crossing the interface is a frozen dataclass with a ``to_dict``
form, so orchestration layers (DREAMS, council services, MCP adapters) can log
or transmit requests, responses, identities and errors without importing any
model code.
"""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from enum import Enum

SCHEMA_VERSION = 'quillan.inference/v1'

ARTIFACT_KINDS = ('trained', 'synthetic', 'external')
DECODING_MODES = ('greedy',)
# length: hit max_new_tokens; stop: a requested stop sequence matched; end: the model ended on its own (EOS)
FINISH_REASONS = ('length', 'stop', 'end')
_REQUEST_ID = re.compile(r'^[A-Za-z0-9._:-]{1,128}$')
_SHA256 = re.compile(r'^[0-9a-f]{64}$')


class ErrorCode(str, Enum):
    INVALID_REQUEST = 'invalid_request'
    CONTEXT_OVERFLOW = 'context_overflow'
    UNSUPPORTED = 'unsupported'
    TIMEOUT = 'timeout'
    BACKEND_UNAVAILABLE = 'backend_unavailable'
    ARTIFACT_REJECTED = 'artifact_rejected'
    BACKEND_FAILURE = 'backend_failure'


class InferenceError(Exception):
    """Structured failure. ``retryable`` is advice to orchestrators, not a promise."""

    def __init__(self, code, message, *, retryable=False, details=None):
        super().__init__(f'{ErrorCode(code).value}: {message}')
        self.code = ErrorCode(code)
        self.message = message
        self.retryable = bool(retryable)
        self.details = dict(details or {})

    def to_dict(self):
        return {'schema': SCHEMA_VERSION, 'error': {'code': self.code.value, 'message': self.message,
                'retryable': self.retryable, 'details': self.details}}


def _require(condition, message, code=ErrorCode.INVALID_REQUEST):
    if not condition:
        raise InferenceError(code, message)


def _positive_int(value):
    return type(value) is int and value > 0


@dataclass(frozen=True)
class ModelIdentity:
    """Who answered. ``artifact_kind`` is a declaration; ``provenance`` says what backs it."""

    backend: str
    model_id: str
    architecture: str
    artifact_kind: str
    artifact_sha256: str | None = None
    artifact_format: str | None = None
    provenance: str = 'unverified'

    def __post_init__(self):
        for name in ('backend', 'model_id', 'architecture', 'provenance'):
            _require(isinstance(getattr(self, name), str) and getattr(self, name).strip(),
                     f'identity.{name} must be a nonempty string')
        _require(self.artifact_kind in ARTIFACT_KINDS, f'identity.artifact_kind must be one of {ARTIFACT_KINDS}')
        _require(self.artifact_sha256 is None or (isinstance(self.artifact_sha256, str) and _SHA256.match(self.artifact_sha256)),
                 'identity.artifact_sha256 must be lowercase hex SHA-256')
        _require(self.artifact_kind != 'trained' or self.artifact_sha256 is not None,
                 'a trained identity must be bound to an artifact_sha256')

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class BackendCapabilities:
    """What a backend can do. Limits are in the backend's own token units."""

    max_context_tokens: int
    max_new_tokens: int
    decoding_modes: tuple = ('greedy',)
    deterministic: bool = True
    streaming: bool = False
    stop_sequences: bool = False
    cooperative_timeout: bool = True
    tokenizer: str = 'unspecified'

    def __post_init__(self):
        _require(_positive_int(self.max_context_tokens) and _positive_int(self.max_new_tokens),
                 'capability token limits must be positive integers')
        _require(isinstance(self.decoding_modes, tuple) and self.decoding_modes
                 and all(m in DECODING_MODES for m in self.decoding_modes), 'unknown decoding mode in capabilities')
        for name in ('deterministic', 'streaming', 'stop_sequences', 'cooperative_timeout'):
            _require(type(getattr(self, name)) is bool, f'capabilities.{name} must be bool')

    def to_dict(self):
        d = asdict(self)
        d['decoding_modes'] = list(self.decoding_modes)
        return d


@dataclass(frozen=True)
class InferenceRequest:
    request_id: str
    prompt: str
    max_new_tokens: int
    timeout_s: float = 30.0
    decoding: str = 'greedy'
    stop: tuple = ()
    schema: str = SCHEMA_VERSION

    def __post_init__(self):
        _require(self.schema == SCHEMA_VERSION, f'unsupported schema {self.schema!r}', ErrorCode.UNSUPPORTED)
        _require(isinstance(self.request_id, str) and _REQUEST_ID.match(self.request_id),
                 'request_id must be 1-128 chars of [A-Za-z0-9._:-]')
        _require(isinstance(self.prompt, str) and self.prompt, 'prompt must be a nonempty string')
        _require(type(self.max_new_tokens) is int and self.max_new_tokens >= 0, 'max_new_tokens must be a non-negative int')
        _require(type(self.timeout_s) in (int, float) and math.isfinite(self.timeout_s) and self.timeout_s > 0,
                 'timeout_s must be a positive finite number')
        _require(isinstance(self.decoding, str), 'decoding must be a string')
        _require(isinstance(self.stop, tuple) and all(isinstance(s, str) and s for s in self.stop),
                 'stop must be a tuple of nonempty strings')

    def to_dict(self):
        d = asdict(self)
        d['stop'] = list(self.stop)
        return d


@dataclass(frozen=True)
class InferenceResponse:
    request_id: str
    text: str
    identity: ModelIdentity
    prompt_tokens: int
    completion_tokens: int
    finish_reason: str
    latency_s: float = 0.0
    schema: str = SCHEMA_VERSION
    warnings: tuple = field(default=())

    def __post_init__(self):
        _require(isinstance(self.text, str), 'response.text must be a string', ErrorCode.BACKEND_FAILURE)
        _require(isinstance(self.identity, ModelIdentity), 'response.identity missing', ErrorCode.BACKEND_FAILURE)
        _require(type(self.prompt_tokens) is int and self.prompt_tokens >= 0 and type(self.completion_tokens) is int
                 and self.completion_tokens >= 0, 'response token counts invalid', ErrorCode.BACKEND_FAILURE)
        _require(self.finish_reason in FINISH_REASONS, 'response.finish_reason invalid', ErrorCode.BACKEND_FAILURE)

    def to_dict(self):
        d = asdict(self)
        d['identity'] = self.identity.to_dict()
        d['warnings'] = list(self.warnings)
        return d
