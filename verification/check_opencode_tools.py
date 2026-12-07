"""Real OpenCode CLI, local simulated model, file-only Bubblewrap profile."""

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import threading
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from factory import build
from factory.cli import _install_registration
from factory.schema import artifact_schema
from studio.runner import StepRunner
from studio.wire import canonical, ROOT
from verification.tests.test_domain import sample
from examples.m8_workspace_snapshot import workspace_snapshot


class Provider(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.received.append(
            [item.get("function", {}).get("name", item.get("name")) for item in request.get("tools", [])]
        )
        if self.server.turn == 0:
            tool = next(
                (
                    item
                    for item in request.get("tools", [])
                    if item.get("function", {}).get("name") == "write"
                ),
                None,
            )
            if tool is None:
                self.send_error(400)
                return
            delta = {
                "role": "assistant",
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "call_workspace_write",
                        "type": "function",
                        "function": {
                            "name": "write",
                            "arguments": json.dumps(
                                {
                                    "filePath": "/tmp/attempt/workspace/implemented.txt",
                                    "content": "Created by the OpenCode write tool.\n",
                                }
                            ),
                        },
                    }
                ],
            }
            finish = "tool_calls"
        else:
            delta = {
                "role": "assistant",
                "content": json.dumps({"result": "COMPLETE", "outputs": {}}, separators=(",", ":")),
            }
            finish = "stop"
        self.server.turn += 1
        chunks = [
            {"id": "m8-tool-smoke", "object": "chat.completion.chunk", "created": 0, "model": "fixture", "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
            {"id": "m8-tool-smoke", "object": "chat.completion.chunk", "created": 0, "model": "fixture", "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]},
        ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for chunk in chunks:
            self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *_):
        pass


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def terminal(runner, key, timeout=45):
    with runner.store.changed:
        if not runner.store.changed.wait_for(lambda: runner.store.load(key)["terminal"], timeout):
            raise TimeoutError("OpenCode workspace Step did not terminate")
    return runner.store.load(key)["terminal"]


def check(binary):
    binary = Path(binary).resolve(strict=True)
    bwrap = Path(shutil.which("bwrap") or "").resolve(strict=True)
    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    provider.turn = 0
    provider.received = []
    server_thread = threading.Thread(target=provider.serve_forever)
    server_thread.start()
    try:
        with TemporaryDirectory(prefix="opencode-step-tools-") as temp:
            root = Path(temp)
            registry_path = root / "implementations.json"
            built_snapshot = build(workspace_snapshot)
            _install_registration(built_snapshot, registry_path)
            manifest = json.loads(registry_path.read_text())
            manifest["adapter.opencode"] = {
                "kind": "agent",
                "entry": "entry.py",
                "models": ["studio/fixture"],
                "logs": ["OpenCode workspace tool activity"],
                "metrics": ["opencode_tool_calls"],
                "options": {
                    "binary": str(binary),
                    "binary_sha256": sha256(binary),
                    "bubblewrap": str(bwrap),
                    "bubblewrap_sha256": sha256(bwrap),
                    "provider_port": provider.server_port,
                    "tool_profile": "workspace-fs",
                    "workspace_input": "workspace",
                    "workspace_output": "changes",
                    "adapter_version": "opencode-adapter:1",
                },
            }
            shutil.copyfile(ROOT / "adapters/opencode/entry.py", root / "entry.py")
            registry_path.write_bytes(canonical(manifest) + b"\n")

            definition = sample("agent")
            definition["id"] = "engineering.opencode-workspace-edit"
            definition["implementation"].update(
                agent="adapter.opencode",
                model="studio/fixture",
                prompt="Inspect the supplied controlled repository, make the requested change using file tools, and return the declared result.",
            )
            definition["contract"]["inputs"] = {
                "workspace": {
                    "type": "WorkspaceArchive@1",
                    "representation": "artifact",
                    "format": "binary",
                    "required": True,
                    "schema": artifact_schema("WorkspaceArchive@1"),
                }
            }
            definition["contract"]["outputs"] = {
                "changes": {
                    "type": "WorkspaceArchive@1",
                    "representation": "artifact",
                    "format": "binary",
                    "required": True,
                    "schema": artifact_schema("WorkspaceArchive@1"),
                }
            }
            definition["contract"]["results"] = {"COMPLETE": {"required_outputs": ["changes"]}}
            definition["bindings"] = {
                "inputs": {"workspace": {"target": "file", "path": "inputs/workspace.zip"}},
                "outputs": {"changes": {"source": "file", "path": "outputs/workspace.zip"}},
            }

            runner = StepRunner(root / "state", implementation_manifest=registry_path)
            try:
                snapshot_ref = runner.registry.publish(built_snapshot.definition)
                snapshot_key = runner.start(snapshot_ref, {"inputs": {}, "parameters": {}})
                snapshot = terminal(runner, snapshot_key)
                if snapshot["status"] != "SUCCEEDED":
                    raise AssertionError(snapshot["error"])

                agent_ref = runner.registry.publish(definition)
                run_key = runner.start(
                    agent_ref,
                    {"inputs": {"workspace": snapshot["outputs"]["workspace"]}, "parameters": {}},
                )
                result = terminal(runner, run_key)
                runner.telemetry.queue.join()
                if result["status"] != "SUCCEEDED":
                    raise AssertionError(result["error"])
                output = runner.artifacts.read(result["outputs"]["changes"], definition["contract"]["outputs"]["changes"])
                with zipfile.ZipFile(io.BytesIO(output)) as archive:
                    members = archive.namelist()
                    if "implemented.txt" not in members:
                        raise AssertionError(json.dumps({
                            "members": members,
                            "evidence": result["evidence"],
                            "provider_tools": provider.received,
                        }, sort_keys=True))
                    changed = archive.read("implemented.txt").decode("utf-8")
                execution = runner.store.load(run_key)
                event_types = [event["event_type"] for _, event in runner.store.stream(run_key)]
                evidence = result["evidence"][0]
                if "write" not in evidence.get("tool_calls", []):
                    raise AssertionError("OpenCode did not report its write tool call")
                if not any(event == "ProgramMetric" for event in event_types):
                    raise AssertionError("tool telemetry metric was not persisted")
                if not any(event == "ProgramLog" for event in event_types):
                    raise AssertionError("tool telemetry log was not persisted")
                print(json.dumps({
                    "adapter": "OpenCode 1.19.5 real CLI",
                    "model": "simulated local provider",
                    "sandbox": "Bubblewrap read-only root with writable attempt workspace; shared network for local provider",
                    "result": result["result"],
                    "tool_calls": evidence["tool_calls"],
                    "modified_files": evidence["modified_files"],
                    "workspace_file": changed,
                    "telemetry_events": [event for event in event_types if event in ("ProgramLog", "ProgramMetric", "Progress")],
                    "attempt_generation": execution["attempts"][0]["generation"],
                }, sort_keys=True))
            finally:
                runner.close()
    finally:
        provider.shutdown()
        server_thread.join()
        provider.server_close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python verification/check_opencode_tools.py /absolute/path/opencode")
    check(sys.argv[1])
