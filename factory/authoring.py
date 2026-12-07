"""Local Studio authoring. Only the operator CLI calls approve()."""

import ast
import inspect
from dataclasses import replace
from io import BytesIO
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory

from studio.domain import definition
from studio.implementations import Implementation
from studio.wire import LIMIT, Problem, canonical, digest, need, parse

from .packages import MAX_FILES, _archive_files, _validate, archive_bytes, write_manifest

HASH = r"sha256:[a-f0-9]{64}"
SOURCE_PATH = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*(/[a-zA-Z0-9_][a-zA-Z0-9_.-]*)*")


def authoring_root(data):
    return Path(data) / "authoring"


def _path(data, category, key):
    need(isinstance(key, str) and re.fullmatch(HASH, key), "digest", "expected a SHA-256 digest")
    return authoring_root(data) / category / key[7:]


def put(data, category, key, content):
    target = _path(data, category, key)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent) as staged:
        staged.write(content)
        staged.flush()
        os.fsync(staged.fileno())
        try:
            os.link(staged.name, target)
        except FileExistsError:
            need(target.read_bytes() == content, "digest", "immutable content already differs", "CONFLICT")
        fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def get(data, category, key, *, required=True):
    path = _path(data, category, key)
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        need(not required, "digest", "snapshot or package was not found", "NOT_FOUND")
        return None
    if category != "approvals":
        need(digest(content) == key, "digest", "stored content has changed", "CONFLICT")
    return content


def inspect_archive(content):
    return _validate(_archive_files(BytesIO(content)))


def import_archive(data, content):
    manifest, files = inspect_archive(content)
    key = digest(content)
    put(data, "packages", key, content)
    return package_info(key, manifest, files)


def package_info(key, manifest, files):
    definition_value = parse(files["definition.json"])
    author_files, entry = authoring_files(files)
    return {
        "archive": key,
        "definition": definition_value,
        "package_digest": manifest["package_digest"],
        "dependencies": manifest["identity"].get("dependencies", []),
        "files": sorted(files),
        "authoring_files": sorted(author_files),
        "entry": entry,
    }


def authoring_files(files):
    layout = files.get("authoring-layout.json")
    metadata = parse(layout) if layout else {}
    need(isinstance(metadata, dict)
         and (metadata.get("entry") is None or isinstance(metadata["entry"], str)),
         "package.authoring", "invalid authoring layout")
    if layout and "source_prefix" not in metadata:
        return {name.removeprefix("authoring/"): value for name, value in files.items()
                if name.startswith("authoring/")}, metadata.get("entry")
    sources = {name.removeprefix("author-source-files/"): value for name, value in files.items()
               if name.startswith("author-source-files/")}
    support = {name.removeprefix("support/"): value for name, value in files.items()
               if name.startswith("support/")}
    generated = {"author-source.py", "authoring-layout.json", "definition.json", "implementation.py",
                 "registry.json", "package-manifest.json"}
    extras = {name: content for name, content in files.items()
              if name not in generated and not name.startswith(("support/", "author-source-files/"))}
    if layout:
        prefix = metadata["source_prefix"]
        entries = metadata.get("synthetic", [])
        need(isinstance(prefix, str) and (not prefix or prefix.endswith("/") and SOURCE_PATH.fullmatch(prefix[:-1]))
             and isinstance(entries, list) and all(isinstance(name, str) for name in entries),
             "package.authoring", "invalid authoring source layout")
        synthetic = set(entries)
        return {**extras, **support, **{prefix + name: value for name, value in sources.items()
                              if name not in synthetic}}, metadata.get("entry")
    main = files.get("author-source.py")
    candidates = [name for name, value in sources.items() if value == main]
    entry = candidates[0] if len(candidates) == 1 else None
    # Older SDK packages store executable source and project support separately.
    # Transform CSV and other src-layout projects carry the entry in pyproject.
    if support.get("pyproject.toml") and entry:
        import tomllib
        try:
            project = tomllib.loads(support["pyproject.toml"].decode())
        except (ValueError, UnicodeError):
            project = {}
        if project.get("tool", {}).get("factory", {}).get("entry") == "src/" + entry:
            sources = {"src/" + name: value for name, value in sources.items()}
            entry = "src/" + entry
    if main is not None and entry is None:
        entry = "author-source.py"
        sources[entry] = main
    if entry and "/" not in entry and sources.get("__init__.py") == b"":
        sources.pop("__init__.py", None)
    return {**extras, **support, **sources}, entry


