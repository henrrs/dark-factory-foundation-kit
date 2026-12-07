"""Authoritative local StepRunner. Executors and watchdogs only submit observations."""

from contextlib import contextmanager
import heapq
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

from .artifacts import ArtifactStore, bytes_at
from .domain import StepExecution, envelope, resolve, outputs, valid, RESULT, DEFINITION, PROTOCOL
from .lifecycle import TERMINAL, TRANSITIONS
from .store import Store
from .implementations import Implementations
from .strategies import human, prompt_for
from .telemetry import AttemptTelemetry, TelemetryPublisher
from .wire import ROOT, Problem, need, canonical, digest, parse, check_tree


class Clock:
    def __init__(self):
        self.epoch = time.time() - time.monotonic()

    def __call__(self):
        return self.epoch + time.monotonic()


def err(code, message, category="runtime", retryable=False, path="execution"):
    return {"code": code, "message": message, "category": category, "retryable": retryable, "path": path}


def as_error(e):
    return err(e.code, e.message, "contract", path=e.path)


class StepRunner:
    def __init__(
        self,
        directory,
        *,
        clock=None,
        automatic=True,
        actor="repository-owner",
        model_port=None,
        implementation_manifest=None,
        implementations=None,
        telemetry_sink=None,
        fault_hook=None,
    ):
        self.implementations = implementations or Implementations(
            implementation_manifest, model_port=model_port,
            operator_manifest=Path(directory).resolve() / "authoring" / "implementations.json",
        )
        self.store = Store(Path(directory), self.implementations)
        self.registry = self.store.registry
        self.artifacts = ArtifactStore(self.store)
        self.clock = clock or Clock()
        self.actor = actor
        self.automatic = automatic
        self.fault_hook = fault_hook
        self.work = self.store.root / "attempts"
        self.work.mkdir(exist_ok=True, mode=0o700)
        self.scheduled = {}
        self.timers = []
        self.processes = {}
        self.workers = set()
        self.closing = False
        self.impl_digest = digest(
            b"".join(
                (ROOT / "studio" / n).read_bytes()
                for n in (
                    "worker.py",
                    "strategies.py",
                    "expressions.py",
                    "implementations.py",
                    "artifacts.py",
                    "domain.py",
                    "runner.py",
                    "supervisor.py",
                    "wire.py",
                    "store.py",
                    "lifecycle.py",
                    "telemetry.py",
                    "telemetry_client.py",
                )
            )
        )
        # Audit only: changes to scheduling, storage, and HTTP do not alter a
        # component's executable identity.  Keep the old attribute as a
        # read-only compatibility alias for existing diagnostics.
        from factory.runtime_identity import runtime_release_identity

        self.runtime_release_digest = runtime_release_identity()
        self.schemas_digest = digest(canonical([DEFINITION, RESULT, PROTOCOL]))
        self.telemetry = TelemetryPublisher(self.store, self.clock, telemetry_sink)
        self._recover()
        self.scheduler = threading.Thread(target=self._loop, daemon=True)
        if automatic:
            self.scheduler.start()

    @contextmanager
    def edit(self, key, after_commit=None):
        # Hold the authority mutex until the committed deadline is also indexed.
        with self.store.changed:
            with self.store.transaction(after_commit):
                run = self.store.load(key)
                was_terminal = run["status"] in TERMINAL
                yield run
                self.store.save(run)
                committed = not was_terminal and run["status"] in TERMINAL
                if committed and run["status"] == "SUCCEEDED":
                    attempt = run["attempts"][-1]
                    cutoff = min(run["deadline"], attempt["deadline"], attempt["lease"])
                    if run["policy"].get("progress_timeout_s"):
                        cutoff = min(cutoff, attempt["progress_at"] + run["policy"]["progress_timeout_s"])
                    need(self.clock() < cutoff, "lease", "authority expired before commit", "FENCED")
            if committed:
                self._publish_metrics(run)
            self._schedule(run)

    def _schedule(self, r):
        st = r["status"]
        due = r["deadline"]
        if st in TERMINAL:
            self.scheduled.pop(r["id"], None)
            return
        if st in ("RUNNING", "FINALIZING"):
            a = r["attempts"][-1]
            due = min(due, a["lease"], a["deadline"])
            if r["policy"].get("progress_timeout_s"):
                due = min(due, a["progress_at"] + r["policy"]["progress_timeout_s"])
        elif st == "WAITING":
            due = min(due, r["wait_deadline"])
        elif st == "RETRY_WAIT":
            if r["attempts"][-1]["cleanup"] == "released":
                due = min(due, r["retry_at"])
        elif st == "CANCELLING":
            due = r["cleanup_deadline"]
        elif st == "READY":
            due = min(due, self.clock())
        if self.scheduled.get(r["id"]) != due:
            self.scheduled[r["id"]] = due
            heapq.heappush(self.timers, (due, r["id"]))
        self.store.changed.notify_all()

    def _loop(self):
        with self.store.changed:
            while not self.closing:
                if not self.timers:
                    self.store.changed.wait()
                    continue
                due, key = self.timers[0]
                if self.scheduled.get(key) != due:
                    heapq.heappop(self.timers)
                    continue
                delay = due - self.clock()
                if delay > 0:
                    self.store.changed.wait(delay)
                    continue
                heapq.heappop(self.timers)
                del self.scheduled[key]
                try:
                    self.drive(key)
                except sqlite3.OperationalError:
                    # The database is authoritative. Keep the timer alive across transient I/O failure.
                    retry = self.clock() + 1
                    self.scheduled[key] = retry
                    heapq.heappush(self.timers, (retry, key))

    def _move(self, r, status, event, **data):
        need(status in TRANSITIONS[r["status"]], "status", "illegal lifecycle transition", "CONFLICT")
        r["status"] = status
        self.store.event(r, self.clock(), event, data)

    def _end(self, r, status, error=None, result=None, values=None, evidence=None):
        a = r["attempts"][-1] if r["attempts"] else None
        terminal = {
            "protocol_version": "1.0",
            "execution_id": r["id"],
            "attempt_id": a["id"] if a else None,
            "status": status,
            "result": result,
            "outputs": values or {},
            "error": error,
            "evidence": evidence or [],
        }
        if error:
            envelope("error", error)
        valid(RESULT, terminal, "terminal")
        r["terminal"] = terminal
        r["ended"] = self.clock()
        r["metrics"]["execution_duration_s"] = max(0, r["ended"] - r["created"])
        r["metrics"]["output_bytes"] = len(canonical(terminal["outputs"]))
        self._move(
            r,
            status,
            "ResultCommitted" if status == "SUCCEEDED" else "ExecutionTerminated",
            result=result,
            error=error,
        )

    def _publish_metrics(self, r):
        self.telemetry.put(
            r["id"], r["terminal"]["attempt_id"], "metric", "ExecutionMetrics", dict(r["metrics"])
        )

    def start(self, ref, fixture, scenario="normal"):
        envelope(
            "run",
            {"protocol_version": "1.0", "definition_ref": ref, "fixture": fixture, "scenario": scenario},
        )
        check_tree(fixture)
        d, pin = self.registry.publication(ref)
        now = self.clock()
        key = uuid.uuid4().hex
        p = d["policy"]
        try:
            scope = resolve(d, fixture, self.artifacts.read)
            failure = None
        except Problem as exc:
            scope = fixture
            failure = as_error(exc)
        impl = d["implementation"]
        manifest = {
            "identity_profile": "step-execution:2",
            "protocol_version": "1.0",
            "schema_version": "lab:1",
            "definition_ref": ref,
            "definition_digest": ref["digest"],
            "implementation": impl,
            "implementation_digest": pin["digest"] if pin else None,
            "schema_digest": self.schemas_digest,
            "runtime_release_digest": self.runtime_release_digest,
            "environment_digest": None,
            "sdk_adapter_digest": None,
            "python_version": sys.version.split()[0],
            "policy": p,
            "inputs": scope["inputs"],
            "parameters": scope["parameters"],
            "artifact_inputs": {
                name: fixture["inputs"][name]
                for name, binding in d["bindings"]["inputs"].items()
                if binding.get("target") == "json_projection" and name in fixture["inputs"]
            },
            "fixture_digest": digest(canonical(fixture)),
            "input_digest": digest(canonical(scope)),
            "scenario": scenario,
        }
        if pin:
            manifest["implementation_ref"] = pin
            package = self.registry.package_info(ref)
            manifest["package_digest"] = package["package_digest"] if package else None
            if impl["type"] in ("script", "agent"):
                manifest["adapter_digest"] = pin["digest"]
                try:
                    entry = self.implementations.select(impl)
                    options = parse(entry.options)
                    runtime = options.get("factory_runtime", {})
                    manifest["environment_digest"] = runtime.get("environment_digest") or runtime.get("digest")
                    manifest["sdk_adapter_digest"] = runtime.get("digest")
                except Problem as exc:
                    manifest["environment_digest"] = None
                    manifest["sdk_adapter_digest"] = None
                    failure = as_error(exc)
        else:
            manifest["package_digest"] = None
        try:
            self.registry.require_implementation(d, pin)
        except Problem as exc:
            failure = as_error(exc)
        if impl["type"] == "agent":
            manifest["prompt_digest"] = digest(prompt_for(d).encode())
        r: StepExecution = {
            "id": key,
            "instance": {
                "node_id": "isolated." + uuid.uuid4().hex,
                "definition_ref": ref,
                "parameters": scope["parameters"],
            },
            "activation_key": key,
            "manifest": manifest,
            "status": "PENDING",
            "created": now,
            "ended": None,
            "deadline": now + p["execution_timeout_s"],
            "policy": p,
            "attempts": [],
            "sequence": 0,
            "retries": 0,
            "terminal": None,
            "subscription": None,
            "checkpoint": None,
            "inbox": None,
            "metrics": {"input_bytes": len(canonical(scope)), "retries": 0, "wait_duration_s": 0},
        }
        with self.store.changed:
            with self.store.transaction():
                self.store.event(r, now, "ExecutionCreated", {})
                if failure:
                    self._end(r, "FAILED", failure)
                else:
                    self._move(r, "READY", "InputsValidated")
                self.store.save(r)
            if failure:
                self._publish_metrics(r)
            self._schedule(r)
        return key

    def _launch(self, r):
        manifest = r["manifest"]
        if manifest.get("identity_profile") != "step-execution:2":
            self._end(r, "FAILED", err(
                "LEGACY_IDENTITY_UNVERIFIED",
                "legacy execution manifest is viewable but has no separated implementation identity",
            ))
            return
        if manifest.get("protocol_version") != "1.0":
            self._end(r, "FAILED", err("PROTOCOL_UNSUPPORTED", "execution protocol version is not supported"))
            return
        try:
            d, pin = self.registry.publication(manifest["definition_ref"])
            need(
                pin == manifest.get("implementation_ref"),
                "manifest.implementation_ref",
                "execution pin differs from publication",
                "IMPLEMENTATION_CHANGED",
            )
            need(pin is not None and manifest.get("implementation_digest") == pin.get("digest"),
                 "manifest.implementation_digest", "implementation identity differs from publication",
                 "IMPLEMENTATION_CHANGED")
            self.registry.require_implementation(d, pin)
        except Problem as exc:
            self._end(r, "FAILED", as_error(exc))
            return
        now = self.clock()
        g = len(r["attempts"]) + 1
        p = r["policy"]
        hard = min(r["deadline"], now + p["attempt_timeout_s"])
        a = {
            "id": f"{r['id']}-{g}",
            "generation": g,
            "started": now,
            "deadline": hard,
            "lease": min(hard, now + p["heartbeat_timeout_s"]),
            "heartbeat": now,
            "beat_seq": 0,
            "progress_at": now,
            "progress": 0,
            "status": "active",
            "cleanup": "reserved",
            "ended": None,
        }
        r["attempts"].append(a)
        if g == 1:
            r["metrics"]["queue_duration_s"] = now - r["created"]
        self._move(r, "RUNNING", "AttemptStarted", deadline=hard, lease=a["lease"])
        if self.automatic:
            worker = threading.Thread(target=self._work, args=(r["id"], g), daemon=True)
            self.workers.add(worker)
            worker.start()

    def _stop(self, r, disposition):
        a = r["attempts"][-1]
        a.update(status=disposition, ended=self.clock())
        a["duration_s"] = a["ended"] - a["started"]
        proc = self.processes.get(a["id"])
        if proc:
            a["cleanup"] = "stopping"
            self._send(proc, "STOP")
        elif a["cleanup"] != "quarantined":
            a["cleanup"] = "released"

    @staticmethod
    def _send(proc, msg):
        try:
            proc.stdin.write((str(msg) + "\n").encode())
            proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def _fail(self, r, error):
        if r["status"] in ("RUNNING", "FINALIZING"):
            self._stop(
                r,
                "expired"
                if error["code"] in ("LEASE_EXPIRED", "ATTEMPT_TIMEOUT", "PROGRESS_TIMEOUT")
                else "failed",
            )
        self.store.event(r, self.clock(), "AttemptFailed" if r["attempts"] else "ActivationFailed", error)
        if (
            error["retryable"]
            and r["status"] in ("RUNNING", "FINALIZING")
            and r["retries"] + 1 < r["policy"]["max_attempts"]
            and self.clock() < r["deadline"]
            and r["attempts"][-1]["cleanup"] != "quarantined"
        ):
            r["retry_at"] = self.clock() + r["policy"].get("backoff_s", 1)
            self._move(r, "RETRY_WAIT", "RetryScheduled", reason=error["code"], retry_at=r["retry_at"])
        else:
            diagnostics = r["attempts"][-1].get("diagnostics", []) if r["attempts"] else []
            self._end(r, "FAILED", error, evidence=diagnostics)

    def _expire(self, r):
        st = r["status"]
        if st in TERMINAL:
            return False
        if st == "CANCELLING":
            if self.clock() < r["cleanup_deadline"]:
                return False
            r["attempts"][-1]["cleanup"] = "quarantined"
            self._end(r, "CANCELLED", evidence=[{"type": "cleanup", "disposition": "quarantined"}])
            return True
        now = self.clock()
        if now >= r["deadline"]:
            self._fail(r, err("EXECUTION_TIMEOUT", "execution deadline reached"))
        elif st == "WAITING" and now >= r["wait_deadline"]:
            self._fail(r, err("WAIT_TIMEOUT", "human response deadline reached"))
        elif st in ("RUNNING", "FINALIZING"):
            a = r["attempts"][-1]
            if now >= a["deadline"]:
                code = "ATTEMPT_TIMEOUT"
            elif now >= a["lease"]:
                code = "LEASE_EXPIRED"
            elif (
                r["policy"].get("progress_timeout_s")
                and now >= a["progress_at"] + r["policy"]["progress_timeout_s"]
            ):
                code = "PROGRESS_TIMEOUT"
            else:
                return False
            self.store.event(r, now, "LeaseExpired", {"reason": code})
            self._fail(r, err(code, "attempt authority expired", retryable=True))
        else:
            return False
        return True

    def drive(self, key):
        with self.edit(key) as r:
            if self._expire(r):
                return
            if (
                r["status"] == "RETRY_WAIT"
                and r["attempts"][-1]["cleanup"] == "released"
                and self.clock() >= r["retry_at"]
            ):
                r["retries"] += 1
                r["metrics"]["retries"] = r["retries"]
                self._move(r, "READY", "RetryReady")
            if r["status"] == "READY":
                self._launch(r)

    def _live(self, r, g, states=("RUNNING", "FINALIZING")):
        return not self._expire(r) and r["status"] in states and r["attempts"][-1]["generation"] == g

    def heartbeat(self, key, g, seq):
        with self.edit(key) as r:
            if not self._live(r, g):
                return None
            a = r["attempts"][-1]
            if seq <= a["beat_seq"]:
                return None
            now = self.clock()
            lag = now - a["heartbeat"]
            a.update(
                beat_seq=seq,
                heartbeat=now,
                lease=min(a["deadline"], now + r["policy"]["heartbeat_timeout_s"]),
            )
            self.store.event(r, now, "Heartbeat", {"beat_seq": seq, "lease": a["lease"], "interval_s": lag})
            return a["lease"] - now

    def progress(self, key, g, marker):
        with self.edit(key) as r:
            if not self._live(r, g):
                return False
            a = r["attempts"][-1]
            if marker <= a["progress"]:
                return False
            a.update(progress=marker, progress_at=self.clock())
            self.store.event(r, self.clock(), "Progress", {"marker": marker})
            return True

    def _observe_program(self, key, g, registration, event):
        kind = event["kind"]
        if kind == "progress":
            return self.progress(key, g, event["marker"])
        if kind == "log":
            if event["message"] not in registration.logs:
                return False
            data = {field: event[field] for field in ("level", "message")}
            name = "ProgramLog"
        else:
            if event["name"] not in registration.metrics:
                return False
            data = {field: event[field] for field in ("name", "value")}
            name = "ProgramMetric"
        with self.store.changed:
            run = self.store.load(key)
            if run["status"] != "RUNNING" or run["attempts"][-1]["generation"] != g:
                return False
            self.telemetry.put(key, run["attempts"][-1]["id"], kind, name, data)
        return True

    def cancel(self, key):
        with self.edit(key) as r:
            if r["status"] in TERMINAL or r["status"] == "CANCELLING":
                return
            if self._expire(r) and r["status"] in TERMINAL:
                return
            if r["status"] in ("RUNNING", "FINALIZING"):
                self._stop(r, "interrupted")
            r["subscription"] = None
            r["cleanup_deadline"] = self.clock() + r["policy"].get("graceful_timeout_s", 1) + 3
            self._move(r, "CANCELLING", "CancellationRequested")
            if not r["attempts"] or r["attempts"][-1]["cleanup"] != "stopping":
                self._end(r, "CANCELLED")

    def _suspend(self, r, sub):
        self._stop(r, "suspended")
        r["wait_started"] = self.clock()
        r["wait_deadline"] = min(
            r["deadline"],
            self.clock() + r["policy"].get("wait_timeout_s", r["policy"]["execution_timeout_s"]),
        )
        r["subscription"] = sub
        self._move(r, "WAITING", "Suspended", subscription_id=sub, wait_deadline=r["wait_deadline"])
        if r["inbox"]:
            self._resume(r)

    def _resume(self, r):
        r["checkpoint"] = r["inbox"]
        r["subscription"] = None
        r["metrics"]["wait_duration_s"] += self.clock() - r["wait_started"]
        self._move(r, "READY", "SignalConsumed", signal_id=r["inbox"]["signal_id"])

    def signal(self, msg, actor):
        check_tree(msg)
        envelope("signal", msg)
        key = msg["execution_id"]
        with self.edit(key) as r:
            if self._expire(r):
                return False
            d = self.registry.get(r["instance"]["definition_ref"])
            impl = d["implementation"]
            need(
                impl["type"] == "human" and actor == impl["assignee"],
                "actor",
                "local role is not assigned",
                "PERMISSION_DENIED",
            )
            need(msg["subscription_id"] == key + ".review", "subscription_id", "unknown subscription")
            if r["inbox"] == msg:
                return True
            if r["status"] not in ("READY", "RUNNING", "WAITING") or r["inbox"]:
                self.store.event(r, self.clock(), "SignalRejected", {"reason": "closed"})
                return False
            proposed = human({"request": {"checkpoint": msg}, "definition": d, "actor": actor})
            allowed = {
                b.get("field", n)
                for n in d["contract"]["outputs"]
                for b in [d["bindings"]["outputs"].get(n, {})]
            }
            need(set(msg["fields"]) <= allowed, "fields", "undeclared form field")
            outputs(d, self._scope(r), msg["result"], proposed["outputs"], self.artifacts.read)
            if self._expire(r):
                return False
            r["inbox"] = msg
            self.store.event(
                r, self.clock(), "SignalReceived", {"signal_id": msg["signal_id"], "actor": actor}
            )
            if r["status"] == "WAITING":
                self._resume(r)
            return True

    @staticmethod
    def _scope(r):
        return {k: r["manifest"][k] for k in ("inputs", "parameters")}

    def _request(self, r, a):
        req = {
            "protocol_version": "1.0",
            "execution_id": r["id"],
            "attempt_id": a["id"],
            "lease_generation": a["generation"],
            "definition_ref": r["instance"]["definition_ref"],
            **self._scope(r),
            "deadline": a["deadline"],
            "checkpoint": r["checkpoint"],
        }
        envelope("request", req)
        return req

    def propose(self, key, g, proposal, work=None):
        # Mark FINALIZING durably before reading any candidate output bytes.
        with self.edit(key) as r:
            if not self._live(r, g, ("RUNNING",)):
                return False
            d = self.registry.get(r["instance"]["definition_ref"])
            try:
                check_tree(proposal)
                envelope("proposal", proposal)
                if proposal["kind"] == "Waiting":
                    need(
                        d["implementation"]["type"] == "human"
                        and r["checkpoint"] is None
                        and proposal["subscription_id"] == key + ".review",
                        "proposal",
                        "invalid subscription",
                    )
                    self._suspend(r, proposal["subscription_id"])
                    return True
                if proposal["kind"] == "Failed":
                    r["attempts"][-1]["diagnostics"] = proposal.get("evidence", [])
                    e = dict(proposal["error"])
                    e["retryable"] = e["code"] == "TRANSIENT"
                    self._fail(r, e)
                    return True
                if d["implementation"]["type"] == "human":
                    need(r["checkpoint"] is not None, "checkpoint", "accepted human response required")
                    authorized = human(
                        {
                            "request": {"checkpoint": r["checkpoint"]},
                            "definition": d,
                            "actor": d["implementation"]["assignee"],
                        }
                    )
                    need(proposal == authorized, "proposal", "proposal must match authorized human response")
                self._move(r, "FINALIZING", "ResultProposed")
                for item in proposal["evidence"]:
                    if item.get("type") == "script":
                        r["attempts"][-1]["diagnostics"] = [item]
                        self.telemetry.put(key, r["attempts"][-1]["id"], "log", "ScriptExited", item)
            except Problem as exc:
                self._fail(r, as_error(exc))
                return False
        try:
            work = work or self.work / r["attempts"][-1]["id"]
            values, prepared = self.artifacts.collect(d, proposal, work)

            def verify(ref, port):
                for descriptor, data in prepared:
                    if ref == descriptor:
                        self.artifacts.verify(ref, data, port)
                        return
                self.artifacts.read(ref, port)

            outputs(d, self._scope(r), proposal["result"], values, verify)
            if self.fault_hook:
                self.fault_hook("staged", key)
            postcommit = (lambda: self.fault_hook("committed", key)) if self.fault_hook else None
            with self.edit(key, postcommit) as r:
                if not self._live(r, g, ("FINALIZING",)):
                    return False
                self.artifacts.publish(prepared)
                if self.fault_hook:
                    self.fault_hook("publishing", key)
                if not self._live(r, g, ("FINALIZING",)):
                    # Roll back blobs along with this transaction. Timer enforces expiry.
                    raise Problem("lease", "authorization expired during publication", "FENCED")
                self._stop(r, "completed")
                proof = {
                    "type": "contract_validation",
                    "definition_digest": r["instance"]["definition_ref"]["digest"],
                    "inputs_digest": r["manifest"]["input_digest"],
                    "outputs_digest": digest(canonical(values)),
                }
                self._end(
                    r,
                    "SUCCEEDED",
                    result=proposal["result"],
                    values=values,
                    evidence=[*proposal["evidence"], proof],
                )
            return True
        except sqlite3.Error:
            self.failure(key, g, err("STORAGE_ERROR", "publication transaction failed", retryable=True))
            return False
        except (Problem, OSError) as exc:
            self.failure(
                key,
                g,
                as_error(exc) if isinstance(exc, Problem) else err("STAGING_ERROR", "output staging failed"),
            )
            return False

    def failure(self, key, g, error):
        with self.edit(key) as r:
            if self._live(r, g):
                self._fail(r, error)

    def _receipt(self, r):
        # Deliberately local fault fixture: a separate durable write with a stable idempotency key.
        key = r["activation_key"]
        with self.store.transaction() as db:
            old = db.execute("SELECT receipt FROM receipts WHERE effect_key=?", (key,)).fetchone()
            if old:
                return old[0], True
            receipt = uuid.uuid4().hex
            db.execute("INSERT INTO receipts VALUES(?,?)", (key, receipt))
            return receipt, False

    def _work(self, key, g):
        a_id = f"{key}-{g}"
        work = self.work / a_id
        clean = "released"
        proc = None
        observations = None
        try:
            with self.store.changed:
                with self.edit(key) as r:
                    if self.closing or not self._live(r, g, ("RUNNING",)):
                        return
                a = r["attempts"][-1]
                d = self.registry.get(r["instance"]["definition_ref"])
                req = self._request(r, a)
                scenario = r["manifest"]["scenario"]
                if scenario == "unknown_effect":
                    receipt, seen = self._receipt(r)
                    if not seen:
                        self.failure(
                            key,
                            g,
                            err(
                                "TRANSIENT",
                                "injected loss of acknowledgement after ledger write",
                                retryable=True,
                            ),
                        )
                        return
                    with self.edit(key) as rec:
                        self.store.event(
                            rec,
                            self.clock(),
                            "EffectReconciled",
                            {"fixture": "local ledger", "receipt": receipt},
                        )
                fault = scenario if scenario not in ("retry_once", "heartbeat_loss") or g == 1 else "normal"
                ctx = {
                    "definition": d,
                    "request": req,
                    "fault": fault,
                    "actor": d["implementation"].get("assignee"),
                }
                self.telemetry.put(
                    key, a_id, "log", "AdapterStarted", {"strategy": d["implementation"]["type"]}
                )
                if d["implementation"]["type"] == "human" and fault == "normal":
                    self.propose(key, g, human(ctx))
                    return
                work.mkdir(mode=0o700)
                (work / "outputs").mkdir()
                self.registry.require_implementation(d, r["manifest"].get("implementation_ref"))
                registration = self.implementations.select(d["implementation"])
                if registration:
                    ctx["registration"] = registration.prepare(work)
                self.artifacts.materialize(d, req["inputs"], work)
                (work / "request.json").write_bytes(canonical(ctx))
                now = self.clock()
                mono = time.monotonic()
                argv = [
                    sys.executable,
                    "-I",
                    "-u",
                    str(ROOT / "studio" / "supervisor.py"),
                    str(mono + a["lease"] - now),
                    str(mono + a["deadline"] - now),
                    str(r["policy"]["heartbeat_interval_s"]),
                    str(r["policy"].get("graceful_timeout_s", 1)),
                    "off" if fault == "heartbeat_loss" else "on",
                ]
                fds = ()
                if registration:
                    observations = AttemptTelemetry(
                        lambda event: self._observe_program(key, g, registration, event),
                        self.telemetry.note_drop,
                    )
                    fds = (observations.sender.fileno(),)
                    argv.append(str(fds[0]))
                proc = subprocess.Popen(
                    argv,
                    cwd=work,
                    pass_fds=fds,
                    env={"LANG": "C.UTF-8"},
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                self.processes[a_id] = proc
            if observations:
                observations.sender.close()
                observations.thread.start()
            report = {}
            for raw in proc.stdout:
                msg = json.loads(raw)
                if msg["type"] == "started" and not registration:
                    self.progress(key, g, 1)
                if msg["type"] == "heartbeat":
                    with self.store.changed:
                        received = time.monotonic()
                        ttl = self.heartbeat(key, g, msg["seq"])
                        if ttl is not None:
                            self._send(proc, received + ttl)
                if msg["type"] == "stopped":
                    report = msg
            proc.wait()
            if observations:
                observations.close()
                observations = None
            clean = report.get("cleanup", "quarantined")
            with self.store.changed:
                self.processes.pop(a_id, None)
                self._cleaned(key, g, clean, report)
            if clean != "released":
                self.failure(key, g, err("QUARANTINE", "termination could not be confirmed"))
            elif report.get("reason") != "completed":
                self.failure(key, g, err("LEASE_EXPIRED", "watchdog stopped attempt", retryable=True))
            elif report["exit_code"] != 0:
                self.failure(key, g, err("PROCESS_EXIT", "worker exited without a valid proposal"))
            else:
                self.propose(key, g, parse(bytes_at(work / "proposal.json")), work)
        except (OSError, ValueError, Problem) as exc:
            self.failure(
                key,
                g,
                as_error(exc)
                if isinstance(exc, Problem)
                else err("WORKER_ERROR", "attempt infrastructure failure"),
            )
        finally:
            if observations:
                observations.close()
            if proc:
                proc.stdin.close()
                proc.stdout.close()
                if proc.poll() is None:
                    proc.wait()
                with self.store.changed:
                    if self.processes.pop(a_id, None):
                        clean = "quarantined"
                        self._cleaned(key, g, clean, {})
            if clean == "released" and work.exists():
                shutil.rmtree(work)
            with self.store.changed:
                self.workers.discard(threading.current_thread())
                self.store.changed.notify_all()

    def _cleaned(self, key, g, clean, report):
        with self.edit(key) as r:
            # Cleanup can release physical resources, never authority for another generation.
            if not r["attempts"] or r["attempts"][-1]["generation"] != g:
                return
            a = r["attempts"][-1]
            if a["cleanup"] == "released":
                return
            a["cleanup"] = clean
            a["resources"] = {
                k: report[k] for k in ("child_cpu_s", "child_maxrss_kib", "exit_code") if k in report
            }
            self.store.event(r, self.clock(), "ResourcesReclaimed", {"generation": g, "disposition": clean})
            self.telemetry.put(key, a["id"], "metric", "ProcessResources", a["resources"])
            if r["status"] == "CANCELLING":
                self._end(r, "CANCELLED")
            if r["status"] == "RETRY_WAIT" and clean == "quarantined":
                self._end(r, "FAILED", err("QUARANTINE", "resource cleanup unresolved"))

    def _recover(self):
        with self.store.changed:
            rows = self.store.db.execute(
                "SELECT id FROM runs WHERE status NOT IN ('SUCCEEDED','CANCELLED','FAILED','SKIPPED')"
            ).fetchall()
            for (key,) in rows:
                with self.edit(key) as r:
                    if r["attempts"]:
                        a = r["attempts"][-1]
                        work = self.work / a["id"]
                        if work.exists():
                            receipt = work / "cleanup.json"
                            a["cleanup"] = (
                                json.loads(receipt.read_bytes())["cleanup"]
                                if receipt.is_file()
                                else "quarantined"
                            )
                        elif a["cleanup"] != "quarantined":
                            a["cleanup"] = "released"
                    self.store.event(r, self.clock(), "RuntimeRecovered", {})
                    if r["status"] == "CANCELLING":
                        self._end(r, "CANCELLED")
                    elif not self._expire(r):
                        if r["status"] in ("RUNNING", "FINALIZING"):
                            self._fail(
                                r,
                                err(
                                    "INTERRUPTED", "runtime restarted before terminal commit", retryable=True
                                ),
                            )
                        elif r["status"] == "RETRY_WAIT" and r["attempts"][-1]["cleanup"] == "quarantined":
                            self._end(r, "FAILED", err("QUARANTINE", "previous process cleanup unresolved"))
            for path in self.work.iterdir():
                # Unique staging directories carry no public blob references. Only reclaim with an explicit stop receipt.
                receipt = path / "cleanup.json"
                match = path.name.rsplit("-", 1)
                if len(match) != 2 or not match[1].isdigit():
                    continue
                row = self.store.db.execute("SELECT status FROM runs WHERE id=?", (match[0],)).fetchone()
                report = json.loads(receipt.read_bytes()) if receipt.is_file() else {}
                clean = report.get("cleanup", "quarantined")
                if row and row[0] in TERMINAL:
                    with self.edit(match[0]) as r:
                        a = next((a for a in r["attempts"] if a["id"] == path.name), None)
                        if a and a["cleanup"] != clean:
                            a["cleanup"] = clean
                            self.store.event(
                                r,
                                self.clock(),
                                "CleanupReconciled",
                                {"generation": a["generation"], "disposition": clean},
                            )
                if clean == "released":
                    shutil.rmtree(path)

    def close(self):
        with self.store.changed:
            self.closing = True
            for proc in self.processes.values():
                self._send(proc, "STOP")
            self.store.changed.notify_all()
        if self.automatic:
            self.scheduler.join()
        with self.store.changed:
            self.store.changed.wait_for(lambda: not self.workers)
        self.telemetry.close()
        self.store.close()
