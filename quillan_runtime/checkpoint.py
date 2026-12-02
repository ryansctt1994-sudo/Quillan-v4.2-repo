"""Strict, local-only versioned checkpoint and character vocabulary contract."""
from dataclasses import asdict
from pathlib import Path
import torch
from .model import Config, QuillanGPT

FORMAT = 'quillan-v4.2-dense-reference-v1'


class CharacterTokenizer:
    def __init__(self, characters):
        if not isinstance(characters, (list, tuple)) or len(characters) < 2 or any(type(c) is not str or len(c) != 1 for c in characters) or len(set(characters)) != len(characters):
            raise ValueError('Expected unique ordered characters')
        self.characters = tuple(characters)
        self.ids = {c: i for i, c in enumerate(self.characters)}

    def encode(self, text):
        if not isinstance(text, str):
            raise ValueError('Expected text')
        try:
            return [self.ids[c] for c in text]
        except KeyError as exc:
            raise ValueError(f'Character outside checkpoint vocabulary: {exc.args[0]!r}') from exc

    def decode(self, ids):
        if any(type(i) is not int or not 0 <= i < len(self.characters) for i in ids):
            raise ValueError('Token outside checkpoint vocabulary')
        return ''.join(self.characters[i] for i in ids)


def save_checkpoint(path, model, tokenizer, *, artifact_kind):
    if artifact_kind not in ('synthetic', 'trained') or len(tokenizer.characters) != model.cfg.vocab_size:
        raise ValueError('Invalid artifact kind or vocabulary size')
    torch.save({'format': FORMAT, 'artifact_kind': artifact_kind, 'config': asdict(model.cfg), 'characters': list(tokenizer.characters), 'state_dict': model.state_dict()}, path)


def load_checkpoint(path, *, allow_synthetic=False):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.stat().st_size > 512*1024*1024:
        raise ValueError('Checkpoint exceeds reference size limit')
    payload = torch.load(path, map_location='cpu', weights_only=True)
    if type(payload) is not dict or set(payload) != {'format', 'artifact_kind', 'config', 'characters', 'state_dict'} or payload['format'] != FORMAT:
        raise ValueError('Unsupported checkpoint format; legacy/ONI conversion not implemented')
    if payload['artifact_kind'] != 'trained' and not (allow_synthetic and payload['artifact_kind'] == 'synthetic'):
        raise ValueError('Synthetic or unknown checkpoint kind; generation refused')
    cfg = Config(**payload['config'])
    tok = CharacterTokenizer(payload['characters'])
    if len(tok.characters) != cfg.vocab_size:
        raise ValueError('Checkpoint vocabulary size mismatch')
    model = QuillanGPT(cfg)
    expected, state = model.state_dict(), payload['state_dict']
    if not isinstance(state, dict) or set(expected) != set(state):
        raise ValueError('Checkpoint tensor keys mismatch')
    for name, tensor in state.items():
        ref = expected[name]
        if type(tensor) is not torch.Tensor or tensor.shape != ref.shape or tensor.dtype != ref.dtype or tensor.layout != torch.strided or not torch.isfinite(tensor).all().item():
            raise ValueError(f'Invalid tensor: {name}')
    model.load_state_dict(state, strict=True)
    return model.eval(), tok, payload['artifact_kind']
