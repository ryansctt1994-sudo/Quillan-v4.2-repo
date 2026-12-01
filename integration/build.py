"""Version-pinned integration build entry point; no model or daemon autostart."""
import argparse
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = {
    "native": "components/quillan.cpp",
    "kernels": "components/muse-kernels",
    "mcp": "components/mcp-devkit",
    "validation": "components/validation-kit",
}


def run(*args, cwd=None, capture=False):
    return subprocess.run(args, cwd=cwd or ROOT, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def verify(name):
    rel = COMPONENTS[name]
    row = run("git", "ls-tree", "HEAD", "--", rel, capture=True).strip()
    meta, _, path = row.partition("\t")
    fields = meta.split()
    if len(fields) != 3 or fields[:2] != ["160000", "commit"] or path != rel:
        raise RuntimeError(f"Missing committed gitlink: {rel}")
    checkout = ROOT / rel
    if not checkout.is_dir() or not (checkout / ".git").exists():
        raise RuntimeError(f"Initialize {rel} first (build.py init)")
    actual = run("git", "rev-parse", "HEAD", cwd=checkout, capture=True).strip()
    if actual != fields[2]:
        raise RuntimeError(f"{rel}: expected {fields[2]}, got {actual}")
    if run("git", "status", "--porcelain", cwd=checkout, capture=True).strip():
        raise RuntimeError(f"{rel}: working tree is not clean")
    print(f"{name}: {actual}", flush=True)
    return checkout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init", "status", "native", "dashboard"))
    args = parser.parse_args()
    if args.command == "init":
        run("git", "submodule", "update", "--init", "--", *COMPONENTS.values())
    if args.command in ("init", "status"):
        for name in COMPONENTS:
            verify(name)
    elif args.command == "native":
        src = verify("native")
        if platform.machine().lower() not in ("x86_64", "amd64"):
            raise RuntimeError("Current native build requires x86-64 with AVX2/FMA")
        print("Requires AVX2/FMA-capable hardware; Debug preserves test assertions.", flush=True)
        out = ROOT / ".build" / "native"
        run("cmake", "-S", str(src), "-B", str(out), "-DCMAKE_BUILD_TYPE=Debug")
        run("cmake", "--build", str(out), "--config", "Debug")
        run("ctest", "--test-dir", str(out), "-C", "Debug", "--output-on-failure")
    else:
        src = verify("validation")
        npm = shutil.which("npm")
        if not npm:
            raise RuntimeError("Install Node.js and npm first")
        run(npm, "ci", cwd=src)
        run(npm, "run", "lint", cwd=src)
        run(npm, "run", "build", cwd=src)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Build blocked: {exc}", file=sys.stderr)
        sys.exit(1)
