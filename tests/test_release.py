from contextlib import redirect_stdout, redirect_stderr
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/validate"))
spec = importlib.util.spec_from_file_location("release_validation", ROOT / "scripts/validate/release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
import qualification_inputs


class ReleaseGate(unittest.TestCase):
    def test_full_plan_retains_duration_churn_and_all_external_gates(self):
        stages = {s["name"]: s["command"] for s in release.stages(Path("/tmp/run"), Path("/tmp/peer"), Path("/tmp/wg"), "full")}
        for name, value in [("generic-isolation-30min", "1800"), ("overload-10min", "600"), ("churn-1000", "1000"), ("wireguard-30min", "1800")]:
            self.assertIn(value, stages[name])
        self.assertTrue({"interop", "network", "recovery", "shutdown", "operations", "external-process"} <= stages.keys())
    def test_checks_plan_cannot_include_long_qualification(self):
        names = {s["name"] for s in release.stages(Path("/tmp/run"), Path("/tmp/peer"), None, "checks")}
        self.assertNotIn("wireguard-30min", names)
        self.assertNotIn("generic-isolation-30min", names)
    def test_gate_rejects_failed_missing_and_wrong_revision_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "evidence.json"
            source = {"src/reactor.rs": "hash", "fuzz/Cargo.lock": "old"}
            self.assertFalse(release.evidence_valid(p, source))
            artifact = Path(directory) / "passed.log"
            artifact.write_text("passed")
            reports = {}
            artifacts = {str(artifact): release.sha(artifact)}
            for task in release.TASKS:
                report = Path(directory) / f"{task}.json"
                report.write_text(json.dumps(dict(task=task, status="passed", production_inputs=source)))
                reports[task] = str(report)
                artifacts[str(report)] = release.sha(report)
            summary = dict(status="passed", production_inputs=source,
                           tasks=dict.fromkeys(release.TASKS, "passed"),
                           task_reports=reports, artifacts=artifacts)
            for invalid in (
                dict(status="failed"), dict(status="checks-passed"), dict(production_inputs={}),
                dict(task_reports={}), dict(task_reports=dict(reports, T073=reports["T074"])),
            ):
                p.write_text(json.dumps(summary | invalid))
                self.assertFalse(release.evidence_valid(p, source))
            p.write_text(json.dumps(summary))
            self.assertTrue(release.evidence_valid(p, source))

            # A matching wrapper cannot make reports from the old fuzz graph current.
            changed = source | {"fuzz/Cargo.lock": "new"}
            p.write_text(json.dumps(summary | {"production_inputs": changed}))
            self.assertFalse(release.evidence_valid(p, changed))
            p.write_text(json.dumps(summary))
            report = Path(reports["T073"])
            original = report.read_text()
            report.write_text(original + "\n")
            self.assertFalse(release.evidence_valid(p, source))
            report.write_text(original)
            artifact.write_text("changed")
            self.assertFalse(release.evidence_valid(p, source))
    def test_resume_rejects_source_binary_and_shortened_duration_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); old = root / "old"; out = root / "new"
            (old / "operations").mkdir(parents=True); (old / "interop").mkdir()
            binary = root / "binary"; binary.write_text("binary")
            peer = root / "peer"; peer.write_text("peer")
            source = {"src/reactor.rs": "hash"}
            plan = [dict(name="soak", command=["run", str(out / "soak"), "1800"]), dict(name="network", command=["net"])]
            d = dict(status="failed", scope="full", architecture=release.platform.machine(), production_inputs=source,
                checks=[dict(name="soak", command=["run", str(old / "soak"), "1800"], status="passed", exit_code=0), dict(name="network", command=["net"], status="failed", exit_code=1)])
            summary = old / "summary.json"; summary.write_text(json.dumps(d))
            (old / "soak.log").write_text("passed")
            (old / "operations/manifest.json").write_text(json.dumps(dict(binary_sha256=release.sha(binary))))
            (old / "interop/manifest.json").write_text(json.dumps(dict(remora_binary_sha256=release.sha(binary), peer_binary_sha256=release.sha(peer))))
            self.assertEqual(len(release.resume_prefix(summary, out, plan, source, binary, peer)), 1)
            for changed in [{}, {"src/reactor.rs": "changed"}]:
                with self.assertRaises(ValueError): release.resume_prefix(summary, out, plan, changed, binary, peer)
            d["checks"][0]["command"][-1] = "10"; summary.write_text(json.dumps(d))
            with self.assertRaises(ValueError): release.resume_prefix(summary, out, plan, source, binary, peer)
            d["checks"][0]["command"][-1] = "1800"; summary.write_text(json.dumps(d)); binary.write_text("changed")
            with self.assertRaises(ValueError): release.resume_prefix(summary, out, plan, source, binary, peer)

    def test_inputs_include_build_and_lock_contract(self):
        files = release.inputs()
        self.assertTrue({"Cargo.toml", "Cargo.lock", "build.rs", "rust-toolchain.toml", "src/reactor.rs", "tools/interop/go.sum", "registry:quiche/src/lib.rs", "dependencies/quiche.json", "registry:quiche/Cargo.lock"} <= files.keys())
        self.assertTrue({
            "fuzz/Cargo.lock", "fuzz/fuzz_targets/lifecycle.rs", "fuzz/seeds/lifecycle/replace",
            "scripts/validate/fuzz.sh", "scripts/validate/safety.sh", "scripts/validate/dependencies.py",
            "tools/safety/Cargo.lock", "tools/safety/src/lib.rs", "tests/lifecycle/commitment.rs",
        } <= files.keys())

    def test_shell_report_requires_unchanged_inputs(self):
        source = {"tools/safety/Cargo.lock": "digest"}
        with tempfile.TemporaryDirectory() as directory:
            snapshot = Path(directory) / "inputs.json"
            snapshot.write_text(json.dumps(source))
            args = ["qualification_inputs.py", "--finish", "T074", "--before", str(snapshot)]
            with (
                patch.object(sys, "argv", args),
                patch.object(qualification_inputs, "inputs", return_value=source),
                redirect_stdout(io.StringIO()) as stdout,
            ):
                qualification_inputs.main()
            self.assertEqual(json.loads(stdout.getvalue()),
                             dict(task="T074", status="passed", production_inputs=source))
            with (
                patch.object(sys, "argv", args),
                patch.object(qualification_inputs, "inputs",
                             return_value={"tools/safety/Cargo.lock": "changed"}),
                redirect_stdout(io.StringIO()) as stdout,
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as error,
            ):
                qualification_inputs.main()
            self.assertEqual(error.exception.code, 1)
            self.assertEqual(stdout.getvalue(), "")

if __name__ == "__main__": unittest.main()
