"""Operator-owned registry for supervised, standalone Python entry points."""

from dataclasses import dataclass
from pathlib import Path
import re
from types import MappingProxyType

from .wire import ROOT, Problem, canonical, digest, need, parse

ID = re.compile(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+")
METRIC = re.compile(r"[a-z][a-z0-9_]{0,47}")
MODEL = re.compile(r"[a-zA-Z0-9_.:/-]{1,100}")


@dataclass(frozen=True)
class Implementation:
    kind: str
    source: bytes
    models: tuple[str, ...]
    logs: tuple[str, ...]
    options: bytes
    metrics: tuple[str, ...] = ()

    @property
    def digest(self):
        return digest(
            canonical(
                [self.kind, digest(self.source), self.models, self.logs, digest(self.options), self.metrics]
            )
        )

    def prepare(self, work):
        (work / "implementation.py").write_bytes(self.source)
        return {"logs": self.logs, "options": parse(self.options)}


class Implementations:
    def __init__(self, manifest=None, *, model_port=None, operator_manifest=None):
        self.entries = {}
        self.operator_manifest = operator_manifest
        self.native_digest = digest(
            canonical(
                {
                    name: digest(Path(__file__).with_name(name).read_bytes())
                    for name in ("strategies.py", "expressions.py")
                }
            )
        )
        self._load(ROOT / "examples" / "implementations" / "registry.json")
        if model_port is not None:
            need(type(model_port) is int and 0 < model_port < 65536, "model_port", "invalid loopback port")
            entry = self.entries["local.model"]
            self.entries["local.model"] = Implementation(
                entry.kind, entry.source, entry.models, entry.logs, canonical({"port": model_port})
            )
        if manifest:
            self._load(Path(manifest))
        self.entries = MappingProxyType(self.entries)

    def _load(self, manifest, entries=None, selected=None):
        if entries is None:
            entries = self.entries
        manifest = manifest.resolve(strict=True)
        document = parse(manifest.read_bytes())
        need(isinstance(document, dict), "registry", "expected map of implementation IDs")
        for name, spec in document.items():
            if selected is not None and name != selected:
                continue
            at = f"registry.{name}"
            need(
                ID.fullmatch(name) and name not in entries, at, "invalid or duplicate implementation ID"
            )
            need(
                isinstance(spec, dict)
                and set(spec) <= {"kind", "entry", "models", "logs", "metrics", "options"},
                at,
                "unknown registration field",
            )
            kind, entry = spec.get("kind"), spec.get("entry")
            need(kind in ("script", "agent") and isinstance(entry, str), at, "kind and Python entry required")
            relative = Path(entry)
            source = manifest.parent / relative
            need(
                not relative.is_absolute()
                and ".." not in relative.parts
                and relative.suffix == ".py"
                and source.resolve().is_relative_to(manifest.parent)
                and source.is_file(),
                at,
                "entry must be a Python file inside the package",
            )
            models, logs = spec.get("models", []), spec.get("logs", [])
            need(
                isinstance(models, list) and all(isinstance(x, str) and MODEL.fullmatch(x) for x in models),
                at,
                "invalid models",
            )
            need(
                isinstance(logs, list) and all(isinstance(x, str) and len(x) <= 200 for x in logs),
                at,
                "invalid diagnostic allowlist",
            )
            metrics = spec.get("metrics", [])
            need(
                isinstance(metrics, list)
                and len(metrics) <= 64
                and all(isinstance(x, str) and METRIC.fullmatch(x) for x in metrics),
                at,
                "invalid metric allowlist",
            )
            options = spec.get("options", {})
            need(isinstance(options, dict), at, "options must be an object")
            entries[name] = Implementation(
                kind, source.read_bytes(), tuple(models), tuple(logs), canonical(options), tuple(metrics)
            )

    def select(self, impl):
        kind = impl["type"]
        if kind not in ("script", "agent"):
            return None
        field = "script_ref" if kind == "script" else "agent"
        name = impl[field]
        entry = self.entries.get(name)
        if entry is None and kind == "script" and self.operator_manifest and self.operator_manifest.is_file():
            registrations = {}
            self._load(self.operator_manifest, registrations, selected=name)
            entry = registrations.get(name)
        need(
            entry and entry.kind == kind,
            f"implementation.{field}",
            "implementation is not registered",
            "IMPLEMENTATION_UNAVAILABLE",
        )
        options = parse(entry.options)
        if "factory_runtime" in options:
            from factory.runtime_identity import runtime_identity

            identity = options["factory_runtime"]
            dependencies = identity.get("dependencies", []) if isinstance(identity, dict) else []

            try:
                current = runtime_identity(dependencies)
            except RuntimeError as exc:
                raise Problem(f"implementation.{field}", "provision the exact Python dependencies",
                              "IMPLEMENTATION_CHANGED") from exc
            need(
                identity == current,
                f"implementation.{field}",
                "the pinned Step SDK runtime or Python dependencies changed",
                "IMPLEMENTATION_CHANGED",
            )
        if kind == "agent":
            need(
                MODEL.fullmatch(impl["model"]) and (not entry.models or impl["model"] in entry.models),
                "implementation.model",
                "model is not registered",
            )
        return entry

    def reference(self, impl):
        entry = self.select(impl)
        kind = impl["type"]
        if entry is None:
            return {"kind": kind, "id": "studio." + kind, "digest": self.native_digest}
        return {
            "kind": kind,
            "id": impl["script_ref" if kind == "script" else "agent"],
            "digest": entry.digest,
        }
