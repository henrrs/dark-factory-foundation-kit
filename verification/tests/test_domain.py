import copy
import json
import tempfile
import unittest
from pathlib import Path
from studio.domain import definition, resolve, outputs
from studio.store import Store
from studio.wire import ROOT, Problem, parse, canonical


def sample(kind, what="step"):
    return json.loads((ROOT / "examples" / f"{kind}.{what}.json").read_text())


class Core(unittest.TestCase):
    def test_A01_four_templates_immutable_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp))
            try:
                for kind in ("gate", "human", "script", "agent"):
                    d = sample(kind)
                    ref = store.registry.publish(d)
                    self.assertEqual(store.registry.publish(d), ref)
                    self.assertEqual(store.registry.get(ref), d)
                    resolve(d, sample(kind, "fixture"))
                    d["metadata"]["name"] = "Revised"
                    with self.assertRaises(Problem):
                        store.registry.publish(d)
            finally:
                store.close()

    def test_A02_invalid_definitions_and_missing_parameter(self):
        d = sample("gate")
        for key, val, container in [
            ("name", "", ["metadata"]),
            ("type", "bad", ["implementation"]),
            ("format", "", ["contract", "inputs", "coverage"]),
            ("lost", {}, ["bindings", "inputs"]),
            ("rule", "inputs.missing", ["implementation"]),
            ("rule", "open('file')", ["implementation"]),
            ("network", True, ["permissions"]),
            ("schema", {"$ref": "https://invalid.invalid"}, ["contract", "inputs", "coverage"]),
        ]:
            bad = copy.deepcopy(d)
            obj = bad
            for k in container:
                obj = obj[k]
            obj[key] = val
            with self.subTest(key=key), self.assertRaises(Problem) as err:
                definition(bad)
            self.assertTrue(err.exception.path)
        param = d["contract"]["parameters"]["minimum_coverage"]
        del param["default"]
        param["required"] = True
        with self.assertRaisesRegex(Problem, "parameters.minimum_coverage"):
            resolve(d, {"inputs": sample("gate", "fixture")["inputs"], "parameters": {}})

    def test_A03_protocol_ports_and_variants(self):
        d = sample("gate")
        ref = {"kind": "reference", "semantic_type": "Commit@1", "locator": "repo", "revision": "abc"}
        for rep, typ, val in [
            ("value", "Nullable@1", None),
            ("reference", "Commit@1", ref),
            (
                "artifact",
                "Report@1",
                dict(
                    kind="artifact",
                    artifact_id="0" * 64,
                    checksum="sha256:" + "0" * 64,
                    semantic_type="Report@1",
                    media_type="text/plain",
                    filename="a.txt",
                    size_bytes=1,
                ),
            ),
        ]:
            port = {"type": typ, "representation": rep, "format": "json", "required": False, "schema": {}}
            d["contract"]["outputs"] = {"x": port}
            d["contract"]["results"] = {"YES": {"required_outputs": ["x"]}, "NO": {"required_outputs": []}}
            outputs(d, {}, "NO", {})
            outputs(d, {}, "YES", parse(canonical({"x": val})))
            port["cardinality"] = "collection"
            outputs(d, {}, "YES", {"x": [val, val]})
            for result, v in [("BAD", {}), ("YES", {}), ("YES", {"x": None}), ("NO", {"alien": None})]:
                with self.assertRaises(Problem):
                    outputs(d, {}, result, v)
        for raw in ['{"x":2,"x":3}', '{"x":1e999}', "NaN", '{"password":"test"}']:
            with self.assertRaises(Problem):
                parse(raw)
