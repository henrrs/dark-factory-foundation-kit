"""M7 SDK acceptance and conformance through the existing StepRunner."""

from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from factory import Input, Parameter, Rule, agent, build, gate
from factory.cli import _install_registration
from factory.runtime_identity import runtime_identity
from factory.testing import run_step
from studio.domain import definition
from studio.runner import StepRunner
from studio.wire import Problem, ROOT, digest
from examples.m7.agent import release_brief
from examples.m7.artifact import render_coverage
from examples.m7.gate import quality_gate
from examples.m7.human import review_change
from examples.m7.instrumented import count_records
from examples.m7.minimal import normalize
from examples.m7.structured import summarize
from examples.m7.cancel import wait_for_cancel
from examples.m7.timeout import bounded
from examples.m7.type_inference import (
    calculate_statistics,
    custom_outcome,
    enum_literal,
    failed_postcondition,
    invalid_output,
    single_structured_output,
    shipping_cost,
    typed_dict_output,
    unsupported_set,
    unsupported_union,
)
from examples.m8_sdk_fixes import (
    binding_collision,
    binary_artifact,
    duplicate_input,
    duplicate_outputs,
    duplicate_parameters,
    invariant_positive,
    missing_result_output,
    require_positive,
)
from examples.m8_artifact_projection import publish_reports, quality_gate as m8_quality_gate
from examples.m8_multimodule.step import normalize_nested


M7 = ROOT / "examples" / "m7"


def fixture(name):
    return json.loads((M7 / f"{name}.fixture.json").read_text())


class SDKInference(unittest.TestCase):
    def test_M7_infers_inputs_optionals_and_explicit_parameters(self):
        built = build(calculate_statistics)
        contract = built.definition["contract"]
        self.assertEqual(contract["inputs"]["label"]["type"], "string@1")
        self.assertEqual(contract["inputs"]["label"]["schema"]["type"], ["string", "null"])
        self.assertTrue(contract["inputs"]["label"]["required"])
        self.assertFalse(contract["inputs"]["title"]["required"])
        self.assertEqual(contract["parameters"]["scale"], {"schema": {"type": "number"}, "required": False, "default": 1.5})
        self.assertEqual(contract["outputs"]["comment"]["schema"]["type"], ["string", "null"])
        self.assertFalse(contract["outputs"]["comment"]["required"])
        self.assertEqual(calculate_statistics([2.0, 4.0], None).average, 4.5)
        self.assertNotIn("title", contract["parameters"])

    def test_M7_structured_returns_expand_or_remain_one_port_explicitly(self):
        expanded = build(calculate_statistics).definition["contract"]["outputs"]
        self.assertEqual(set(expanded), {"average", "maximum", "comment"})
        single = build(single_structured_output).definition["contract"]["outputs"]
        self.assertEqual(set(single), {"statistics"})
        self.assertEqual(single["statistics"]["type"], "Statistics@1")
        self.assertEqual(single["statistics"]["schema"]["required"], ["average", "maximum"])
        typed = build(typed_dict_output).definition["contract"]["outputs"]
        self.assertEqual(set(typed), {"label", "score", "detail"})
        self.assertFalse(typed["detail"]["required"])

    def test_M7_enum_literal_and_unsupported_types_are_explicit(self):
        contract = build(enum_literal).definition["contract"]
        self.assertEqual(contract["inputs"]["mode"]["schema"]["enum"], ["fast", "careful"])
        self.assertEqual(contract["inputs"]["count"]["schema"]["enum"], [1, 2, 3])
        self.assertEqual(contract["outputs"]["result"]["schema"]["enum"], ["FAST", "SLOW"])
        for component, message in ((unsupported_set, "unsupported Python type set"), (unsupported_union, "only Optional\\[T\\] unions")):
            with self.subTest(component=component.__name__), self.assertRaisesRegex(Problem, message):
                build(component)

    def test_M7_json_values_are_constructed_as_enum_and_dataclass_inputs(self):
        enum_result = run_step(enum_literal, inputs={"mode": "fast", "count": 2})
        self.assertTrue(enum_result.succeeded, enum_result.error)
        self.assertEqual(enum_result.outputs["result"], "FAST")
        structured = run_step(shipping_cost, inputs={"request": {"weight": 4.0, "mode": "fast"}})
        self.assertTrue(structured.succeeded, structured.error)
        self.assertEqual(structured.outputs["result"], 6.0)

    def test_M7_definitions_and_implementation_bundles_are_deterministic(self):
        first, second = build(normalize), build(normalize)
        self.assertEqual(first.canonical, second.canonical)
        self.assertEqual(first.implementation_entry, second.implementation_entry)
        self.assertEqual(first.implementation_spec, second.implementation_spec)
        self.assertEqual(first.implementation_spec["options"]["factory_runtime"], runtime_identity())
        definition(first.definition)

    def test_M7_component_declared_business_result_is_not_a_technical_failure(self):
        result = run_step(custom_outcome, inputs={"value": -1})
        self.assertTrue(result.succeeded, result.error)
        self.assertEqual((result.result, result.outputs), ("DECLINED", {"accepted": False}))


