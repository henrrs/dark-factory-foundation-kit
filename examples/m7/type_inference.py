from dataclasses import dataclass
from enum import Enum
from typing import Annotated, Literal, NotRequired, Optional, TypedDict
from factory import Output, Parameter, Result, StepOutcome, step

@dataclass
class Statistics:
    average: float
    maximum: float
    comment: Optional[str] = None

class Payload(TypedDict):
    label: str
    score: int
    detail: NotRequired[str]

class Mode(Enum):
    FAST = "fast"
    CAREFUL = "careful"

@dataclass
class ShippingRequest:
    weight: float
    mode: Mode

@step(id="test.calculate-statistics", version="1.0.0")
def calculate_statistics(
    values: list[float],
    label: Optional[str],
    title: str = "untitled",
    scale: Annotated[float, Parameter(default=1.5)] = 1.5,
) -> Statistics:
    scaled = [value * scale for value in values]
    return Statistics(sum(scaled) / len(scaled), max(scaled), label or title)

@step(
    id="test.single-structured-output",
    version="1.0.0",
    outputs=[Output("statistics", type=Statistics, semantic_type="Statistics@1")],
)
def single_structured_output(values: list[float]) -> Statistics:
    return Statistics(sum(values) / len(values), max(values))

@step(id="test.typed-dict-output", version="1.0.0")
def typed_dict_output(label: str, score: int) -> Payload:
    return {"label": label, "score": score}

@step(id="test.enum-literal", version="1.0.0")
def enum_literal(mode: Mode, count: Literal[1, 2, 3]) -> Literal["FAST", "SLOW"]:
    return "FAST" if mode is Mode.FAST and count < 3 else "SLOW"

@step(id="test.dataclass-input", version="1.0.0")
def shipping_cost(request: ShippingRequest) -> float:
    multiplier = 1.5 if request.mode is Mode.FAST else 1.0
    return request.weight * multiplier

@step(id="test.unsupported-set", version="1.0.0")
def unsupported_set(values: set[int]) -> int:
    return len(values)

@step(id="test.unsupported-union", version="1.0.0")
def unsupported_union(value: int | str) -> str:
    return str(value)

@step(
    id="test.custom-outcome",
    version="1.0.0",
    outputs=[Output("accepted", type=bool)],
    results=["ACCEPTED", "DECLINED"],
)
def custom_outcome(value: int) -> StepOutcome:
    return StepOutcome("ACCEPTED" if value > 0 else "DECLINED", {"accepted": value > 0})

@step(
    id="test.invalid-output",
    version="1.0.0",
    outputs=[Output("count", type=int, schema={"type": "integer", "minimum": 0})],
)
def invalid_output() -> int:
    return -1

@step(
    id="test.failed-postcondition",
    version="1.0.0",
    results=[Result("COMPLETED", postconditions=("outputs.result > 0",))],
)
def failed_postcondition() -> int:
    return 0
