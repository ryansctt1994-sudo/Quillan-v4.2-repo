"""Model variants for the council-vs-dense experiment.

* ``council``     : the unmodified quillan_runtime model (32 gated experts, each d -> 4d -> d).
* ``dense_wide``  : identical, except each block's feed-forward is one dense d -> 32*4d -> d layer.
                    Matches the council's feed-forward parameters and active compute per token.
* ``dense_narrow``: identical, feed-forward d -> 4d -> d (the compute of a single expert).

Only the feed-forward path differs. Attention, layer norms, embeddings, head and
residual structure are the runtime's own code.
"""
import torch
from torch import nn

from quillan_runtime.model import Block, Config, QuillanGPT

VARIANTS = ('council', 'dense_wide', 'dense_narrow')


class DenseBlock(nn.Module):
    """quillan_runtime.model.Block with the gated expert sum replaced by one dense FFN."""

    def __init__(self, cfg, width):
        super().__init__()
        d = cfg.n_embd
        self.attn = nn.MultiheadAttention(d, cfg.n_head, dropout=cfg.dropout, batch_first=True)
        self.ln1 = nn.LayerNorm(d)
        self.ln2 = nn.LayerNorm(d)
        self.ffn = nn.Sequential(nn.Linear(d, width), nn.GELU(), nn.Linear(width, d), nn.Dropout(cfg.dropout))
        self.dropout = nn.Dropout(cfg.dropout)

    def forward(self, x, mask):  # same residual structure as Block.forward
        h = self.ln1(x)
        x = x + self.dropout(self.attn(h, h, h, attn_mask=mask, need_weights=False)[0])
        return x + self.dropout(self.ffn(self.ln2(x)))


def build(variant, cfg):
    """Construct a variant. Call torch.manual_seed first for a reproducible initialization."""
    if variant not in VARIANTS:
        raise ValueError(f'unknown variant {variant!r}')
    model = QuillanGPT(cfg)
    if variant != 'council':
        width = 4 * cfg.n_embd * (cfg.n_council_experts if variant == 'dense_wide' else 1)
        model.blocks = nn.ModuleList(DenseBlock(cfg, width) for _ in range(cfg.n_layer))
    return model


def ffn_parameters(model):
    """Parameters in the feed-forward path (experts + gate, or the dense FFN)."""
    total = 0
    for block in model.blocks:
        parts = [block.ffn] if isinstance(block, DenseBlock) else [block.gate, block.experts]
        total += sum(p.numel() for part in parts for p in part.parameters())
    return total


@torch.no_grad()
def gate_statistics(model, ids):
    """Council only: mean gate entropy (nats; uniform over 32 = ln 32 ~ 3.466) and mean max gate."""
    if not isinstance(model.blocks[0], Block):
        return None
    t = ids.shape[1]
    x = model.token_embedding(ids) + model.position_embedding(torch.arange(t))
    mask = torch.ones(t, t, dtype=torch.bool).triu(1)
    stats = []
    for block in model.blocks:  # mirrors Block.forward (dropout is 0 in this experiment)
        h = block.ln1(x)
        x = x + block.attn(h, h, h, attn_mask=mask, need_weights=False)[0]
        h = block.ln2(x)
        g = torch.softmax(block.gate(h), dim=-1)
        stats.append({'entropy': float(-(g * g.clamp_min(1e-12).log()).sum(-1).mean()),
                      'max_gate': float(g.max(-1).values.mean())})
        x = x + sum(expert(h) * g[..., i:i + 1] for i, expert in enumerate(block.experts))
    return stats
