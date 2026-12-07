"""Adapter from a trusted Python function to the existing worker JSON protocol."""

import base64
from dataclasses import asdict, fields, is_dataclass
from enum import Enum
import io
import importlib.util
import json
import os
from pathlib import Path
from pathlib import PurePosixPath
import signal
import sys
import threading
import types
import typing
from typing import Mapping, get_args, get_origin

from studio.artifacts import local_file
from studio.wire import LIMIT, Problem, canonical, check_tree, need, parse

from .context import StepContext
from .model import StepOutcome


def _jsonable(value):
    if isinstance(value, Enum):
        return _jsonable(value.value)
    if is_dataclass(value) and not isinstance(value, type):
        return _jsonable(asdict(value))
    if isinstance(value, Mapping):
        need(all(isinstance(key, str) for key in value), "outputs", "object keys must be strings")
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if value is None or type(value) in (str, int, float, bool):
        return value
    raise Problem("outputs", f"unsupported returned value {type(value).__name__}")


def _coerce(value, annotation, path):
    if annotation is typing.Any:
        return value
    if get_origin(annotation) is typing.Annotated:
        annotation = get_args(annotation)[0]
    origin, args = get_origin(annotation), get_args(annotation)
    if origin in (typing.Union, types.UnionType):
        alternatives = [item for item in args if item is not type(None)]
        if value is None:
            return None
        if len(alternatives) == 1:
            return _coerce(value, alternatives[0], path)
        return value
    if origin in (list, typing.List) and isinstance(value, list):
        item_type = args[0] if args else typing.Any
        return [_coerce(item, item_type, f"{path}[{index}]") for index, item in enumerate(value)]
    if origin in (dict, typing.Dict) and isinstance(value, dict):
        key_type, value_type = args if len(args) == 2 else (str, typing.Any)
        return {
            _coerce(key, key_type, path + ".<key>"): _coerce(item, value_type, path + ".<value>")
            for key, item in value.items()
        }
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        try:
            return annotation(value)
        except (ValueError, TypeError) as exc:
            raise Problem(path, "value is not a declared Enum member") from exc
    if isinstance(annotation, type) and typing.is_typeddict(annotation) and isinstance(value, dict):
        hints = typing.get_type_hints(annotation, include_extras=True)
        return {key: _coerce(item, hints[key], path + "." + key) if key in hints else item for key, item in value.items()}
    if isinstance(annotation, type) and is_dataclass(annotation) and isinstance(value, dict):
        hints = typing.get_type_hints(annotation, include_extras=True)
        values = {
            field.name: _coerce(value[field.name], hints.get(field.name, field.type), path + "." + field.name)
            for field in fields(annotation)
            if field.name in value
        }
        try:
            return annotation(**values)
        except (TypeError, ValueError) as exc:
            raise Problem(path, "could not construct dataclass from JSON object") from exc
    return value


def _proposal(function_value, private, function_name, argument_map, return_shape, output_names, cancelled):
    request = private["request"]
    kwargs = {}
    for arg_name, port_name in argument_map["inputs"].items():
        if port_name in request["inputs"]:
            kwargs[arg_name] = request["inputs"][port_name]
    for arg_name, port_name in argument_map["parameters"].items():
        if port_name in request["parameters"]:
            kwargs[arg_name] = request["parameters"][port_name]
    try:
        hints = typing.get_type_hints(function_value, include_extras=True)
    except (NameError, TypeError) as exc:
        raise Problem("function.annotations", "runtime could not resolve pinned type annotations") from exc
    for arg_name, value in list(kwargs.items()):
        if arg_name in hints:
            kwargs[arg_name] = _coerce(value, hints[arg_name], "inputs." + argument_map.get("inputs", {}).get(arg_name, argument_map.get("parameters", {}).get(arg_name, arg_name)))
    if argument_map.get("context"):
        kwargs[argument_map["context"]] = StepContext(private, cancelled=cancelled)
    value = function_value(**kwargs)
    if isinstance(value, StepOutcome):
        business, outputs = value.result, value.outputs
    else:
        business = "COMPLETED"
        if return_shape == "none":
            need(value is None, "outputs", "function annotated None must return None")
            outputs = {}
        elif return_shape == "mapping":
            if is_dataclass(value) and not isinstance(value, type):
                outputs = asdict(value)
            else:
                need(isinstance(value, Mapping), "outputs", "structured return must be a mapping or dataclass")
                outputs = dict(value)
        else:
            need(len(output_names) == 1, "outputs", "single return requires exactly one declared output")
            outputs = {output_names[0]: value}

    response = {}
    bindings = private.get("bindings", {}).get("outputs", {})
    for name, item in outputs.items():
        need(isinstance(name, str), "outputs", "output names must be strings")
        binding = bindings.get(name, {"source": "value"})
        field = binding.get("field", name)
        port = private["contract"]["outputs"].get(name, {})
        if binding["source"] == "file" and port.get("representation") == "artifact" and isinstance(item, bytes):
            need(len(item) <= LIMIT, "outputs." + name, "artifact size limit exceeded")
            target = local_file(Path.cwd(), binding["path"], "outputs")
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            target = local_file(Path.cwd(), binding["path"], "outputs")
            with target.open("xb") as artifact:
                artifact.write(item)
            continue
        item = _jsonable(item)
        if binding["source"] == "file" and port.get("format") == "json" and not isinstance(item, str):
            response[field] = canonical(item).decode("utf-8")
        else:
            response[field] = item
    check_tree(response)
    need(isinstance(business, str), "result", "business result must be a string")
    return {"result": business, "outputs": response}


