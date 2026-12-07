import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest

from studio.artifacts import local_file
from studio.lifecycle import TERMINAL
from studio.runner import StepRunner
from studio.strategies import completed, prompt_for
from studio.wire import ROOT, Problem, digest
from verification.tests.test_domain import sample


class Lab(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = StepRunner(self.tmp.name)

    def tearDown(self):
        self.r.close()
        self.tmp.cleanup()

    def run_step(self, kind, scenario="normal", update=None, fixture=None, wait=TERMINAL):
        d = sample(kind)
        if update:
            update(d)
        key = self.r.start(self.r.registry.publish(d), fixture or sample(kind, "fixture"), scenario)
        return self.wait(key, wait)

    def wait(self, key, states, timeout=8):
        with self.r.store.changed:
            self.assertTrue(
                self.r.store.changed.wait_for(lambda: self.r.store.load(key)["status"] in states, timeout),
                self.r.store.load(key),
            )
            return self.r.store.load(key)

    def test_A04_script_exit_and_capture(self):
        ok = self.run_step("script")["terminal"]
        self.assertEqual(ok["outputs"]["test_report"], {"passed": True, "coverage": 87})
        self.assertEqual(
            ok["evidence"][0],
            {
                "type": "script",
                "exit_code": 0,
                "stdout": "Report written",
                "stderr": "Trusted fixture completed",
            },
        )
        bad = self.run_step("script", "script_error")["terminal"]
        self.assertEqual(bad["error"]["code"], "PROCESS_EXIT")

        def command(d):
            d["implementation"]["script_ref"] = "unregistered"

        with self.assertRaises(Problem):
            self.run_step("script", update=command)

    def test_A05_A06_artifact_evidence_materialization_integrity(self):
        r = self.run_step("agent")
        self.assertEqual(r["terminal"]["result"], "GENERATED")
        ev = r["terminal"]["evidence"][0]
        self.assertEqual(ev["adapter"], "lab.fake-agent")
        self.assertEqual(ev["source"], "adapter-observed")
        self.assertNotIn("prompt_preview", ev)
        ref = r["terminal"]["outputs"]["specification"]
        data = self.r.artifacts.read(ref)
        self.assertEqual(ref["checksum"], digest(data))
        d = json.loads((ROOT / "examples/materialize/inspect.step.json").read_text())
        published = self.r.registry.publish(d)
        f = {"inputs": {"specification": ref}, "parameters": {}}
        result = self.wait(self.r.start(published, f), TERMINAL)["terminal"]
        self.assertEqual(
            result["outputs"]["inspection"],
            {"size_bytes": len(data), "headings": ["Overview", "Requirements", "Acceptance Criteria"]},
        )
        with self.r.store.transaction() as db:
            db.execute("UPDATE blobs SET bytes=? WHERE id=?", (b"modified", ref["artifact_id"]))
        broken = self.wait(self.r.start(published, f), TERMINAL)
        self.assertEqual(broken["attempts"], [])
        self.assertEqual(broken["terminal"]["error"]["path"], "artifact.checksum")
        for fault in ("missing_output",):
            self.assertEqual(self.run_step("agent", fault)["terminal"]["outputs"], {})

        def headings(d):
            d["version"] = "1.0.1"
            d["contract"]["outputs"]["specification"]["constraints"]["required_sections"].append("Security")

        self.assertEqual(
            self.run_step("agent", update=headings)["terminal"]["error"]["path"], "artifact.required_sections"
        )

    def test_A07_durable_human_role_and_duplicates(self):
        r = self.run_step("human", wait={"WAITING"})
        self.assertFalse(self.r.processes)
        self.assertEqual(r["attempts"][0]["cleanup"], "released")
        self.r.close()
        self.r = StepRunner(self.tmp.name)
        msg = dict(
            protocol_version="1.0",
            execution_id=r["id"],
            subscription_id=r["subscription"],
            signal_id="review-1",
            result="REJECTED",
            fields={"feedback": "revise"},
        )
        with self.assertRaises(Problem):
            self.r.signal(msg, "someone-else")
        with self.assertRaises(Problem):
            self.r.signal({**msg, "fields": {"feedback": 2}}, "repository-owner")
        self.assertTrue(self.r.signal(msg, "repository-owner"))
        end = self.wait(r["id"], TERMINAL)
        self.assertEqual(
            (end["status"], end["terminal"]["result"], len(end["attempts"]), end["retries"]),
            ("SUCCEEDED", "REJECTED", 2, 0),
        )
        self.assertTrue(self.r.signal(msg, "repository-owner"))
        self.assertFalse(self.r.signal({**msg, "signal_id": "late"}, "repository-owner"))

    def test_A08_threshold_and_bad_inputs(self):
        f = sample("gate", "fixture")
        for cov, expected in ((79, "REJECTED"), (80, "APPROVED")):
            f["inputs"]["coverage"] = cov
            r = self.run_step("gate", fixture=f)
            self.assertEqual((r["status"], r["terminal"]["result"]), ("SUCCEEDED", expected))
        f["inputs"]["coverage"] = "80"
        self.assertEqual(self.run_step("gate", fixture=f)["status"], "FAILED")

        def invalid_rule(d):
            d["version"] = "1.0.1"
            d["implementation"]["rule"] = "inputs.coverage"

        self.assertEqual(
            self.run_step("gate", update=invalid_rule)["terminal"]["error"]["path"], "implementation.rule"
        )

    def test_A09_missing_output_postcondition(self):
        self.assertEqual(self.run_step("script", "missing_output")["status"], "FAILED")

        def post(d):
            d["version"] = "1.0.1"
            d["contract"]["results"]["COMPLETED"]["postconditions"] = ["outputs.test_report.coverage > 90"]

        end = self.run_step("script", update=post)["terminal"]
        self.assertEqual(
            (end["status"], end["outputs"], end["error"]["path"]), ("FAILED", {}, "postconditions")
        )

    def test_A10_retry_then_rerun_and_exhaustion(self):
        def quick(d):
            d["policy"]["backoff_s"] = 0

        r = self.run_step("script", "retry_once", quick)
        self.assertEqual((r["status"], len(r["attempts"]), r["retries"]), ("SUCCEEDED", 2, 1))
        self.assertNotEqual(self.run_step("script", update=quick)["id"], r["id"])

        def once(d):
            d["policy"]["max_attempts"] = 1
            d["version"] = "1.0.1"

        self.assertEqual(self.run_step("script", "retry_once", once)["status"], "FAILED")

    def test_A11_real_renewals_without_progress(self):
        def policy(d):
            d["policy"].update(
                heartbeat_interval_s=1,
                heartbeat_timeout_s=2,
                progress_timeout_s=3,
                attempt_timeout_s=6,
                execution_timeout_s=10,
                graceful_timeout_s=0,
                max_attempts=1,
            )

        r = self.run_step("script", "no_progress", policy)
        self.assertEqual(r["terminal"]["error"]["code"], "PROGRESS_TIMEOUT")
        beats = [e for _, e in self.r.store.stream(r["id"]) if e["event_type"] == "Heartbeat"]
        self.assertGreaterEqual(len(beats), 2)
        self.assertGreater(beats[-1]["data"]["lease"], beats[0]["data"]["lease"])

    def test_A05_sections_inside_code_are_not_markdown_headings(self):
        from studio.artifacts import inspect_bytes

        p = sample("agent")["contract"]["outputs"]["specification"]
        with self.assertRaisesRegex(Problem, "artifact.required_sections"):
            inspect_bytes(b"## Overview\n~~~md\n## Requirements\n## Acceptance Criteria\n~~~\n", p)

    def test_A13_independent_watchdog_and_descendants(self):
        def short(d):
            d["policy"].update(
                heartbeat_interval_s=1,
                heartbeat_timeout_s=2,
                attempt_timeout_s=4,
                execution_timeout_s=8,
                max_attempts=1,
                graceful_timeout_s=0,
            )

        r = self.run_step("script", "heartbeat_loss", short, wait={"RUNNING"})
        path = self.r.work / (r["id"] + "-1") / "fault-pids.json"
        limit = time.monotonic() + 2
        while not path.is_file() and time.monotonic() < limit:
            time.sleep(0.01)
        pids = json.loads(path.read_bytes())
        end = self.wait(r["id"], TERMINAL)
        self.assertEqual(end["terminal"]["error"]["code"], "LEASE_EXPIRED")
        with self.r.store.changed:
            self.assertTrue(self.r.store.changed.wait_for(lambda: not self.r.workers, 3))
        for pid in pids:
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)
        self.assertEqual(self.r.store.load(r["id"])["attempts"][0]["cleanup"], "released")
        self.assertEqual(self.run_step("script", update=short)["status"], "SUCCEEDED")

    def test_A15_telemetry_loss_and_durable_cursor(self):
        self.r.telemetry.sink = lambda msg: (_ for _ in ()).throw(OSError())
        r = self.run_step("gate")
        self.r.telemetry.queue.join()
        self.assertGreater(self.r.telemetry.dropped, 0)
        events = self.r.store.stream(r["id"])
        self.assertEqual([e["event_type"] for _, e in events].count("ResultCommitted"), 1)
        self.assertEqual(self.r.store.stream(r["id"], events[-2][0]), events[-1:])
        self.assertEqual(r["status"], "SUCCEEDED")

    def test_A16_unknown_effect_reconciliation(self):
        r = self.run_step("script", "unknown_effect", lambda d: d["policy"].update(backoff_s=0))
        self.assertEqual((r["status"], r["retries"]), ("SUCCEEDED", 1))
        self.assertEqual(self.r.store.db.execute("SELECT count(*) FROM receipts").fetchone()[0], 1)
        self.assertIn("EffectReconciled", [e["event_type"] for _, e in self.r.store.stream(r["id"])])

    def test_A17_paths_symbols_and_sensitive_inputs(self):
        work = Path(self.tmp.name) / "test"
        work.mkdir()
        (work / "outputs").symlink_to(self.tmp.name)
        for p in ("outputs/a", "outputs/../a", "/absolute", "inputs/file"):
            with self.assertRaises(Problem):
                local_file(work, p, "outputs")
        f = sample("agent", "fixture")
        f["inputs"]["work_item"]["title"] = "password=fixture-only"
        with self.assertRaises(Problem):
            self.run_step("agent", fixture=f)
        self.assertEqual(self.r.store.db.execute("SELECT count(*) FROM runs").fetchone()[0], 0)

    def test_A18_manifest(self):
        r = self.run_step("agent")
        m = r["manifest"]
        self.assertEqual(m["inputs"], sample("agent", "fixture")["inputs"])
        self.assertEqual(m["definition_ref"], r["instance"]["definition_ref"])
        self.assertEqual(m["prompt_digest"], digest(prompt_for(sample("agent")).encode()))
        self.assertNotIn("prompt_preview", r["terminal"]["evidence"][0])
        self.assertEqual(m["implementation_digest"], m["implementation_ref"]["digest"])
        self.assertEqual(m["definition_digest"], m["definition_ref"]["digest"])
        self.assertEqual(m["identity_profile"], "step-execution:2")
        self.assertTrue(m["runtime_release_digest"].startswith("sha256:"))
        self.assertEqual(m["package_digest"], None)
        self.assertGreater(r["metrics"]["input_bytes"], 0)


