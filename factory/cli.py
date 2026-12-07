"""Small local development CLI; publication is an operator-only action."""

import argparse
from contextlib import contextmanager
from dataclasses import replace
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
from tempfile import TemporaryDirectory

from studio.runner import StepRunner
from studio.domain import definition as build_definition
from studio.wire import Problem, ROOT, canonical, digest, need, parse

from .builder import StepDraft, build, _module_layout, _support_files
from .packages import archive_bytes, export_package, import_package, read_package, write_manifest
from .testing import _merged_manifest, run_step


def _load(path, selected=None):
    source = Path(path).resolve(strict=True)
    sys.path.insert(0, str(ROOT))
    root, relative = _module_layout(source)
    package_name = "factory_author_" + digest(str(root).encode() + b"\0" + source.read_bytes())[7:]
    for name in tuple(sys.modules):
        if name == package_name or name.startswith(package_name + "."):
            sys.modules.pop(name, None)
    package = types.ModuleType(package_name)
    package.__path__ = [str(root)]
    package.__package__ = package_name
    sys.modules[package_name] = package
    module_name = package_name + "." + str(Path(relative).with_suffix("")).replace(os.sep, ".")
    spec = importlib.util.spec_from_file_location(module_name, source)
    need(spec is not None and spec.loader is not None, "source", "could not load Python source")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    author_paths = [str(source.parent), str(root)]
    for author_path in reversed(author_paths):
        if author_path not in sys.path:
            sys.path.insert(0, author_path)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise Problem("source", f"authoring module could not be imported ({type(exc).__name__})") from exc
    finally:
        for author_path in author_paths:
            if author_path in sys.path:
                sys.path.remove(author_path)
    choices = []
    for name, value in vars(module).items():
        if isinstance(value, StepDraft) or (callable(value) and hasattr(value, "__factory_step__")):
            choices.append((name, value))
    if selected:
        choices = [item for item in choices if item[0] == selected or getattr(item[1], "__name__", None) == selected]
    need(len(choices) == 1, "component", "source must define exactly one authored Step; use --component to select one")
    return choices[0][1]


def _json_file(path, default):
    if path is None:
        return default
    return parse(Path(path).read_bytes())


def _print(value):
    encoded = canonical(value) + b"\n"
    stream = getattr(sys.stdout, "buffer", None)
    if stream is None:
        sys.stdout.write(encoded.decode("utf-8"))
    else:
        stream.write(encoded)


def _inspect(built):
    d = built.definition
    return {
        "component_ref": built.ref,
        "strategy": d["implementation"]["type"],
        "inputs": {name: {"type": p["type"], "required": p["required"]} for name, p in d["contract"]["inputs"].items()},
        "parameters": d["contract"]["parameters"],
        "outputs": {name: {"type": p["type"], "representation": p["representation"], "format": p["format"]} for name, p in d["contract"]["outputs"].items()},
        "results": d["contract"]["results"],
        "bindings": d["bindings"],
        "policy": d["policy"],
        "implementation_ref": d["implementation"],
    }


