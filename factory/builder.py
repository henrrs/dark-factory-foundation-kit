"""Deterministic authoring API that emits the canonical StepDefinition."""

import ast
import base64
from dataclasses import dataclass
import inspect
from importlib.metadata import packages_distributions
import os
from pathlib import Path
from pathlib import PurePosixPath
import re
import typing
from typing import Annotated, Any, get_args, get_origin

from studio.domain import StepDefinition, definition
from studio.wire import NAME, Problem, canonical, digest, need

from .context import StepContext
from .model import Artifact, Input, MISSING, Output, Parameter, Result, Rule
from .schema import artifact_schema, infer_schema, reference_schema, semantic_name


DEFAULT_POLICY = {
    "heartbeat_interval_s": 10,
    "heartbeat_timeout_s": 30,
    "progress_timeout_s": None,
    "attempt_timeout_s": 1800,
    "execution_timeout_s": 7200,
    "max_attempts": 3,
    "graceful_timeout_s": 15,
}

EXTENSIONS = {
    "markdown": "md",
    "text": "txt",
    "json": "json",
    "csv": "csv",
    "binary": "bin",
    "pdf": "pdf",
    "parquet": "parquet",
}


@dataclass(frozen=True)
class StepDraft:
    document: StepDefinition
    source: bytes | None = None
    function_name: str | None = None
    argument_map: dict | None = None
    return_shape: str | None = None
    output_names: tuple[str, ...] = ()
    logs: tuple[str, ...] = ()
    metrics: tuple[str, ...] = ()
    implementation_entry: bytes | None = None
    implementation_spec: dict | None = None
    source_files: dict[str, bytes] | None = None
    support_files: dict[str, bytes] | None = None
    authoring_layout: dict | None = None

    @property
    def definition(self):
        return self.document.value()

    @property
    def canonical(self):
        return self.document.document

    @property
    def ref(self):
        return self.document.ref

    def write(self, directory):
        root = Path(directory)
        root.mkdir(parents=True, exist_ok=True)
        (root / "definition.json").write_bytes(self.canonical + b"\n")
        if self.source is not None:
            (root / "author-source.py").write_bytes(self.source)
        if self.authoring_layout:
            (root / "authoring-layout.json").write_bytes(canonical(self.authoring_layout) + b"\n")
        for name, content in (self.source_files or {}).items():
            path = root / "author-source-files" / PurePosixPath(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        for name, content in (self.support_files or {}).items():
            path = root / "support" / PurePosixPath(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        if self.implementation_entry is not None:
            (root / "implementation.py").write_bytes(self.implementation_entry)
            name = self.definition["implementation"]["script_ref"]
            (root / "registry.json").write_bytes(canonical({name: self.implementation_spec}) + b"\n")
        return root


def _metadata(component_id, *, name=None, description="", category="general", owner="local-author", tags=(), capabilities=()):
    return {
        "name": name or component_id.rsplit(".", 1)[-1].replace("-", " ").replace("_", " ").title(),
        "description": description,
        "category": category,
        "owner": owner,
        "tags": list(tags),
        "capabilities": list(capabilities),
    }


def _policy(overrides=None, *, human_wait=False):
    result = dict(DEFAULT_POLICY)
    if human_wait:
        result.update(execution_timeout_s=604800, wait_timeout_s=259200)
    if overrides:
        need(isinstance(overrides, dict), "policy", "policy overrides must be a mapping")
        unknown = set(overrides) - {
            "heartbeat_interval_s",
            "heartbeat_timeout_s",
            "progress_timeout_s",
            "attempt_timeout_s",
            "execution_timeout_s",
            "max_attempts",
            "graceful_timeout_s",
            "wait_timeout_s",
            "backoff_s",
        }
        need(not unknown, "policy", f"unsupported policy fields: {', '.join(sorted(unknown))}")
        result.update(overrides)
    return result


def _safe_extension(format):
    need(format in EXTENSIONS, "format", "unsupported local artifact format")
    return EXTENSIONS[format]


def _unwrap_annotated(annotation):
    if get_origin(annotation) is not Annotated:
        return annotation, ()
    args = get_args(annotation)
    return args[0], args[1:]


def _semantic_type(spec, annotation, component_id):
    explicit = spec.semantic_type
    if isinstance(spec.type, str) and re.fullmatch(r"[^\s@]+(?:\.[^\s@]+)*@[1-9][0-9]*", spec.type):
        need(not explicit or explicit == spec.type, f"contract.{spec.name}.type", "conflicting semantic type declarations")
        explicit = spec.type
    return semantic_name(annotation, explicit, component_id=component_id, port=spec.name)


def _annotation_type(spec, annotation, path):
    if spec.type is not None:
        if isinstance(spec.type, str) and "@" in spec.type:
            need(spec.schema is not None, path + ".schema", "semantic type strings require an explicit JSON Schema")
            return Any
        return spec.type
    return annotation


def _port(spec, annotation, component_id, path, *, required_default=True):
    py_type = _annotation_type(spec, annotation, path)
    semantic_type = _semantic_type(spec, py_type, component_id)
    if spec.schema is not None:
        schema = dict(spec.schema)
    elif spec.representation == "artifact":
        schema = artifact_schema(semantic_type)
    elif spec.representation == "reference":
        schema = reference_schema(semantic_type)
    else:
        need(py_type is not None, path + ".type", "type annotation or JSON Schema required")
        schema = infer_schema(py_type, path + ".schema")
    result = {
        "type": semantic_type,
        "representation": spec.representation,
        "format": spec.format,
        "required": required_default if spec.required is None else spec.required,
        "schema": schema,
    }
    if spec.cardinality != "single":
        result["cardinality"] = spec.cardinality
    if spec.constraints:
        result["constraints"] = dict(spec.constraints)
    return result


def _parameter(spec, annotation, path):
    py_type = spec.type if spec.type is not None else annotation
    if isinstance(py_type, str) and "@" in py_type:
        need(spec.schema is not None, path + ".schema", "semantic type strings require an explicit JSON Schema")
        py_type = Any
    need(py_type is not None or spec.schema is not None, path + ".type", "type annotation or JSON Schema required")
    schema = dict(spec.schema) if spec.schema is not None else infer_schema(py_type, path + ".schema")
    default = spec.default
    required = spec.required if spec.required is not None else default is MISSING
    entry = {"schema": schema, "required": required}
    if default is not MISSING:
        entry["default"] = default
    return entry


def _results(specs, outputs, *, default="COMPLETED"):
    names = set(outputs)
    if specs is None:
        required = [n for n, p in outputs.items() if p["required"]]
        return {default: {"required_outputs": required}}
    result = {}
    for spec in specs:
        if isinstance(spec, str):
            spec = Result(spec)
        need(isinstance(spec, Result), "contract.results", "expected Result values")
        need(spec.name not in result, "contract.results." + spec.name, "duplicate result name")
        required = list(spec.required_outputs)
        if not required:
            required = [n for n, p in outputs.items() if p["required"]]
        need(set(required) <= names, "contract.results." + spec.name, "result requires an undeclared output")
        entry = {"required_outputs": required}
        if spec.postconditions:
            entry["postconditions"] = list(spec.postconditions)
        result[spec.name] = entry
    need(bool(result), "contract.results", "at least one result is required")
    return result


def _output_binding(spec, kind):
    need(spec.expression is None or kind == "gate", "bindings.outputs." + spec.name, "expressions are available only to Gates")
    need(spec.path is None or spec.representation == "artifact", "bindings.outputs." + spec.name, "custom paths require an Artifact output")
    if kind == "gate":
        return {"source": "expression", "expression": spec.expression} if spec.expression else {"source": "value"}
    if spec.representation == "artifact":
        path = spec.path or f"outputs/{spec.name}.{_safe_extension(spec.format)}"
        return {"source": "file", "path": path}
    if kind == "human":
        return {"source": "form_response", "field": spec.name}
    if kind == "agent":
        return {"source": "structured_response", "field": spec.name}
    return {"source": "value"}


def _input_binding(spec):
    if spec.project_json:
        need(
            spec.representation == "artifact" and spec.format == "json",
            "bindings.inputs." + spec.name,
            "JSON projection requires a JSON Artifact input",
        )
        return {"target": "json_projection"}
    if spec.path:
        source = "file" if spec.representation == "artifact" else "json_file"
        return {"target": source, "path": spec.path}
    if spec.representation == "artifact":
        return {"target": "file", "path": f"inputs/{spec.name}.{_safe_extension(spec.format)}"}
    return None


def _base_document(component_id, version, *, metadata=None, policy=None, human_wait=False):
    return {
        "id": component_id,
        "version": version,
        "metadata": metadata or _metadata(component_id),
        "contract": {"inputs": {}, "outputs": {}, "parameters": {}, "results": {}},
        "implementation": {},
        "bindings": {"inputs": {}, "outputs": {}},
        "requirements": {},
        "effects": [],
        "permissions": {},
        "policy": _policy(policy, human_wait=human_wait),
    }


def _validate_identity(component_id, version):
    need(isinstance(component_id, str) and re.fullmatch(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+", component_id), "id", "expected a dotted lowercase component id")
    need(isinstance(version, str) and re.fullmatch(r"\d+\.\d+\.\d+", version), "version", "expected semantic version")


def _check_binding_paths(document):
    for direction in ("inputs", "outputs"):
        paths = {}
        for name, binding in document["bindings"][direction].items():
            path = binding.get("path")
            if path is None:
                continue
            need(isinstance(path, str), f"bindings.{direction}.{name}.path", "binding path must be a string")
            need(
                path not in paths,
                f"bindings.{direction}.{name}",
                f"binding path conflicts with port {paths.get(path)}",
            )
            paths[path] = name


def _draft(document):
    _check_binding_paths(document)
    return StepDraft(definition(document))


def _as_specs(specs, cls, path):
    result = list(specs or ())
    need(all(isinstance(item, cls) for item in result), path, f"expected {cls.__name__} declarations")
    names = [item.name for item in result]
    need(
        all(isinstance(name, str) and NAME.fullmatch(name) for name in names),
        path,
        "names must be non-empty identifiers of at most 80 characters",
    )
    need(len(names) == len(set(names)), path, "duplicate port name")
    return result


def _parameter_specs(specs, path):
    result = list(specs or ())
    need(all(isinstance(item, Parameter) for item in result), path, "expected Parameter declarations")
    names = [item.name for item in result]
    need(
        all(isinstance(name, str) and NAME.fullmatch(name) for name in names),
        path,
        "parameters require valid, non-empty names",
    )
    need(len(names) == len(set(names)), path, "duplicate parameter name")
    return result


def _predicate_specs(specs, path):
    if isinstance(specs, str):
        specs = (specs,)
    need(isinstance(specs, (list, tuple)), path, "expected one predicate or a list of predicates")
    result = tuple(specs)
    need(all(isinstance(item, str) and item.strip() for item in result), path, "predicates must be non-empty strings")
    return result


def agent(
    *,
    id,
    version,
    executor,
    inputs=(),
    outputs=(),
    results=None,
    prompt,
    model="fixture",
    parameters=(),
    metadata=None,
    policy=None,
):
    """Declare an Agent using an already registered, trusted adapter."""
    _validate_identity(id, version)
    need(isinstance(executor, str) and executor, "implementation.agent", "registered executor id required")
    need(isinstance(prompt, (str, Path)) and str(prompt).strip(), "implementation.prompt", "prompt text or file required")
    prompt_text = Path(prompt).read_text(encoding="utf-8") if isinstance(prompt, Path) else str(prompt)
    prompt_path = Path(prompt_text)
    if "\n" not in prompt_text and len(prompt_text) < 240 and prompt_path.is_file():
        prompt_text = prompt_path.read_text(encoding="utf-8")
    doc = _base_document(id, version, metadata=metadata, policy=policy)
    c = doc["contract"]
    input_specs = _as_specs(inputs, Input, "contract.inputs")
    output_specs = _as_specs(outputs, Output, "contract.outputs")
    for spec in input_specs:
        c["inputs"][spec.name] = _port(spec, spec.type, id, "contract.inputs." + spec.name)
        binding = _input_binding(spec)
        if binding:
            doc["bindings"]["inputs"][spec.name] = binding
    for spec in output_specs:
        c["outputs"][spec.name] = _port(spec, spec.type, id, "contract.outputs." + spec.name)
        doc["bindings"]["outputs"][spec.name] = _output_binding(spec, "agent")
    for spec in _parameter_specs(parameters, "contract.parameters"):
        c["parameters"][spec.name] = _parameter(spec, spec.type, "contract.parameters." + spec.name)
    c["results"] = _results(results, c["outputs"])
    doc["implementation"] = {"type": "agent", "agent": executor, "model": model, "prompt": prompt_text}
    return _draft(doc)


def human(
    *,
    id,
    version,
    inputs=(),
    fields=(),
    outputs=None,
    actions,
    instructions,
    assignee="repository-owner",
    parameters=(),
    metadata=None,
    policy=None,
):
    """Declare a durable form and its allowed business actions."""
    _validate_identity(id, version)
    need(isinstance(instructions, str) and instructions.strip(), "implementation.instructions", "instructions required")
    output_specs = _as_specs(outputs if outputs is not None else fields, Output, "contract.outputs")
    action_specs = list(actions)
    need(bool(action_specs), "contract.results", "at least one action required")
    doc = _base_document(id, version, metadata=metadata, policy=policy, human_wait=True)
    c = doc["contract"]
    for spec in _as_specs(inputs, Input, "contract.inputs"):
        c["inputs"][spec.name] = _port(spec, spec.type, id, "contract.inputs." + spec.name)
        binding = _input_binding(spec)
        if binding:
            doc["bindings"]["inputs"][spec.name] = binding
    for spec in output_specs:
        c["outputs"][spec.name] = _port(spec, spec.type, id, "contract.outputs." + spec.name)
        doc["bindings"]["outputs"][spec.name] = _output_binding(spec, "human")
    for spec in _parameter_specs(parameters, "contract.parameters"):
        c["parameters"][spec.name] = _parameter(spec, spec.type, "contract.parameters." + spec.name)
    c["results"] = _results(action_specs, c["outputs"])
    doc["implementation"] = {"type": "human", "assignee": assignee, "instructions": instructions}
    return _draft(doc)


def gate(
    *,
    id,
    version,
    inputs,
    rules,
    default,
    outputs=(),
    results=None,
    parameters=(),
    metadata=None,
    policy=None,
):
    """Declare a restricted-expression Gate with an explicit UNIQUE hit policy."""
    _validate_identity(id, version)
    input_specs = _as_specs(inputs, Input, "contract.inputs")
    output_specs = _as_specs(outputs, Output, "contract.outputs")
    rule_specs = list(rules)
    need(1 <= len(rule_specs) <= 32, "implementation.rules", "one to 32 rules required")
    rule_specs = [Rule(item.when, item.result) if isinstance(item, Rule) else item for item in rule_specs]
    need(all(isinstance(item, Rule) for item in rule_specs), "implementation.rules", "expected Rule values")
    action_names = list(dict.fromkeys([*(item.result for item in rule_specs), default]))
    need(all(isinstance(name, str) for name in action_names), "implementation.default", "result names must be strings")
    doc = _base_document(id, version, metadata=metadata, policy=policy)
    c = doc["contract"]
    for spec in input_specs:
        c["inputs"][spec.name] = _port(spec, spec.type, id, "contract.inputs." + spec.name)
        binding = _input_binding(spec)
        if binding:
            doc["bindings"]["inputs"][spec.name] = binding
    for spec in output_specs:
        c["outputs"][spec.name] = _port(spec, spec.type, id, "contract.outputs." + spec.name)
        doc["bindings"]["outputs"][spec.name] = _output_binding(spec, "gate")
    for spec in _parameter_specs(parameters, "contract.parameters"):
        c["parameters"][spec.name] = _parameter(spec, spec.type, "contract.parameters." + spec.name)
    c["results"] = _results(results if results is not None else action_names, c["outputs"])
    need(
        set(c["results"]) == set(action_names),
        "contract.results",
        "Gate results must cover each rule result and the default exactly",
    )
    doc["implementation"] = {
        "type": "gate",
        "rules": [{"when": rule.when, "result": rule.result} for rule in rule_specs],
        "default": default,
        "hit_policy": "UNIQUE",
    }
    return _draft(doc)


def step(
    *,
    id,
    version,
    inputs=None,
    outputs=None,
    parameters=None,
    results=None,
    metadata=None,
    policy=None,
    preconditions=(),
    invariants=(),
    source_root=None,
    support_root=None,
    dependencies=(),
):
    """Decorate a directly callable Python transformation."""
    _validate_identity(id, version)

    def decorate(function):
        need(inspect.isfunction(function), "step", "@step decorates a Python function")
        setattr(
            function,
            "__factory_step__",
            {
                "id": id,
                "version": version,
                "inputs": inputs,
                "outputs": outputs,
                "parameters": parameters,
                "results": results,
                "metadata": metadata,
                "policy": policy,
                "preconditions": _predicate_specs(preconditions, "step.preconditions"),
                "invariants": _predicate_specs(invariants, "step.invariants"),
                "source_root": source_root,
                "support_root": support_root,
                "dependencies": tuple(dependencies),
            },
        )
        return function

    return decorate


def _get_hints(function):
    try:
        return typing.get_type_hints(function, include_extras=True)
    except (NameError, TypeError) as exc:
        raise Problem("function.annotations", "could not resolve annotations; use imported concrete types") from exc


def _field_specs(annotation, component_id):
    origin = get_origin(annotation)
    if isinstance(annotation, type) and typing.is_typeddict(annotation):
        try:
            hints = typing.get_type_hints(annotation, include_extras=True)
        except (NameError, TypeError) as exc:
            raise Problem("function.return", "could not resolve TypedDict annotations") from exc
        required_keys = set(getattr(annotation, "__required_keys__", hints))
        optional_keys = set(getattr(annotation, "__optional_keys__", set()))
        for name, hint in hints.items():
            if get_origin(hint) is typing.Required:
                required_keys.add(name)
                optional_keys.discard(name)
            if get_origin(hint) is typing.NotRequired:
                optional_keys.add(name)
                required_keys.discard(name)
        return [
            Output(
                name,
                type=get_args(hint)[0] if get_origin(hint) in (typing.Required, typing.NotRequired) else hint,
                required=name in required_keys and name not in optional_keys,
            )
            for name, hint in hints.items()
        ]
    if isinstance(annotation, type) and __import__("dataclasses").is_dataclass(annotation):
        from dataclasses import MISSING as DC_MISSING, fields

        try:
            hints = typing.get_type_hints(annotation, include_extras=True)
        except (NameError, TypeError) as exc:
            raise Problem("function.return", "could not resolve dataclass annotations") from exc
        return [
            Output(
                field.name,
                type=hints.get(field.name, field.type),
                required=field.default is DC_MISSING and field.default_factory is DC_MISSING,
            )
            for field in fields(annotation)
        ]
    return None


def _module_layout(path):
    """Return the local package root and importable relative module path."""
    path = Path(path).resolve(strict=True)
    root = path.parent
    package_parts = []
    cursor = path.parent
    while (cursor / "__init__.py").is_file():
        package_parts.insert(0, cursor.name)
        root = cursor.parent
        cursor = cursor.parent
    return root, PurePosixPath(*package_parts, path.name).as_posix()


def _support_files(directory):
    root = Path(directory)
    files = {}
    for name in ("README.md", "pyproject.toml", "dependency.lock", "requirements.lock"):
        path = root / name
        if path.exists():
            need(not path.is_symlink() and path.is_file(), "package.support", "support files must be regular files")
            files[name] = path.read_bytes()
    for directory in ("tests", "fixtures"):
        source_directory = root / directory
        if source_directory.exists():
            need(source_directory.is_dir() and not source_directory.is_symlink(), "package.support", f"{directory} must be a regular directory")
            for current, dirs, names in os.walk(source_directory, followlinks=False):
                base = Path(current)
                dirs.sort()
                names.sort()
                need(not base.is_symlink() and all(not (base / name).is_symlink() for name in dirs), "package.support", "symbolic links are not allowed")
                for name in names:
                    path = base / name
                    need(not path.is_symlink() and path.is_file(), "package.support", "support files must be regular files")
                    files[path.relative_to(root).as_posix()] = path.read_bytes()
    need(len(files) <= 128 and sum(map(len, files.values())) <= 4_194_304, "package.support", "support files exceed size limits")
    return files


def _source_info(function, source_root=None, dependencies=()):
    try:
        path = Path(inspect.getsourcefile(function)).resolve(strict=True)
        source = path.read_bytes()
    except (OSError, TypeError) as exc:
        raise Problem("function.source", "authoring function must come from a readable Python file") from exc
    if source_root is None:
        root, entry_module = _module_layout(path)
        explicit_inventory = False
    else:
        root = Path(source_root)
        if not root.is_absolute():
            root = path.parent / root
        try:
            root = root.resolve(strict=True)
            need(root.is_dir() and path.is_relative_to(root), "function.source_root",
                 "entry point must be inside an existing source root")
        except OSError as exc:
            raise Problem("function.source_root", "source root does not exist") from exc
        entry_module = path.relative_to(root).as_posix()
        explicit_inventory = True
    stdlib = __import__("sys").stdlib_module_names | {"factory"}
    pending = [path]
    source_files = {}
    trees = {}
    if explicit_inventory:
        inventory = []
        for current, dirs, names in os.walk(root, followlinks=False):
            base = Path(current)
            dirs[:] = sorted(d for d in dirs if d not in (".git", ".venv", "venv", "__pycache__") and not d.startswith("."))
            need(not base.is_symlink() and all(not (base / name).is_symlink() for name in dirs),
                 "function.source_root", "source roots cannot contain symbolic links")
            for name in sorted(names):
                candidate = base / name
                if name.endswith(".py"):
                    need(not candidate.is_symlink() and candidate.is_file(), "function.source_root",
                         "Python sources must be regular files")
                    inventory.append(candidate)
        need(path in inventory, "function.source_root", "entry point is absent from source inventory")
        need(0 < len(inventory) <= 64, "function.source_root", "source inventory exceeds 64 Python files")
        need(sum(item.stat().st_size for item in inventory) <= 4_194_304,
             "function.source_root", "source inventory exceeds 4 MiB")
        pending = inventory
    declared = {item.partition("==")[0].lower().replace("_", "-").replace(".", "-")
                for item in dependencies if isinstance(item, str)}
    dependency_roots = set()
    for module, distributions in packages_distributions().items():
        if any(dist.lower().replace("_", "-").replace(".", "-") in declared for dist in distributions):
            dependency_roots.add(module.split(".", 1)[0])
    local_roots = {
        PurePosixPath(item.relative_to(root).as_posix()).parts[0].removesuffix(".py")
        for item in pending
    } if explicit_inventory else set()
    while pending:
        current = pending.pop()
        need(not current.is_symlink() and current.is_file(), "function.source", "local module must be a regular file")
        try:
            relative = current.relative_to(root).as_posix()
        except ValueError as exc:
            raise Problem("function.source", "local module escaped the author package") from exc
        if relative in source_files:
            continue
        source = current.read_bytes()
        need(len(source) <= 1_048_576, "function.source", "source module exceeds 1 MiB")
        source_files[relative] = source
        need(len(source_files) <= 64 and sum(map(len, source_files.values())) <= 4_194_304,
             "function.source", "author package exceeds module or size limit")
        parent_parts = PurePosixPath(relative).parent.parts
        initializers = [root / "__init__.py"]
        initializers.extend(root.joinpath(*parent_parts[:depth], "__init__.py") for depth in range(1, len(parent_parts) + 1))
        pending.extend(item for item in initializers if item.is_file() and not item.is_symlink())
        try:
            tree = ast.parse(source, filename=relative)
        except SyntaxError as exc:
            raise Problem("function.source", "source module is not valid Python") from exc
        trees[relative] = tree
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name.split(".", 1)[0] for alias in node.names]
                need(all(module in stdlib or module in local_roots or module in dependency_roots for module in modules),
                     "function.source", "only standard library and factory imports are supported unless local modules or third-party packages are explicitly pinned")
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0:
                    module = (node.module or "").split(".", 1)[0]
                    need(module in stdlib or module in local_roots or module in dependency_roots,
                         "function.source", "only standard library and factory imports are supported unless local modules or third-party packages are explicitly pinned")
                    continue
                if explicit_inventory:
                    continue
                current_parts = PurePosixPath(relative).parent.parts
                trim = node.level - 1
                need(trim <= len(current_parts), "function.source", "relative import escaped the author package")
                base = current_parts[: len(current_parts) - trim] if trim else current_parts
                targets = ([node.module] if node.module else [])
                if not node.module:
                    targets.extend(alias.name for alias in node.names if alias.name != "*")
                need(bool(targets), "function.source", "relative star import is unsupported")
                for target in targets:
                    parts = base + tuple(target.split("."))
                    module_path = root.joinpath(*parts)
                    candidates = (module_path.with_suffix(".py"), module_path / "__init__.py")
                    local = next((candidate for candidate in candidates if candidate.is_file() and not candidate.is_symlink()), None)
                    need(local is not None, "function.source", "relative import does not resolve to a local Python module")
                    pending.append(local)
    source_files.setdefault("__init__.py", b"")
    for directory in {PurePosixPath(name).parent for name in source_files}:
        if directory.parts:
            init = (directory / "__init__.py").as_posix()
            source_files.setdefault(init, b"")
    logs, metrics = set(), set()
    for tree in trees.values():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            value = node.func.value
            if node.func.attr in {"debug", "info", "warn", "error"} and isinstance(value, ast.Attribute) and value.attr == "log":
                if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    message = node.args[0].value
                    if len(message) <= 200:
                        logs.add(message)
            if node.func.attr == "metric" and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                metrics.add(node.args[0].value)
    need(len(logs) <= 64 and len(metrics) <= 64, "function.telemetry", "too many static log or metric declarations")
    return entry_module, source_files, tuple(sorted(logs)), tuple(sorted(metrics))


def _function_draft(function):
    config = getattr(function, "__factory_step__", None)
    need(config is not None, "step", "function is not decorated with @step")
    component_id, version = config["id"], config["version"]
    dependencies = config.get("dependencies") or ()
    need(isinstance(dependencies, (tuple, list)) and all(isinstance(item, str) for item in dependencies),
         "step.dependencies", "dependencies must be exact string pins")
    need(len(set(dependencies)) == len(dependencies), "step.dependencies", "duplicate dependency pin")
    entry_module, source_files, logs, metrics = _source_info(
        function, source_root=config.get("source_root"), dependencies=dependencies
    )
    source = source_files[entry_module]
    signature = inspect.signature(function)
    hints = _get_hints(function)
    input_values = _as_specs(config["inputs"], Input, "step.inputs")
    parameter_values = _parameter_specs(config["parameters"], "step.parameters")
    input_overrides = {item.name: item for item in input_values}
    parameter_overrides = {item.name: item for item in parameter_values}
    need(not (set(input_overrides) & set(parameter_overrides)), "step.inputs", "an argument cannot be both input and parameter")

    doc = _base_document(component_id, version, metadata=config["metadata"], policy=config["policy"])
    c = doc["contract"]
    arg_map = {"inputs": {}, "parameters": {}, "context": None}
    for name, param in signature.parameters.items():
        need(param.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY), "function." + name, "*args and **kwargs are not supported")
        annotation, annotated = _unwrap_annotated(hints.get(name, param.annotation))
        if annotation is StepContext:
            need(arg_map["context"] is None, "function", "only one StepContext parameter is supported")
            arg_map["context"] = name
            continue
        input_meta = next((item for item in annotated if isinstance(item, Input)), None)
        parameter_meta = next((item for item in annotated if isinstance(item, Parameter)), None)
        need(not (input_meta and parameter_meta), "function." + name, "argument cannot be both input and parameter")
        if name in input_overrides:
            need(input_meta is None and parameter_meta is None, "function." + name, "declare the input either in the decorator or Annotated")
            spec = input_overrides[name]
        elif input_meta:
            spec = input_meta
        else:
            spec = None
        if name in parameter_overrides:
            need(spec is None and parameter_meta is None, "function." + name, "declare the parameter either in the decorator or Annotated")
            parameter_spec = parameter_overrides[name]
        elif parameter_meta:
            parameter_spec = parameter_meta
        else:
            parameter_spec = None
        need(not (spec and parameter_spec), "function." + name, "argument cannot be both input and parameter")
        if parameter_spec:
            pname = parameter_spec.name or name
            need(pname not in c["parameters"], "contract.parameters." + pname, "duplicate parameter name")
            pspec = Parameter(
                pname,
                type=parameter_spec.type or annotation,
                default=parameter_spec.default,
                required=parameter_spec.required,
                semantic_type=parameter_spec.semantic_type,
                schema=parameter_spec.schema,
            )
            if pspec.default is MISSING and param.default is not inspect.Parameter.empty:
                pspec = Parameter(pname, type=pspec.type, default=param.default, required=False, semantic_type=pspec.semantic_type, schema=pspec.schema)
            c["parameters"][pname] = _parameter(pspec, annotation, "contract.parameters." + pname)
            arg_map["parameters"][name] = pname
            continue
        if spec is None:
            spec = Input(name, type=annotation, required=param.default is inspect.Parameter.empty)
        else:
            spec = Input(
                spec.name,
                type=spec.type if spec.type is not None else annotation,
                semantic_type=spec.semantic_type,
                schema=spec.schema,
                required=spec.required if spec.required is not None else param.default is inspect.Parameter.empty,
                representation=spec.representation,
                format=spec.format,
                constraints=spec.constraints,
                cardinality=spec.cardinality,
                path=spec.path,
                project_json=spec.project_json,
            )
        need(not (not spec.required and param.default is inspect.Parameter.empty), "function." + name, "an optional function input needs a Python default so missing remains distinct from null")
        need(spec.name not in c["inputs"], "contract.inputs." + spec.name, "duplicate input port name")
        c["inputs"][spec.name] = _port(spec, annotation, component_id, "contract.inputs." + spec.name)
        binding = _input_binding(spec)
        if binding:
            doc["bindings"]["inputs"][spec.name] = binding
        arg_map["inputs"][name] = spec.name
    need(set(input_overrides) <= set(signature.parameters), "step.inputs", "declaration does not match a function argument")
    need(set(parameter_overrides) <= set(signature.parameters), "step.parameters", "declaration does not match a function argument")

    returns = hints.get("return", signature.return_annotation)
    need(returns is not inspect.Signature.empty, "function.return", "annotate the return type or declare outputs explicitly")
    returns, _return_metadata = _unwrap_annotated(returns)
    declared_outputs = config["outputs"]
    if declared_outputs is not None:
        output_specs = _as_specs(declared_outputs, Output, "contract.outputs")
        return_shape = "mapping" if len(output_specs) > 1 else "single"
    elif returns in (None, type(None)):
        output_specs, return_shape = [], "none"
    elif field_specs := _field_specs(returns, component_id):
        output_specs, return_shape = field_specs, "mapping"
    else:
        output_specs, return_shape = [Output("result", type=returns)], "single"
    for spec in output_specs:
        annotation = spec.type if spec.type is not None else returns
        c["outputs"][spec.name] = _port(spec, annotation, component_id, "contract.outputs." + spec.name)
        doc["bindings"]["outputs"][spec.name] = _output_binding(spec, "script")
    c["results"] = _results(config["results"], c["outputs"])
    c["preconditions"] = list(config["preconditions"])
    c["invariants"] = list(config["invariants"])
    ref_suffix = digest(canonical([component_id, version]))[7:]
    script_ref = f"factory.sdk.{component_id.replace('.', '-')}.v{ref_suffix}"
    doc["implementation"] = {"type": "script", "script_ref": script_ref}
    canonical_definition = definition(doc)

    from .runtime_identity import runtime_identity

    bundle = canonical({name: base64.b64encode(content).decode("ascii") for name, content in sorted(source_files.items())})
    bundle64 = base64.b64encode(bundle).decode("ascii")
    entry = (
        "from factory.runtime import execute_bundle\n"
        f"execute_bundle({bundle64!r}, {entry_module!r}, {function.__name__!r}, {arg_map!r}, {return_shape!r}, {list(c['outputs'])!r})\n"
    ).encode("utf-8")
    spec = {
        "kind": "script",
        "entry": "implementation.py",
        "logs": list(logs),
        "metrics": list(metrics),
        "options": {"factory_runtime": runtime_identity(dependencies)},
    }
    support_root = Path(inspect.getsourcefile(function)).resolve(strict=True).parent
    if config.get("source_root") is not None:
        support_root = Path(config["source_root"])
        if not support_root.is_absolute():
            support_root = Path(inspect.getsourcefile(function)).resolve(strict=True).parent / support_root
        support_root = support_root.resolve(strict=True)
    if config.get("support_root") is not None:
        support_root = Path(config["support_root"])
        if not support_root.is_absolute():
            support_root = Path(inspect.getsourcefile(function)).resolve(strict=True).parent / support_root
        support_root = support_root.resolve(strict=True)
    entry_path = Path(inspect.getsourcefile(function)).resolve(strict=True)
    source_base = entry_path
    for _ in PurePosixPath(entry_module).parts:
        source_base = source_base.parent
    source_prefix = ""
    if source_base != support_root and source_base.is_relative_to(support_root):
        source_prefix = source_base.relative_to(support_root).as_posix() + "/"
    return StepDraft(
        canonical_definition,
        source,
        function.__name__,
        arg_map,
        return_shape,
        tuple(c["outputs"]),
        logs,
        metrics,
        entry,
        spec,
        source_files,
        _support_files(support_root),
        {
            "entry": source_prefix + entry_module,
            "source_prefix": source_prefix,
            "synthetic": sorted(name for name in source_files if not (source_base / name).is_file()),
        },
    )


def build(component):
    """Return the deterministic definition and trusted package for a component."""
    if isinstance(component, StepDraft):
        return component
    if callable(component):
        return _function_draft(component)
    raise Problem("component", "expected a decorated function, Agent, Human or Gate draft")

