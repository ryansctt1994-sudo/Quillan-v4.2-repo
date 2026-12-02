"""The runtime's council block is a dense FFN whose 4d-wide output slices are scaled by softmax gates.

These tests pin that identity, which is what makes ``dense_wide`` the matched baseline in
experiments/council_vs_dense.
"""
import math
import sys
import unittest
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'experiments' / 'council_vs_dense'))
from models import DenseBlock, build, ffn_parameters, gate_statistics  # noqa: E402
from quillan_runtime.model import Block, Config  # noqa: E402

CFG = Config(vocab_size=11, block_size=16, n_embd=16, n_head=4, n_layer=2, n_council_experts=32)


class CouncilEquivalenceTests(unittest.TestCase):
    def setUp(self):
        torch.manual_seed(0)
        self.council = Block(CFG).eval()
        e, d = CFG.n_council_experts, CFG.n_embd
        self.dense = DenseBlock(CFG, e * 4 * d).eval()
        for name in ('attn', 'ln1', 'ln2'):
            getattr(self.dense, name).load_state_dict(getattr(self.council, name).state_dict())
        first = [ex[0] for ex in self.council.experts]
        second = [ex[2] for ex in self.council.experts]
        with torch.no_grad():
            self.dense.ffn[0].weight.copy_(torch.cat([l.weight for l in first], 0))
            self.dense.ffn[0].bias.copy_(torch.cat([l.bias for l in first], 0))
            self.second_w = torch.cat([l.weight for l in second], 1)
            self.second_b = torch.stack([l.bias for l in second])
        self.x = torch.randn(3, 16, d)
        self.mask = torch.ones(16, 16, dtype=torch.bool).triu(1)

    def test_uniform_gates_equal_dense_ffn_scaled_by_one_over_e(self):
        with torch.no_grad():
            self.council.gate.weight.zero_()
            self.council.gate.bias.zero_()
            self.dense.ffn[2].weight.copy_(self.second_w / CFG.n_council_experts)
            self.dense.ffn[2].bias.copy_(self.second_b.mean(0))
            torch.testing.assert_close(self.council(self.x, self.mask), self.dense(self.x, self.mask),
                                       rtol=1e-5, atol=1e-6)

    def test_learned_gates_scale_each_expert_slice(self):
        """General case: council = attention residual + sum_i g_i(x) * (slice_i of dense hidden) @ W2_i + g_i b2_i."""
        with torch.no_grad():
            torch.nn.init.normal_(self.council.gate.weight, std=0.5)
            h1 = self.x + self.council.attn(*(self.council.ln1(self.x),) * 3, attn_mask=self.mask,
                                            need_weights=False)[0]
            h = self.council.ln2(h1)
            g = torch.softmax(self.council.gate(h), -1)
            hidden = torch.nn.functional.gelu(self.dense.ffn[0](h))
            d4 = 4 * CFG.n_embd
            expected = h1 + sum(
                g[..., i:i + 1] * (hidden[..., i * d4:(i + 1) * d4] @ self.second_w[:, i * d4:(i + 1) * d4].T
                                   + self.second_b[i]) for i in range(CFG.n_council_experts))
            torch.testing.assert_close(self.council(self.x, self.mask), expected, rtol=1e-5, atol=1e-5)

    def test_variants_match_parameters_and_gate_stats(self):
        torch.manual_seed(1)
        council, wide, narrow = (build(v, CFG) for v in ('council', 'dense_wide', 'dense_narrow'))
        c, w = ffn_parameters(council), ffn_parameters(wide)
        d, e = CFG.n_embd, CFG.n_council_experts
        # The only extra council parameters: the gate (d*e + e) and e-1 additional output biases of size d.
        self.assertEqual(c - w, CFG.n_layer * ((d * e + e) + (e - 1) * d))
        self.assertLess(ffn_parameters(narrow) * 30, c)
        with torch.no_grad():
            for block in council.blocks:
                block.gate.weight.zero_()
                block.gate.bias.zero_()
        stats = gate_statistics(council.eval(), torch.randint(0, 11, (2, 16)))
        for s in stats:
            self.assertAlmostEqual(s['entropy'], math.log(32), places=4)
            self.assertAlmostEqual(s['max_gate'], 1 / 32, places=6)
        self.assertIsNone(gate_statistics(wide.eval(), torch.randint(0, 11, (2, 16))))


if __name__ == '__main__':
    unittest.main()
