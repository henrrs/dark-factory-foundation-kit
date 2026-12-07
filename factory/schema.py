"""Conservative Python-to-JSON-Schema inference for the supported SDK profile."""

from dataclasses import MISSING as DC_MISSING, fields, is_dataclass
from enum import Enum
import types
import typing
from typing import Any, Literal, get_args, get_origin

from studio.wire import Problem, need


JSON_TYPE = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
    type(None): "null",
}


def _literal_schema(values, path):
    need(bool(values), path, "Literal must declare at least one value")
    kinds = {type(v) for v in values}
    need(kinds <= {str, int, float, bool, type(None)}, path, "Literal values must be JSON primitives")
    return {"enum": list(values)}


def _strip_optional(annotation, path):
    origin = get_origin(annotation)
    if origin in (typing.Union, types.UnionType):
        args = get_args(annotation)
        nonnull = [arg for arg in args if arg is not type(None)]
        if len(nonnull) == 1 and len(args) == 2:
            return nonnull[0], True
        raise Problem(path, "only Optional[T] unions are supported; declare other unions with an explicit schema")
    return annotation, False


def _type_schema(annotation, path, depth=0):
    need(depth <= 12, path, "type nesting exceeds SDK limit")
    if get_origin(annotation) is typing.Annotated:
        annotation = get_args(annotation)[0]
    if annotation is Any or annotation is typing.Any or annotation is object:
        return {}
    if annotation in JSON_TYPE:
        return {"type": JSON_TYPE[annotation]}

    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin is Literal:
        return _literal_schema(args, path)
    if origin in (typing.Union, types.UnionType):
        inner, nullable = _strip_optional(annotation, path)
        schema = _type_schema(inner, path, depth + 1)
        if not nullable:
            return schema
        typ = schema.get("type")
        if isinstance(typ, str):
            schema["type"] = [typ, "null"]
        elif isinstance(typ, list):
            schema["type"] = list(dict.fromkeys([*typ, "null"]))
        elif "enum" in schema:
            schema["enum"] = [*schema["enum"], None]
        else:
            raise Problem(path, "Optional requires a JSON type or Literal")
        return schema

    if origin in (list, typing.List):
        item_type = args[0] if args else Any
        return {"type": "array", "items": _type_schema(item_type, path + ".items", depth + 1)}
    if annotation is list:
        return {"type": "array", "items": {}}
    if origin in (dict, typing.Dict):
        key_type = args[0] if args else str
        need(key_type is str, path, "JSON object keys must be strings")
        value_type = args[1] if len(args) == 2 else Any
        return {"type": "object", "additionalProperties": _type_schema(value_type, path + ".values", depth + 1)}
    if annotation is dict:
        return {"type": "object", "additionalProperties": {}}

    if isinstance(annotation, type) and issubclass(annotation, Enum):
        values = [member.value for member in annotation]
        schema = _literal_schema(values, path)
        return schema

    if isinstance(annotation, type) and typing.is_typeddict(annotation):
        try:
            hints = typing.get_type_hints(annotation, include_extras=True)
        except (NameError, TypeError) as exc:
            raise Problem(path, "could not resolve TypedDict field annotations") from exc
        required = set(getattr(annotation, "__required_keys__", hints))
        optional = set(getattr(annotation, "__optional_keys__", set()))
        properties = {}
        for name, hinted in hints.items():
            field_type = get_args(hinted)[0] if get_origin(hinted) in (typing.Required, typing.NotRequired) else hinted
            properties[name] = _type_schema(field_type, path + "." + name, depth + 1)
        # Required/NotRequired wrappers are part of the annotation on some Python versions.
        for name, hinted in hints.items():
            if get_origin(hinted) is typing.Required:
                required.add(name)
                optional.discard(name)
            elif get_origin(hinted) is typing.NotRequired:
                optional.add(name)
                required.discard(name)
        return {
            "type": "object",
            "required": sorted(required - optional),
            "properties": properties,
            "additionalProperties": False,
        }

    if isinstance(annotation, type) and is_dataclass(annotation):
        try:
            hints = typing.get_type_hints(annotation, include_extras=True)
        except (NameError, TypeError) as exc:
            raise Problem(path, "could not resolve dataclass field annotations") from exc
        properties, required = {}, []
        for field in fields(annotation):
            hinted = hints.get(field.name, field.type)
            properties[field.name] = _type_schema(hinted, path + "." + field.name, depth + 1)
            if field.default is DC_MISSING and field.default_factory is DC_MISSING:
                required.append(field.name)
        return {
            "type": "object",
            "required": required,
            "properties": properties,
            "additionalProperties": False,
        }

    raise Problem(path, f"unsupported Python type {getattr(annotation, '__name__', repr(annotation))}; provide an explicit JSON Schema")


def infer_schema(annotation, path):
    return _type_schema(annotation, path)


def semantic_name(annotation, explicit=None, *, component_id="component", port="value"):
    if explicit:
        return explicit
    if get_origin(annotation) in (typing.Union, types.UnionType):
        arguments = [item for item in get_args(annotation) if item is not type(None)]
        if len(arguments) == 1:
            annotation = arguments[0]
    if isinstance(annotation, type):
        name = {
            str: "string",
            int: "integer",
            float: "number",
            bool: "boolean",
            list: "array",
            dict: "object",
            type(None): "null",
        }.get(annotation, getattr(annotation, "__name__", "json"))
    else:
        origin = get_origin(annotation)
        if origin is Literal:
            name = "literal"
        elif origin in (list, typing.List):
            name = "array"
        elif origin in (dict, typing.Dict):
            name = "object"
        else:
            name = getattr(annotation, "__name__", "json")
    return f"{component_id}.{port}@1" if name == "bytes" else f"{name}@1"


def artifact_schema(semantic_type):
    return {
        "type": "object",
        "required": [
            "kind",
            "artifact_id",
            "semantic_type",
            "media_type",
            "filename",
            "size_bytes",
            "checksum",
        ],
        "properties": {
            "kind": {"const": "artifact"},
            "artifact_id": {"type": "string", "minLength": 1},
            "semantic_type": {"const": semantic_type},
            "media_type": {"type": "string", "minLength": 1},
            "filename": {"type": "string", "minLength": 1},
            "size_bytes": {"type": "integer", "minimum": 0},
            "checksum": {"type": "string", "pattern": "^sha256:[0-9a-f]{64}$"},
        },
        "additionalProperties": False,
    }


def reference_schema(semantic_type):
    return {
        "type": "object",
        "required": ["kind", "semantic_type", "locator", "revision"],
        "properties": {
            "kind": {"const": "reference"},
            "semantic_type": {"const": semantic_type},
            "locator": {"type": "string", "minLength": 1},
            "revision": {"type": "string", "minLength": 1},
        },
        "additionalProperties": False,
    }

