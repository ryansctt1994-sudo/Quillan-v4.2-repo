import tempfile
import unittest
from pathlib import Path
import torch
from quillan_runtime import Config, QuillanGPT, CharacterTokenizer, save_checkpoint, load_checkpoint


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        torch.set_num_threads(1)
        torch.manual_seed(42)
        self.tok = CharacterTokenizer(list(' abé!'))
        self.model = QuillanGPT(Config(5, 8, 8, 2, 2)).eval()
        self.ids = torch.tensor([[1, 2, 3]])

    def test_forward_causal_and_deterministic(self):
        with torch.inference_mode():
            logits = self.model(self.ids)
            changed = self.model(torch.tensor([[1, 2, 4]]))
            self.assertEqual(tuple(logits.shape), (1, 3, 5))
            self.assertTrue(torch.isfinite(logits).all())
            torch.testing.assert_close(logits, self.model(self.ids), rtol=0, atol=0)
            torch.testing.assert_close(logits[:, :2], changed[:, :2], rtol=0, atol=0)
        self.assertEqual(len(self.model.blocks[0].experts), 32)

    def test_tokenizer(self):
        self.assertEqual(self.tok.decode(self.tok.encode('abé!')), 'abé!')
        with self.assertRaises(ValueError): self.tok.encode('x')
        with self.assertRaises(ValueError): self.tok.decode([-1])
        with self.assertRaises(ValueError): CharacterTokenizer(['a', 'a'])

    def test_generation_bounds(self):
        result = self.model.generate(self.ids, 3)
        self.assertEqual(tuple(result.shape), (1, 6))
        self.assertTrue(torch.equal(result[:, :3], self.ids))
        with self.assertRaises(ValueError): self.model.generate(self.ids, 6)
        with self.assertRaises(ValueError): self.model(torch.tensor([[5]]))
        with self.assertRaises(ValueError): Config(5, 8, 7, 2, 2)

    def test_checkpoint_roundtrip_and_rejections(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'model.pt'
            with self.assertRaises(FileNotFoundError): load_checkpoint(path)
            save_checkpoint(path, self.model, self.tok, artifact_kind='synthetic')
            with self.assertRaises(ValueError): load_checkpoint(path)
            model, tok, kind = load_checkpoint(path, allow_synthetic=True)
            self.assertEqual(kind, 'synthetic')
            self.assertEqual(tok.characters, self.tok.characters)
            torch.testing.assert_close(model(self.ids), self.model(self.ids), rtol=0, atol=0)
            payload = torch.load(path, weights_only=True)
            payload['state_dict']['head.bias'][0] = float('nan')
            torch.save(payload, path)
            with self.assertRaisesRegex(ValueError, 'Invalid tensor'): load_checkpoint(path, allow_synthetic=True)
            payload['state_dict'].pop('head.bias')
            torch.save(payload, path)
            with self.assertRaisesRegex(ValueError, 'keys mismatch'): load_checkpoint(path, allow_synthetic=True)
            torch.save({'model_state_dict': {}}, path)
            with self.assertRaisesRegex(ValueError, 'Unsupported checkpoint'): load_checkpoint(path)


if __name__ == '__main__':
    unittest.main()
