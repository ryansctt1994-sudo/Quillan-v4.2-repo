"""Adapter exposing the Phase 2 dense-council CPU reference as an InferenceBackend.

PyTorch is imported only here, so the contract package stays dependency-free.
"""
import hashlib
from pathlib import Path

from .contracts import BackendCapabilities, ErrorCode, InferenceError, InferenceResponse, ModelIdentity

ARCHITECTURE = 'quillan-v4.2-dense-council'


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


class ReferenceBackend:
    def __init__(self, model, tokenizer, *, artifact_kind, artifact_sha256=None, model_id=None, provenance=None):
        import torch
        from quillan_runtime.checkpoint import FORMAT
        if model.training:
            raise InferenceError(ErrorCode.ARTIFACT_REJECTED, 'model must be in eval() mode')
        if artifact_kind == 'trained' and not artifact_sha256:
            raise InferenceError(ErrorCode.ARTIFACT_REJECTED,
                                 'in-memory models cannot claim trained; load a hashed checkpoint with from_checkpoint')
        if len(tokenizer.characters) != model.cfg.vocab_size:
            raise InferenceError(ErrorCode.ARTIFACT_REJECTED, 'tokenizer does not match model vocabulary')
        self._torch, self._model, self._tok = torch, model, tokenizer
        block = model.cfg.block_size
        self._caps = BackendCapabilities(max_context_tokens=block, max_new_tokens=max(1, block - 1),
                                         tokenizer=f'character/{len(tokenizer.characters)}')
        self._identity = ModelIdentity(
            backend='quillan-reference-cpu',
            model_id=model_id or (f'{ARCHITECTURE}@{artifact_sha256[:12]}' if artifact_sha256 else f'{ARCHITECTURE}@in-memory'),
            architecture=ARCHITECTURE, artifact_kind=artifact_kind, artifact_sha256=artifact_sha256,
            artifact_format=FORMAT,
            provenance=provenance or 'artifact_kind is the checkpoint\'s own declaration; training not independently verified')

    @classmethod
    def from_checkpoint(cls, path, *, allow_synthetic=False):
        from quillan_runtime.checkpoint import load_checkpoint
        path = Path(path)
        try:
            digest = sha256_file(path)
            model, tok, kind = load_checkpoint(path, allow_synthetic=allow_synthetic)
        except FileNotFoundError as exc:
            raise InferenceError(ErrorCode.BACKEND_UNAVAILABLE, f'checkpoint not found: {path.name}') from exc
        except Exception as exc:  # malformed, unsafe, synthetic-without-opt-in, legacy placeholder
            raise InferenceError(ErrorCode.ARTIFACT_REJECTED, str(exc) or type(exc).__name__,
                                 details={'file': path.name}) from exc
        if sha256_file(path) != digest:
            raise InferenceError(ErrorCode.ARTIFACT_REJECTED, 'checkpoint changed while loading')
        return cls(model, tok, artifact_kind=kind, artifact_sha256=digest)

    def identity(self):
        return self._identity

    def capabilities(self):
        return self._caps

    def generate(self, request, deadline):
        try:
            ids = self._tok.encode(request.prompt)
        except ValueError as exc:
            raise InferenceError(ErrorCode.INVALID_REQUEST, str(exc)) from None
        limit = self._caps.max_context_tokens
        if len(ids) + request.max_new_tokens > limit:
            raise InferenceError(ErrorCode.CONTEXT_OVERFLOW, 'prompt plus completion exceeds context',
                                 details={'prompt_tokens': len(ids), 'requested': request.max_new_tokens, 'limit': limit})
        torch = self._torch
        x = torch.tensor([ids], dtype=torch.long)
        new = []
        with torch.inference_mode():
            for _ in range(request.max_new_tokens):
                deadline.check()
                nxt = int(self._model(x)[0, -1].argmax().item())
                new.append(nxt)
                x = torch.cat((x, torch.tensor([[nxt]], dtype=torch.long)), dim=1)
        return InferenceResponse(request.request_id, self._tok.decode(new), self._identity, len(ids), len(new), 'length')