def analyze(source):
    need(isinstance(source, str) and len(source.encode()) <= 131072,
         "source", "entry source must be UTF-8 text up to 128 KiB")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise Problem("source", f"invalid Python syntax at line {getattr(exc, 'lineno', None) or 1}") from exc
    functions = [item for item in tree.body if isinstance(item, ast.FunctionDef)]
    decorated = [item for item in functions if any(
        isinstance(decorator, ast.Call)
        and (getattr(decorator.func, "id", None) == "step" or getattr(decorator.func, "attr", None) == "step")
        for decorator in item.decorator_list
    )]
    need(len(decorated) == 1, "source", "declare one synchronous @step function in the entry file")
    function = decorated[0]
    args = function.args.args + function.args.kwonlyargs
    return {
        "function": function.name,
        "inputs": [{"name": arg.arg, "type": ast.unparse(arg.annotation) if arg.annotation else "declared by SDK"}
                   for arg in args],
        "output": ast.unparse(function.returns) if function.returns else "declared by SDK",
    }


def snapshot_files(data, value):
    files = {}
    if value["base"]:
        _, archive_files = inspect_archive(get(data, "packages", value["base"]))
        files, _ = authoring_files(archive_files)
    for name, content in value["edits"].items():
        need(SOURCE_PATH.fullmatch(name) and len(name) <= 512
             and all(len(part) <= 128 and part != "__pycache__" for part in name.split("/")),
             "source.files", "use relative authoring file names without hidden directories")
        if content is None:
            files.pop(name, None)
        else:
            need(isinstance(content, str), "source.files", "edits must be UTF-8 text")
            files[name] = content.encode()
    need(len(files) <= MAX_FILES - 16, "source.files", "too many authoring files")
    for name in files:
        need(SOURCE_PATH.fullmatch(name), "source.files", "unsupported authoring path")
        need(not any(parent.as_posix() in files for parent in Path(name).parents),
             "source.files", "a file cannot also be a directory")
    return files


def stage(data, value):
    need(isinstance(value, dict) and set(value) == {"entry", "edits", "base"}
         and isinstance(value["edits"], dict) and len(value["edits"]) <= MAX_FILES
         and isinstance(value["entry"], str) and value["entry"].endswith(".py"),
         "source", "entry, file edits and optional package digest are required")
    files = snapshot_files(data, value)
    need(value["entry"] in files, "source.entry", "entry file is missing")
    try:
        preview = analyze(files[value["entry"]].decode())
    except UnicodeError as exc:
        raise Problem("source.entry", "entry file must be UTF-8") from exc
    encoded = canonical(value)
    need(len(encoded) <= LIMIT, "source", "source edits exceed the request limit")
    key = digest(encoded)
    put(data, "snapshots", key, encoded)
    return {"snapshot": key, "preview": preview}


def approved(data, key, *, required=True):
    content = get(data, "approvals", key, required=required)
    if content is None:
        return None
    return parse(content)["archive"]


