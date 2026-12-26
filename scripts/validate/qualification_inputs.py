#!/usr/bin/env python3
"""Fingerprint the sources and runners used by release prerequisites."""

import argparse
import json
from pathlib import Path

from quiche_inputs import input_hashes, sha

ROOT = Path(__file__).resolve().parents[2]
TASKS = ("T073", "T074", "T075")


def inputs():
    paths = {
        "Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "build.rs",
        "fuzz/Cargo.toml", "fuzz/Cargo.lock", "fuzz/build.rs",
        "tools/safety/Cargo.toml", "tools/safety/Cargo.lock",
        "tools/traffic/Cargo.toml", "tools/traffic/Cargo.lock",
        "tools/interop/go.mod", "tools/interop/go.sum", "tools/build/Dockerfile",
    }
    paths.update(f"scripts/validate/{name}" for name in (
        "fuzz.sh", "safety.sh", "dependencies.sh", "dependencies.py",
        "fixtures.sh", "fixture_ports.py", "quiche_inputs.py", "quiche_tests.py",
        "qualification_inputs.py",
    ))
    for directory, pattern in (
        ("src", "*.rs"), ("tests", "*.rs"), ("tools/safety/src", "*.rs"),
        ("tools/traffic/src", "*.rs"), ("tools/interop", "*.go"),
        ("fuzz/src", "*.rs"), ("fuzz/support", "*.rs"), ("fuzz/fuzz_targets", "*.rs"),
        ("fuzz/seeds", "*"),
    ):
        paths.update(path.relative_to(ROOT).as_posix()
                     for path in (ROOT / directory).rglob(pattern) if path.is_file())
    return {**{name: sha(ROOT / name) for name in sorted(paths)}, **input_hashes()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--finish", choices=("T073", "T074"),
                        help="Record a successful shell runner after checking its inputs")
    parser.add_argument("--before", type=Path, help="Input snapshot from before the run")
    args = parser.parse_args()
    if bool(args.finish) != bool(args.before):
        parser.error("--finish and --before must be used together")
    current = inputs()
    if args.finish:
        if json.loads(args.before.read_text()) != current:
            parser.exit(1, "qualification inputs changed during the run\n")
        current = dict(task=args.finish, status="passed", production_inputs=current)
    print(json.dumps(current, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
