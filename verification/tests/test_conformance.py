"""Compare durable runtime traces with an independent reference transition relation."""

from io import BytesIO
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from studio.lifecycle import TRANSITIONS
from studio.runner import StepRunner
from studio.strategies import completed
from verification.explore import Marking, successors
from verification.tests.test_domain import sample


def follow(labels):
    marking = Marking()
    history = [marking.state]
    for label in labels:
        (marking,) = [target for name, target in successors(marking) if name == label]
        if marking.state != history[-1]:
            history.append(marking.state)
    return history


class Conformance(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 0
        self.r = StepRunner(tmp.name, clock=lambda: self.now, automatic=False)
        self.addCleanup(self.r.close)
        self.good = completed("REJECTED", {"coverage": 65, "decision": "REJECTED"}, [])

    def start(self, kind="gate", **policy):
        d = sample(kind)
        d["policy"].update(
            heartbeat_interval_s=1,
            heartbeat_timeout_s=2,
            attempt_timeout_s=4,
            execution_timeout_s=8,
            max_attempts=2,
            backoff_s=1,
            **policy,
        )
        return self.r.start(self.r.registry.publish(d), sample(kind, "fixture"))

    def compare(self, key, labels):
        history = []
        for _, e in self.r.store.stream(key):
            if e["channel"] == "control" and (not history or e["status"] != history[-1]):
                history.append(e["status"])
        self.assertEqual(history, follow(labels))

    def test_M5_abstract_edges_match_allowed_lifecycle_edges(self):
        todo = [Marking()]
        seen = set(todo)
        edges = set()
        while todo:
            marking = todo.pop()
            for _, target in successors(marking):
                if target.state != marking.state:
                    edges.add((marking.state, target.state))
                if target not in seen:
                    seen.add(target)
                    todo.append(target)
        self.assertEqual(edges, {(old, new) for old, allowed in TRANSITIONS.items() for new in allowed})

    def test_M5_retry_is_blocked_on_cleanup_and_stale_receipt_has_no_authority(self):
        key = self.start()
        self.r.drive(key)
        # Simulate only the watchdog transport here. Physical group cleanup is covered by A13.
        self.r.processes[key + "-1"] = SimpleNamespace(stdin=BytesIO())
        self.now = 2
        self.r.drive(key)
        self.now = 3
        self.r.drive(key)
        self.assertEqual(self.r.store.load(key)["status"], "RETRY_WAIT")
        del self.r.processes[key + "-1"]
        self.r._cleaned(key, 1, "released", {})
        self.r.drive(key)
        self.assertFalse(self.r.propose(key, 1, self.good))
        self.r.processes[key + "-2"] = SimpleNamespace(stdin=BytesIO())
        self.r.cancel(key)
        self.r._cleaned(key, 1, "released", {})
        self.assertEqual(self.r.store.load(key)["status"], "CANCELLING")
        del self.r.processes[key + "-2"]
        self.r._cleaned(key, 2, "released", {})
        self.compare(
            key,
            [
                "admit computation",
                "authorize",
                "time advances",
                "time advances",
                "expiry",
                "time advances",
                "cleanup confirmed",
                "backoff elapsed",
                "authorize",
                "stale message rejected",
                "cancel/revoke",
                "cleanup confirmed",
            ],
        )

    def test_M5_human_early_signal_resume_and_terminal_absorption(self):
        key = self.start("human")
        signal = {
            "protocol_version": "1.0",
            "execution_id": key,
            "subscription_id": key + ".review",
            "signal_id": "early",
            "result": "REJECTED",
            "fields": {"feedback": "revise"},
        }
        self.assertTrue(self.r.signal(signal, self.r.actor))
        self.r.drive(key)
        self.assertTrue(self.r.propose(key, 1, {"kind": "Waiting", "subscription_id": key + ".review"}))
        self.r.drive(key)
        self.assertTrue(
            self.r.propose(
                key,
                2,
                completed(
                    "REJECTED",
                    {"feedback": "revise"},
                    [{"type": "human_response", "signal_id": "early", "actor": self.r.actor}],
                ),
            )
        )
        self.r.cancel(key)
        self.assertTrue(self.r.signal(signal, self.r.actor))
        self.assertEqual(self.r.store.load(key)["retries"], 0)
        self.compare(
            key,
            [
                "admit human",
                "matching signal arrives",
                "authorize",
                "durable suspend",
                "consume signal",
                "authorize",
                "valid proposal",
                "commit",
                "duplicate/late delivery",
            ],
        )

    def test_M5_invalid_proposal_never_publishes(self):
        key = self.start()
        self.r.drive(key)
        self.assertFalse(self.r.propose(key, 1, completed("REJECTED", {}, [])))
        self.assertEqual(self.r.store.load(key)["terminal"]["outputs"], {})
        self.compare(key, ["admit computation", "authorize", "invalid proposal", "reject contract"])

    def test_M5_expiry_at_finalization_fences_commit(self):
        key = self.start()
        self.r.drive(key)

        def advance(point, _):
            if point == "publishing":
                self.now = 2

        self.r.fault_hook = advance
        self.assertFalse(self.r.propose(key, 1, self.good))
        self.assertEqual(self.r.store.load(key)["status"], "RETRY_WAIT")
        self.assertFalse(any(e["event_type"] == "ResultCommitted" for _, e in self.r.store.stream(key)))
        self.compare(
            key,
            ["admit computation", "authorize", "valid proposal", "time advances", "time advances", "expiry"],
        )