def _install_registration(built, registry_path):
    if not built.implementation_spec:
        return None
    registry = Path(registry_path).resolve()
    registry.parent.mkdir(parents=True, exist_ok=True)
    lock_path = registry.with_name(registry.name + ".lock")
    name = built.definition["implementation"]["script_ref"]
    package_id = digest(name.encode())[7:]
    relative_entry = f"factory-implementations/{package_id}/implementation.py"
    spec = dict(built.implementation_spec)
    spec["entry"] = relative_entry
    lock_path.touch(mode=0o600, exist_ok=True)
    with lock_path.open("r+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        manifest = parse(registry.read_bytes()) if registry.is_file() else {}
        need(isinstance(manifest, dict), "registry", "operator registry must be an object")
        existing = manifest.get(name)
        destination = (registry.parent / relative_entry).resolve()
        need(destination.is_relative_to(registry.parent.resolve()), "registry", "package path escaped registry directory")
        if existing is not None:
            need(existing == spec and destination.is_file() and destination.read_bytes() == built.implementation_entry, "registry." + name, "published implementation identity is immutable", "CONFLICT")
            return registry

        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        need(not destination.is_symlink(), "registry.entry", "symbolic link rejected")
        temporary_entry = destination.with_name(destination.name + ".tmp")
        need(not temporary_entry.exists(), "registry.entry", "stale package staging file exists")
        temporary_entry.write_bytes(built.implementation_entry)
        os.chmod(temporary_entry, 0o600)
        os.replace(temporary_entry, destination)
        manifest[name] = spec
        encoded = canonical(manifest) + b"\n"
        with tempfile.NamedTemporaryFile(dir=registry.parent, prefix=registry.name + ".", delete=False) as stream:
            temporary_manifest = Path(stream.name)
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary_manifest, 0o600)
        os.replace(temporary_manifest, registry)
        directory_fd = os.open(registry.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        return registry


@contextmanager
def _resolved_component(built, external_manifest):
    """Resolve author-generated and operator-installed implementations identically."""
    with tempfile.TemporaryDirectory(prefix="factory-step-resolve-") as temp:
        root = Path(temp)
        manifests = []
        if external_manifest:
            manifests.append(Path(external_manifest))
        if built.implementation_spec:
            package = root / "package"
            built.write(package)
            manifests.append(package / "registry.json")
        if len(manifests) > 1:
            manifest = _merged_manifest(manifests, root / "implementations.json")
        else:
            manifest = manifests[0] if manifests else None
        runner = StepRunner(root / "state", implementation_manifest=manifest, automatic=False)
        try:
            runner.registry.validate(built.definition)
            yield runner
        finally:
            runner.close()


def _command(args):
    if args.action == "authorize":
        from .authoring import approve

        _print(approve(args.data, args.digest))
        return
    if args.action == "import":
        target = import_package(args.source, args.output)
        manifest, _ = read_package(target)
        _print({"imported": True, "trusted": False, "directory": str(target.resolve()), "package_digest": manifest["package_digest"]})
        return
    if args.action == "inspect-package":
        manifest, _ = read_package(args.source)
        _print(manifest)
        return
    if args.action == "test-package":
        from .authoring import inspect_archive, script_registration

        content = Path(args.source).read_bytes()
        need(digest(content) == args.digest, "package", "reviewed archive digest does not match", "CONFLICT")
        manifest, files = inspect_archive(content)
        built = script_registration(files)
        if built is None:
            built = StepDraft(build_definition(parse(files["definition.json"])))
        with _resolved_component(built, args.implementations) as runner:
            need(runner.implementations.reference(built.definition["implementation"])
                 == manifest["identity"]["implementation_ref"], "package", "implementation identity changed",
                 "IMPLEMENTATION_CHANGED")
        fixture = _json_file(args.fixture, {"inputs": {}, "parameters": {}})
        result = run_step(built, inputs=fixture["inputs"], parameters=fixture["parameters"],
                          implementation_manifest=args.implementations)
        _print({"status": result.status, "result": result.result, "outputs": result.outputs,
                "error": result.error, "package_digest": manifest["package_digest"]})
        return
    if args.action == "publish-package":
        manifest, files = read_package(args.source)
        source_path = Path(args.source)
        if source_path.is_dir():
            _, package_archive = archive_bytes(source_path)
        else:
            package_archive = source_path.read_bytes()
        definition_value = parse(files["definition.json"])
        implementation = definition_value["implementation"]
        installed = None
        if implementation["type"] == "script":
            from .runtime_identity import runtime_identity

            published_runtime = manifest["identity"].get("runtime_identity")
            dependencies = published_runtime.get("dependencies", []) if isinstance(published_runtime, dict) else []
            need(
                published_runtime == runtime_identity(dependencies),
                "package.runtime_identity",
                "package requires a different pinned SDK runtime",
                "IMPLEMENTATION_CHANGED",
            )
            package_registry = parse(files["registry.json"])
            spec = package_registry[implementation["script_ref"]]
            draft = StepDraft(
                document=build_definition(definition_value),
                source=files.get("author-source.py"),
                implementation_entry=files[spec["entry"]],
                implementation_spec=spec,
            )
            installed = _install_registration(draft, args.registry)
        selected_registry = installed or args.implementations
        runner = StepRunner(args.data, implementation_manifest=selected_registry, automatic=False)
        try:
            current = runner.implementations.reference(implementation)
            need(
                current == manifest["identity"]["implementation_ref"],
                "package.implementation_ref",
                "operator registry does not match the package's pinned implementation",
                "IMPLEMENTATION_CHANGED",
            )
            ref = runner.registry.publish(
                definition_value,
                package={"package_digest": manifest["package_digest"], "bytes": package_archive},
            )
        finally:
            runner.close()
        _print({"published": True, "component_ref": ref, "package_digest": manifest["package_digest"], "operator_registry": str(selected_registry) if selected_registry else None, "data": str(Path(args.data).resolve())})
        return
    if args.action == "export-published":
        runner = StepRunner(args.data, implementation_manifest=args.implementations, automatic=False)
        try:
            matches = [item["ref"] for item in runner.registry.catalog()
                       if item["ref"]["id"] == args.id and item["ref"]["version"] == args.version]
            need(len(matches) == 1, "component_ref", "published component version was not found", "NOT_FOUND")
            info, content = runner.registry.package(matches[0])
        finally:
            runner.close()
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=target.name + ".", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        _print({"exported": True, "archive": str(target.resolve()), **info})
        return
    component = _load(args.source, getattr(args, "component", None))
    built = build(component)
    if isinstance(component, StepDraft) and built.source is None and args.action in {"build", "export", "publish"}:
        source = Path(args.source).resolve()
        built = replace(built, source=source.read_bytes(),
                        source_files={source.name: source.read_bytes()},
                        support_files=_support_files(source.parent),
                        authoring_layout={"entry": source.name, "source_prefix": ""})
    if args.action == "validate":
        with _resolved_component(built, args.implementations):
            _print({"valid": True, **_inspect(built)})
    elif args.action == "inspect":
        _print(_inspect(built))
    elif args.action == "build":
        with _resolved_component(built, args.implementations) as runner:
            target = built.write(args.output)
            package_manifest = write_manifest(
                built,
                target,
                runner.implementations.reference(built.definition["implementation"]),
            )
            _print({"built": True, "directory": str(target.resolve()), "definition": str((target / "definition.json").resolve()), "implementation": str((target / "implementation.py").resolve()) if built.implementation_entry else None, "registry_fragment": str((target / "registry.json").resolve()) if built.implementation_entry else None})
    elif args.action == "export":
        with _resolved_component(built, args.implementations) as runner, TemporaryDirectory(prefix="factory-step-export-") as temp:
            package_dir = built.write(Path(temp) / "package")
            write_manifest(
                built,
                package_dir,
                runner.implementations.reference(built.definition["implementation"]),
            )
            manifest = export_package(package_dir, args.output)
            _print({"exported": True, "archive": str(Path(args.output).resolve()), "package_digest": manifest["package_digest"]})
    elif args.action == "test":
        fixture = _json_file(args.fixture, {"inputs": {}, "parameters": {}})
        response = None
        if args.signal_result:
            response = {"result": args.signal_result, "fields": _json_file(args.signal_fields, {})}
        with _resolved_component(built, args.implementations):
            result = run_step(
                built,
                inputs=fixture["inputs"],
                parameters=fixture["parameters"],
                human_response=response,
                implementation_manifest=args.implementations,
                data=args.data,
                timeout=args.timeout,
                scenario=args.scenario,
                cancel_after=args.cancel_after,
            )
        _print({"execution_id": result.execution["id"], "status": result.status, "result": result.result, "outputs": result.outputs, "error": result.error, "evidence": result.evidence, "events": list(result.events)})
    elif args.action == "publish":
        with _resolved_component(built, args.implementations) as source_runner, TemporaryDirectory(prefix="factory-step-publish-") as temp:
            package_dir = built.write(Path(temp) / "package")
            package_manifest = write_manifest(
                built,
                package_dir,
                source_runner.implementations.reference(built.definition["implementation"]),
            )
            _, package_archive = archive_bytes(package_dir)
            registration = _install_registration(built, args.registry)
        registry = registration or args.implementations
        runner = StepRunner(args.data, implementation_manifest=registry, automatic=False)
        try:
            current = runner.implementations.reference(built.definition["implementation"])
            need(current == package_manifest["identity"]["implementation_ref"],
                 "package.implementation_ref", "operator registry differs from built package", "IMPLEMENTATION_CHANGED")
            ref = runner.registry.publish(
                built.definition,
                package={"package_digest": package_manifest["package_digest"], "bytes": package_archive},
            )
        finally:
            runner.close()
        _print({"published": True, "component_ref": ref, "implementation_ref": built.implementation_spec, "operator_registry": str(registry) if registry else None, "data": str(Path(args.data).resolve())})


def main(argv=None):
    parser = argparse.ArgumentParser(prog="factory", description="Author and run Steps through the Dark Factory local runtime")
    sub = parser.add_subparsers(dest="root_command", required=True)
    step_parser = sub.add_parser("step", help="Step development lifecycle")
    actions = step_parser.add_subparsers(dest="action", required=True)
    command = actions.add_parser("authorize", help="build a reviewed Studio snapshot or authorize an exact imported archive")
    command.add_argument("digest")
    command.add_argument("--data", default=".studio")
    command.set_defaults(handler=_command)
    for action in ("validate", "inspect"):
        command = actions.add_parser(action)
        command.add_argument("source")
        command.add_argument("--component")
        command.add_argument("--implementations")
        command.set_defaults(handler=_command)
    command = actions.add_parser("export")
    command.add_argument("source")
    command.add_argument("--component")
    command.add_argument("--implementations")
    command.add_argument("--output", required=True)
    command.set_defaults(handler=_command)
    command = actions.add_parser("import")
    command.add_argument("source")
    command.add_argument("--output", required=True)
    command.set_defaults(handler=_command)
    command = actions.add_parser("inspect-package")
    command.add_argument("source")
    command.set_defaults(handler=_command)
    command = actions.add_parser("test-package", help="test an archive explicitly trusted by its SHA-256")
    command.add_argument("source")
    command.add_argument("--digest", required=True)
    command.add_argument("--fixture")
    command.add_argument("--implementations")
    command.set_defaults(handler=_command)
    command = actions.add_parser("export-published")
    command.add_argument("--id", required=True)
    command.add_argument("--version", required=True)
    command.add_argument("--data", default=".studio")
    command.add_argument("--implementations")
    command.add_argument("--output", required=True)
    command.set_defaults(handler=_command)
    command = actions.add_parser("publish-package")
    command.add_argument("source")
    command.add_argument("--implementations")
    command.add_argument("--registry", default=".factory/implementations.json")
    command.add_argument("--data", default=".studio")
    command.set_defaults(handler=_command)
    command = actions.add_parser("build")
    command.add_argument("source")
    command.add_argument("--component")
    command.add_argument("--output", required=True)
    command.add_argument("--implementations")
    command.set_defaults(handler=_command)
    command = actions.add_parser("test")
    command.add_argument("source")
    command.add_argument("--component")
    command.add_argument("--fixture")
    command.add_argument("--implementations")
    command.add_argument("--data")
    command.add_argument("--timeout", type=float, default=30)
    command.add_argument("--cancel-after", type=float)
    command.add_argument("--scenario", choices=("normal", "missing_output", "retry_once", "heartbeat_loss", "hang", "no_progress", "unknown_effect", "script_error"), default="normal")
    command.add_argument("--signal-result")
    command.add_argument("--signal-fields")
    command.set_defaults(handler=_command)
    command = actions.add_parser("publish")
    command.add_argument("source")
    command.add_argument("--component")
    command.add_argument("--registry", default=".factory/implementations.json")
    command.add_argument("--data", default=".studio")
    command.add_argument("--implementations")
    command.set_defaults(handler=_command)
    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except Problem as exc:
        _print({"error": exc.public()})
        raise SystemExit(2) from None

