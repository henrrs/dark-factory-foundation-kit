"""Framework-independent authoring and runtime contracts."""

from dataclasses import dataclass
import json
import re
from typing import TypedDict, Literal, NotRequired
from jsonschema import Draft202012Validator as Validator
from jsonschema.exceptions import SchemaError
from .expressions import expression
from .wire import ROOT, LIMIT, NAME, Problem, need, canonical, digest, check_tree, safe_path, parse


class Port(TypedDict):
    type: str
    representation: Literal["value", "artifact", "reference"]
    format: str
    required: bool
    schema: dict
    constraints: NotRequired[dict]
    cardinality: NotRequired[Literal["single", "collection"]]


class ComponentContract(TypedDict):
    inputs: dict[str, Port]
    outputs: dict[str, Port]
    parameters: dict
    results: dict
    preconditions: NotRequired[list[str]]
    invariants: NotRequired[list[str]]


class Binding(TypedDict, total=False):
    source: str
    target: str
    path: str
    field: str
    expression: str


class Script(TypedDict):
    type: Literal["script"]
    script_ref: str


class Agent(TypedDict):
    type: Literal["agent"]
    agent: str
    model: str
    prompt: str


class Gate(TypedDict):
    type: Literal["gate"]
    rule: str
    on_true: NotRequired[str]
    on_false: NotRequired[str]


class Human(TypedDict):
    type: Literal["human"]
    assignee: str
    instructions: str


StepImplementation = Script | Agent | Gate | Human


class ExecutionPolicy(TypedDict):
    heartbeat_interval_s: int
    heartbeat_timeout_s: int
    attempt_timeout_s: int
    execution_timeout_s: int
    max_attempts: int
    progress_timeout_s: NotRequired[int | None]
    graceful_timeout_s: NotRequired[int]
    wait_timeout_s: NotRequired[int]
    backoff_s: NotRequired[int]


class StepInstance(TypedDict):
    node_id: str
    definition_ref: dict
    parameters: dict


class StepAttempt(TypedDict):
    id: str
    generation: int
    started: float
    deadline: float
    lease: float
    heartbeat: float
    beat_seq: int
    progress_at: float
    progress: int
    ended: float | None
    cleanup: str
    duration_s: NotRequired[float]
    resources: NotRequired[dict]
    diagnostics: NotRequired[list]
    status: str


class ExecutionResult(TypedDict):
    protocol_version: str
    execution_id: str
    attempt_id: str | None
    status: str
    result: str | None
    outputs: dict
    evidence: list
    error: dict | None


class StepExecution(TypedDict):
    id: str
    instance: StepInstance
    activation_key: str
    manifest: dict
    created: float
    ended: float | None
    deadline: float
    sequence: int
    retries: int
    policy: ExecutionPolicy
    subscription: str | None
    checkpoint: dict | None
    inbox: dict | None
    metrics: dict
    retry_at: NotRequired[float]
    wait_started: NotRequired[float]
    wait_deadline: NotRequired[float]
    cleanup_deadline: NotRequired[float]
    status: str
    attempts: list[StepAttempt]
    terminal: ExecutionResult | None


def schema_file(name):
    return json.loads((ROOT / "examples" / name).read_text())


DEFINITION = schema_file("step-definition.schema.json")
RESULT = schema_file("step-result.schema.json")
PROTOCOL = schema_file("protocol-v1.schema.json")


def valid(schema, value, path):
    err = next(Validator(schema).iter_errors(value), None)
    if err:
        suffix = "".join("." + str(k) for k in err.absolute_path)
        if err.validator == "required":
            suffix += "." + next(k for k in err.validator_value if k not in err.instance)
        raise Problem(path + suffix, f"violates {err.validator} constraint")


def envelope(kind, value):
    valid({"$defs": PROTOCOL["$defs"], "$ref": "#/$defs/" + kind}, value, kind)