class SDKExecution(unittest.TestCase):
    def test_M8_gate_projects_verified_json_artifacts_to_typed_inputs(self):
        producer = build(publish_reports)
        gate_draft = build(m8_quality_gate)
        with TemporaryDirectory() as temp:
            registry = Path(temp) / "implementations.json"
            _install_registration(producer, registry)
            runner = StepRunner(Path(temp) / "state", implementation_manifest=registry)
            try:
                producer_ref = runner.registry.publish(producer.definition)
                gate_ref = runner.registry.publish(gate_draft.definition)

                def execute(coverage_value, critical_issues):
                    key = runner.start(
                        producer_ref,
                        {
                            "inputs": {"coverage_value": coverage_value, "critical_issues": critical_issues},
                            "parameters": {},
                        },
                    )
                    with runner.store.changed:
                        self.assertTrue(
                            runner.store.changed.wait_for(lambda: runner.store.load(key)["terminal"], 15)
                        )
                    return runner.store.load(key)["terminal"]

                good = execute(85, 0)
                self.assertEqual(good["status"], "SUCCEEDED", good["error"])
                approved = runner.start(
                    gate_ref,
                    {"inputs": {name: good["outputs"][name] for name in ("coverage", "sonar")}, "parameters": {}},
                )
                with runner.store.changed:
                    self.assertTrue(
                        runner.store.changed.wait_for(lambda: runner.store.load(approved)["terminal"], 10)
                    )
                self.assertEqual(runner.store.load(approved)["terminal"]["result"], "APPROVED")
                self.assertEqual(
                    runner.store.load(approved)["manifest"]["artifact_inputs"]["coverage"],
                    good["outputs"]["coverage"],
                )

                boundary_reports = execute(80, 0)
                rejected = runner.start(
                    gate_ref,
                    {"inputs": {name: boundary_reports["outputs"][name] for name in ("coverage", "sonar")}, "parameters": {}},
                )
                with runner.store.changed:
                    self.assertTrue(
                        runner.store.changed.wait_for(lambda: runner.store.load(rejected)["terminal"], 10)
                    )
                self.assertEqual(runner.store.load(rejected)["terminal"]["result"], "REJECTED")

                invalid = runner.start(
                    gate_ref,
                    {
                        "inputs": {
                            "coverage": good["outputs"]["invalid_coverage"],
                            "sonar": good["outputs"]["sonar"],
                        },
                        "parameters": {},
                    },
                )
                failed = runner.store.load(invalid)
                self.assertEqual(failed["status"], "FAILED")
                self.assertEqual(failed["attempts"], [])
                self.assertEqual(failed["terminal"]["error"]["path"], "inputs.coverage.coverage", failed["terminal"]["error"])

                altered_ref = dict(good["outputs"]["coverage"])
                altered_ref["checksum"] = "sha256:" + "0" * 64
                tampered = runner.start(
                    gate_ref,
                    {"inputs": {"coverage": altered_ref, "sonar": good["outputs"]["sonar"]}, "parameters": {}},
                )
                rejected_ref = runner.store.load(tampered)
                self.assertEqual(rejected_ref["status"], "FAILED")
                self.assertEqual(rejected_ref["attempts"], [])
            finally:
                runner.close()

    def test_M7_minimal_direct_call_and_supervised_execution(self):
        self.assertEqual(normalize("  HELLO "), "hello")
        result = run_step(normalize, inputs=fixture("minimal")["inputs"])
        self.assertTrue(result.succeeded, result.error)
        self.assertEqual(result.outputs, {"result": "dark factory"})
        self.assertEqual(result.execution["attempts"][0]["generation"], 1)
        self.assertIn("implementation_ref", result.execution["manifest"])
        self.assertTrue(any(e["event_type"] == "ResultCommitted" for e in result.events))

    def test_M7_missing_is_distinct_from_null_and_runtime_checks_contract(self):
        missing = run_step(calculate_statistics, inputs={"values": [1.0, 2.0]})
        self.assertEqual(missing.status, "FAILED")
        self.assertEqual(missing.error["path"], "inputs.label")
        self.assertEqual(missing.execution["attempts"], [])
        null = run_step(calculate_statistics, inputs={"values": [1.0, 2.0], "label": None})
        self.assertTrue(null.succeeded, null.error)
        self.assertEqual(null.outputs["comment"], "untitled")

    def test_M7_multiple_inputs_parameters_and_multiple_outputs(self):
        result = run_step(summarize, inputs=fixture("structured")["inputs"], parameters={})
        self.assertTrue(result.succeeded, result.error)
        self.assertEqual(result.outputs, {"net": 150.25, "line_count": 4})

    def test_M7_object_is_single_output_when_explicitly_declared(self):
        result = run_step(single_structured_output, inputs={"values": [2.0, 4.0]})
        self.assertTrue(result.succeeded, result.error)
        self.assertEqual(result.outputs, {"statistics": {"average": 3.0, "maximum": 4.0, "comment": None}})

    def test_M7_artifact_is_materialized_validated_and_retrievable(self):
        values = fixture("artifact")["inputs"]
        result = run_step(render_coverage, inputs=values)
        self.assertTrue(result.succeeded, result.error)
        ref = result.outputs["report"]
        body = result.read_artifact(ref)
        self.assertIn(b"Coverage: 92.5%", body)
        self.assertEqual(digest(body), ref["checksum"])
        self.assertEqual(ref["media_type"], "text/markdown")

    def test_M7_agent_uses_registered_adapter_with_new_contract_and_artifact(self):
        result = run_step(release_brief, inputs=fixture("agent")["inputs"], implementation_manifest=M7 / "registry.json")
        self.assertTrue(result.succeeded, result.error)
        self.assertEqual(result.result, "REVIEW_REQUIRED")
        self.assertEqual(result.outputs["risk"], "HIGH")
        self.assertIn(b"Version: 4.2.0", result.read_artifact(result.outputs["brief"]))
        self.assertEqual(result.evidence[0]["adapter"], "m7.fake-release-agent")

    def test_M7_human_waits_durably_then_resumes_declared_action(self):
        inputs = fixture("human")["inputs"]
        waiting = run_step(review_change, inputs=inputs)
        self.assertEqual(waiting.status, "WAITING")
        self.assertIsNone(waiting.execution["terminal"])
        self.assertEqual(waiting.execution["attempts"][0]["status"], "suspended")
        self.assertEqual(waiting.execution["attempts"][0]["cleanup"], "released")
        resumed = run_step(
            review_change,
            inputs=inputs,
            human_response={"result": "REJECTED", "fields": {"comment": "Risk exceeds policy.", "risk": "HIGH"}},
        )
        self.assertTrue(resumed.succeeded, resumed.error)
        self.assertEqual(resumed.result, "REJECTED")
        self.assertEqual(resumed.outputs, {"comment": "Risk exceeds policy.", "risk": "HIGH"})

    def test_M7_gate_unique_default_and_business_rejection(self):
        review = run_step(quality_gate, inputs={"quality": {"coverage": 75.0}, "critical_findings": 0})
        self.assertTrue(review.succeeded, review.error)
        self.assertEqual(review.result, "REVIEW_REQUIRED")
        rejected = run_step(quality_gate, inputs={"quality": {"coverage": 99.0}, "critical_findings": 2})
        self.assertTrue(rejected.succeeded, rejected.error)
        self.assertEqual(rejected.result, "REJECTED")
        approved = run_step(quality_gate, inputs=fixture("gate")["inputs"])
        self.assertTrue(approved.succeeded, approved.error)
        self.assertEqual(approved.result, "APPROVED")

    def test_M7_gate_overlap_and_evaluation_error_are_technical_failures(self):
        overlapping = gate(
            id="test.overlap-gate",
            version="1.0.0",
            inputs=[Input("value", type=int)],
            rules=[Rule("inputs.value >= 0", "YES"), Rule("inputs.value == 1", "YES")],
            default="NO",
        )
        ambiguous = run_step(overlapping, inputs={"value": 1})
        self.assertEqual(ambiguous.status, "FAILED")
        self.assertEqual(ambiguous.error["code"], "GATE_AMBIGUOUS")

        broken = gate(
            id="test.bad-evaluation",
            version="1.0.0",
            inputs=[Input("value", type=int)],
            rules=[Rule('inputs.value == "high"', "YES")],
            default="NO",
        )
        failed = run_step(broken, inputs={"value": 1})
        self.assertEqual(failed.status, "FAILED")
        self.assertNotEqual(failed.result, "NO")

    def test_M7_context_emits_live_log_progress_and_metrics(self):
        direct_context = __import__("factory").StepContext.for_test()
        self.assertEqual(count_records([4, 5], direct_context), 2)
        self.assertEqual(direct_context.test_events[0]["message"], "Counting records")
        self.assertTrue(__import__("factory").StepContext.for_test(cancelled=True).cancelled())
        result = run_step(count_records, inputs=fixture("instrumented")["inputs"])
        self.assertTrue(result.succeeded, result.error)
        terminal_index = next(i for i, event in enumerate(result.events) if event["event_type"] == "ResultCommitted")
        observations = [
            (index, event)
            for index, event in enumerate(result.events)
            if event["event_type"] in ("ProgramLog", "Progress", "ProgramMetric")
        ]
        self.assertTrue(observations)
        self.assertTrue(all(event["status"] == "RUNNING" and index < terminal_index for index, event in observations))
        self.assertTrue(any(event["event_type"] == "ProgramLog" and event["channel"] == "log" for _, event in observations))
        self.assertTrue(any(event["event_type"] == "Progress" and event["channel"] == "control" for _, event in observations))
        self.assertTrue(any(event["event_type"] == "ProgramMetric" and event["channel"] == "metric" for _, event in observations))

    def test_M7_invalid_output_and_false_postcondition_do_not_commit(self):
        invalid = run_step(invalid_output)
        self.assertEqual(invalid.status, "FAILED")
        self.assertEqual(invalid.error["path"], "outputs.count")
        self.assertEqual(invalid.outputs, {})
        postcondition = run_step(failed_postcondition)
        self.assertEqual(postcondition.status, "FAILED")
        self.assertEqual(postcondition.error["path"], "postconditions")
        self.assertEqual(postcondition.outputs, {})

    def test_M7_execution_harness_exercises_retry_timeout_and_cancel(self):
        retried = run_step(normalize, inputs=fixture("minimal")["inputs"], scenario="retry_once")
        self.assertTrue(retried.succeeded, retried.error)
        self.assertEqual(len(retried.execution["attempts"]), 2)
        self.assertEqual(retried.execution["attempts"][0]["id"], retried.execution["id"] + "-1")
        self.assertEqual(retried.execution["attempts"][1]["id"], retried.execution["id"] + "-2")

        timed_out = run_step(bounded, inputs={"value": 1}, scenario="hang", timeout=10)
        self.assertEqual(timed_out.status, "FAILED")
        self.assertIn(timed_out.error["code"], {"ATTEMPT_TIMEOUT", "EXECUTION_TIMEOUT"})
        self.assertEqual(timed_out.execution["attempts"][0]["cleanup"], "released")

        cancelled = run_step(wait_for_cancel, cancel_after=0.5, timeout=8)
        self.assertEqual(cancelled.status, "CANCELLED")
        self.assertIsNone(cancelled.execution["terminal"]["result"])