def execute_bundle(bundle_b64, entry_module, function_name, argument_map, return_shape, output_names):
    """Entry called only from a registered, operator-trusted package."""
    private = parse(sys.stdin.buffer.read(LIMIT + 1))
    cancelled = threading.Event()
    previous = signal.getsignal(signal.SIGTERM)

    def request_cancel(_signum, _frame):
        cancelled.set()

    signal.signal(signal.SIGTERM, request_cancel)
    package_root = Path.cwd() / "factory_authored_component"
    added_paths = [str(package_root), str(Path.cwd())]
    loaded = []
    stdout = sys.stdout
    try:
        raw_bundle = base64.b64decode(bundle_b64, validate=True)
        need(len(raw_bundle) <= 5_600_000, "function.source", "pinned source package exceeds size limit")
        bundle = json.loads(raw_bundle)
        need(isinstance(bundle, dict) and 0 < len(bundle) <= 64, "function.source", "invalid pinned source package")
        need(not package_root.exists(), "function.source", "author source staging path already exists")
        package_root.mkdir(mode=0o700)
        total = 0
        for name, encoded in bundle.items():
            relative = PurePosixPath(name) if isinstance(name, str) else PurePosixPath("invalid")
            need(
                isinstance(name, str)
                and name.endswith(".py")
                and not relative.is_absolute()
                and "\\" not in name
                and "\x00" not in name
                and all(part not in ("", ".", "..") for part in relative.parts),
                "function.source",
                "unsafe path in pinned source package",
            )
            content = base64.b64decode(encoded, validate=True)
            total += len(content)
            need(len(content) <= 1_048_576 and total <= 4_194_304, "function.source", "pinned source package exceeds size limit")
            target = package_root.joinpath(*relative.parts)
            need(target.resolve().is_relative_to(package_root.resolve()), "function.source", "pinned source escaped staging")
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            target.write_bytes(content)
        entry = PurePosixPath(entry_module)
        need(
            entry_module in bundle
            and entry.suffix == ".py"
            and not entry.is_absolute()
            and all(part not in ("", ".", "..") for part in entry.parts),
            "function.source",
            "entry module is missing from pinned source package",
        )
        module_file = package_root.joinpath(*entry.parts)
        module_name = "factory_authored_component." + ".".join(entry.with_suffix("").parts)
        sys.path[0:0] = added_paths
        loaded.append(module_name)
        spec = importlib.util.spec_from_file_location(module_name, module_file)
        need(spec is not None and spec.loader is not None, "function.source", "pinned entry module could not be loaded")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        # Author output is intentionally not protocol output. Structured observations use StepContext.
        with io.StringIO() as captured, __import__("contextlib").redirect_stdout(captured):
            spec.loader.exec_module(module)
            function_value = module.__dict__.get(function_name)
            need(callable(function_value), "function", "registered function was not defined")
            proposal = _proposal(
                function_value,
                private,
                function_name,
                argument_map,
                return_shape,
                output_names,
                cancelled.is_set,
            )
        check_tree(proposal)
    except Exception:
        signal.signal(signal.SIGTERM, previous)
        raise SystemExit(1)
    else:
        pass
    finally:
        signal.signal(signal.SIGTERM, previous)
        for name in tuple(sys.modules):
            if name == "factory_authored_component" or name.startswith("factory_authored_component."):
                sys.modules.pop(name, None)
        for added_path in added_paths:
            if added_path in sys.path:
                sys.path.remove(added_path)
    stdout.buffer.write(canonical(proposal))
    stdout.buffer.flush()