# Only the bounded regex shapes required by the portable examples, or exact literal patterns.
PATTERNS = {r"\.md$", "^sha256:[0-9a-f]{64}$"}
KEYWORDS = {
    "type",
    "required",
    "properties",
    "additionalProperties",
    "items",
    "enum",
    "const",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minLength",
    "maxLength",
    "pattern",
    "maxItems",
    "minItems",
    "description",
    "title",
    "maxProperties",
    "minProperties",
}


def schema_profile(s, path):
    need(isinstance(s, dict) and set(s) <= KEYWORDS, path, "unsupported lab schema keyword")
    if "pattern" in s:
        need(
            s["pattern"] in PATTERNS or re.fullmatch(r"\^?[A-Za-z0-9_-]{1,80}\$?", s["pattern"]),
            path,
            "unsupported regex",
        )
    children = list(s.get("properties", {}).items())
    for key in ("items", "additionalProperties"):
        if isinstance(s.get(key), dict):
            children.append((key, s[key]))
    for k, child in children:
        schema_profile(child, path + "." + k)


def schema_shape(s):
    return {k: schema_shape(v) for k, v in s.get("properties", {}).items()}


def predicate(source, scope, path):
    need(expression(source, scope, path) is True, path, "predicate did not hold")


def gates(impl):
    if "rules" in impl:
        return tuple(dict.fromkeys([*(rule["result"] for rule in impl["rules"]), impl["default"]]))
    return (impl.get("on_true", "APPROVED"), impl.get("on_false", "REJECTED"))


def json_types(schema):
    types = schema.get("type")
    if types is None:
        return None
    types = {types} if isinstance(types, str) else set(types)
    return types | {"integer"} if "number" in types else types


