"""Opt-in OpenCode 1.19.5 adapter with an optional filesystem-only tool profile."""

import hashlib
import io
import json
import os
from pathlib import Path
from pathlib import PurePosixPath
import re
import stat
import subprocess
import sys
import time
import zipfile

from studio.wire import SECRET_TEXT, digest

LIMIT = 1_048_576
MAX_WORKSPACE_FILES = 256
MAX_WORKSPACE_BYTES = LIMIT
TOOL_LOG = "OpenCode workspace tool activity"
TOOL_METRIC = "opencode_tool_calls"
TOOLS = {"read", "write", "edit", "glob", "grep"}


def _verified_binary(path_value, expected):
    path = Path(path_value)
    if not path.is_absolute() or not path.is_file():
        raise ValueError("registered executable unavailable")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("registered executable changed")
    return path.resolve(strict=True)


def _relative(name):
    path = PurePosixPath(name)
    if (
        not isinstance(name, str)
        or not name
        or path.is_absolute()
        or "\\" in name
        or "\x00" in name
        or any(part in ("", ".", "..") for part in name.split("/"))
        or any(part in ("", ".", "..") for part in path.parts)
        or any(part.startswith(".") for part in path.parts)
    ):
        raise ValueError("unsafe workspace path")
    return path


def _extract_workspace(archive_path, target):
    raw = archive_path.read_bytes()
    if len(raw) > MAX_WORKSPACE_BYTES:
        raise ValueError("workspace archive exceeds size limit")
    files = {}
    total = 0
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if not 1 <= len(infos) <= MAX_WORKSPACE_FILES:
                raise ValueError("invalid workspace file count")
            names = set()
            for info in infos:
                name = info.filename.rstrip("/") if info.is_dir() else info.filename
                relative = _relative(name)
                normalized = relative.as_posix()
                if normalized in names:
                    raise ValueError("duplicate workspace path")
                names.add(normalized)
                mode = info.external_attr >> 16
                if (mode & 0o170000) == stat.S_IFLNK or info.flag_bits & 1:
                    raise ValueError("workspace links or encrypted files are not allowed")
                if info.is_dir():
                    (target / Path(*relative.parts)).mkdir(mode=0o700, parents=True, exist_ok=True)
                    continue
                if info.file_size > MAX_WORKSPACE_BYTES:
                    raise ValueError("workspace file exceeds size limit")
                total += info.file_size
                if total > MAX_WORKSPACE_BYTES:
                    raise ValueError("workspace archive exceeds size limit")
                data = archive.read(info)
                try:
                    text = data.decode("utf-8")
                except UnicodeError as exc:
                    raise ValueError("this workspace profile accepts UTF-8 text files only") from exc
                if SECRET_TEXT.search(text):
                    raise ValueError("credential-like workspace content rejected")
                path = target.joinpath(*relative.parts)
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(data)
                files[normalized] = data
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise ValueError("invalid workspace archive") from exc
    return raw, files


def _workspace_files(root):
    files = {}
    total = 0
    for current, dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        dirs.sort()
        names.sort()
        if base.is_symlink():
            raise ValueError("workspace symbolic link rejected")
        for name in dirs:
            child = base / name
            if child.is_symlink():
                raise ValueError("workspace symbolic link rejected")
        dirs[:] = [name for name in dirs if not name.startswith(".")]
        for name in names:
            if name.startswith("."):
                continue
            path = base / name
            if path.is_symlink() or not path.is_file():
                raise ValueError("workspace contains a non-regular file")
            relative = path.relative_to(root).as_posix()
            _relative(relative)
            data = path.read_bytes()
            total += len(data)
            if len(files) >= MAX_WORKSPACE_FILES or total > MAX_WORKSPACE_BYTES:
                raise ValueError("workspace output exceeds size limits")
            try:
                text = data.decode("utf-8")
            except UnicodeError as exc:
                raise ValueError("this workspace profile accepts UTF-8 text files only") from exc
            if SECRET_TEXT.search(text):
                raise ValueError("credential-like workspace output rejected")
            files[relative] = data
    return files


