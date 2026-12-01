import argparse
import json
import tempfile
from pathlib import Path
import torch
from . import Config, QuillanGPT, CharacterTokenizer, save_checkpoint, load_checkpoint


def main():
    parser = argparse.ArgumentParser(description='Quillan v4.2 CPU reference (local only)')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('smoke')
    generate = sub.add_parser('generate')
    generate.add_argument('--checkpoint', required=True)
    generate.add_argument('--prompt', required=True)
    generate.add_argument('--max-new-tokens', type=int, default=16)
    args = parser.parse_args()
    torch.set_num_threads(1)
    if args.command == 'smoke':
        torch.manual_seed(42)
        tok = CharacterTokenizer(list(' abcdefghijklmnopqrstuvwxyz!'))
        model = QuillanGPT(Config(len(tok.characters), 16, 16, 4, 2)).eval()
        ids = torch.tensor([tok.encode('hello')])
        with torch.inference_mode(), tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'synthetic.pt'
            save_checkpoint(path, model, tok, artifact_kind='synthetic')
            loaded, restored, kind = load_checkpoint(path, allow_synthetic=True)
            before, after = model(ids), loaded(ids)
            if not torch.equal(before, after) or not torch.isfinite(after).all() or restored.decode(ids[0].tolist()) != 'hello':
                raise RuntimeError('Reference smoke failed')
            generated = loaded.generate(ids, 3)
            print(json.dumps({'artifact_kind': kind, 'parameters': sum(p.numel() for p in model.parameters()), 'logits_shape': list(after.shape), 'generated_shape': list(generated.shape), 'checkpoint_exact': True, 'tokenizer_roundtrip': True}))
    else:
        model, tok, kind = load_checkpoint(args.checkpoint)
        ids = torch.tensor([tok.encode(args.prompt)], dtype=torch.long)
        generated = model.generate(ids, args.max_new_tokens)
        print(tok.decode(generated[0].tolist()))


if __name__ == '__main__':
    main()
