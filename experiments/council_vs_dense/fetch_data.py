"""Download Tiny Shakespeare (public domain) at a pinned revision and verify its SHA-256."""
import hashlib
import urllib.request
from pathlib import Path

URL = ('https://huggingface.co/datasets/Trelis/tiny-shakespeare/resolve/'
       '2225a5674b252d623cfb151ef099d179629c2f49/input.txt')
SHA256 = '86c4e6aa9db7c042ec79f339dcb96d42b0075e16b8fc2e86bf0ca57e2dc565ed'
DEST = Path(__file__).resolve().parent / 'data' / 'input.txt'


def main():
    if not (DEST.exists() and hashlib.sha256(DEST.read_bytes()).hexdigest() == SHA256):
        DEST.parent.mkdir(exist_ok=True)
        with urllib.request.urlopen(URL, timeout=120) as r:
            raw = r.read(2_000_000)
        if hashlib.sha256(raw).hexdigest() != SHA256:
            raise SystemExit('downloaded file does not match the pinned SHA-256')
        DEST.write_bytes(raw)
    print(f'{DEST} sha256={SHA256}')


if __name__ == '__main__':
    main()
