"""Optional integration test for the real OpenCode executable with a loopback model stub."""

import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.runner import StepRunner
from verification.tests.test_domain import sample


class Provider(BaseHTTPRequestHandler):
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.received.append((self.path, req))
        reply = json.dumps({"result": "COMPLETE", "outputs": {"classification": "accessible"}})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for delta, finish in [
            ({"role": "assistant", "content": reply}, None),
            ({}, "stop"),
        ]:
            frame = {
                "id": "studio-fixture",
                "object": "chat.completion.chunk",
                "created": 0,
                "model": "fixture",
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            }
            self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *_):
        pass


def check(binary):
    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    provider.received = []
    serve = threading.Thread(target=provider.serve_forever)
    serve.start()
    try:
        with TemporaryDirectory() as temp:
            path = Path(temp)
            shutil.copyfile(
                Path(__file__).resolve().parents[1] / "adapters/opencode/entry.py", path / "entry.py"
            )
            with binary.open("rb") as f:
                sha = hashlib.file_digest(f, "sha256").hexdigest()
            manifest = path / "registry.json"
            manifest.write_text(
                json.dumps(
                    {
                        "adapter.opencode": {
                            "kind": "agent",
                            "entry": "entry.py",
                            "models": ["studio/fixture"],
                            "options": {
                                "binary": str(binary),
                                "binary_sha256": sha,
                                "provider_port": provider.server_port,
                            },
                        }
                    }
                )
            )
            r = StepRunner(path / "storage", implementation_manifest=manifest)
            try:
                d = sample("agent")
                d["id"] = "transit.classify-route"
                d["implementation"].update(agent="adapter.opencode", model="studio/fixture")
                d["implementation"]["prompt"] = "Classify the access to the station."
                d["contract"]["inputs"] = {
                    "station": {
                        "type": "Station@1",
                        "representation": "value",
                        "format": "json",
                        "schema": {"type": "string"},
                        "required": True,
                    }
                }
                d["contract"]["outputs"] = {
                    "classification": {
                        "type": "Access@1",
                        "representation": "value",
                        "format": "json",
                        "schema": {"enum": ["accessible"]},
                        "required": True,
                    }
                }
                d["contract"]["results"] = {"COMPLETE": {"required_outputs": ["classification"]}}
                d["bindings"]["outputs"] = {}
                key = r.start(r.registry.publish(d), {"inputs": {"station": "Central"}, "parameters": {}})
                with r.store.changed:
                    assert r.store.changed.wait_for(lambda: r.store.load(key)["terminal"], 30), len(
                        provider.received
                    )
                res = r.store.load(key)["terminal"]
                assert res["status"] == "SUCCEEDED", (
                    res["error"],
                    [(p, q.get("model")) for p, q in provider.received],
                )
                assert res["outputs"] == {"classification": "accessible"}
                assert provider.received[0][0] == "/v1/chat/completions"
                assert "Public contract" in json.dumps(provider.received[0][1]["messages"])
                print(
                    "PASS OpenCode real CLI · stub OpenAI-compatible loopback · COMPLETE · classification=accessible"
                )
            finally:
                r.close()
    finally:
        provider.shutdown()
        serve.join()
        provider.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    check(parser.parse_args().binary.resolve(strict=True))
