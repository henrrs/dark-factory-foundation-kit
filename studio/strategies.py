"""Strategies propose business results. Only local fixed adapters can write files."""

import base64
import binascii
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile

from .artifacts import MEDIA, bytes_at, local_file
from .expressions import expression
from .wire import LIMIT, canonical, need, parse, Problem
from .telemetry_client import MAX_FRAME


def completed(result, outputs, evidence):
    return {"kind": "Completed", "result": result, "outputs": outputs, "evidence": evidence}


def response_fields(d):
    fields = {}
    for name, port in d["contract"]["outputs"].items():
        binding = d["bindings"]["outputs"].get(name, {"source": "value"})
        field = binding.get("field", name)
        description = {"port": name, "source": binding["source"], "schema": port["schema"]}
        if binding["source"] == "file":
            description = {
                "port": name,
                "source": "file",
                "file_media_type": MEDIA[port["format"]],
                "content": "UTF-8 string or object with base64 string",
            }
        fields[field] = description
    return fields


def prompt_for(d):
    return (
        d["implementation"]["prompt"]
        + "\nPublic contract (JSON):\n"
        + canonical(d["contract"]).decode()
        + "\nReturn exactly one JSON object with result (a declared business result) and outputs (an object)."
        + "\nAvailable response fields (JSON):\n"
        + canonical(response_fields(d)).decode()
    )


def file_content(value, path):
    if isinstance(value, str):
        return value.encode("utf-8")
    need(
        isinstance(value, dict) and set(value) == {"base64"} and isinstance(value["base64"], str),
        path,
        "file response must be UTF-8 text or a base64 object",
    )
    try:
        return base64.b64decode(value["base64"], validate=True)
    except (ValueError, binascii.Error) as exc:
        raise Problem(path, "invalid base64 artifact") from exc


def collect_response(d, answer):
    need(
        isinstance(answer, dict)
        and set(answer) <= (
            {"result", "outputs", "log", "agent_evidence"}
            if d["implementation"]["type"] == "agent"
            else {"result", "outputs", "log"}
        )
        and isinstance(answer.get("result"), str)
        and isinstance(answer.get("outputs"), dict),
        "response",
        "expected result and outputs",
    )
    fields = response_fields(d)
    outputs = {}
    for field, value in answer["outputs"].items():
        need(field in fields, "response.outputs." + field, "undeclared response field")
        name = fields[field]["port"]
        binding = d["bindings"]["outputs"].get(name, {"source": "value"})
        path = "outputs." + name
        if binding["source"] in ("file", "json_file"):
            target = local_file(Path.cwd(), binding["path"], "outputs")
            if (
                binding["source"] == "file"
                and d["implementation"]["type"] == "agent"
                and value == {"staged_file": True}
            ):
                bytes_at(target)
                continue
            data = canonical(value) if binding["source"] == "json_file" else file_content(value, path)
            need(len(data) <= LIMIT, path, "artifact size limit exceeded")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        else:
            outputs[name] = value
    return outputs


