"""Loopback HTTP API and resumable server-sent execution stream."""

import argparse
import ast
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import signal
import threading
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit, parse_qs
from factory import authoring

from . import __version__
from .domain import definition, envelope
from .runner import StepRunner
from .wire import LIMIT, ROOT, Problem, canonical, need, parse

ASSETS = {
    "/": ("index.html", "text/html"),
    "/studio.css": ("studio.css", "text/css"),
    "/studio.js": ("studio.js", "text/javascript"),
    **{
        "/" + name: (name, "image/svg+xml")
        for name in ("step-anatomy.svg", "execution-protocol.svg", "composition.svg")
    },
}
ERROR_STATUS = {"NOT_FOUND": 404, "CONFLICT": 409, "PERMISSION_DENIED": 403, "ORIGIN": 403}


def templates():
    return {
        k: {
            "definition": json.loads((ROOT / "examples" / f"{k}.step.json").read_text()),
            "fixture": json.loads((ROOT / "examples" / f"{k}.fixture.json").read_text()),
        }
        for k in ("agent", "script", "human", "gate")
    }


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, runner):
        self.runner = runner
        self.templates = templates()
        for t in self.templates.values():
            candidate = definition(t["definition"])
            try:
                runner.registry.get(candidate.ref)
            except Problem as exc:
                if exc.code != "NOT_FOUND":
                    raise
                runner.registry.publish(t["definition"])
            t["ref"] = candidate.ref
        self.draft_root = runner.store.root / "draft-runs"
        self.draft_root.mkdir(mode=0o700, exist_ok=True)
        self.draft_runs = {}
        self.draft_lock = threading.RLock()
        super().__init__(("127.0.0.1", port), Handler)

    def draft_runner(self, key):
        with self.draft_lock:
            return self.draft_runs.get(key)

    def close_drafts(self):
        with self.draft_lock:
            drafts = list(self.draft_runs.values())
            self.draft_runs.clear()
        for item in drafts:
            item["runner"].close()
            item["directory"].cleanup()

    def approved_package(self, key):
        root = self.runner.store.root
        archive = authoring.approved(root, key, required=False)
        need(archive, "authorization", "authorize this exact digest with the local CLI", "PERMISSION_DENIED")
        content = authoring.get(root, "packages", archive)
        manifest, files = authoring.inspect_archive(content)
        info = authoring.package_info(archive, manifest, files)
        current = self.runner.implementations.reference(info["definition"]["implementation"])
        need(current == manifest["identity"]["implementation_ref"], "implementation_ref",
             "authorized implementation or environment changed", "IMPLEMENTATION_CHANGED")
        return info, {"package_digest": info["package_digest"], "bytes": content}

    def draft_evidence(self, run, draft):
        run["draft_definition"] = draft["definition"]
        if draft.get("archive"):
            run["authoring_archive"] = draft["archive"]
            run["authoring_key"] = draft["key"]
        if run.get("terminal"):
            if draft.get("expected_outputs") is not None:
                run["expected_outputs"] = draft["expected_outputs"]
                run["expectation_passed"] = canonical(run["terminal"]["outputs"]) == canonical(draft["expected_outputs"])
            if draft.get("expected_result") is not None:
                run["expected_result"] = draft["expected_result"]
                run["expectation_passed"] = run["terminal"]["result"] == draft["expected_result"]

    def prepare_draft_fixture(self, draft_runner, definition_value, fixture):
        fixture = json.loads(canonical(fixture))
        for name, binding in definition_value["bindings"]["inputs"].items():
            if name not in fixture["inputs"] or binding.get("target") not in ("file", "json_projection"):
                continue
            value = fixture["inputs"][name]
            port = definition_value["contract"]["inputs"][name]
            if isinstance(value, dict) and value.get("kind") == "artifact":
                data = self.runner.artifacts.read(value, port)
                filename = value["filename"]
            elif binding["target"] == "json_projection" and not isinstance(value, str):
                data = canonical(value)
                filename = name + ".json"
            elif isinstance(value, str):
                data = value.encode("utf-8")
                filename = name + "." + {"markdown": "md", "text": "txt", "json": "json", "csv": "csv"}.get(port["format"], "bin")
            else:
                data = canonical(value)
                filename = name + "." + {"json": "json", "csv": "csv"}.get(port["format"], "bin")
            ref = draft_runner.artifacts.stage(data, filename, port)
            with draft_runner.store.transaction():
                draft_runner.artifacts.publish([(ref, data)])
            fixture["inputs"][name] = ref
        return fixture


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass  # Never log request paths or user data.

    def send_bytes(self, data, kind, status=200, attachment=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.end_headers()
        self.wfile.write(data)

    def json(self, value, status=200):
        self.send_bytes(canonical(value), "application/json; charset=utf-8", status)

    def guard(self):
        port = self.server.server_port
        host = self.headers.get("Host", "")
        need(host in (f"127.0.0.1:{port}", f"localhost:{port}"), "host", "local host required", "ORIGIN")
        origin = self.headers.get("Origin")
        need(not origin or origin == "http://" + host, "origin", "same-origin request required", "ORIGIN")

    def do_GET(self):
        self.handle_api(False)

    def do_POST(self):
        self.handle_api(True)

    def handle_api(self, post):
        try:
            self.guard()
            u = urlsplit(self.path)
            r = self.server.runner
            if post:
                if u.path == "/api/packages/import":
                    need(self.headers.get_content_type() in ("application/zip", "application/octet-stream"),
                         "package", "Step Package archive required")
                    length = int(self.headers.get("Content-Length", "-1"))
                    need(0 <= length <= 64 * 1024 * 1024, "package", "invalid archive size")
                    info = authoring.import_archive(r.store.root, self.rfile.read(length))
                    return self.json({**info, "imported": True, "trusted": False})
                need(
                    self.headers.get_content_type() == "application/json", "body", "application/json required"
                )
                length = int(self.headers.get("Content-Length", "-1"))
                need(0 <= length <= LIMIT, "body", "invalid message size")
                value = parse(self.rfile.read(length))
                if u.path == "/api/source-snapshots":
                    return self.json(authoring.stage(r.store.root, value), 201)
                if u.path == "/api/authoring/publish":
                    need(isinstance(value, dict) and set(value) == {"key", "execution_id"},
                         "publication", "approved digest and test execution required")
                    info, package = self.server.approved_package(value["key"])
                    need(isinstance(value["execution_id"], str), "execution_id", "expected execution ID")
                    tested = self.server.draft_runner(value["execution_id"])
                    need(tested and tested.get("archive") == info["archive"], "execution_id",
                         "test this exact approved package before publishing", "CONFLICT")
                    run = tested["runner"].store.load(value["execution_id"])
                    need(run["status"] == "SUCCEEDED", "execution_id", "a successful test is required", "CONFLICT")
                    expected = tested.get("expected_outputs")
                    need(expected is None or canonical(expected) == canonical(run["terminal"]["outputs"]),
                         "execution_id", "test outputs did not match expectations", "CONFLICT")
                    return self.json(r.registry.publish(info["definition"], package=package), 201)
                if u.path == "/api/authoring/publish-definition":
                    from factory.packages import package_definition

                    need(isinstance(value, dict) and set(value) == {"definition", "base"},
                         "publication", "definition and original package digest required")
                    candidate = r.registry.validate(value["definition"]).value()
                    _, files = authoring.inspect_archive(authoring.get(r.store.root, "packages", value["base"]))
                    original = parse(files["definition.json"])
                    kind = candidate["implementation"]["type"]
                    need(kind != "script" and kind == original["implementation"]["type"]
                         and candidate["id"] == original["id"] and candidate["version"] != original["version"],
                         "publication", "use a new revision of the same visual component", "CONFLICT")
                    package = package_definition(candidate, r.implementations, authoring=files)
                    return self.json(r.registry.publish(candidate, package=package), 201)
                if u.path == "/api/parse":
                    return self.json(value)
                if u.path == "/api/validate":
                    return self.json(r.registry.validate(value).ref)
                if u.path == "/api/analyze-code":
                    need(isinstance(value, dict) and set(value) == {"source"}
                         and isinstance(value["source"], str) and len(value["source"]) <= 65536,
                         "source", "bounded Python source is required")
                    try:
                        tree = ast.parse(value["source"])
                    except SyntaxError as exc:
                        raise Problem("source", f"Python syntax error at line {exc.lineno or 1}") from exc
                    functions = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
                    need(len(functions) == 1 and isinstance(functions[0], ast.FunctionDef),
                         "source", "define exactly one synchronous function")
                    allowed = (ast.Import, ast.ImportFrom, ast.FunctionDef)
                    for index, statement in enumerate(tree.body):
                        docstring = (
                            index == 0
                            and isinstance(statement, ast.Expr)
                            and isinstance(statement.value, ast.Constant)
                            and isinstance(statement.value.value, str)
                        )
                        need(isinstance(statement, allowed) or docstring,
                             "source", "top-level code may contain only imports, a docstring, and the function")
                    function = functions[0]
                    need(all(arg.annotation is not None for arg in function.args.args),
                         "source", "annotate each function input")
                    need(function.returns is not None, "source", "annotate the function output")
                    return self.json({
                        "analyzed": True,
                        "executed": False,
                        "function": function.name,
                        "inputs": [
                            {"name": arg.arg, "type": ast.unparse(arg.annotation)}
                            for arg in function.args.args
                        ],
                        "output": ast.unparse(function.returns),
                    })
                if u.path == "/api/definitions":
                    from factory.packages import package_definition

                    r.registry.validate(value)
                    need(not value["implementation"].get("script_ref", "").startswith("factory.studio."),
                         "implementation", "publish the approved source package", "CONFLICT")
                    package = package_definition(value, r.implementations)
                    return self.json(r.registry.publish(value, package=package), 201)
                if u.path == "/api/runs":
                    envelope("run", value)
                    key = r.start(value["definition_ref"], value["fixture"], value.get("scenario", "normal"))
                    return self.json({"execution_id": key}, 201)
                if u.path == "/api/draft-runs":
                    need(isinstance(value, dict)
                         and set(value) <= {"definition", "key", "fixture", "scenario", "expected_result", "expected_outputs"}
                         and (("definition" in value) != ("key" in value))
                         and isinstance(value.get("fixture"), dict),
                         "draft_run", "definition or approved digest and fixture are required")
                    package = info = None
                    if "key" in value:
                        info, package = self.server.approved_package(value["key"])
                        candidate = info["definition"]
                    else:
                        candidate = definition(value["definition"]).value()
                        need(not candidate["implementation"].get("script_ref", "").startswith("factory.studio."),
                             "implementation", "test the approved source package", "CONFLICT")
                    directory = TemporaryDirectory(prefix="step-draft-", dir=self.server.draft_root)
                    try:
                        draft_runner = StepRunner(directory.name, implementations=r.implementations)
                    except BaseException:
                        directory.cleanup()
                        raise
                    try:
                        validated = draft_runner.registry.validate(candidate)
                        ref = draft_runner.registry.publish(candidate, package=package)
                        fixture = self.server.prepare_draft_fixture(
                            draft_runner, validated.value(), value["fixture"]
                        )
                        key = draft_runner.start(ref, fixture, value.get("scenario", "normal"))
                    except BaseException:
                        draft_runner.close()
                        directory.cleanup()
                        raise
                    # Retain the isolated store until the browser closes the inspector or the server exits.
                    with self.server.draft_lock:
                        self.server.draft_runs[key] = {
                            "runner": draft_runner,
                            "directory": directory,
                            "definition": validated.value(),
                            "expected_result": value.get("expected_result"),
                            "expected_outputs": value.get("expected_outputs"),
                            "archive": info["archive"] if info else None,
                            "key": value.get("key"),
                        }
                    return self.json({"execution_id": key, "draft": True}, 201)
                if u.path == "/api/signals":
                    target = self.server.draft_runner(value.get("execution_id"))
                    draft = target is not None
                    draft_runner = target["runner"] if draft else r
                    need(draft_runner.signal(value, draft_runner.actor), "signal", "subscription closed", "CONFLICT")
                    return self.json({"accepted": True})
                m = re.fullmatch(r"/api/runs/([a-f0-9]{32})/cancel", u.path)
                if m:
                    envelope("cancel", value)
                    target = self.server.draft_runner(m[1])
                    (target["runner"] if target else r).cancel(m[1])
                    return self.json({"accepted": True})
            else:
                match = re.fullmatch("/api/authoring/(" + authoring.HASH + ")", u.path)
                if match:
                    key = match[1]
                    approved = authoring.approved(r.store.root, key, required=False)
                    if approved is None:
                        return self.json({"authorized": False})
                    info, _ = self.server.approved_package(key)
                    return self.json({"authorized": True, **info})
                match = re.fullmatch("/api/authoring/packages/(" + authoring.HASH + ")(/file)?", u.path)
                if match:
                    content = authoring.get(r.store.root, "packages", match[1])
                    if not match[2]:
                        return self.send_bytes(content, "application/zip", attachment="component.dfstep")
                    filename = parse_qs(u.query).get("name", [""])[0]
                    _, files = authoring.inspect_archive(content)
                    if parse_qs(u.query).get("authoring") == ["1"]:
                        files, _ = authoring.authoring_files(files)
                    need(filename in files, "package.file", "file not found", "NOT_FOUND")
                    return self.send_bytes(files[filename], "application/octet-stream", attachment="authoring-file")
                if u.path in ASSETS:
                    name, mime = ASSETS[u.path]
                    return self.send_bytes((ROOT / "ui" / name).read_bytes(), mime)
                package_match = re.fullmatch(
                    r"/api/definitions/([a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+)/([0-9A-Za-z.+_-]+)/sha256:([a-f0-9]{64})/(package|authoring)",
                    u.path,
                )
                if package_match:
                    component_id, version, digest_value, mode = package_match.groups()
                    ref = {"id": component_id, "version": version, "digest": "sha256:" + digest_value}
                    _info, content = r.registry.package(ref)
                    if mode == "authoring":
                        return self.json(authoring.import_archive(r.store.root, content))
                    return self.send_bytes(content, "application/zip", attachment=f"{component_id}-{version}.dfstep")
                if u.path == "/api/catalog":
                    with r.store.changed:
                        recent = [
                            {"id": k, "status": s}
                            for k, s in r.store.db.execute(
                                "SELECT id,status FROM runs ORDER BY rowid DESC LIMIT 100"
                            )
                        ]
                    return self.json(
                        {
                            "templates": self.server.templates,
                            "definitions": r.registry.catalog(),
                            "agents": [
                                {"id": name, "models": list(entry.models)}
                                for name, entry in r.implementations.entries.items()
                                if entry.kind == "agent"
                            ],
                            "runs": recent,
                            "actor": r.actor,
                            "data_directory": str(r.store.root),
                        }
                    )
                m = re.fullmatch(
                    r"/api/runs/([0-9a-f]{32})(/events|/artifacts/([A-Za-z_][a-zA-Z_0-9]*)(?:/([0-9]+))?)?",
                    u.path,
                )
                if m:
                    target = self.server.draft_runner(m[1])
                    current = target["runner"] if target else r
                    run = current.store.load(m[1])
                    if target:
                        self.server.draft_evidence(run, target)
                    if not m[2]:
                        return self.json(run)
                    if m[2] == "/events":
                        cursor = int(
                            self.headers.get("Last-Event-ID") or parse_qs(u.query).get("after", ["0"])[0]
                        )
                        need(0 <= cursor < 2**63, "after", "invalid cursor")
                        return self.events(current, m[1], cursor, target)
                    ref = (run["terminal"] or {}).get("outputs", {}).get(m[3])
                    if m[4] and isinstance(ref, list) and int(m[4]) < len(ref):
                        ref = ref[int(m[4])]
                    need(
                        isinstance(ref, dict) and ref.get("kind") == "artifact",
                        "artifact",
                        "unknown artifact",
                        "NOT_FOUND",
                    )
                    return self.send_bytes(
                        current.artifacts.read(ref), ref["media_type"], attachment=ref["filename"]
                    )
            raise Problem("path", "unknown resource", "NOT_FOUND")
        except Problem as exc:
            self.close_connection = True
            self.json({"error": exc.public()}, ERROR_STATUS.get(exc.code, 422))
        except (ValueError, OverflowError):
            self.close_connection = True
            self.json(
                {"error": {"code": "BAD_REQUEST", "path": "request", "message": "malformed request"}}, 400
            )
        except (BrokenPipeError, ConnectionResetError):
            pass

    def events(self, r, key, cursor, draft=None):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        first = True
        while True:
            with r.store.changed:
                if r.closing:
                    return
                events = r.store.stream(key, cursor)
                if not events and not first:
                    r.store.changed.wait_for(lambda: r.closing or r.store.stream(key, cursor), timeout=8)
                    if r.closing:
                        return
                    events = r.store.stream(key, cursor)
                if events or first:
                    if events:
                        cursor = events[-1][0]
                    data = {
                        "run": r.store.load(key),
                        "events": [e for _, e in events],
                        "dropped_telemetry": r.telemetry.dropped,
                    }
                    if draft is not None:
                        self.server.draft_evidence(data["run"], draft)
                    chunk = b"id: " + str(cursor).encode() + b"\ndata: " + canonical(data) + b"\n\n"
                else:
                    chunk = b": keepalive\n\n"
            first = False
            self.wfile.write(chunk)
            self.wfile.flush()


def main():
    parser = argparse.ArgumentParser(description="Dark Factory Step Studio")
    parser.add_argument("--version", action="version", version=f"Dark Factory Foundation {__version__}")
    parser.add_argument("--data", type=Path, default=Path(".studio"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--actor", default="repository-owner")
    parser.add_argument(
        "--model-port", type=int, help="opt in to a credential-free /api/generate model on loopback"
    )
    parser.add_argument("--implementations", type=Path, help="operator-owned implementation registry JSON")
    args = parser.parse_args()
    r = StepRunner(
        args.data, actor=args.actor, model_port=args.model_port, implementation_manifest=args.implementations
    )
    server = None
    try:
        server = Server(args.port, r)
        with server:

            def stop(*_):
                threading.Thread(target=server.shutdown, daemon=True).start()

            signal.signal(signal.SIGTERM, stop)
            print(f"Step Studio · http://127.0.0.1:{server.server_port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    finally:
        if server:
            server.close_drafts()
        r.close()