def _archive(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            archive.writestr(info, data)
    return output.getvalue()


def _emit(ctx, **event):
    channel = ctx.get("telemetry")
    if channel is None:
        return False
    import socket

    sock = socket.fromfd(channel["fd"], socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        sock.setblocking(False)
        frame = json.dumps({"protocol_version": "1.0", **event}, allow_nan=False).encode("utf-8")
        return len(frame) <= min(channel.get("max_bytes", 2048), 2048) and sock.send(frame) == len(frame)
    except (OSError, ValueError, TypeError):
        return False
    finally:
        sock.close()


def _events_response(stream, ctx, *, allow_tools):
    parts = []
    finished = False
    tool_calls = []
    seen_calls = set()
    total = 0
    while True:
        line = stream.readline(LIMIT + 1)
        if not line:
            break
        total += len(line)
        if len(line) > LIMIT or total > 8 * LIMIT:
            raise ValueError("OpenCode event stream exceeds size limits")
        event = json.loads(line)
        if event["type"] == "error":
            raise ValueError("OpenCode reported an execution error")
        if event["type"] == "tool_use":
            if not allow_tools:
                raise ValueError("OpenCode attempted a disabled tool")
            part = event.get("part", {})
            tool = part.get("tool")
            if tool not in TOOLS:
                raise ValueError("OpenCode used an unsupported tool")
            state = part.get("state", {})
            call_id = part.get("callID", part.get("id", tool + str(len(tool_calls))))
            if state.get("status") not in ("running", "pending") and call_id not in seen_calls:
                seen_calls.add(call_id)
                if len(tool_calls) >= 64:
                    raise ValueError("OpenCode tool call limit exceeded")
                tool_calls.append(tool)
                count = len(tool_calls)
                _emit(ctx, kind="log", level="info", message=TOOL_LOG)
                _emit(ctx, kind="metric", name=TOOL_METRIC, value=count)
                _emit(ctx, kind="progress", marker=count)
        if event["type"] == "text":
            parts.append(event["part"]["text"])
        if event["type"] == "step_finish":
            finished = event["part"]["reason"] == "stop"
    if not finished or not parts:
        raise ValueError("OpenCode did not complete a text response")
    return "".join(parts).encode("utf-8"), tool_calls


def _sandbox_command(bwrap, binary, work, workspace, model):
    sandbox_root = Path("/tmp/attempt")
    sandbox_binary = Path("/tmp/bin/opencode")
    return [
        str(bwrap),
        "--unshare-user",
        "--unshare-pid",
        "--unshare-ipc",
        "--unshare-uts",
        "--ro-bind",
        "/",
        "/",
        "--tmpfs",
        "/home",
        "--tmpfs",
        "/root",
        "--tmpfs",
        "/tmp",
        "--dir",
        "/tmp/bin",
        "--ro-bind",
        str(binary),
        str(sandbox_binary),
        "--dir",
        str(sandbox_root),
        "--bind",
        str(work),
        str(sandbox_root),
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--chdir",
        str(sandbox_root / workspace.relative_to(work)),
        str(sandbox_binary),
        "run",
        "--pure",
        "--format",
        "json",
        "--agent",
        "step",
        "--model",
        model,
        "--title",
        "Step Studio execution",
    ]


def main(ctx):
    options = ctx["options"]
    binary = _verified_binary(options["binary"], options["binary_sha256"])
    model = ctx["model"]
    port = options["provider_port"]
    if type(port) is not int or not 0 < port < 65536:
        return 78
    if not re.fullmatch(r"studio/[A-Za-z0-9_.-]{1,70}", model):
        return 78
    work = Path.cwd() / "opencode"
    work.mkdir(mode=0o700)
    for directory in ("home", "config", "data", "state", "cache"):
        (work / directory).mkdir(mode=0o700, exist_ok=True)
    workspace_name = options.get("workspace_input")
    output_name = options.get("workspace_output")
    profile = options.get("tool_profile")
    allow_tools = profile == "workspace-fs"
    workspace = None
    before_bytes = b""
    before_files = {}
    if allow_tools:
        if not isinstance(workspace_name, str) or not isinstance(output_name, str):
            return 78
        bwrap = _verified_binary(options["bubblewrap"], options["bubblewrap_sha256"])
        in_binding = ctx["bindings"]["inputs"].get(workspace_name, {})
        out_binding = ctx["bindings"]["outputs"].get(output_name, {})
        if in_binding.get("target") != "file" or out_binding.get("source") != "file":
            return 78
        if (
            ctx["contract"]["inputs"][workspace_name]["representation"] != "artifact"
            or ctx["contract"]["inputs"][workspace_name]["format"] != "binary"
            or ctx["contract"]["outputs"][output_name]["representation"] != "artifact"
            or ctx["contract"]["outputs"][output_name]["format"] != "binary"
        ):
            return 78
        source = Path.cwd().joinpath(*PurePosixPath(in_binding["path"]).parts)
        if source.is_symlink() or not source.is_file():
            return 78
        workspace = work / "workspace"
        before_bytes, before_files = _extract_workspace(source, workspace)
    config = {
        "autoupdate": False,
        "share": "disabled",
        "enabled_providers": ["studio"],
        "permission": {"*": "deny"},
        "agent": {
            "step": {
                "mode": "primary",
                "permission": (
                    {"*": "deny", "read": "allow", "write": "allow", "edit": "allow", "glob": "allow", "grep": "allow"}
                    if allow_tools
                    else {"*": "deny"}
                ),
                "steps": 1,
            }
        },
        "provider": {
            "studio": {
                "npm": "@ai-sdk/openai-compatible",
                "name": "Studio loopback",
                "options": {"baseURL": f"http://127.0.0.1:{port}/v1"},
                "models": {model.split("/", 1)[1]: {"name": "Studio model"}},
            }
        },
    }
    if allow_tools:
        config["permission"] = {
            "*": "deny",
            "read": "allow",
            "write": "allow",
            "edit": "allow",
            "glob": "allow",
            "grep": "allow",
        }
    config_path = (workspace / "opencode.json") if workspace else (work / "opencode.json")
    if workspace and config_path.exists():
        return 78
    config_path.write_text(json.dumps(config), encoding="utf-8")
    cwd = workspace if workspace else work
    env = {
        "LANG": "C.UTF-8",
        "PATH": os.defpath,
        "HOME": str(work / "home"),
        "PWD": str(cwd),
        "XDG_CONFIG_HOME": str(work / "config"),
        "XDG_DATA_HOME": str(work / "data"),
        "XDG_STATE_HOME": str(work / "state"),
        "XDG_CACHE_HOME": str(work / "cache"),
        "OPENCODE_TEST_HOME": str(work),
        "OPENCODE_DISABLE_MODELS_FETCH": "true",
        "OPENCODE_DISABLE_DEFAULT_PLUGINS": "true",
        "OPENCODE_DISABLE_AUTOUPDATE": "true",
        "OPENCODE_DISABLE_EXTERNAL_SKILLS": "true",
        "OPENCODE_DISABLE_CLAUDE_CODE": "true",
        "OPENCODE_DISABLE_LSP_DOWNLOAD": "true",
        "OPENCODE_ENABLE_EXA": "false",
    }
    if allow_tools:
        env.update(
            HOME="/tmp/attempt/home",
            PWD="/tmp/attempt/workspace",
            XDG_CONFIG_HOME="/tmp/attempt/config",
            XDG_DATA_HOME="/tmp/attempt/data",
            XDG_STATE_HOME="/tmp/attempt/state",
            XDG_CACHE_HOME="/tmp/attempt/cache",
            OPENCODE_TEST_HOME="/tmp/attempt",
        )
    if allow_tools:
        argv = _sandbox_command(bwrap, binary, work.resolve(strict=True), workspace, model)
        run_cwd = work
    else:
        argv = [str(binary), "run", "--pure", "--format", "json", "--agent", "step", "--model", model, "--title", "Step Studio execution"]
        run_cwd = cwd
    started = time.monotonic()
    with subprocess.Popen(
        argv,
        cwd=run_cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        proc.stdin.write(ctx["prompt"].encode())
        proc.stdin.close()
        output, tool_calls = _events_response(proc.stdout, ctx, allow_tools=allow_tools)
        return_code = proc.wait()
    if allow_tools:
        config_path.unlink(missing_ok=True)
    if return_code or len(output) > LIMIT:
        return 78
    try:
        answer = json.loads(output)
    except (UnicodeError, json.JSONDecodeError):
        return 78
    if not isinstance(answer, dict) or not isinstance(answer.get("result"), str) or not isinstance(answer.get("outputs"), dict):
        return 78
    if allow_tools:
        output_name = options["workspace_output"]
        out_binding = ctx["bindings"]["outputs"][output_name]
        target = Path.cwd().joinpath(*PurePosixPath(out_binding["path"]).parts)
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        final_files = _workspace_files(workspace)
        archive_bytes = _archive(final_files)
        if len(archive_bytes) > MAX_WORKSPACE_BYTES:
            return 78
        with target.open("xb") as stream:
            stream.write(archive_bytes)
        answer["outputs"][output_name] = {"staged_file": True}
        answer["agent_evidence"] = {
            "adapter_version": options.get("adapter_version", "opencode-adapter:1"),
            "tool_calls": tool_calls,
            "duration_s": round(time.monotonic() - started, 3),
            "modified_files": sorted(
                name for name in set(before_files) | set(final_files)
                if before_files.get(name) != final_files.get(name)
            ),
            "workspace_digest_before": digest(before_bytes),
            "workspace_digest_after": digest(archive_bytes),
        }
    sys.stdout.buffer.write(json.dumps(answer, separators=(",", ":"), sort_keys=True, allow_nan=False).encode())
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(json.load(sys.stdin)))
    except (OSError, ValueError, TypeError, KeyError):
        sys.exit(78)