def invoke_registered(ctx):
    d = ctx["definition"]
    impl = d["implementation"]
    kind = impl["type"]
    registration = ctx["registration"]
    private = {
        "protocol_version": "1.0",
        "request": ctx["request"],
        "bindings": d["bindings"],
        "contract": d["contract"],
        "options": registration["options"],
    }
    prompt = None
    if kind == "agent":
        prompt = prompt_for(d)
        scope = {key: ctx["request"][key] for key in ("inputs", "parameters")}
        private.update(model=impl["model"], prompt=prompt + "\nInput JSON:\n" + canonical(scope).decode())
    fd = ctx.get("telemetry_fd")
    pass_fds = () if fd is None else (fd,)
    if fd is not None:
        private["telemetry"] = {"fd": fd, "protocol_version": "1.0", "max_bytes": MAX_FRAME}
    # -I keeps ambient imports disabled. Add just the directory of the private SDK
    # and explicitly execute the frozen implementation staged for this attempt.
    launcher = (
        "import sys, runpy; sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2]); "
        "sys.argv = ['implementation.py']; runpy.run_path(sys.argv[0], run_name='__main__')"
    )
    with TemporaryFile() as stdout, TemporaryFile() as stderr:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", launcher, str(Path(__file__).parent), str(Path(__file__).resolve().parents[1])],
            input=canonical(private),
            pass_fds=pass_fds,
            stdout=stdout,
            stderr=stderr,
            check=False,
        )
        stdout.seek(0)
        stderr.seek(0)
        raw = stdout.read(LIMIT + 1)
        diagnostics = stderr.read(201).decode(errors="replace").strip()
    logs = registration["logs"]
    if proc.returncode == 78 and kind == "agent":
        raise Problem("implementation.agent", "agent endpoint unavailable", "ADAPTER_UNAVAILABLE")
    evidence = {
        "type": kind,
        "exit_code": proc.returncode,
        "stdout": "",
        "stderr": diagnostics if diagnostics in logs else ("script error" if diagnostics else ""),
    }
    if proc.returncode:
        return {
            "kind": "Failed",
            "error": {
                "code": "PROCESS_EXIT",
                "message": "registered implementation failed",
                "path": "implementation",
                "category": "executor",
                "retryable": False,
            },
            "evidence": [evidence],
        }
    answer = parse(raw)
    values = collect_response(d, answer)
    if kind == "agent":
        observed = answer.get("agent_evidence", {})
        need(
            isinstance(observed, dict)
            and set(observed)
            <= {
                "adapter_version",
                "tool_calls",
                "duration_s",
                "modified_files",
                "workspace_digest_before",
                "workspace_digest_after",
            },
            "agent_evidence",
            "adapter evidence fields are invalid",
        )
        evidence = {
            "type": "agent",
            "adapter": impl["agent"],
            "model": impl["model"],
            "source": "adapter-observed",
            **observed,
        }
    elif answer.get("log") in logs:
        evidence["stdout"] = answer["log"]
    return completed(answer["result"], values, [evidence])


def gate(ctx):
    d = ctx["definition"]
    scope = {k: ctx["request"][k] for k in ("inputs", "parameters")}
    impl = d["implementation"]
    if "rules" in impl:
        matches = []
        for index, candidate in enumerate(impl["rules"]):
            matched = expression(candidate["when"], scope, f"implementation.rules.{index}.when")
            need(type(matched) is bool, f"implementation.rules.{index}.when", "rule must return a boolean")
            if matched:
                matches.append(candidate)
        need(
            len(matches) <= 1,
            "implementation.rules",
            "UNIQUE gate matched more than one rule",
            "GATE_AMBIGUOUS",
        )
        selected = matches[0] if matches else None
        business = selected["result"] if selected else impl["default"]
        rule = selected is not None
    else:
        rule = expression(impl["rule"], scope, "implementation.rule")
        need(type(rule) is bool, "implementation.rule", "rule must return a boolean")
        business = impl.get("on_true", "APPROVED") if rule else impl.get("on_false", "REJECTED")
    vals = {
        n: expression(b["expression"], {**scope, "rule": rule, "result": business}, "bindings.outputs." + n)
        for n, b in d["bindings"]["outputs"].items()
        if b["source"] == "expression"
    }
    for name in d["contract"]["outputs"]:
        if (
            d["bindings"]["outputs"].get(name, {"source": "value"})["source"] == "value"
            and name in scope["inputs"]
        ):
            vals[name] = scope["inputs"][name]
    return completed(business, vals, [{"type": "rule", "matched": rule, "rules_evaluated": 1}])


def human(ctx):
    sig = ctx["request"]["checkpoint"]
    if sig is None:
        return {"kind": "Waiting", "subscription_id": ctx["request"]["execution_id"] + ".review"}
    values = {}
    for name in ctx["definition"]["contract"]["outputs"]:
        binding = ctx["definition"]["bindings"]["outputs"].get(name, {})
        field = binding.get("field", name)
        if field in sig["fields"]:
            values[name] = sig["fields"][field]
    return completed(
        sig["result"],
        values,
        [{"type": "human_response", "signal_id": sig["signal_id"], "actor": ctx["actor"]}],
    )


STRATEGIES = {"script": invoke_registered, "agent": invoke_registered, "human": human, "gate": gate}