def definition(d):
    check_tree(d)
    need(len(canonical(d)) <= LIMIT, "$", "definition too large")
    valid(DEFINITION, d, "definition")
    c, impl, p = d["contract"], d["implementation"], d["policy"]
    need(
        d["metadata"]["owner"].strip() and d["metadata"]["name"].strip(),
        "metadata",
        "name and owner required",
    )
    for k in ("requirements", "permissions", "effects"):
        need(not d.get(k), k, "outside trusted local profile", "PERMISSION_DENIED")
    need(
        0
        < p["heartbeat_interval_s"]
        < p["heartbeat_timeout_s"]
        <= p["attempt_timeout_s"]
        <= p["execution_timeout_s"]
        <= 2_592_000,
        "policy",
        "ordered deadlines required (execution limit 30 days)",
    )
    need(
        p["max_attempts"] <= 10 and p.get("graceful_timeout_s", 1) <= 60,
        "policy",
        "retry or cleanup limit exceeded",
    )
    kind = impl["type"]
    scopes = {}
    for direction in ("inputs", "parameters", "outputs"):
        scopes[direction] = {}
        for name, port in c[direction].items():
            path = "contract." + direction + "." + name
            need(NAME.fullmatch(name), path, "invalid name")
            try:
                Validator.check_schema(port["schema"])
            except SchemaError as exc:
                raise Problem(path + ".schema", "invalid JSON Schema") from exc
            schema_profile(port["schema"], path + ".schema")
            scopes[direction][name] = schema_shape(port["schema"])
            if "default" in port:
                valid(port["schema"], port["default"], path + ".default")
            cs = port.get("constraints", {})
            need(
                not cs or port.get("representation") == "artifact",
                path + ".constraints",
                "artifact constraints only",
            )
            valid(
                {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "encoding": {"const": "utf-8"},
                        "max_size_bytes": {"type": "integer", "minimum": 1, "maximum": LIMIT},
                        "nonempty": {"type": "boolean"},
                        "required_sections": {"type": "array", "items": {"type": "string", "minLength": 1}},
                    },
                },
                cs,
                path + ".constraints",
            )
            if port.get("representation") == "artifact":
                need(
                    port["format"] in ("markdown", "text", "json", "csv", "binary", "pdf", "parquet"),
                    path + ".format",
                    "unknown artifact format",
                )
    before = {k: scopes[k] for k in ("inputs", "parameters")}
    for group in ("preconditions", "invariants"):
        for i, pred in enumerate(c.get(group, [])):
            expression(pred, before, f"contract.{group}.{i}", validate=True)
    for name, v in c["results"].items():
        need(
            NAME.fullmatch(name) and set(v["required_outputs"]) <= c["outputs"].keys(),
            "contract.results." + name,
            "invalid result or unknown port",
        )
        for i, pred in enumerate(v.get("postconditions", [])):
            expression(
                pred, {**scopes, "result": name}, f"contract.results.{name}.postconditions.{i}", validate=True
            )
    if kind == "gate":
        if "rules" in impl:
            need(impl["hit_policy"] == "UNIQUE", "implementation.hit_policy", "only UNIQUE gate policy is supported")
            for i, rule in enumerate(impl["rules"]):
                expression(rule["when"], before, f"implementation.rules.{i}.when", validate=True)
            possible = gates(impl)
            need(
                all(n in c["results"] for n in possible),
                "implementation",
                "declare every gate result and its default",
            )
        else:
            expression(impl["rule"], before, "implementation.rule", validate=True)
            possible = gates(impl)
            need(all(n in c["results"] for n in possible), "implementation", "declare both gate results")
    paths = set()
    response_names = set()
    for direction in ("inputs", "outputs"):
        for name, b in d["bindings"][direction].items():
            path = f"bindings.{direction}.{name}"
            need(name in c[direction], path, "unknown port")
            target = "target" if direction == "inputs" else "source"
            mode = b.get(target)
            extra = {
                "file": "path",
                "json_file": "path",
                "expression": "expression",
                "form_response": "field",
                "structured_response": "field",
            }
            allowed = (
                ("value", "file", "json_file", "json_projection")
                if direction == "inputs"
                else ("value", "file", "json_file", "form_response", "expression", "structured_response")
            )
            need(isinstance(mode, str) and mode in allowed, path, "unsupported binding")
            fields = {target, extra[mode]} if mode in extra else {target}
            need(set(b) == fields, path, "incorrect binding fields")
            if direction == "outputs":
                supported = {
                    "script": {"file", "json_file", "value"},
                    "agent": {"file", "json_file", "structured_response", "value"},
                    "human": {"form_response", "value"},
                    "gate": {"expression", "value"},
                }
                need(mode in supported[kind], path, "binding is unavailable for this strategy")
            if mode in ("file", "json_file"):
                value = safe_path(b["path"], direction)
                need(
                    value not in paths
                    and not any(x.startswith(value + "/") or value.startswith(x + "/") for x in paths),
                    path,
                    "path collision",
                )
                paths.add(value)
                if mode == "file":
                    port = c[direction][name]
                    need(
                        port["representation"] == "artifact" and port.get("cardinality") != "collection",
                        path,
                        "file requires a single artifact",
                    )
            if mode == "expression":
                need(kind == "gate", path, "gate binding required")
                expression(b["expression"], {**before, "rule": True, "result": "APPROVED"}, path, validate=True)
            if mode in ("form_response", "structured_response"):
                need(
                    isinstance(b["field"], str)
                    and bool(NAME.fullmatch(b["field"]))
                    and kind == ("human" if mode == "form_response" else "agent"),
                    path,
                    "incorrect response binding",
                )
            if mode == "json_projection":
                port = c["inputs"][name]
                need(
                    direction == "inputs"
                    and port["representation"] == "artifact"
                    and port["format"] == "json",
                    path,
                    "JSON projection requires a JSON Artifact input",
                )
    gate_required = set()
    if kind == "gate":
        gate_required = {name for result in gates(impl) for name in c["results"][result]["required_outputs"]}
    for name, port in c["outputs"].items():
        binding = d["bindings"]["outputs"].get(name, {})
        if kind == "gate" and binding.get("source", "value") == "value":
            source = c["inputs"].get(name)
            path = "bindings.outputs." + name
            need(
                source is not None or not (port["required"] or name in gate_required),
                path,
                "required gate output needs an expression or an input with the same name",
            )
            if source is not None:
                need(
                    all(source[k] == port[k] for k in ("type", "representation", "format"))
                    and source.get("cardinality", "single") == port.get("cardinality", "single"),
                    path,
                    "gate passthrough requires compatible input and output ports",
                )

                source_types, target_types = json_types(source["schema"]), json_types(port["schema"])
                need(
                    source_types is None or target_types is None or not source_types.isdisjoint(target_types),
                    path,
                    "gate passthrough schemas declare disjoint JSON types",
                )
        if kind in ("script", "agent", "human"):
            field = binding.get("field", name)
            need(field not in response_names, "bindings.outputs." + name, "duplicate response field")
            response_names.add(field)
    return StepDefinition(canonical(d))


