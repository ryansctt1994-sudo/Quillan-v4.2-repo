"""Quillan universal inference interface (Phase 3A).

Model-independent: importing this package does not import PyTorch. The
reference adapter lives in ``quillan_inference.reference`` and imports it lazily.
"""
from .contracts import (ARTIFACT_KINDS, SCHEMA_VERSION, BackendCapabilities, ErrorCode, InferenceError,
                        InferenceRequest, InferenceResponse, ModelIdentity)
from .backend import BackendRegistry, Deadline, InferenceBackend, run_inference
from .synthetic import SyntheticBackend

__all__ = ['ARTIFACT_KINDS', 'SCHEMA_VERSION', 'BackendCapabilities', 'BackendRegistry', 'Deadline', 'ErrorCode',
           'InferenceBackend', 'InferenceError', 'InferenceRequest', 'InferenceResponse', 'ModelIdentity',
           'SyntheticBackend', 'run_inference']
