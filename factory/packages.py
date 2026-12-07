"""Deterministic, integrity-checked local Step Package archives.

Import verifies content and contracts but never registers code for execution.
"""
import os
from pathlib import Path, PurePosixPath
import tempfile
import zipfile

from studio.domain import definition
from studio.wire import Problem, canonical, digest, need, parse


FORMAT = "dark-factory-step-package"
PACKAGE_VERSION = 1
MAX_FILES = 256
MAX_FILE_SIZE = 16 * 1024 * 1024
MAX_PACKAGE_SIZE = 64 * 1024 * 1024
MANIFEST = "package-manifest.json"


def _member(name):
    parts = name.split("/") if isinstance(name, str) else ()
    need(
        isinstance(name, str)
        and name
        and "\\" not in name
        and "\x00" not in name
        and not name.startswith("/")
        and all(part not in ("", ".", "..") for part in parts),
        "package.files",
        "unsafe package path",
    )
    return name


def _file_entries(directory):
    root = Path(directory)
    entries = {}
    for current, dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        need(not base.is_symlink(), "package.files", "symbolic links are not allowed")
        dirs.sort()
        names.sort()
        for name in dirs:
            need(not (base / name).is_symlink(), "package.files", "symbolic links are not allowed")
        for name in names:
            path = base / name
            need(not path.is_symlink() and path.is_file(), "package.files", "only regular files are allowed")
            relative = path.relative_to(root).as_posix()
            _member(relative)
            if relative == MANIFEST:
                continue
            size = path.stat().st_size
            need(size <= MAX_FILE_SIZE, "package.files", "package file exceeds size limit")
            entries[relative] = path.read_bytes()
            need(sum(map(len, entries.values())) <= MAX_PACKAGE_SIZE, "package.files", "package exceeds size limit")
    need(0 < len(entries) <= MAX_FILES, "package.files", "invalid number of package files")
    return entries


def _identity(built, implementation_ref, files):
    need(
        isinstance(implementation_ref, dict)
        and set(implementation_ref) == {"kind", "id", "digest"}
        and all(isinstance(implementation_ref.get(key), str) for key in ("kind", "id", "digest")),
        "package.implementation_ref",
        "resolved implementation identity required",
    )
    definition_value = built.definition
    runtime = (
        built.implementation_spec.get("options", {}).get("factory_runtime")
        if built.implementation_spec
        else None
    )
    artifact_requirements = []
    for direction in ("inputs", "outputs"):
        for name, port in definition_value["contract"][direction].items():
            if port["representation"] == "artifact":
                artifact_requirements.append(
                    {
                        "direction": direction,
                        "name": name,
                        "semantic_type": port["type"],
                        "format": port["format"],
                        "cardinality": port.get("cardinality", "single"),
                    }
                )
    return {
        "component_ref": built.ref,
        "definition_digest": built.ref["digest"],
        "implementation_ref": dict(implementation_ref),
        "entry_point": (
            built.implementation_spec.get("entry")
            if built.implementation_spec
            else None
        ),
        "runtime_identity": runtime,
        "runtime_requirements": {
            "python": runtime.get("python"),
            "packages": runtime.get("packages", {}),
        } if runtime else None,
        "sdk_compatibility": {
            "version": runtime.get("version"),
            "runtime_digest": runtime.get("digest"),
        } if runtime else None,
        "dependencies": runtime.get("dependencies", []) if runtime else [],
        "tests": sorted(name for name in files if name.startswith("support/tests/")),
        "fixtures": sorted(name for name in files if name.startswith("support/fixtures/")),
        "documentation": sorted(name for name in files if name.lower().endswith(".md")),
        "dependency_lock": next(
            (name for name in ("support/dependency.lock", "support/requirements.lock") if name in files),
            None,
        ),
        "artifact_requirements": artifact_requirements,
        "external_implementation": implementation_ref if impl_type(definition_value) == "agent" else None,
        "format": FORMAT,
        "package_version": PACKAGE_VERSION,
        "component_version": definition_value["version"],
    }


def impl_type(definition_value):
    return definition_value["implementation"]["type"]


def write_manifest(built, directory, implementation_ref):
    root = Path(directory)
    files = _file_entries(root)
    payload = {
        "identity": _identity(built, implementation_ref, files),
        "files": {
            name: {"sha256": digest(data), "size": len(data)}
            for name, data in sorted(files.items())
        },
    }
    payload["package_digest"] = digest(canonical(payload))
    (root / MANIFEST).write_bytes(canonical(payload) + b"\n")
    return payload


def archive_bytes(directory):
    root = Path(directory)
    payload, files = read_package(root, allow_directory_without_manifest=False)
    from io import BytesIO

    stream = BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, data in sorted({**files, MANIFEST: (root / MANIFEST).read_bytes()}.items()):
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_STORED
            archive.writestr(info, data)
    return payload, stream.getvalue()


def package_definition(value, implementations, *, authoring=None):
    """Create a package for a visual definition using operator-trusted code only."""
    from tempfile import TemporaryDirectory

    from .builder import StepDraft

    document = definition(value)
    implementation = value["implementation"]
    entry = implementations.select(implementation)
    spec = None
    source = None
    if implementation["type"] == "script":
        need(entry is not None, "package.implementation", "trusted script registration required")
        spec = {
            "kind": entry.kind,
            "entry": "implementation.py",
            "logs": list(entry.logs),
            "metrics": list(entry.metrics),
            "options": parse(entry.options),
        }
        source = entry.source
    built = StepDraft(document=document, implementation_entry=source, implementation_spec=spec)
    with TemporaryDirectory(prefix="step-definition-package-") as temp:
        directory = built.write(Path(temp) / "package")
        if authoring is not None:
            from .authoring import authoring_files

            files, entry = authoring_files(authoring)
            for filename, content in files.items():
                path = directory / "authoring" / _member(filename)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            (directory / "authoring-layout.json").write_bytes(canonical({"entry": entry}))
        implementation_ref = implementations.reference(implementation)
        manifest = write_manifest(built, directory, implementation_ref)
        _payload, content = archive_bytes(directory)
    return {"package_digest": manifest["package_digest"], "bytes": content}


