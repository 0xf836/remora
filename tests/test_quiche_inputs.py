from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/validate"))
import quiche_inputs
import quiche_tests


class QuicheInputs(unittest.TestCase):
    def fixture(self, root):
        (root / "src").mkdir(parents=True)
        names = ["Cargo.toml", "Cargo.lock", "src/lib.rs", "src/tests.rs"]
        for name in names:
            (root / name).write_text(name)
        (root / ".cargo-ok").touch()
        return {name: quiche_inputs.sha(root / name) for name in names}

    def test_published_sources_match_policy(self):
        self.assertEqual(quiche_inputs.verify()["version"], "0.30.2")

    def test_changed_missing_extra_and_symlink_fail(self):
        for change in ["changed", "missing", "extra", "symlink"]:
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                expected = self.fixture(root)
                quiche_inputs.verify_tree(root, expected)
                source = root / "src/lib.rs"
                if change == "changed":
                    source.write_text("changed")
                elif change == "extra":
                    (root / "src/extra.rs").write_text("extra")
                else:
                    source.unlink()
                    if change == "symlink":
                        source.symlink_to(root / "src/tests.rs")
                with self.assertRaises(ValueError):
                    quiche_inputs.verify_tree(root, expected)

    def test_only_exact_registry_version_is_accepted(self):
        policy = {"source": "registry+https://github.com/rust-lang/crates.io-index",
                  "version": "0.30.2"}
        package = {"name": "quiche", **policy}
        quiche_inputs.select_package([package], policy)
        cases = [[dict(package, source=None)], [dict(package, source="git+https://example.com")],
                 [dict(package, version="0.30.1")], [package, package]]
        for packages in cases:
            with self.subTest(packages=packages), self.assertRaises(ValueError):
                quiche_inputs.select_package(packages, policy)

    def test_test_harness_copies_published_manifest_lock_and_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "registry"
            files = quiche_inputs.verify_tree(source, self.fixture(source))
            out = root / "test-package"
            with patch.object(quiche_tests, "resolve", return_value=({}, files, source)):
                self.assertEqual(quiche_tests.prepare(out), out / "Cargo.toml")
                with self.assertRaises(FileExistsError):
                    quiche_tests.prepare(out)
            self.assertEqual((out / "Cargo.lock").read_text(), "Cargo.lock")
            (out / "src/lib.rs").write_text("modified test copy")
            self.assertEqual((source / "src/lib.rs").read_text(), "src/lib.rs")


if __name__ == "__main__":
    unittest.main()
