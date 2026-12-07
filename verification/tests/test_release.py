from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from studio.domain import definition
from studio.lifecycle import TERMINAL
from studio.runner import StepRunner
from studio.telemetry import AttemptTelemetry
from studio.telemetry_client import Telemetry
from studio.wire import Problem
from verification.tests.test_domain import sample


REGISTERED_SCRIPT = """
import json
import os
from pathlib import Path
import sys
import time
from telemetry_client import Telemetry

context = json.load(sys.stdin)
telemetry = Telemetry(context)
Path("program.pid").write_text(str(os.getpid()))
telemetry.log("Sampling complete")
telemetry.progress(1)
telemetry.progress(1)
telemetry._emit(kind="progress", marker=900, execution_id="incorrect")
telemetry.metric("samples", 7)
telemetry.metric("unregistered_metric", 10)
telemetry.log("password=fixture-value")
if context["request"]["inputs"]["coverage"] == 87:
    while not Path("release").is_file():
        time.sleep(0.02)
else:
    while True:
        for n in range(128):
            telemetry.log("Sampling complete")
        time.sleep(0.01)
json.dump({"result":"COMPLETED","outputs":{"test_report":{"passed":True,"coverage":87}}},sys.stdout)
"""


class Release(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def package(self, source):
        path = self.root / "entry.py"
        path.write_text(source)
        manifest = self.root / "registry.json"
        manifest.write_text(
            json.dumps(
                {
                    "checks.statistics": {
                        "kind": "script",
                        "entry": path.name,
                        "logs": ["Sampling complete"],
                        "metrics": ["samples"],
                    }
                }
            )
        )
        return manifest, path

    def runner(self, **kwargs):
        return StepRunner(self.root / "state", **kwargs)

    def wait(self, runner, key, condition):
        with runner.store.changed:
            self.assertTrue(
                runner.store.changed.wait_for(lambda: condition(runner.store.load(key)), 20),
                runner.store.load(key),
            )

    def test_M6_same_component_ref_cannot_execute_replaced_program(self):
        before = 'print(\'{"result":"COMPLETED","outputs":{"test_report":{"passed":true,"coverage":42}}}\')'
        manifest, program = self.package(before)
        d = sample("script")
        d["implementation"]["script_ref"] = "checks.statistics"
        f = sample("script", "fixture")
        r = self.runner(implementation_manifest=manifest)
        try:
            ref = r.registry.publish(d)
            self.assertEqual(r.registry.publish(d), ref)
            pin = r.registry.publication(ref)[1]
            key = r.start(ref, f)
            self.wait(r, key, lambda run: run["status"] in TERMINAL)
            self.assertEqual(r.store.load(key)["terminal"]["outputs"]["test_report"]["coverage"], 42)
        finally:
            r.close()
        program.write_text(before.replace("42", "99"))
        r = self.runner(implementation_manifest=manifest)
        try:
            self.assertEqual(r.registry.publication(ref), (d, pin))
            with self.assertRaisesRegex(Problem, "Publish a new version"):
                r.registry.publish(d)
            rejected = r.store.load(r.start(ref, f))
            self.assertEqual(
                (rejected["terminal"]["error"]["code"], rejected["attempts"]), ("IMPLEMENTATION_CHANGED", [])
            )
            self.assertEqual(rejected["manifest"]["implementation_ref"], pin)
            d["version"] = "2.0.0"
            new_ref = r.registry.publish(d)
            key = r.start(new_ref, f)
            self.wait(r, key, lambda run: run["status"] in TERMINAL)
            result = r.store.load(key)
            self.assertNotEqual(result["manifest"]["implementation_ref"], pin)
            self.assertEqual(result["terminal"]["outputs"]["test_report"]["coverage"], 99)
        finally:
            r.close()

    def test_M6_legacy_publication_stays_readable_and_unpinned(self):
        storage = self.root / "state"
        storage.mkdir()
        d = sample("script")
        old = definition(d)
        with closing(sqlite3.connect(storage / "studio.sqlite3")) as db, db:
            db.execute(
                "CREATE TABLE definitions(id TEXT, version TEXT, digest TEXT, document BLOB, PRIMARY KEY(id,version))"
            )
            db.execute(
                "INSERT INTO definitions VALUES(?,?,?,?)",
                (old.ref["id"], old.ref["version"], old.ref["digest"], old.document),
            )
        r = self.runner(automatic=False)
        try:
            self.assertEqual(r.registry.publication(old.ref), (d, None))
            with self.assertRaises(Problem):
                r.registry.publish(d)
            end = r.store.load(r.start(old.ref, sample("script", "fixture")))
            self.assertEqual(
                (end["terminal"]["error"]["code"], end["attempts"]), ("IMPLEMENTATION_UNPINNED", [])
            )
            self.assertEqual(r.registry.catalog()[0]["implementation_ref"], None)
        finally:
            r.close()

    def test_M6_gate_requires_producer_for_common_and_branch_outputs(self):
        d = sample("gate")
        del d["bindings"]["outputs"]["decision"]
        r = self.runner(automatic=False)
        try:
            for required in (True, False):
                d["contract"]["outputs"]["decision"]["required"] = required
                with (
                    self.subTest(required=required),
                    self.assertRaisesRegex(Problem, "bindings.outputs.decision"),
                ):
                    r.registry.publish(d)
            self.assertEqual(r.registry.catalog(), [])
            d["bindings"]["outputs"]["decision"] = {
                "source": "expression",
                "expression": 'rule ? "APPROVED" : "REJECTED"',
            }
            # An exact same-name passthrough still works without an explicit binding.
            del d["bindings"]["outputs"]["coverage"]
            r.registry.validate(d)
            d["contract"]["outputs"]["coverage"]["schema"] = {"type": "string"}
            with self.assertRaisesRegex(Problem, "disjoint JSON types"):
                r.registry.validate(d)
        finally:
            r.close()

    def test_M6_live_program_logs_progress_and_metrics_precede_terminal(self):
        manifest, _ = self.package(REGISTERED_SCRIPT)
        r = self.runner(implementation_manifest=manifest)
        try:
            d = sample("script")
            d["implementation"]["script_ref"] = "checks.statistics"
            key = r.start(r.registry.publish(d), sample("script", "fixture"))

            def observed(run):
                names = {e["event_type"] for _, e in r.store.stream(key)}
                return run["status"] == "RUNNING" and {"ProgramLog", "Progress", "ProgramMetric"} <= names

            self.wait(r, key, observed)
            before = r.store.load(key)
            self.assertIsNone(before["terminal"])
            self.assertEqual(before["attempts"][0]["progress"], 1)
            (r.work / (key + "-1") / "release").touch()
            self.wait(r, key, lambda run: run["status"] in TERMINAL)
            self.assertEqual(r.store.load(key)["status"], "SUCCEEDED")
            r.telemetry.queue.join()
            events = [e for _, e in r.store.stream(key)]

            def select(name):
                return [e for e in events if e["event_type"] == name]

            for name, channel, data in [
                ("ProgramLog", "log", {"level": "info", "message": "Sampling complete"}),
                ("ProgramMetric", "metric", {"name": "samples", "value": 7}),
                ("Progress", "control", {"marker": 1}),
            ]:
                (event,) = select(name)
                self.assertEqual(
                    (event["channel"], event["lease_generation"], event["data"]), (channel, 1, data)
                )
                self.assertLess(event["sequence"], select("ResultCommitted")[0]["sequence"])
            self.assertGreaterEqual(r.telemetry.dropped, 4)
            self.assertNotIn("fixture-value", json.dumps(events))
        finally:
            r.close()

    def test_M6_telemetry_backpressure_uses_nonblocking_sends(self):
        channel = AttemptTelemetry(lambda _: True, lambda: None)
        # Leave the receiver undrained and force the kernel to reject sends.
        client = Telemetry({"telemetry": {"fd": channel.sender.fileno()}})
        try:
            self.assertTrue(client.log("Sampling complete"))
            self.assertIn(False, [client.log("Sampling complete") for _ in range(1024)])
            self.assertFalse(client.log("x" * 4096))
        finally:
            client.socket.close()
            channel.close()

    def test_M6_log_flood_cannot_extend_deadline_or_block_forced_stop(self):
        manifest, _ = self.package(REGISTERED_SCRIPT)
        now = [100]
        r = self.runner(implementation_manifest=manifest, clock=lambda: now[0])
        try:
            d = sample("script")
            d["implementation"]["script_ref"] = "checks.statistics"
            d["policy"].update(
                heartbeat_interval_s=1,
                heartbeat_timeout_s=10,
                attempt_timeout_s=12,
                execution_timeout_s=60,
                graceful_timeout_s=0,
                max_attempts=1,
            )
            f = sample("script", "fixture")
            f["inputs"]["coverage"] = 80
            key = r.start(r.registry.publish(d), f)
            self.wait(r, key, lambda run: bool(run["attempts"] and run["attempts"][0]["progress"]))
            pid = int((r.work / (key + "-1") / "program.pid").read_text())
            with r.store.changed:
                now[0] = 112
                r.store.changed.notify_all()
            self.wait(
                r, key, lambda run: run["status"] in TERMINAL and run["attempts"][0]["cleanup"] == "released"
            )
            end = r.store.load(key)
            self.assertEqual(end["terminal"]["error"]["code"], "ATTEMPT_TIMEOUT")
            self.assertEqual(end["terminal"]["outputs"], {})
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)
        finally:
            r.close()