def script_registration(files):
    from .builder import StepDraft

    doc = definition(parse(files["definition.json"]))
    impl = doc.value()["implementation"]
    if impl["type"] != "script":
        return None
    record = parse(files["registry.json"])[impl["script_ref"]]
    runtime = record.get("options", {}).get("factory_runtime")
    if runtime:
        from .runtime_identity import runtime_identity
        need(isinstance(runtime, dict) and isinstance(runtime.get("dependencies"), list),
             "package.runtime_identity", "invalid SDK environment")
        try:
            current = runtime_identity(runtime["dependencies"])
        except RuntimeError as exc:
            raise Problem("package.runtime_identity", "provision the exact Python dependencies",
                          "IMPLEMENTATION_CHANGED") from exc
        need(runtime == current, "package.runtime_identity",
             "published Python environment has changed", "IMPLEMENTATION_CHANGED")
    need(record["entry"] == "implementation.py" and record["kind"] == "script", "package.registry",
         "expected the SDK script registration and entry point")
    return StepDraft(document=doc, implementation_entry=files[record["entry"]], implementation_spec=record)


def approve(data, key):
    """Operator entry point. Review the exact digest before invoking this command."""
    from .cli import _install_registration, _load
    from .builder import build, _module_layout

    previous = approved(data, key, required=False)
    if previous:
        manifest, files = inspect_archive(get(data, "packages", previous))
        archive = previous
    elif (source := get(data, "snapshots", key, required=False)) is None:
        archive = key
        manifest, files = inspect_archive(get(data, "packages", archive))
    else:
        request = parse(source)
        snapshot = snapshot_files(data, request)
        with TemporaryDirectory(prefix="factory-authorize-") as directory:
            root = Path(directory)
            project = root / "source"
            for name, content in snapshot.items():
                target = project / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            component = _load(project / request["entry"])
            config = getattr(component, "__factory_step__", None)
            need(config is not None, "source", "expected a deterministic SDK Step")
            entry = Path(inspect.getsourcefile(component)).resolve()
            need(entry == project / request["entry"], "source.entry", "entry point escaped the snapshot")
            source_root, _ = _module_layout(entry)
            if config.get("source_root") is not None:
                source_root = (entry.parent / config["source_root"]).resolve()
            support_root = entry.parent if config.get("source_root") is None else source_root
            if config.get("support_root") is not None:
                support_root = (entry.parent / config["support_root"]).resolve()
            need(source_root.is_relative_to(project) and support_root.is_relative_to(project),
                 "source", "source and support roots must be inside the authorized snapshot")
            built = build(component)
            need(built.implementation_spec is not None, "source", "expected a deterministic SDK Step")
            need(all((project / name).read_bytes() == content for name, content in snapshot.items()),
                 "source", "source files changed during build", "CONFLICT")
            prefix = source_root.relative_to(project)
            need(built.source == snapshot[request["entry"]]
                 and all(snapshot.get((prefix / name).as_posix()) == content
                         or (name.endswith("__init__.py") and not content
                             and (prefix / name).as_posix() not in snapshot)
                         for name, content in built.source_files.items()),
                 "source", "executable modules must belong to the authorized snapshot", "CONFLICT")
            # Different drafts of a version can be tested before publication. The
            # canonical component version itself still admits only one publication.
            value = built.definition
            name = "factory.studio.s" + key[7:]
            value["implementation"]["script_ref"] = name
            built = replace(built, document=definition(value))
            package = built.write(root / "package")
            for filename, content in snapshot.items():
                path = package / "authoring" / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            (package / "authoring-layout.json").write_bytes(canonical({"entry": request["entry"]}))
            spec = built.implementation_spec
            implementation = Implementation("script", built.implementation_entry, (),
                                            tuple(spec["logs"]), canonical(spec["options"]), tuple(spec["metrics"]))
            write_manifest(built, package, {"kind": "script", "id": name, "digest": implementation.digest})
            manifest, content = archive_bytes(package)
            archive = digest(content)
            put(data, "packages", archive, content)
            _, files = inspect_archive(content)
    registration = script_registration(files)
    if registration:
        _install_registration(registration, authoring_root(data) / "implementations.json")
    put(data, "approvals", key, canonical({"archive": archive}))
    return package_info(archive, manifest, files)
