"""Unit, contract and supervised execution helpers for authored Steps."""

from dataclasses import dataclass
import json
from pathlib import Path
import tempfile
import threading
import uuid
import shutil

from studio.lifecycle import TERMINAL
from studio.runner import StepRunner
from studio.wire import ROOT, canonical, parse

from .builder import StepDraft, build


@dataclass(frozen=True)
class StepResult:
    """Snapshot of the real runtime execution and its validated result."""

    execution: dict
    definition: dict
    events: tuple[dict, ...]
    artifacts: dict[str, bytes]

    @property
    def status(self):
        return self.execution["status"]

    @property
    def succeeded(self):
        return self.status == "SUCCEEDED"

    @property
    def result(self):
        terminal = self.execution.get("terminal")
        return terminal.get("result") if terminal else None

    @property
    def outputs(self):
        terminal = self.execution.get("terminal")
        return terminal.get("outputs", {}) if terminal else {}

    @property
    def error(self):
        terminal = self.execution.get("terminal")
        return terminal.get("error") if terminal else None

    @property
    def evidence(self):
        terminal = self.execution.get("terminal")
        return terminal.get("evidence", []) if terminal else []

    def read_artifact(self, reference):
        return self.artifacts[reference["artifact_id"]]


def _merged_manifest(manifests, destination):
    entries = {}
    target = Path(destination)
    for index, manifest_path in enumerate(manifests):
        manifest_path = Path(manifest_path)
        for name, original in parse(manifest_path.read_bytes()).items():
            if name in entries:
                raise ValueError(f"duplicate temporary implementation id: {name}")
            spec = dict(original)
            if "entry" in spec:
                relative = Path(spec["entry"])
                source = manifest_path.parent / relative
                package = target.parent / "registered" / str(index) / name.replace(".", "_")
                package.mkdir(parents=True, exist_ok=True)
                copied = package / source.name
                shutil.copyfile(source, copied)
                spec["entry"] = copied.relative_to(target.parent).as_posix()
            entries[name] = spec
    target.write_bytes(canonical(entries) + b"\n")
    return target


def run_step(
    component,
    *,
    inputs=None,
    parameters=None,
    human_response=None,
    implementation_manifest=None,
    data=None,
    timeout=30,
    scenario="normal",
    cancel_after=None,
):
    """Build, pin and run a component through a temporary real StepRunner.

    No permanent publication is made. Native adapters and trusted implementation
    packages are exactly the same ones used by the local runtime.
    """
    built = build(component)
    if isinstance(component, StepDraft):
        built = component
    fixture = {"inputs": dict(inputs or {}), "parameters": dict(parameters or {})}
    with tempfile.TemporaryDirectory(prefix="factory-step-test-") as temp:
        root = Path(temp)
        package = root / "package"
        built.write(package)
        manifests = []
        if implementation_manifest:
            manifests.append(Path(implementation_manifest))
        if built.implementation_spec:
            manifests.append(package / "registry.json")
        combined = None
        if manifests:
            combined = _merged_manifest(manifests, root / "registry.json")
        state = Path(data) if data is not None else root / "state"
        runner = StepRunner(state, implementation_manifest=combined)
        try:
            ref = runner.registry.publish(built.definition)
            key = runner.start(ref, fixture, scenario)
            canceller = None
            if cancel_after is not None:
                if type(cancel_after) not in (int, float) or cancel_after < 0:
                    raise ValueError("cancel_after must be a non-negative number of seconds")
                canceller = threading.Timer(cancel_after, runner.cancel, args=(key,))
                canceller.daemon = True
                canceller.start()
            human = built.definition["implementation"]["type"] == "human"
            wait_for = (lambda: runner.store.load(key)["status"] in TERMINAL | {"WAITING"}) if human else (
                lambda: runner.store.load(key)["status"] in TERMINAL
            )
            with runner.store.changed:
                if not runner.store.changed.wait_for(wait_for, timeout=timeout):
                    raise TimeoutError(f"Step {built.definition['id']} did not complete within {timeout}s")
                execution = runner.store.load(key)
            if human_response is not None and execution["status"] == "WAITING":
                signal = {
                    "protocol_version": "1.0",
                    "execution_id": key,
                    "subscription_id": execution["subscription"],
                    "signal_id": uuid.uuid4().hex,
                    "result": human_response["result"],
                    "fields": dict(human_response.get("fields", {})),
                }
                runner.signal(signal, built.definition["implementation"]["assignee"])
                with runner.store.changed:
                    if not runner.store.changed.wait_for(lambda: runner.store.load(key)["status"] in TERMINAL, timeout=timeout):
                        raise TimeoutError(f"Human Step {built.definition['id']} did not resume")
                    execution = runner.store.load(key)
            with runner.store.changed:
                if not runner.store.changed.wait_for(lambda: not runner.workers, timeout=timeout):
                    raise TimeoutError(f"Step {built.definition['id']} cleanup did not finish within {timeout}s")
                execution = runner.store.load(key)
            runner.telemetry.queue.join()
            stored = runner.store.stream(key)
            artifacts = {}
            terminal = execution.get("terminal") or {}

            def collect(value):
                if isinstance(value, dict):
                    if value.get("kind") == "artifact":
                        artifacts[value["artifact_id"]] = runner.artifacts.read(value)
                    else:
                        for child in value.values():
                            collect(child)
                elif isinstance(value, list):
                    for child in value:
                        collect(child)

            collect(terminal.get("outputs", {}))
            return StepResult(execution, built.definition, tuple(event for _, event in stored), artifacts)
        finally:
            if "canceller" in locals() and canceller is not None:
                canceller.cancel()
                canceller.join()
            runner.close()

