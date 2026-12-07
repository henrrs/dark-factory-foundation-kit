"""Step Package integrity and safe local import tests."""

import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

from factory.cli import main
from factory.packages import MANIFEST, import_package, read_package
from studio.wire import Problem, ROOT
from studio.runner import StepRunner


M7 = ROOT / "examples" / "m7"


class Packages(unittest.TestCase):
    def test_M8_sdk_build_exports_and_imports_identical_verified_package(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            built_dir = root / "built"
            with contextlib.redirect_stdout(io.StringIO()):
                main(["step", "build", str(M7 / "minimal.py"), "--output", str(built_dir)])
            manifest, files = read_package(built_dir)
            self.assertEqual(manifest["identity"]["component_ref"]["id"], "text.normalize")
            self.assertEqual(manifest["identity"]["implementation_ref"]["kind"], "script")
            self.assertIn("author-source.py", files)
            self.assertIn("implementation.py", files)
            self.assertIn("registry.json", files)
            self.assertEqual(
                manifest["identity"]["definition_digest"],
                manifest["identity"]["component_ref"]["digest"],
            )

            archive = root / "normalize.dfstep"
            with contextlib.redirect_stdout(io.StringIO()):
                main(["step", "export", str(M7 / "minimal.py"), "--output", str(archive)])
            imported = root / "imported"
            with contextlib.redirect_stdout(io.StringIO()) as output:
                main(["step", "import", str(archive), "--output", str(imported)])
            imported_info = json.loads(output.getvalue())
            self.assertTrue(imported_info["imported"])
            self.assertFalse(imported_info["trusted"])

            imported_manifest, imported_files = read_package(imported)
            self.assertEqual(imported_manifest["package_digest"], manifest["package_digest"])
            self.assertEqual(imported_files, files)
            self.assertEqual(import_package(archive, imported), imported)

            operator_registry = root / "operator" / "implementations.json"
            state = root / "state"
            published = io.StringIO()
            with contextlib.redirect_stdout(published):
                main([
                    "step", "publish-package", str(imported),
                    "--registry", str(operator_registry), "--data", str(state),
                ])
            self.assertTrue(json.loads(published.getvalue())["published"])
            runner = StepRunner(state, implementation_manifest=operator_registry)
            try:
                ref = manifest["identity"]["component_ref"]
                key = runner.start(ref, json.loads((M7 / "minimal.fixture.json").read_text()))
                with runner.store.changed:
                    self.assertTrue(runner.store.changed.wait_for(lambda: runner.store.load(key)["terminal"] is not None, 5))
                self.assertEqual(runner.store.load(key)["terminal"]["outputs"], {"result": "dark factory"})
            finally:
                runner.close()

    def test_M8_package_import_rejects_tampering_and_traversal(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "normalize.dfstep"
            with contextlib.redirect_stdout(io.StringIO()):
                main(["step", "export", str(M7 / "minimal.py"), "--output", str(archive)])

            with zipfile.ZipFile(archive) as original:
                entries = {info.filename: original.read(info.filename) for info in original.infolist()}
            entries["author-source.py"] += b"\n# changed after publication\n"
            tampered = root / "tampered.dfstep"
            with zipfile.ZipFile(tampered, "w") as changed:
                for name, data in entries.items():
                    changed.writestr(name, data)
            with self.assertRaisesRegex(Problem, "digest mismatch"):
                read_package(tampered)

            traversal = root / "traversal.dfstep"
            with zipfile.ZipFile(traversal, "w") as unsafe:
                unsafe.writestr("../outside.py", b"raise RuntimeError('must not run')")
            with self.assertRaisesRegex(Problem, "unsafe package path"):
                read_package(traversal)

    def test_M8_package_import_refuses_different_content_at_existing_destination(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            first = root / "first.dfstep"
            second = root / "second.dfstep"
            with contextlib.redirect_stdout(io.StringIO()):
                main(["step", "export", str(M7 / "minimal.py"), "--output", str(first)])
                main(["step", "export", str(ROOT / "examples" / "m7" / "artifact.py"), "--output", str(second)])
            destination = root / "imported"
            import_package(first, destination)
            with self.assertRaisesRegex(Problem, "different package"):
                import_package(second, destination)


if __name__ == "__main__":
    unittest.main()
