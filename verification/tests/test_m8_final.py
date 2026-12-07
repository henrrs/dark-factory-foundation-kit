"""Final M8 regressions for operator approvals and sealed packages."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory import authoring
from factory.cli import main
from studio.runner import StepRunner
from studio.wire import Problem, digest


SOURCE = '''from factory import step

@step(id="test.authoring", version="1.0.0", source_root=".")
def multiply(value: int) -> int:
    from helpers import factor
    return value * factor
'''


class Authoring(unittest.TestCase):
    def test_approval_pins_source_and_exact_package_across_restart(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            first = authoring.stage(root, {
                "entry": "step.py", "base": None,
                "edits": {"step.py": SOURCE, "helpers.py": "factor = 2\n", "README.md": "first\n"},
            })
            original = authoring.approve(root, first["snapshot"])
            self.assertEqual(authoring.approve(root, first["snapshot"]), original)
            revised = authoring.stage(root, {
                "entry": "step.py", "base": original["archive"], "edits": {"helpers.py": "factor = 3\n"},
            })
            self.assertNotEqual(first["snapshot"], revised["snapshot"])
            self.assertIsNone(authoring.approved(root, revised["snapshot"], required=False))
            updated = authoring.approve(root, revised["snapshot"])
            self.assertNotEqual(original["definition"]["implementation"], updated["definition"]["implementation"])
            for info, expected in [(original, 10), (updated, 15)]:
                archive = authoring.get(root, "packages", info["archive"])
                self.assertEqual(digest(archive), info["archive"])
                _, files = authoring.inspect_archive(archive)
                recovered, entry = authoring.authoring_files(files)
                self.assertEqual(entry, "step.py")
                self.assertEqual(recovered["README.md"], b"first\n")
                self.assertEqual(recovered["step.py"], SOURCE.encode())
                runner = StepRunner(root / str(expected), implementations=StepRunnerImplementations(root))
                try:
                    ref = runner.registry.publish(info["definition"], package={
                        "package_digest": info["package_digest"], "bytes": archive,
                    })
                    key = runner.start(ref, {"inputs": {"value": 5}, "parameters": {}})
                    with runner.store.changed:
                        self.assertTrue(runner.store.changed.wait_for(
                            lambda: runner.store.load(key)["status"] in {"SUCCEEDED", "FAILED"}, 20))
                    result = runner.store.load(key)
                    self.assertEqual(result["terminal"]["outputs"], {"result": expected})
                    self.assertEqual(result["manifest"]["package_digest"], info["package_digest"])
                finally:
                    runner.close()

            runner = StepRunner(root / "15", implementations=StepRunnerImplementations(root))
            try:
                original_archive = authoring.get(root, "packages", original["archive"])
                with self.assertRaises(Problem) as error:
                    runner.registry.publish(original["definition"], package={
                        "package_digest": original["package_digest"], "bytes": original_archive,
                    })
                self.assertEqual(error.exception.code, "CONFLICT")
                ref = runner.registry.catalog()[0]["ref"]
                self.assertEqual(runner.registry.package(ref)[1], authoring.get(root, "packages", updated["archive"]))
            finally:
                runner.close()

    def test_static_stage_has_no_import_authority(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / "executed"
            source = f"from pathlib import Path\nPath({str(marker)!r}).touch()\n" + SOURCE
            staged = authoring.stage(root, {"entry": "step.py", "base": None, "edits": {"step.py": source}})
            self.assertFalse(marker.exists())
            self.assertIsNone(authoring.approved(root, staged["snapshot"], required=False))
            with self.assertRaises(Problem):
                authoring.stage(root, {"entry": "step.py", "base": None,
                                       "edits": {"step.py": source, "../outside.py": ""}})

    def test_sdk_package_import_preserves_archive_and_authoring_layout(self):
        from studio.wire import ROOT
        with TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "transform.dfstep"
            with redirect_stdout(StringIO()):
                main(["step", "export", str(ROOT / "examples/reference_steps/transform_csv/src/step.py"),
                      "--output", str(archive)])
            content = archive.read_bytes()
            imported = authoring.import_archive(root, content)
            self.assertIsNone(authoring.approved(root, imported["archive"], required=False))
            self.assertEqual(authoring.get(root, "packages", imported["archive"]), content)
            self.assertEqual(imported["entry"], "src/step.py")
            self.assertIn("src/transformations/normalizer.py", imported["authoring_files"])
            self.assertIn("tests/test_transform.py", imported["authoring_files"])
            self.assertIn("dependency.lock", imported["authoring_files"])
            self.assertEqual(imported["dependencies"], ["attrs==26.1.0"])


def StepRunnerImplementations(root):
    from studio.implementations import Implementations
    return Implementations(operator_manifest=authoring.authoring_root(root) / "implementations.json")
