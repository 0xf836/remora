#!/usr/bin/env python3
"""Bind quiche evidence to the registry package used by Cargo."""
import hashlib
import json
from pathlib import Path
import subprocess
import tomllib

ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / "dependencies/quiche.json"
LOCKS = ("Cargo.lock", "tools/traffic/Cargo.lock", "fuzz/Cargo.lock")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select_package(graph, policy):
    packages = [p for p in graph if p["name"] == "quiche"]
    if len(packages) != 1 or any(
        packages[0].get(key) != policy[key] for key in ("source", "version")
    ):
        raise ValueError("quiche is not resolved to the pinned registry package")
    return packages[0]


def verify_tree(root, expected):
    if not {"Cargo.toml", "Cargo.lock", "src/lib.rs"} <= expected.keys():
        raise ValueError("incomplete quiche source policy")
    files = {}
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError(f"unexpected quiche symlink: {relative}")
        if path.is_file() and relative != ".cargo-ok":
            files[relative] = path
    if files.keys() != expected.keys():
        raise ValueError("quiche input file set changed")
    for name, path in files.items():
        if sha(path) != expected[name]:
            raise ValueError(f"quiche source changed: {name}")
    return {"registry:quiche/" + name: path for name, path in files.items()}


def resolve():
    policy = json.loads(POLICY.read_text())
    for name in LOCKS:
        lock = tomllib.loads((ROOT / name).read_text())
        if select_package(lock["package"], policy).get("checksum") != policy["checksum"]:
            raise ValueError(f"quiche checksum mismatch: {name}")
    try:
        metadata = json.loads(subprocess.check_output(
            ["cargo", "metadata", "--locked", "--offline", "--all-features", "--format-version=1"],
            cwd=ROOT, text=True,
        ))
    except subprocess.CalledProcessError as error:
        raise ValueError("cannot resolve quiche offline; run cargo fetch --locked first") from error
    package = select_package(metadata["packages"], policy)
    root = Path(package["manifest_path"]).parent
    files = verify_tree(root, policy["files_sha256"])
    files["dependencies/quiche.json"] = POLICY
    return policy, files, root


def input_hashes():
    return {name: sha(path) for name, path in resolve()[1].items()}


def verify():
    policy, _, _ = resolve()
    return provenance(policy)


def provenance(policy):
    return {key: policy[key] for key in ("version", "source", "checksum", "upstream")}


if __name__ == "__main__":
    policy, files, _ = resolve()
    print(json.dumps({"status": "passed", **provenance(policy),
                      "inputs_sha256": {name: sha(path) for name, path in files.items()}}))
