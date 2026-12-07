"""Immutable values used by the Step authoring API."""

from dataclasses import dataclass
from typing import Any


class _Missing:
    pass


MISSING = _Missing()


@dataclass(frozen=True)
class Input:
    name: str
    type: Any = None
    semantic_type: str | None = None
    schema: dict | None = None
    required: bool | None = None
    representation: str = "value"
    format: str = "json"
    constraints: dict | None = None
    cardinality: str = "single"
    path: str | None = None
    project_json: bool = False


@dataclass(frozen=True)
class Output:
    name: str
    type: Any = None
    semantic_type: str | None = None
    schema: dict | None = None
    required: bool | None = None
    representation: str = "value"
    format: str = "json"
    constraints: dict | None = None
    cardinality: str = "single"
    path: str | None = None
    expression: str | None = None


def Artifact(
    name: str,
    *,
    format: str,
    semantic_type: str | None = None,
    schema: dict | None = None,
    required: bool = True,
    constraints: dict | None = None,
    path: str | None = None,
) -> Output:
    """Declare one immutable artifact output with a conventional safe binding."""
    return Output(
        name=name,
        type=bytes,
        semantic_type=semantic_type,
        schema=schema,
        required=required,
        representation="artifact",
        format=format,
        constraints=constraints,
        path=path,
    )


@dataclass(frozen=True)
class Parameter:
    """Explicit execution configuration; defaults never turn inputs into parameters."""

    name: str | None = None
    type: Any = None
    default: Any = MISSING
    required: bool | None = None
    semantic_type: str | None = None
    schema: dict | None = None


@dataclass(frozen=True)
class Result:
    name: str
    required_outputs: tuple[str, ...] = ()
    postconditions: tuple[str, ...] = ()

    def __init__(self, name: str, required_outputs=(), postconditions=()):
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "required_outputs", (required_outputs,) if isinstance(required_outputs, str) else tuple(required_outputs))
        object.__setattr__(self, "postconditions", (postconditions,) if isinstance(postconditions, str) else tuple(postconditions))


@dataclass(frozen=True)
class Rule:
    when: str
    result: str


@dataclass(frozen=True)
class StepOutcome:
    """Optional explicit business result returned by a deterministic function."""

    result: str
    outputs: dict

