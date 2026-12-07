from typing import Annotated
from factory import Output, Parameter, StepContext, step

@step(
    id="finance.summarize-balance",
    version="1.0.0",
    outputs=[Output("net", type=float, semantic_type="NetAmount@1"), Output("line_count", type=int)],
)
def summarize(
    credits: list[float],
    debits: list[float],
    rounding: Annotated[int, Parameter(default=2)],
    ctx: StepContext,
) -> dict[str, float]:
    net = round(sum(credits) - sum(debits), rounding)
    ctx.log.info("Balance summary computed")
    return {"net": net, "line_count": len(credits) + len(debits)}
