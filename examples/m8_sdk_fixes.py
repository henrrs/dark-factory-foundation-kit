"""Small regression Steps for known M7 SDK defects."""

from typing import Annotated
from factory import Artifact, Input, Output, Parameter, Result, step


@step(
    id="testing.m8-binary-artifact",
    version="1.0.0",
    outputs=[Artifact("payload", format="binary", constraints={"nonempty": True})],
)
def binary_artifact() -> bytes:
    return b"abc\x00"


@step(id="testing.m8-duplicate-input", version="1.0.0")
def duplicate_input(
    left: Annotated[int, Input("shared")],
    right: Annotated[str, Input("shared")],
) -> str:
    return f"{left}:{right}"


@step(
    id="testing.m8-duplicate-outputs",
    version="1.0.0",
    outputs=[Output("shared", type=int), Output("shared", type=str)],
)
def duplicate_outputs(left: int, right: str) -> dict:
    return {"shared": left}


@step(
    id="testing.m8-duplicate-parameters",
    version="1.0.0",
    parameters=[Parameter("tuning"), Parameter("tuning")],
)
def duplicate_parameters(first: int, second: int) -> int:
    return first + second


@step(
    id="testing.m8-missing-result-output",
    version="1.0.0",
    results=[Result("COMPLETED", required_outputs=("missing",))],
)
def missing_result_output() -> int:
    return 1


@step(
    id="testing.m8-binding-collision",
    version="1.0.0",
    outputs=[
        Artifact("first", format="binary", path="outputs/shared.bin"),
        Artifact("second", format="binary", path="outputs/shared.bin"),
    ],
)
def binding_collision() -> dict:
    return {"first": b"one", "second": b"two"}


@step(
    id="testing.m8-precondition",
    version="1.0.0",
    preconditions="inputs.value > 0",
)
def require_positive(value: int) -> int:
    return value


@step(
    id="testing.m8-invariant",
    version="1.0.0",
    invariants="inputs.value > 0",
)
def invariant_positive(value: int) -> int:
    return value
