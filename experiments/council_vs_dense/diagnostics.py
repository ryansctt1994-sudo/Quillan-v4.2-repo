"""Exploratory council diagnostics inspired by collaborator OCT hypothesis.

These are descriptive metrics, not an implementation or validation of OCT.
"""
import math

import torch
from torch.nn import functional as F

from quillan_runtime.model import Block


@torch.no_grad()
def summarize(gates, outputs):
    """Per-token gates [..., experts], one aligned output tensor per expert."""
    if gates.ndim < 2 or gates.shape[-1] < 1 or gates.numel() == 0:
        raise ValueError('empty or invalid gate tensor')
    e = gates.shape[-1]
    if len(outputs) != e or any(o.shape != outputs[0].shape for o in outputs):
        raise ValueError('unaligned expert outputs')
    g = gates.detach().double().reshape(-1, e)
    if (not torch.isfinite(g).all() or (g < 0).any()
            or not torch.allclose(g.sum(-1), torch.ones_like(g[:, 0]), atol=1e-6, rtol=1e-6)):
        raise ValueError('invalid gate probabilities')
    entropy = -(g * g.clamp_min(1e-300).log()).sum(-1)
    usage = g.mean(0)
    global_entropy = -(usage * usage.clamp_min(1e-300).log()).sum()
    vectors = torch.stack([o.detach().double().reshape(-1) for o in outputs])
    if not torch.isfinite(vectors).all():
        raise ValueError('nonfinite expert output')
    norms = vectors.norm(dim=1)
    valid = norms > 0
    unit = vectors[valid] / norms[valid, None]
    cosine = unit @ unit.T
    pairs = cosine[torch.ones_like(cosine, dtype=torch.bool).triu(1)]
    return {
        'experts': e,
        'tokens': g.shape[0],
        'gate_entropy_nats': entropy.mean().item(),
        'gate_entropy_normalized': entropy.mean().item() / math.log(e) if e > 1 else None,
        'mean_token_effective_experts': entropy.exp().mean().item(),
        'effective_experts_global': global_entropy.exp().item(),
        'mean_max_gate': g.max(-1).values.mean().item(),
        'mean_gate_usage': usage.tolist(),
        'mean_pairwise_output_cosine': pairs.mean().item() if pairs.numel() else None,
        'mean_absolute_output_cosine': pairs.abs().mean().item() if pairs.numel() else None,
        'valid_output_pairs': pairs.numel(),
        'zero_output_experts': (~valid).sum().item(),
    }


@torch.no_grad()
def collect(model, ids):
    """Observe the actual forward path on a fixed probe in eval mode.

    No hooks persist, no gradients or optimizer updates are performed, and
    the prior per-module training flags are restored even on failure.
    """
    if not isinstance(model.blocks[0], Block):
        return None
    handles, stats = [], []
    modes = [(m, m.training) for m in model.modules()]
    try:
        model.eval()
        for block in model.blocks:
            record = {'gate': None, 'outputs': {}}
            stats.append(record)

            def gate_hook(_m, _args, out, r=record):
                r['gate'] = F.softmax(out, dim=-1)

            handles.append(block.gate.register_forward_hook(gate_hook))
            for index, expert in enumerate(block.experts):
                def expert_hook(_m, _args, out, r=record, i=index):
                    r['outputs'][i] = out.detach()

                handles.append(expert.register_forward_hook(expert_hook))
        model(ids)
        return [summarize(r['gate'], [r['outputs'][i] for i in range(len(r['outputs']))])
                for r in stats]
    finally:
        for handle in handles:
            handle.remove()
        for module, training in modes:
            module.training = training