class SDKPublication(unittest.TestCase):
    def test_M8_multimodule_sources_are_bundled_and_execute_from_the_pinned_package(self):
        built = build(normalize_nested)
        self.assertTrue(any(name.endswith("/helpers.py") for name in built.source_files))
        self.assertTrue(any(name.endswith("/step.py") for name in built.source_files))
        with TemporaryDirectory() as temp:
            root = Path(temp)
            package = built.write(root / "package")
            self.assertTrue((package / "author-source-files" / "m8_multimodule" / "helpers.py").is_file())
            registry = _install_registration(built, root / "implementations.json")
            runner = StepRunner(root / "state", implementation_manifest=registry)
            try:
                from factory.packages import read_package, write_manifest

                impl_ref = runner.implementations.reference(built.definition["implementation"])
                manifest = write_manifest(built, package, impl_ref)
                self.assertIn("support/tests/test_helpers.py", manifest["identity"]["tests"])
                self.assertIn("support/README.md", manifest["identity"]["documentation"])
                self.assertEqual(read_package(package)[0]["package_digest"], manifest["package_digest"])
                ref = runner.registry.publish(built.definition)
                key = runner.start(ref, {"inputs": {"value": "  HELLO  "}, "parameters": {}})
                with runner.store.changed:
                    self.assertTrue(
                        runner.store.changed.wait_for(lambda: runner.store.load(key)["terminal"], 15)
                    )
                terminal = runner.store.load(key)["terminal"]
                self.assertEqual(terminal["status"], "SUCCEEDED", terminal["error"])
                self.assertEqual(terminal["outputs"]["result"], "hello")
            finally:
                runner.close()

    def test_M7_operator_registration_is_atomic_idempotent_and_code_immutable(self):
        built = build(normalize)
        with TemporaryDirectory() as temp:
            registry = Path(temp) / "trusted" / "implementations.json"
            installed = _install_registration(built, registry)
            self.assertEqual(installed, registry.resolve())
            manifest = json.loads(registry.read_text())
            name = built.definition["implementation"]["script_ref"]
            source = registry.parent / manifest[name]["entry"]
            self.assertEqual(source.read_bytes(), built.implementation_entry)
            self.assertEqual(_install_registration(built, registry), registry.resolve())
            altered = replace(built, implementation_entry=built.implementation_entry + b"\n# changed\n")
            with self.assertRaisesRegex(Problem, "identity is immutable"):
                _install_registration(altered, registry)

    def test_M7_published_revision_pins_the_generated_bundle(self):
        built = build(normalize)
        with TemporaryDirectory() as temp:
            registry = _install_registration(built, Path(temp) / "implementations.json")
            runner = StepRunner(Path(temp) / "state", implementation_manifest=registry, automatic=False)
            try:
                ref = runner.registry.publish(built.definition)
                _, pin = runner.registry.publication(ref)
                current = runner.implementations.reference(built.definition["implementation"])
                self.assertEqual(pin, current)
                self.assertEqual(pin["digest"], current["digest"])
            finally:
                runner.close()

    def test_M8_binary_artifact_bytes_materialize_without_base64(self):
        result = run_step(binary_artifact)
        self.assertTrue(result.succeeded, result.error)
        reference = result.outputs["payload"]
        self.assertEqual(result.read_artifact(reference), b"abc\x00")
        self.assertEqual(digest(result.read_artifact(reference)), reference["checksum"])
        self.assertEqual(reference["media_type"], "application/octet-stream")

    def test_M8_builder_rejects_duplicate_ports_parameters_results_and_binding_paths(self):
        for component, path in (
            (duplicate_input, "contract.inputs"),
            (duplicate_outputs, "contract.outputs"),
            (duplicate_parameters, "step.parameters"),
            (missing_result_output, "contract.results.COMPLETED"),
            (binding_collision, "bindings.outputs"),
        ):
            with self.subTest(component=component.__name__), self.assertRaises(Problem) as raised:
                build(component)
            self.assertTrue(raised.exception.path.startswith(path), raised.exception.public())
        with self.assertRaisesRegex(Problem, "non-empty identifiers"):
            agent(
                id="testing.m8-invalid-port",
                version="1.0.0",
                executor="adapter.example",
                inputs=[Input("not-valid", type=str)],
                prompt="test prompt",
            )

    def test_M8_preconditions_and_input_invariants_use_core_evaluator(self):
        passing = run_step(require_positive, inputs={"value": 2})
        self.assertTrue(passing.succeeded, passing.error)
        self.assertEqual(passing.outputs["result"], 2)

        precondition = run_step(require_positive, inputs={"value": 0})
        self.assertEqual(precondition.status, "FAILED")
        self.assertEqual(precondition.execution["attempts"], [])
        self.assertEqual(precondition.error["path"], "contract.preconditions")

        invariant = run_step(invariant_positive, inputs={"value": -1})
        self.assertEqual(invariant.status, "FAILED")
        self.assertEqual(invariant.execution["attempts"], [])
        self.assertEqual(invariant.error["path"], "contract.invariants")

    def test_M8_external_agent_registration_is_consistent_across_cli_lifecycle(self):
        from factory.cli import main
        import contextlib
        import io

        with TemporaryDirectory() as temp:
            root = Path(temp)
            registry = M7 / "registry.json"
            source = M7 / "agent.py"

            missing = io.StringIO()
            with contextlib.redirect_stdout(missing), self.assertRaises(SystemExit) as raised:
                main(["step", "validate", str(source)])
            self.assertEqual(raised.exception.code, 2)
            self.assertEqual(json.loads(missing.getvalue())["error"]["code"], "IMPLEMENTATION_UNAVAILABLE")

            validated = io.StringIO()
            with contextlib.redirect_stdout(validated):
                main(["step", "validate", str(source), "--implementations", str(registry)])
            self.assertTrue(json.loads(validated.getvalue())["valid"])

            built = io.StringIO()
            with contextlib.redirect_stdout(built):
                main([
                    "step", "build", str(source), "--output", str(root / "package"),
                    "--implementations", str(registry),
                ])
            self.assertTrue(json.loads(built.getvalue())["built"])

            tested = io.StringIO()
            with contextlib.redirect_stdout(tested):
                main([
                    "step", "test", str(source), "--fixture", str(M7 / "agent.fixture.json"),
                    "--implementations", str(registry),
                ])
            self.assertEqual(json.loads(tested.getvalue())["status"], "SUCCEEDED")

            published = io.StringIO()
            with contextlib.redirect_stdout(published):
                main([
                    "step", "publish", str(source), "--implementations", str(registry),
                    "--registry", str(root / "operator-registry.json"), "--data", str(root / "state"),
                ])
            self.assertTrue(json.loads(published.getvalue())["published"])

    def test_M7_cli_build_and_publish_require_operator_registry(self):
        from factory.cli import main
        import contextlib
        import io

        with TemporaryDirectory() as temp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                main(["step", "build", str(M7 / "minimal.py"), "--output", str(Path(temp) / "build")])
            self.assertTrue((Path(temp) / "build" / "definition.json").is_file())
            registry = Path(temp) / "registry.json"
            with contextlib.redirect_stdout(io.StringIO()):
                main(["step", "publish", str(M7 / "minimal.py"), "--registry", str(registry), "--data", str(Path(temp) / "state")])
            self.assertTrue(registry.is_file())
            runner = StepRunner(Path(temp) / "state", implementation_manifest=registry, automatic=False)
            try:
                self.assertTrue(any(item["ref"]["id"] == "text.normalize" for item in runner.registry.catalog()))
            finally:
                runner.close()

    def test_M7_external_dependencies_cannot_be_left_out_of_the_pinned_package(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "untracked.py").write_text("def double(value): return value * 2\n")
            source = root / "component.py"
            source.write_text(
                "from untracked import double\n"
                "from factory import step\n"
                "@step(id='test.untracked-dependency', version='1.0.0')\n"
                "def transform(value: int) -> int:\n    return double(value)\n"
            )
            sys.path.insert(0, str(root))
            try:
                module_name = "m7_untracked_component"
                spec = importlib.util.spec_from_file_location(module_name, source)
                module = importlib.util.module_from_spec(spec)
                sys.modules[module_name] = module
                spec.loader.exec_module(module)
                with self.assertRaisesRegex(Problem, "only standard library and factory imports"):
                    build(module.transform)
            finally:
                sys.path.remove(str(root))
                sys.modules.pop("m7_untracked_component", None)


if __name__ == "__main__":
    unittest.main()
