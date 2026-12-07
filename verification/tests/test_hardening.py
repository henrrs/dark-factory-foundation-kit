import http.server
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from studio.domain import resolve
from studio.lifecycle import TERMINAL
from studio.runner import StepRunner
from studio.server import Server
from studio.strategies import completed
from studio.wire import Problem, ROOT, canonical, parse
from verification.explore import explore
from verification.tests.test_domain import sample


class Hardening(unittest.TestCase):
    def test_A14_crashes_before_during_and_after_terminal_transaction(self):
        code = """
import os,sys,time
from studio.runner import StepRunner
from verification.tests.test_domain import sample
def hook(point,key):
    if point==sys.argv[2]: os._exit(73)
r=StepRunner(sys.argv[1],fault_hook=hook)
d=sample("agent")
d["policy"]["backoff_s"]=0
r.start(r.registry.publish(d),sample("agent","fixture"))
time.sleep(15)
"""
        for point in ("staged", "publishing", "committed"):
            with self.subTest(point=point), tempfile.TemporaryDirectory() as tmp:
                child = subprocess.run([sys.executable, "-c", code, tmp, point], cwd=ROOT, timeout=10)
                self.assertEqual(child.returncode, 73)
                r = StepRunner(tmp, automatic=False)
                try:
                    key = r.store.db.execute("SELECT id FROM runs").fetchone()[0]
                    committed = point == "committed"
                    self.assertEqual(r.store.load(key)["status"], "SUCCEEDED" if committed else "RETRY_WAIT")
                    self.assertEqual(
                        r.store.db.execute("SELECT count(*) FROM blobs").fetchone()[0], int(committed)
                    )
                    self.assertEqual(
                        r.store.db.execute("SELECT count(*) FROM descriptors").fetchone()[0], int(committed)
                    )
                    self.assertEqual(
                        [e["event_type"] for _, e in r.store.stream(key)].count("ResultCommitted"),
                        int(committed),
                    )
                    self.assertFalse(list(r.work.iterdir()))
                finally:
                    r.close()
                r = StepRunner(tmp)
                try:
                    with r.store.changed:
                        self.assertTrue(
                            r.store.changed.wait_for(lambda: r.store.load(key)["status"] == "SUCCEEDED", 5)
                        )
                    run = r.store.load(key)
                    self.assertEqual(len(run["attempts"]), 1 if committed else 2)
                    self.assertEqual(
                        [e["event_type"] for _, e in r.store.stream(key)].count("ResultCommitted"), 1
                    )
                    self.assertGreater(len(r.artifacts.read(run["terminal"]["outputs"]["specification"])), 0)
                finally:
                    r.close()

    def test_A13_watchdog_enforces_lease_without_control_plane(self):
        # Stop the entire authority process. Only the independent supervisor is scheduled.
        import os
        import signal
        import time

        code = """
import sys,time
from studio.runner import StepRunner
from verification.tests.test_domain import sample
r=StepRunner(sys.argv[1])
d=sample("script")
d["policy"].update(heartbeat_interval_s=1,heartbeat_timeout_s=2,graceful_timeout_s=0,max_attempts=1)
key=r.start(r.registry.publish(d),sample("script","fixture"),"hang")
print(key,flush=True)
time.sleep(30)
"""
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.Popen(
                [sys.executable, "-c", code, tmp], cwd=ROOT, stdout=subprocess.PIPE, text=True
            )
            try:
                key = p.stdout.readline().strip()
                work = Path(tmp) / "attempts" / (key + "-1")
                end = time.monotonic() + 3
                while not (work / "fault-pids.json").exists() and time.monotonic() < end:
                    time.sleep(0.02)
                pids = json.loads((work / "fault-pids.json").read_bytes())
                os.kill(p.pid, signal.SIGSTOP)
                end = time.monotonic() + 4
                while not (work / "cleanup.json").exists() and time.monotonic() < end:
                    time.sleep(0.02)
                self.assertEqual(json.loads((work / "cleanup.json").read_bytes())["cleanup"], "released")
                for pid in pids:
                    with self.assertRaises(ProcessLookupError):
                        os.kill(pid, 0)
            finally:
                p.kill()
                p.wait()
                p.stdout.close()
            r = StepRunner(tmp)
            try:
                self.assertEqual(r.store.load(key)["status"], "FAILED")
            finally:
                r.close()

    def test_early_signal_and_isolated_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = StepRunner(tmp, automatic=False)
            try:
                d = sample("human")
                ref = r.registry.publish(d)
                a, b = [r.start(ref, sample("human", "fixture")) for _ in range(2)]
                signal = dict(
                    protocol_version="1.0",
                    execution_id=a,
                    subscription_id=a + ".review",
                    signal_id="early",
                    result="APPROVED",
                    fields={"feedback": "go"},
                )
                self.assertTrue(r.signal(signal, r.actor))
                r.drive(a)
                r.propose(a, 1, {"kind": "Waiting", "subscription_id": a + ".review"})
                self.assertEqual(r.store.load(a)["status"], "READY")
                r.drive(a)
                self.assertEqual(r.store.load(a)["attempts"][1]["generation"], 2)
                self.assertEqual(r.store.load(b)["status"], "READY")
                self.assertIsNone(r.store.load(b)["inbox"])
                self.assertFalse(r.propose(b, 1, completed("APPROVED", {"feedback": "crossed"}, [])))
            finally:
                r.close()

    def test_port_properties_generated_with_reproducible_seed(self):
        rng = random.Random(5842)
        d = sample("script")
        for _ in range(300):
            v = rng.choice(
                [rng.randint(-300, 300), rng.random() * 200, None, False, {}, [], str(rng.randint(0, 99))]
            )
            f = {"inputs": {"coverage": v}, "parameters": {}}
            self.assertEqual(parse(canonical(f)), f)
            if type(v) in (int, float) and 0 <= v <= 100:
                self.assertEqual(resolve(d, f)["parameters"]["minimum_coverage"], 80)
            else:
                with self.assertRaises(Problem):
                    resolve(d, f)

    def test_generated_event_histories(self):
        # Explicit property oracle over observed transactions; generators deliberately include stale messages.
        rng = random.Random(20261206)
        with tempfile.TemporaryDirectory() as tmp:
            clock = [0]
            r = StepRunner(tmp, clock=lambda: clock[0], automatic=False)
            try:
                d = sample("gate")
                d["policy"].update(
                    heartbeat_interval_s=1,
                    heartbeat_timeout_s=2,
                    attempt_timeout_s=4,
                    execution_timeout_s=8,
                    backoff_s=0,
                )
                ref = r.registry.publish(d)
                for _ in range(32):
                    key = r.start(ref, sample("gate", "fixture"))
                    r.drive(key)
                    terminal = None
                    for seq in range(16):
                        before = r.store.load(key)
                        gen = len(before["attempts"])
                        current = rng.choice([0, gen, max(0, gen - 1)])
                        op = rng.choice(["advance", "advance", "beat", "commit", "bad", "cancel", "progress"])
                        if op == "advance":
                            clock[0] += rng.randint(0, 3)
                            r.drive(key)
                        elif op == "beat":
                            r.heartbeat(key, current, seq)
                        elif op == "cancel":
                            r.cancel(key)
                        elif op == "progress":
                            r.progress(key, current, seq)
                        else:
                            proposal = completed(
                                "REJECTED",
                                {"coverage": 65, "decision": "REJECTED"} if op == "commit" else {},
                                [],
                            )
                            accepted = r.propose(key, current, proposal)
                            if accepted:
                                self.assertEqual(gen, current)
                        after = r.store.load(key)
                        if terminal:
                            self.assertEqual(after["terminal"], terminal)
                        if after["status"] in TERMINAL:
                            terminal = after["terminal"]
                            self.assertFalse(any(a["status"] == "active" for a in after["attempts"]))
                            if terminal["status"] == "SUCCEEDED":
                                self.assertEqual(terminal["result"], "REJECTED")
                            else:
                                self.assertEqual(terminal["outputs"], {})
                        self.assertEqual(
                            [a["generation"] for a in after["attempts"]],
                            list(range(1, len(after["attempts"]) + 1)),
                        )
            finally:
                r.close()

    def test_injected_database_failure_rolls_back_blob_and_retries(self):
        import sqlite3

        once = []

        def fail(point, key):
            if point == "publishing" and not once:
                once.append(key)
                raise sqlite3.OperationalError("injected transient storage error")

        with tempfile.TemporaryDirectory() as tmp:
            r = StepRunner(tmp, fault_hook=fail, clock=lambda: 100, automatic=False)
            try:
                d = sample("agent")
                d["policy"].update(backoff_s=0)
                key = r.start(r.registry.publish(d), sample("agent", "fixture"))
                proposal = completed("GENERATED", {}, [])
                for generation in (1, 2):
                    r.drive(key)
                    work = r.work / f"{key}-{generation}"
                    out = work / "outputs"
                    out.mkdir(parents=True)
                    (out / "specification.md").write_text(
                        "## Overview\nDetails\n## Requirements\nRequirements\n## Acceptance Criteria\nTests\n"
                    )
                    (out / "metadata.json").write_text('{"work_item_id":5842}')
                    self.assertEqual(r.propose(key, generation, proposal, work), generation == 2)
                    if generation == 1:
                        self.assertEqual(r.store.load(key)["status"], "RETRY_WAIT")
                        self.assertEqual(r.store.db.execute("SELECT count(*) FROM blobs").fetchone()[0], 0)
                        self.assertEqual(
                            r.store.db.execute("SELECT count(*) FROM descriptors").fetchone()[0], 0
                        )
                end = r.store.load(key)
                self.assertEqual((end["status"], end["retries"]), ("SUCCEEDED", 1))
                self.assertEqual(once, [key])
                events = r.store.stream(key)
                self.assertEqual(
                    [e["data"]["code"] for _, e in events if e["event_type"] == "AttemptFailed"],
                    ["STORAGE_ERROR"],
                )
                self.assertEqual([e["event_type"] for _, e in events].count("ResultCommitted"), 1)
                self.assertEqual(r.store.db.execute("SELECT count(*) FROM blobs").fetchone()[0], 1)
            finally:
                r.close()

    def test_unconfirmed_cleanup_and_pinned_implementation(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = StepRunner(tmp, automatic=False)
            ref = r.registry.publish(sample("script"))
            key = r.start(ref, sample("script", "fixture"))
            r.drive(key)
            directory = r.work / (key + "-1")
            directory.mkdir()
            r.close()
            r = StepRunner(tmp, automatic=False)
            try:
                end = r.store.load(key)
                self.assertEqual(
                    (end["status"], end["attempts"][0]["cleanup"], end["retries"]),
                    ("FAILED", "quarantined", 0),
                )
                self.assertTrue(directory.exists())
                key = r.start(ref, sample("script", "fixture"))
                # Supervisor/release changes are audit metadata, not component identity.
                r.impl_digest = "sha256:changed-release"
                r.runtime_release_digest = "sha256:changed-release"
                r.drive(key)
                r._work(key, 1)
                self.assertEqual(r.store.load(key)["status"], "SUCCEEDED")
            finally:
                r.close()

    def test_human_requires_recorded_signal(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = StepRunner(tmp, automatic=False)
            try:
                key = r.start(r.registry.publish(sample("human")), sample("human", "fixture"))
                r.drive(key)
                self.assertFalse(
                    r.propose(key, 1, completed("APPROVED", {"feedback": "unsubstantiated"}, []))
                )
                self.assertEqual(r.store.load(key)["terminal"]["error"]["path"], "checkpoint")
            finally:
                r.close()

    def test_A20_bounded_and_mutated_models(self):
        model = explore()
        self.assertEqual(model["states"], model["can_reach_a_terminal"])
        self.assertGreater(model["states"], 100)
        self.assertIn("revoked", explore(True)["trace"][-1])

    def test_local_model_adapter_contract_with_stub_endpoint(self):
        class Stub(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.server.requests.append((self.path, req))
                answer = {
                    "markdown": "## Overview\nTest\n## Requirements\na\n## Acceptance Criteria\nb",
                    "metadata": {"work_item_id": 5842},
                }
                self.send_response(200)
                self.end_headers()
                self.wfile.write(canonical({"response": json.dumps(answer)}))

            def log_message(self, *args):
                pass

        model = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        model.requests = []
        t = threading.Thread(target=model.serve_forever)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                r = StepRunner(tmp, model_port=model.server_port)
                try:
                    d = sample("agent")
                    d["implementation"].update(agent="local.model", model="contract-stub")
                    key = r.start(r.registry.publish(d), sample("agent", "fixture"))
                    with r.store.changed:
                        self.assertTrue(
                            r.store.changed.wait_for(lambda: r.store.load(key)["status"] in TERMINAL, 4)
                        )
                    self.assertEqual(r.store.load(key)["status"], "SUCCEEDED")
                    path, req = model.requests[0]
                    self.assertEqual(path, "/api/generate")
                    self.assertIn("TechnicalSpecification@1", req["prompt"])
                    self.assertFalse(req["stream"])
                finally:
                    r.close()
        finally:
            model.shutdown()
            t.join()
            model.server_close()

    def test_http_origin_and_SSE_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = StepRunner(tmp)
            server = Server(0, r)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            base = "http://127.0.0.1:" + str(server.server_port)
            try:
                for headers in ({"Origin": "https://other.invalid"}, {"Host": "other.invalid"}):
                    with self.assertRaises(HTTPError) as exc:
                        urlopen(Request(base + "/api/catalog", headers=headers))
                    self.assertEqual(exc.exception.code, 403)
                    exc.exception.close()
                key = r.start(r.registry.publish(sample("gate")), sample("gate", "fixture"))
                with r.store.changed:
                    self.assertTrue(
                        r.store.changed.wait_for(lambda: r.store.load(key)["status"] == "SUCCEEDED", 3)
                    )
                r.telemetry.queue.join()
                events = r.store.stream(key)
                cursor = events[-2][0]
                with urlopen(
                    Request(base + "/api/runs/" + key + "/events", headers={"Last-Event-ID": str(cursor)}),
                    timeout=2,
                ) as stream:
                    self.assertEqual(stream.readline().strip().decode(), "id: " + str(events[-1][0]))
                    data = json.loads(stream.readline()[6:])
                    self.assertEqual(data["events"], [events[-1][1]])
                    self.assertEqual(data["run"]["status"], "SUCCEEDED")
            finally:
                server.shutdown()
                thread.join()
                server.server_close()
                r.close()
