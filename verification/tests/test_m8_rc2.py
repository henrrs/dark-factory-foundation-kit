"""RC2 identity, package persistence, source inventory, and reference Steps."""

import contextlib
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factory.builder import build
from factory.cli import _install_registration, _load, main
from factory.packages import archive_bytes, read_package, write_manifest
from studio.domain import DEFINITION
from studio.runner import StepRunner
from studio.wire import Problem, ROOT


LIBRARY = ROOT / "examples" / "reference_steps"


def source_paths():
    return [
        LIBRARY / "calculate_statistics.py",
        LIBRARY / "transform_csv" / "src" / "step.py",
        LIBRARY / "generate_report.py",
        LIBRARY / "summarize_document.py",
        LIBRARY / "classify_requirements.py",
        LIBRARY / "review_document.py",
        LIBRARY / "quality_gate.py",
        LIBRARY / "complexity_gate.py",
    ]


class FoundationRC2(unittest.TestCase):
    def wait(self, runner, key, statuses=("SUCCEEDED", "FAILED", "CANCELLED"), timeout=20):
        with runner.store.changed:
            self.assertTrue(
                runner.store.changed.wait_for(
                    lambda: runner.store.load(key)["status"] in statuses, timeout
                ),
                runner.store.load(key),
            )
        return runner.store.load(key)

    def publish(self, runner, built, package_root):
        directory = built.write(package_root)
        identity = runner.implementations.reference(built.definition["implementation"])
        manifest = write_manifest(built, directory, identity)
        _, archive = archive_bytes(directory)
        ref = runner.registry.publish(
            built.definition,
            package={"package_digest": manifest["package_digest"], "bytes": archive},
        )
        return ref, manifest, archive

    def artifact(self, runner, definition, name, content, filename):
        port = definition["contract"]["inputs"][name]
        ref = runner.artifacts.stage(content, filename, port)
        with runner.store.transaction():
            runner.artifacts.publish([(ref, content)])
        return ref

    def test_RC2_supervisor_release_change_does_not_replace_component_identity(self):
        with TemporaryDirectory() as temp:
            runner = StepRunner(temp, automatic=False)
            try:
                from verification.tests.test_domain import sample

                ref = runner.registry.publish(sample("script"))
                key = runner.start(ref, sample("script", "fixture"))
                execution = runner.store.load(key)
                execution["manifest"]["protocol_version"] = "2.0"
                runner.store.save(execution)
                runner.drive(key)
                rejected = runner.store.load(key)
                self.assertEqual(rejected["terminal"]["error"]["code"], "PROTOCOL_UNSUPPORTED")
            finally:
                runner.close()

        with TemporaryDirectory() as temp:
            runner = StepRunner(temp, automatic=False)
            try:
                from verification.tests.test_domain import sample

                ref = runner.registry.publish(sample("script"))
                key = runner.start(ref, sample("script", "fixture"))
                runner.impl_digest = "sha256:compatible-supervisor-change"
                runner.runtime_release_digest = "sha256:compatible-supervisor-change"
                runner.drive(key)
                runner._work(key, 1)
                execution = self.wait(runner, key)
                self.assertEqual(execution["terminal"]["status"], "SUCCEEDED")
                manifest = execution["manifest"]
                self.assertEqual(manifest["implementation_digest"], manifest["implementation_ref"]["digest"])
                self.assertEqual(manifest["definition_digest"], manifest["definition_ref"]["digest"])
                self.assertEqual(manifest["identity_profile"], "step-execution:2")
            finally:
                runner.close()

    def test_RC2_dependency_identity_is_exact_and_detects_environment_change(self):
        component = _load(LIBRARY / "transform_csv" / "src" / "step.py")
        built = build(component)
        runtime = built.implementation_spec["options"]["factory_runtime"]
        self.assertEqual(runtime["dependencies"], ["attrs==26.1.0"])
        self.assertEqual(runtime["environment"]["packages"]["attrs"]["version"], "26.1.0")
        with TemporaryDirectory() as temp:
            registry = Path(temp) / "operator" / "implementations.json"
            _install_registration(built, registry)
            runner = StepRunner(Path(temp) / "state", implementation_manifest=registry)
            try:
                impl = built.definition["implementation"]
                self.assertIsNotNone(runner.implementations.select(impl))
                altered = dict(runtime)
                altered["environment_digest"] = "sha256:" + "0" * 64
                with patch("factory.runtime_identity.runtime_identity", return_value=altered):
                    with self.assertRaises(Problem) as error:
                        runner.implementations.select(impl)
                self.assertEqual(error.exception.code, "IMPLEMENTATION_CHANGED")
            finally:
                runner.close()

    def test_RC2_published_package_is_immutable_recoverable_and_exportable(self):
        source = ROOT / "examples" / "m7" / "minimal.py"
        built = build(_load(source))
        with TemporaryDirectory() as temp:
            root = Path(temp)
            registry_file = root / "operator" / "implementations.json"
            _install_registration(built, registry_file)
            runner = StepRunner(root / "state", implementation_manifest=registry_file)
            try:
                first = built.write(root / "author-one")
                (first / "README.md").write_text("Original documentation\n")
                identity = runner.implementations.reference(built.definition["implementation"])
                first_manifest = write_manifest(built, first, identity)
                _, first_archive = archive_bytes(first)
                ref = runner.registry.publish(
                    built.definition,
                    package={"package_digest": first_manifest["package_digest"], "bytes": first_archive},
                )

                second = built.write(root / "author-two")
                (second / "README.md").write_text("Revised documentation\n")
                second_manifest = write_manifest(built, second, identity)
                _, second_archive = archive_bytes(second)
                self.assertNotEqual(first_manifest["package_digest"], second_manifest["package_digest"])
                with self.assertRaises(Problem) as error:
                    runner.registry.publish(
                        built.definition,
                        package={"package_digest": second_manifest["package_digest"], "bytes": second_archive},
                    )
                self.assertEqual(error.exception.code, "CONFLICT")
                run_key = runner.start(ref, {"inputs": {"text": "  A test  "}, "parameters": {}})
                self.assertEqual(self.wait(runner, run_key)["terminal"]["outputs"]["result"], "a test")
            finally:
                runner.close()

            shutil.rmtree(root / "author-one")
            shutil.rmtree(root / "author-two")
            recovered = StepRunner(root / "state", implementation_manifest=registry_file)
            try:
                info, stored = recovered.registry.package(ref)
                self.assertEqual(stored, first_archive)
                self.assertEqual(info["package_digest"], first_manifest["package_digest"])
            finally:
                recovered.close()

            exported = root / "published.dfstep"
            with contextlib.redirect_stdout(io.StringIO()):
                main([
                    "step", "export-published", "--id", ref["id"], "--version", ref["version"],
                    "--data", str(root / "state"), "--implementations", str(registry_file),
                    "--output", str(exported),
                ])
            exported_manifest, _files = read_package(exported)
            self.assertEqual(exported_manifest["package_digest"], info["package_digest"])

            clean_registry = root / "clean" / "implementations.json"
            clean_data = root / "clean-state"
            with contextlib.redirect_stdout(io.StringIO()):
                main([
                    "step", "publish-package", str(exported), "--registry", str(clean_registry),
                    "--data", str(clean_data),
                ])
            clean = StepRunner(clean_data, implementation_manifest=clean_registry)
            try:
                key = clean.start(ref, {"inputs": {"text": " Portable "}, "parameters": {}})
                result = self.wait(clean, key)
                self.assertEqual(result["terminal"]["outputs"]["result"], "portable")
                self.assertEqual(result["manifest"]["package_digest"], info["package_digest"])
            finally:
                clean.close()

    def test_RC2_reference_library_runs_eight_steps_through_one_runtime(self):
        built = [build(_load(path)) for path in source_paths()]
        with TemporaryDirectory() as temp:
            root = Path(temp)
            registry_file = root / "operator" / "implementations.json"
            for component in built:
                if component.implementation_spec:
                    _install_registration(component, registry_file)
            runner = StepRunner(root / "state", implementation_manifest=registry_file)
            try:
                refs = {}
                for component in built:
                    refs[component.definition["id"]], manifest, _archive = self.publish(
                        runner, component, root / ("pkg-" + component.definition["id"].replace(".", "-"))
                    )
                    self.assertTrue(manifest["package_digest"].startswith("sha256:"))

                stats_key = runner.start(refs["reference.calculate-statistics"],
                                         {"inputs": {"numbers": [2, 4, 8]}, "parameters": {}})
                stats = self.wait(runner, stats_key)
                self.assertEqual(stats["terminal"]["outputs"],
                                 {"minimum": 2, "maximum": 8, "average": 14 / 3, "count": 3})
                empty_stats = runner.start(refs["reference.calculate-statistics"],
                                           {"inputs": {"numbers": []}, "parameters": {}})
                self.assertEqual(runner.store.load(empty_stats)["status"], "FAILED")

                csv_bytes = b"name,city\n Ada , london \nGrace, NEW YORK\n"
                csv_ref = self.artifact(runner, built[1].definition, "source_csv", csv_bytes, "input.csv")
                csv_key = runner.start(refs["reference.transform-csv"], {
                    "inputs": {"source_csv": csv_ref}, "parameters": {"uppercase_column": "city"}
                })
                csv_result = self.wait(runner, csv_key)
                self.assertEqual(csv_result["terminal"]["outputs"]["records_processed"], 2)
                transformed_ref = csv_result["terminal"]["outputs"]["transformed_csv"]
                transformed = runner.artifacts.read(transformed_ref,
                    built[1].definition["contract"]["outputs"]["transformed_csv"])
                self.assertEqual(transformed, b"name,city\nAda,LONDON\nGrace,NEW YORK\n")
                csv_events = [event for _, event in runner.store.stream(csv_key)]
                self.assertTrue(any(event["event_type"] == "ProgramMetric" for event in csv_events))

                report_key = runner.start(refs["reference.generate-report"], {
                    "inputs": {"data": {"records": 2, "status": "ready"}}, "parameters": {}
                })
                report = self.wait(runner, report_key)
                report_ref = report["terminal"]["outputs"]["report"]
                report_bytes = runner.artifacts.read(report_ref)
                self.assertIn(b"# Data Report", report_bytes)

                summary_key = runner.start(refs["reference.summarize-document"], {
                    "inputs": {"document": report_ref}, "parameters": {}
                })
                summary = self.wait(runner, summary_key)
                self.assertEqual(summary["terminal"]["status"], "SUCCEEDED")
                self.assertIn("Data Report", runner.artifacts.read(summary["terminal"]["outputs"]["summary"]).decode())

                classified_key = runner.start(refs["reference.classify-requirements"], {
                    "inputs": {"requirements": ["security review", "reliability target"],
                               "categories": ["security", "reliability"]}, "parameters": {}
                })
                classified = self.wait(runner, classified_key)
                self.assertEqual(classified["terminal"]["result"], "CLASSIFIED")
                self.assertEqual(classified["terminal"]["outputs"]["classification"]["items"][0]["category"], "security")
                insufficient_key = runner.start(refs["reference.classify-requirements"], {
                    "inputs": {"requirements": [], "categories": []}, "parameters": {}
                })
                insufficient = self.wait(runner, insufficient_key)
                self.assertEqual(insufficient["terminal"]["result"], "INSUFFICIENT_INFORMATION")

                review_ref = self.artifact(runner, built[5].definition, "document", report_bytes, "review.md")
                review_key = runner.start(refs["reference.review-document"], {
                    "inputs": {"document": review_ref}, "parameters": {}
                })
                with runner.store.changed:
                    self.assertTrue(runner.store.changed.wait_for(
                        lambda: runner.store.load(review_key)["status"] == "WAITING", 20))
                    self.assertTrue(runner.store.changed.wait_for(lambda: not runner.workers, 10))
                subscription = runner.store.load(review_key)["subscription"]
                runner.close()
                runner = StepRunner(root / "state", implementation_manifest=registry_file)
                self.assertTrue(runner.signal({
                    "protocol_version": "1.0", "execution_id": review_key,
                    "subscription_id": subscription, "signal_id": "review-rc2-1",
                    "result": "REQUEST_CHANGES",
                    "fields": {"comment": "Clarify one point", "review_notes": ["Add an example"]},
                }, "repository-owner"))
                reviewed = self.wait(runner, review_key)
                self.assertEqual(reviewed["terminal"]["result"], "REQUEST_CHANGES")
                self.assertEqual(reviewed["terminal"]["outputs"]["review_notes"], ["Add an example"])

                coverage_ref = self.artifact(runner, built[6].definition, "coverage_report",
                                             b'{"coverage":85}', "coverage.json")
                quality_ref = self.artifact(runner, built[6].definition, "quality_report",
                                            b'{"critical_issues":0}', "quality.json")
                passed_key = runner.start(refs["reference.quality-gate"], {
                    "inputs": {"coverage_report": coverage_ref, "quality_report": quality_ref},
                    "parameters": {"minimum_coverage": 80},
                })
                self.assertEqual(self.wait(runner, passed_key)["terminal"]["result"], "PASSED")
                boundary_ref = self.artifact(runner, built[6].definition, "coverage_report",
                                             b'{"coverage":80}', "boundary.json")
                failed_key = runner.start(refs["reference.quality-gate"], {
                    "inputs": {"coverage_report": boundary_ref, "quality_report": quality_ref},
                    "parameters": {},
                })
                self.assertEqual(self.wait(runner, failed_key)["terminal"]["result"], "FAILED")
                invalid_ref = self.artifact(runner, built[6].definition, "coverage_report",
                                            b'{"coverage":"high"}', "invalid.json")
                invalid_key = runner.start(refs["reference.quality-gate"], {
                    "inputs": {"coverage_report": invalid_ref, "quality_report": quality_ref},
                    "parameters": {},
                })
                self.assertEqual(runner.store.load(invalid_key)["status"], "FAILED")

                outcomes = []
                for score in (5, 5.1, 15, 15.1):
                    key = runner.start(refs["reference.complexity-gate"], {
                        "inputs": {"complexity_score": score}, "parameters": {}
                    })
                    outcomes.append(self.wait(runner, key)["terminal"]["result"])
                self.assertEqual(outcomes, ["LOW", "MEDIUM", "MEDIUM", "HIGH"])
                conflict = runner.start(refs["reference.complexity-gate"], {
                    "inputs": {"complexity_score": 10}, "parameters": {"low_max": 15, "medium_max": 5}
                })
                self.assertEqual(self.wait(runner, conflict)["terminal"]["error"]["code"], "GATE_AMBIGUOUS")
            finally:
                runner.close()

    def test_RC2_reference_library_publishes_through_the_public_cli(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            registry_file = root / "operator" / "implementations.json"
            data = root / "state"
            for path in source_paths():
                with contextlib.redirect_stdout(io.StringIO()):
                    main([
                        "step", "publish", str(path), "--registry", str(registry_file),
                        "--data", str(data),
                    ])
            runner = StepRunner(data, implementation_manifest=registry_file)
            try:
                published = runner.registry.catalog()
                self.assertEqual(len(published), 8)
                for item in published:
                    info = runner.registry.package(item["ref"])[0]
                    self.assertTrue(info["package_digest"].startswith("sha256:"))
            finally:
                runner.close()


if __name__ == "__main__":
    unittest.main()