def export_package(directory, destination):
    payload, content = archive_bytes(directory)
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=target.name + ".", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, target)
    return payload


def _archive_files(path):
    files = {}
    total = 0
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            need(1 <= len(infos) <= MAX_FILES + 1, "package.files", "invalid archive entry count")
            names = set()
            for info in infos:
                name = _member(info.filename)
                need(not info.is_dir() and name not in names, "package.files", "duplicate or directory archive entry")
                names.add(name)
                mode = info.external_attr >> 16
                need((mode & 0o170000) != 0o120000, "package.files", "symbolic links are not allowed")
                need(not info.flag_bits & 1, "package.files", "encrypted packages are not supported")
                need(info.file_size <= MAX_FILE_SIZE, "package.files", "package file exceeds size limit")
                total += info.file_size
                need(total <= MAX_PACKAGE_SIZE, "package.files", "package exceeds size limit")
                files[name] = archive.read(info)
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise Problem("package", "invalid Step Package archive") from exc
    return files


def _validate(files):
    need(MANIFEST in files, "package.manifest", "package manifest missing")
    manifest = parse(files[MANIFEST])
    need(
        isinstance(manifest, dict)
        and set(manifest) == {"identity", "files", "package_digest"},
        "package.manifest",
        "invalid package manifest fields",
    )
    unsigned = {key: manifest[key] for key in ("identity", "files")}
    need(
        manifest["package_digest"] == digest(canonical(unsigned)),
        "package.package_digest",
        "package identity checksum mismatch",
    )
    identity = manifest["identity"]
    need(
        isinstance(identity, dict)
        and identity.get("format") == FORMAT
        and identity.get("package_version") == PACKAGE_VERSION,
        "package.identity",
        "unsupported Step Package format or version",
    )
    declared = manifest["files"]
    need(isinstance(declared, dict) and set(files) - {MANIFEST} == set(declared), "package.files", "file inventory mismatch")
    for name, data in files.items():
        if name == MANIFEST:
            continue
        _member(name)
        need(isinstance(declared[name], dict) and set(declared[name]) == {"sha256", "size"}, "package.files", "invalid file record")
        need(
            declared[name]["size"] == len(data) and declared[name]["sha256"] == digest(data),
            "package.files." + name,
            "package file digest mismatch",
        )
    need("definition.json" in files, "package.definition", "definition missing")
    d = definition(parse(files["definition.json"]))
    need(identity.get("component_ref") == d.ref, "package.component_ref", "component identity mismatch")
    need(identity.get("definition_digest") == d.ref["digest"], "package.definition_digest", "definition digest mismatch")
    impl = d.value()["implementation"]
    ref = identity.get("implementation_ref")
    need(
        isinstance(ref, dict)
        and ref.get("kind") == impl["type"]
        and isinstance(ref.get("id"), str)
        and isinstance(ref.get("digest"), str),
        "package.implementation_ref",
        "implementation identity mismatch",
    )
    if impl["type"] == "script":
        need("registry.json" in files, "package.registry", "script package requires its registration")
        registry = parse(files["registry.json"])
        entry = registry.get(impl["script_ref"])
        need(isinstance(entry, dict), "package.registry", "implementation registration missing")
        entry_path = _member(entry.get("entry", ""))
        need(entry_path in files, "package.registry.entry", "registered entry is absent")
        need(ref["id"] == impl["script_ref"], "package.implementation_ref", "script reference mismatch")
        from studio.implementations import Implementation

        implementation = Implementation(
            entry["kind"],
            files[entry_path],
            tuple(entry.get("models", [])),
            tuple(entry.get("logs", [])),
            canonical(entry.get("options", {})),
            tuple(entry.get("metrics", [])),
        )
        need(ref["digest"] == implementation.digest, "package.implementation_ref", "implementation digest mismatch")
    if impl["type"] == "agent":
        need(ref["id"] == impl["agent"], "package.implementation_ref", "external Agent reference mismatch")
    return manifest, files


def read_package(path, *, allow_directory_without_manifest=False):
    source = Path(path)
    if source.is_dir():
        manifest_path = source / MANIFEST
        if allow_directory_without_manifest and not manifest_path.exists():
            return None, _file_entries(source)
        need(manifest_path.is_file() and not manifest_path.is_symlink(), "package.manifest", "package manifest missing")
        files = _file_entries(source)
        files[MANIFEST] = manifest_path.read_bytes()
    else:
        files = _archive_files(source)
    return _validate(files)


def import_package(source, destination):
    manifest, files = read_package(source)
    target = Path(destination)
    need(not target.is_symlink(), "package.destination", "symbolic link destination rejected")
    if target.exists():
        current, _ = read_package(target)
        need(
            current["package_digest"] == manifest["package_digest"],
            "package.destination",
            "destination already contains a different package",
            "CONFLICT",
        )
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".step-package-", dir=target.parent) as temp:
        staging = Path(temp) / "content"
        staging.mkdir()
        for name, data in files.items():
            relative = PurePosixPath(_member(name))
            path = staging.joinpath(*relative.parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            need(not path.is_symlink(), "package.files", "symbolic link rejected")
            path.write_bytes(data)
        os.replace(staging, target)
    return target
