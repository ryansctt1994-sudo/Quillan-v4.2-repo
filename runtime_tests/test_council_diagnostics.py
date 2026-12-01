import unittest

import torch

from experiments.council_vs_dense.diagnostics import collect, summarize
from experiments.council_vs_dense.models import build
from quillan_runtime.model import Config


class CouncilDiagnosticsTests(unittest.TestCase):
    def test_uniform_and_concentrated_gates(self):
        outputs = [torch.tensor([1., 0.]), torch.tensor([0., 1.])]
        uniform = summarize(torch.tensor([[.5, .5]]), outputs)
        focused = summarize(torch.tensor([[1., 0.]]), outputs)
        self.assertAlmostEqual(uniform['mean_token_effective_experts'], 2.)
        self.assertAlmostEqual(focused['mean_token_effective_experts'], 1.)
        self.assertAlmostEqual(uniform['mean_pairwise_output_cosine'], 0.)
        self.assertEqual(focused['mean_gate_usage'], [1., 0.])

    def test_balanced_usage_can_hide_local_collapse(self):
        result = summarize(torch.eye(2), [torch.ones(2), torch.ones(2)])
        self.assertAlmostEqual(result['effective_experts_global'], 2.)
        self.assertAlmostEqual(result['mean_token_effective_experts'], 1.)
        self.assertAlmostEqual(result['mean_absolute_output_cosine'], 1.)

    def test_zero_expert_not_counted_as_diversity(self):
        result = summarize(torch.tensor([[.5, .5]]), [torch.zeros(2), torch.ones(2)])
        self.assertEqual(result['zero_output_experts'], 1)
        self.assertEqual(result['valid_output_pairs'], 0)
        self.assertIsNone(result['mean_pairwise_output_cosine'])

    def test_invalid_gate_or_output(self):
        for gates, outputs in [(torch.tensor([[.1, .1]]), [torch.ones(2)] * 2),
                               (torch.tensor([[.5, .5]]), [torch.tensor([float('nan')]), torch.ones(1)])]:
            with self.assertRaises(ValueError):
                summarize(gates, outputs)

    def test_observer_does_not_change_forward_or_mode(self):
        cfg = Config(vocab_size=8, block_size=4, n_embd=8, n_head=2, n_layer=2,
                     n_council_experts=3, dropout=0.)
        model = build('council', cfg).train()
        ids = torch.tensor([[0, 1, 2, 3]])
        before = model(ids).detach()
        stats = collect(model, ids)
        self.assertTrue(model.training)
        self.assertTrue(torch.equal(before, model(ids).detach()))
        self.assertEqual(len(stats), 2)
        self.assertEqual(stats[0]['valid_output_pairs'], 3)
        self.assertIsNone(collect(build('dense_wide', cfg), ids))


if __name__ == '__main__':
    unittest.main()