class Temporal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.now = 100
        self.r = StepRunner(self.tmp.name, clock=lambda: self.now, automatic=False)
        d = sample("gate")
        d["policy"].update(
            heartbeat_interval_s=1,
            heartbeat_timeout_s=3,
            attempt_timeout_s=6,
            execution_timeout_s=12,
            backoff_s=1,
        )
        self.key = self.r.start(self.r.registry.publish(d), sample("gate", "fixture"))
        self.r.drive(self.key)
        self.good = completed("REJECTED", {"coverage": 65, "decision": "REJECTED"}, [])

    def tearDown(self):
        self.r.close()
        self.tmp.cleanup()

    def test_A11_heartbeat_order_expiry_hard_deadline(self):
        for n in range(1, 6):
            self.now += 1
            self.assertIsNotNone(self.r.heartbeat(self.key, 1, n))
            self.assertIsNone(self.r.heartbeat(self.key, 1, n))
        self.now += 1
        self.assertIsNone(self.r.heartbeat(self.key, 1, 6))
        self.assertEqual(self.r.store.load(self.key)["status"], "RETRY_WAIT")
        self.now += 1
        self.r.drive(self.key)
        self.assertIsNone(self.r.heartbeat(self.key, 1, 7))
        self.assertIsNotNone(self.r.heartbeat(self.key, 2, 1))
        self.now = 113
        self.r.drive(self.key)
        self.assertEqual(self.r.store.load(self.key)["terminal"]["error"]["code"], "EXECUTION_TIMEOUT")

    def test_A11_progress_and_wait_deadlines(self):
        d = sample("gate")
        d["version"] = "2.0.0"
        d["policy"].update(progress_timeout_s=3, max_attempts=1)
        key = self.r.start(self.r.registry.publish(d), sample("gate", "fixture"))
        self.r.drive(key)
        self.assertTrue(self.r.progress(key, 1, 1))
        for n in (1, 2):
            self.now += 1
            self.r.heartbeat(key, 1, n)
            self.assertFalse(self.r.progress(key, 1, 1))
        self.now += 1
        self.r.drive(key)
        self.assertEqual(self.r.store.load(key)["terminal"]["error"]["code"], "PROGRESS_TIMEOUT")
        h = sample("human")
        h["policy"]["wait_timeout_s"] = 2
        key = self.r.start(self.r.registry.publish(h), sample("human", "fixture"))
        self.r.drive(key)
        self.r.propose(key, 1, {"kind": "Waiting", "subscription_id": key + ".review"})
        self.now += 2
        self.r.drive(key)
        self.assertEqual(self.r.store.load(key)["terminal"]["error"]["code"], "WAIT_TIMEOUT")

    def test_A12_cancel_during_finalization(self):
        staged, release = threading.Event(), threading.Event()

        def hook(where, key):
            if where == "staged":
                staged.set()
                release.wait(3)

        self.r.fault_hook = hook
        t = threading.Thread(target=self.r.propose, args=(self.key, 1, self.good))
        t.start()
        self.assertTrue(staged.wait(2))
        self.r.cancel(self.key)
        release.set()
        t.join()
        end = self.r.store.load(self.key)
        self.assertEqual(
            (end["status"], end["terminal"]["outputs"], end["attempts"][0]["cleanup"]),
            ("CANCELLED", {}, "released"),
        )
        self.assertFalse(self.r.propose(self.key, 1, self.good))

    def test_A14_A16_duplicate_and_stale_result(self):
        self.now += 3
        self.r.drive(self.key)
        self.now += 1
        self.r.drive(self.key)
        self.assertFalse(self.r.propose(self.key, 1, self.good))
        self.assertTrue(self.r.propose(self.key, 2, self.good))
        self.r.cancel(self.key)
        self.assertFalse(self.r.propose(self.key, 2, self.good))
        events = self.r.store.stream(self.key)
        self.assertEqual([e["event_type"] for _, e in events].count("ResultCommitted"), 1)
        self.assertEqual(self.r.store.load(self.key)["status"], "SUCCEEDED")
