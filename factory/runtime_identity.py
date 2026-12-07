"""Executable SDK and local environment identities.

The SDK identity describes code the worker actually imports.  The supervisor
release identity is deliberately separate: operational changes such as a
runner comment do not invalidate an otherwise compatible published Step.
"""

from importlib import metadata
from pathlib import Path
import sys

from studio.wire import ROOT, canonical, digest, need


def _distribution(name):
    """Hash installed distribution contents, not just its version label."""
    try:
        dist = metadata.distribution(name)
    except metadata.PackageNotFoundError as exc:
        raise RuntimeError(f"pinned dependency is missing: {name}") from exc
    files = {}
    for item in dist.files or ():
        relative = item.as_posix()
        if relative.endswith((".pyc", ".pyo")) or "/__pycache__/" in relative:
            continue
        path = Path(dist.locate_file(item))
        if path.is_file():
            try:
                files[relative] = digest(path.read_bytes())
            except OSError as exc:
                raise RuntimeError(f"cannot verify installed dependency: {name}") from exc
    return {"version": dist.version, "files_digest": digest(canonical(files))}


def environment_identity(dependencies=()):
    """Resolve exact, already-provisioned dependencies without installing them."""
    packages = {}
    for declaration in sorted(set(dependencies)):
        name, separator, version = declaration.partition("==")
        need(bool(separator and name and version and " " not in declaration),
             "dependencies", "dependencies must use exact name==version pins")
        actual = _distribution(name)
        need(actual["version"] == version, "dependencies." + name,
             "provisioned dependency differs from its exact pin", "IMPLEMENTATION_CHANGED")
        packages[name] = actual
    identity = {
        "python": sys.version.split()[0],
        "packages": packages,
    }
    identity["digest"] = digest(canonical(identity))
    return identity


def runtime_identity(dependencies=()):
    """Identity of the SDK adapter and worker protocol implementation.

    Files that only supervise, schedule, persist, or render executions are
    intentionally excluded.  Their currently running release is still
    recorded in each ExecutionManifest for diagnostics.
    """
    requirements_path = ROOT / "requirements.txt"
    requirements = requirements_path.read_bytes()
    core = {}
    for raw in requirements.decode("utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        package, _, suffix = line.partition(";")
        name, separator, pinned = package.strip().partition("==")
        need(bool(separator and pinned), "factory.runtime", "SDK requires exact dependency pins")
        if "python_version < \"3.13\"" in suffix and sys.version_info >= (3, 13):
            continue
        actual = _distribution(name.strip())
        need(actual["version"] == pinned.strip(), "factory.runtime",
             f"dependency {name.strip()} differs from requirements.txt")
        core[name.strip()] = actual
    env = environment_identity(dependencies)
    files = [
        ROOT / "factory" / name
        for name in ("runtime.py", "context.py", "model.py")
    ] + [
        ROOT / "studio" / name
        for name in ("worker.py", "strategies.py", "expressions.py", "wire.py", "artifacts.py")
    ] + [
        ROOT / "examples" / name
        for name in ("step-definition.schema.json", "step-result.schema.json", "protocol-v1.schema.json")
    ]
    sources = {str(path.relative_to(ROOT)): digest(path.read_bytes()) for path in files}
    identity = {
        "version": "step-sdk:2",
        "protocol_version": "1.0",
        "dependencies": sorted(set(dependencies)),
        "python": sys.version.split()[0],
        "requirements": digest(requirements),
        "core_environment": core,
        "environment": env,
        "sources": sources,
    }
    identity["environment_digest"] = env["digest"]
    identity["digest"] = digest(canonical(identity))
    return identity


def runtime_release_identity():
    """Audit identity of the local supervisory release, not an execution gate."""
    names = (
        "worker.py", "strategies.py", "expressions.py", "implementations.py",
        "artifacts.py", "domain.py", "runner.py", "supervisor.py", "wire.py",
        "store.py", "lifecycle.py", "telemetry.py", "telemetry_client.py",
    )
    sources = {name: digest((ROOT / "studio" / name).read_bytes()) for name in names}
    return digest(canonical(sources))
