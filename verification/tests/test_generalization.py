from copy import deepcopy
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from studio.lifecycle import TERMINAL
from studio.runner import StepRunner
from studio.wire import Problem, ROOT, digest
from verification.tests.test_domain import sample

PACKAGE = ROOT / "examples" / "generalized"


def load(kind, part="step"):
    return json.loads((PACKAGE / f"{kind}.{part}.json").read_text())


class Generalization(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.r = StepRunner(self.tmp.name, implementation_manifest=PACKAGE / "registry.json")
        self.addCleanup(self.r.close)

    def run_definition(self, definition, fixture):
        ref = self.r.registry.publish(definition)
        key = self.r.start(ref, fixture)
        with self.r.store.changed:
            self.assertTrue(
                self.r.store.changed.wait_for(lambda: self.r.store.load(key)["status"] in TERMINAL, 8)
            )
            return self.r.store.load(key)

    def test_M5_fake_agent_uses_declared_binding_paths(self):
        d = sample("agent")
        d["bindings"]["outputs"]["specification"]["path"] = "outputs/nested/custom.md"
        d["bindings"]["outputs"]["metadata"]["path"] = "outputs/structural/notes.json"
        step = self.run_definition(d, sample("agent", "fixture"))
        result = step["terminal"]
        self.assertEqual(result["result"], "GENERATED", result["error"])
        ref = result["outputs"]["specification"]
        self.assertEqual(ref["filename"], "custom.md")
        self.assertEqual(digest(self.r.artifacts.read(ref)), ref["checksum"])

    def test_M5_new_script_uses_input_file_and_variant_contract(self):
        d = load("inventory")
        f = load("inventory", "fixture")
        d["bindings"]["inputs"]["observed"]["path"] = "inputs/location/data.json"
        d["bindings"]["outputs"]["discrepancies"]["path"] = "outputs/local-delta.csv"
        result = self.run_definition(d, f)["terminal"]
        self.assertEqual(result["result"], "VARIANCE", result["error"])
        self.assertEqual(result["outputs"]["delta"], -3)
        ref = result["outputs"]["discrepancies"]
        self.assertEqual((ref["filename"], ref["media_type"]), ("local-delta.csv", "text/csv"))
        self.assertEqual(self.r.artifacts.read(ref), b"sku,expected,observed,delta\nLINK-20,9,6,-3\n")
        f["parameters"]["expected"] = 6
        result = self.run_definition(d, f)["terminal"]
        self.assertEqual((result["result"], result["outputs"]), ("BALANCED", {"delta": 0}))

    def test_M5_new_agent_uses_structured_response_text_reference_and_variants(self):
        d = load("transit")
        f = load("transit", "fixture")
        result = self.run_definition(d, f)["terminal"]
        self.assertEqual(result["result"], "DIVERT", result["error"])
        values = result["outputs"]
        self.assertEqual(values["route_details"], {"alternative_required": True})
        self.assertEqual(
            values["bulletin"],
            {
                "kind": "reference",
                "semantic_type": "ServiceBulletin@1",
                "locator": "line-2/238",
                "revision": "r3",
            },
        )
        self.assertIn(b"Central", self.r.artifacts.read(values["notice"]))
        self.assertEqual(result["evidence"][0]["source"], "adapter-observed")
        self.assertNotIn("prompt_preview", result["evidence"][0])
        f["inputs"]["lift_available"] = True
        result = self.run_definition(d, f)["terminal"]
        self.assertEqual(
            (result["result"], result["outputs"]),
            ("AVAILABLE", {"route_details": {"alternative_required": False}}),
        )

    def test_M5_registration_is_outside_public_definition_and_pins_source(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("registry.json", "reconcile.py", "route_notice.py"):
                shutil.copyfile(PACKAGE / name, root / name)
            d = load("inventory")
            f = load("inventory", "fixture")
            state = root / "state"
            with self.assertRaisesRegex(Problem, "not registered"):
                self.r.registry.validate(
                    {**d, "implementation": {"type": "script", "script_ref": "inventory.unregistered"}}
                )
            with self.assertRaises(Problem):
                self.r.registry.validate(
                    {
                        **d,
                        "implementation": {
                            "type": "script",
                            "script_ref": "inventory.reconcile",
                            "command": "python",
                        },
                    }
                )
            with self.assertRaisesRegex(Problem, "not registered"):
                self.r.registry.validate(
                    {**d, "implementation": {"type": "script", "script_ref": "transit.route-notice"}}
                )
            with self.assertRaisesRegex(Problem, "duplicate response field"):
                a = load("transit")
                a["bindings"]["outputs"]["route_details"]["field"] = "notice"
                self.r.registry.validate(a)

            def open_runtime():
                return StepRunner(state, implementation_manifest=root / "registry.json", automatic=False)

            r = open_runtime()
            try:
                ref = r.registry.publish(d)
                key = r.start(ref, f)
                pinned = r.store.load(key)["manifest"]["adapter_digest"]
                (root / "reconcile.py").write_text("# changed entry\n")
                self.assertEqual(r.implementations.select(d["implementation"]).digest, pinned)
            finally:
                r.close()
            r = open_runtime()
            try:
                r.drive(key)
                self.assertEqual(r.store.load(key)["terminal"]["error"]["code"], "IMPLEMENTATION_CHANGED")
            finally:
                r.close()
            (root / "registry.json").write_text(
                '{"unsafe.entry":{"kind":"script","entry":"../reconcile.py"}}'
            )
            with self.assertRaisesRegex(Problem, "inside the package"):
                open_runtime()

    def test_M5_registered_output_must_satisfy_contract(self):
        d = deepcopy(load("inventory"))
        d["contract"]["outputs"]["delta"]["schema"]["minimum"] = 0
        result = self.run_definition(d, load("inventory", "fixture"))["terminal"]
        self.assertEqual(
            (result["status"], result["outputs"], result["error"]["path"]), ("FAILED", {}, "outputs.delta")
        )
        self.assertEqual(self.r.store.db.execute("SELECT count(*) FROM blobs").fetchone()[0], 0)