@dataclass(frozen=True)
class StepDefinition:
    document: bytes

    def value(self):
        return json.loads(self.document)

    @property
    def ref(self):
        d = self.value()
        return {"id": d["id"], "version": d["version"], "digest": digest(self.document)}


def ports(specs, values, path, required=(), verify=None):
    need(isinstance(values, dict), path, "object required")
    for name in values:
        need(name in specs, path + "." + name, "undeclared port")
    for name, p in specs.items():
        at = path + "." + name
        need(name in values or not (p["required"] or name in required), at, "required value missing")
        if name not in values:
            continue
        v = values[name]
        valid(p["schema"], v, at)
        rep = p.get("representation", "value")
        coll = p.get("cardinality") == "collection"
        need(not coll or isinstance(v, list), at, "collection requires array")
        if rep in ("artifact", "reference"):
            for item in v if coll else [v]:
                envelope(rep, item)
                need(item["semantic_type"] == p["type"], at, "semantic type mismatch")
                if rep == "artifact":
                    need(item["checksum"] == "sha256:" + item["artifact_id"], at, "artifact digest mismatch")
                    if verify:
                        verify(item, p)


def resolve(d, fixture, verify=None):
    check_tree(fixture)
    envelope("fixture", fixture)
    need(len(canonical(fixture)) <= LIMIT, "fixture", "inline size limit exceeded")
    c = d["contract"]
    params = {k: p["default"] for k, p in c["parameters"].items() if "default" in p}
    params.update(fixture["parameters"])
    scope = {"inputs": dict(fixture["inputs"]), "parameters": params}
    projected = set()
    for name, binding in d["bindings"]["inputs"].items():
        if binding.get("target") != "json_projection" or name not in scope["inputs"]:
            continue
        port = c["inputs"][name]
        ref = scope["inputs"][name]
        envelope("artifact", ref)
        need(ref["semantic_type"] == port["type"], "inputs." + name, "semantic type mismatch")
        need(verify is not None, "inputs." + name, "artifact resolver is unavailable")
        content = verify(ref, port)
        try:
            scope["inputs"][name] = parse(content)
        except Problem as exc:
            raise Problem("inputs." + name, "JSON artifact projection is invalid") from exc
        projected.add(name)
    port_specs = {
        name: ({**port, "representation": "value"} if name in projected else port)
        for name, port in c["inputs"].items()
    }
    ports(port_specs, scope["inputs"], "inputs", verify=verify)
    ports(c["parameters"], scope["parameters"], "parameters", verify=verify)
    for group in ("preconditions", "invariants"):
        for pred in c.get(group, []):
            predicate(pred, scope, "contract." + group)
    return scope


def outputs(d, scope, business, values, verify=None):
    c = d["contract"]
    need(isinstance(business, str) and business in c["results"], "result", "unknown result")
    v = c["results"][business]
    ports(c["outputs"], values, "outputs", v["required_outputs"], verify)
    for pred in v.get("postconditions", []):
        predicate(pred, {**scope, "outputs": values, "result": business}, "postconditions")
