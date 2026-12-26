from contextlib import redirect_stdout
import importlib.util
import io
import json
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/validate"))
spec = importlib.util.spec_from_file_location("deps_validation", ROOT / "scripts/validate/dependencies.py")
deps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deps)
class AdvisoryGate(unittest.TestCase):
    def stream(self, packages):
        advisory = dict(id="GO-test", affected=[dict(package=dict(name="module"), ecosystem_specific=dict(imports=[dict(path=p) for p in packages]))])
        return json.dumps(dict(osv=advisory))+"\n"+json.dumps(dict(finding=dict(osv="GO-test")))
    def test_absent_package_explicitly_non_applicable(self):
        rows = deps.go_applicability(self.stream(["http2"]), {"http3", "http2/hpack"})
        self.assertEqual(rows[0]["disposition"], "not-imported")
    def test_present_package_and_missing_metadata_require_review(self):
        for packages in [["http3"], []]:
            rows = deps.go_applicability(self.stream(packages), {"http3"})
            self.assertEqual(rows[0]["disposition"], "review-required")
    def test_incomplete_or_malformed_report_cannot_pass(self):
        for stream in ['{', json.dumps(dict(finding=dict(osv="missing")))]:
            with self.assertRaises(ValueError): deps.go_applicability(stream, set())

    def test_summary_serializes_published_quiche_lock_audit(self):
        source = {"Cargo.lock": "digest"}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "audit"
            lock_digest = deps.hashlib.sha256(b"published lock").hexdigest()

            def prepare(path):
                path.mkdir()
                (path / "Cargo.lock").write_text("published lock")
                return path / "Cargo.toml"

            def run(command, *, stdout, **kwargs):
                if command[0] == "rustc":
                    stdout.write("rustc 1.99.0 (test)\n")
                return subprocess.CompletedProcess(command, 0)

            with (
                patch.object(sys, "argv", ["dependencies.py", "--output", str(output)]),
                patch.object(deps, "verify", return_value={}),
                patch.object(deps, "input_hashes", return_value={"registry:quiche/Cargo.lock": lock_digest}),
                patch.object(deps, "inputs", return_value=source),
                patch.object(deps, "prepare", side_effect=prepare),
                patch.object(deps.subprocess, "run", side_effect=run),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(deps.main(), 0)
            report = json.loads((output / "summary.json").read_text())
            command = next(row["command"] for row in report["checks"]
                           if row["name"] == "quiche-tests-audit")
            self.assertEqual(command[command.index("--file") + 1],
                             str(output / "quiche-source/Cargo.lock"))
            self.assertEqual(report["task"], "T075")
            self.assertEqual(report["status"], "passed")
            self.assertEqual(report["production_inputs"], source)

if __name__ == "__main__": unittest.main()
