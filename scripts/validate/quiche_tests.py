#!/usr/bin/env python3
"""Test the resolved registry package using its published lockfile."""
import argparse
from pathlib import Path
import shutil
import subprocess

from quiche_inputs import ROOT, input_hashes, resolve


def prepare(output):
    _, files, root = resolve()
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    for path in files.values():
        if path.is_relative_to(root):
            destination = output / path.relative_to(root)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
    return output / "Cargo.toml"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--prepare-only", action="store_true")
    a = p.parse_args()
    before = input_hashes()
    manifest = prepare(a.output.resolve())
    if a.prepare_only:
        print(manifest)
        return 0
    code = subprocess.run(["cargo", "test", "--locked", "--manifest-path", str(manifest),
        "--target-dir", str(ROOT / "target/quiche-tests"), "--lib"], cwd=ROOT).returncode
    if input_hashes() != before:
        raise RuntimeError("quiche inputs changed during tests")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
