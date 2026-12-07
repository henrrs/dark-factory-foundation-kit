from factory import Output, step


@step(
    id="reference.calculate-statistics",
    version="1.0.0",
    outputs=[
        Output("minimum", type=float),
        Output("maximum", type=float),
        Output("average", type=float),
        Output("count", type=int),
    ],
    preconditions=("len(inputs.numbers) > 0",),
)
def calculate_statistics(numbers: list[float]) -> dict:
    return {
        "minimum": min(numbers),
        "maximum": max(numbers),
        "average": sum(numbers) / len(numbers),
        "count": len(numbers),
    }
