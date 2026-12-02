"""Import-safe reference derived from Quillan-v4.2-model/quillan_v4_2.py.
Original architecture: CrashOverrideX / Quillan research project.
Dense council routing; not the separate sparse HNMoE or Ronin architecture.
"""
from dataclasses import dataclass
import torch
from torch import nn
from torch.nn import functional as F


@dataclass(frozen=True)
class Config:
    vocab_size: int
    block_size: int
    n_embd: int
    n_head: int
    n_layer: int
    n_council_experts: int = 32
    dropout: float = 0.0

    def __post_init__(self):
        for name in ('vocab_size', 'block_size', 'n_embd', 'n_head', 'n_layer', 'n_council_experts'):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f'{name} must be a positive integer')
        if self.vocab_size < 2 or self.n_embd % self.n_head:
            raise ValueError('Invalid vocabulary or attention dimensions')
        if type(self.dropout) not in (int, float) or not 0 <= self.dropout < 1:
            raise ValueError('Invalid dropout')
        # Conservative CPU reference limit, not a claim about available RAM.
        d, e, l = self.n_embd, self.n_council_experts, self.n_layer
        estimate = 2*self.vocab_size*d + self.block_size*d + self.vocab_size + l*(5*d*d + 10*d + e*(8*d*d+6*d+1)) + 2*d
        if estimate > 100_000_000 or self.block_size > 4096 or l > 64 or e > 64:
            raise ValueError('Configuration exceeds reference runtime limits')


class Block(nn.Module):
    def __init__(self, cfg):
        super().__init__()
        d = cfg.n_embd
        self.attn = nn.MultiheadAttention(d, cfg.n_head, dropout=cfg.dropout, batch_first=True)
        self.ln1 = nn.LayerNorm(d)
        self.ln2 = nn.LayerNorm(d)
        self.gate = nn.Linear(d, cfg.n_council_experts)
        self.experts = nn.ModuleList(nn.Sequential(nn.Linear(d, 4*d), nn.GELU(), nn.Linear(4*d, d), nn.Dropout(cfg.dropout)) for _ in range(cfg.n_council_experts))
        self.dropout = nn.Dropout(cfg.dropout)

    def forward(self, x, mask):
        h = self.ln1(x)
        x = x + self.dropout(self.attn(h, h, h, attn_mask=mask, need_weights=False)[0])
        h = self.ln2(x)
        gates = F.softmax(self.gate(h), dim=-1)
        result = sum(expert(h)*gates[..., i:i+1] for i, expert in enumerate(self.experts))
        return x + self.dropout(result)


class QuillanGPT(nn.Module):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.token_embedding = nn.Embedding(cfg.vocab_size, cfg.n_embd)
        self.position_embedding = nn.Embedding(cfg.block_size, cfg.n_embd)
        self.blocks = nn.ModuleList(Block(cfg) for _ in range(cfg.n_layer))
        self.norm = nn.LayerNorm(cfg.n_embd)
        self.head = nn.Linear(cfg.n_embd, cfg.vocab_size)

    def forward(self, ids):
        if ids.ndim != 2 or ids.dtype != torch.long or not ids.shape[0] or not 1 <= ids.shape[1] <= self.cfg.block_size:
            raise ValueError('Expected nonempty int64 [batch, time] within context limit')
        if ids.min().item() < 0 or ids.max().item() >= self.cfg.vocab_size:
            raise ValueError('Token ID outside vocabulary')
        t = ids.shape[1]
        x = self.token_embedding(ids) + self.position_embedding(torch.arange(t, device=ids.device))
        mask = torch.ones(t, t, dtype=torch.bool, device=ids.device).triu(1)
        for block in self.blocks:
            x = block(x, mask)
        return self.head(self.norm(x))

    @torch.inference_mode()
    def generate(self, ids, max_new_tokens):
        if self.training:
            raise ValueError('Call eval() before generation')
        if type(max_new_tokens) is not int or max_new_tokens < 0 or ids.ndim != 2 or ids.shape[1] + max_new_tokens > self.cfg.block_size:
            raise ValueError('Invalid generation length or context overflow')
        self(ids)  # Validate even when zero new tokens requested.
        for _ in range(max_new_tokens):
            logits = self(ids)[:, -1, :]
            ids = torch.cat((ids, logits.argmax(dim=-1, keepdim=True)), dim=1)
        return ids
