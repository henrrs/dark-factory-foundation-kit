from factory import Input, Parameter, Rule, gate


complexity_gate = gate(
    id="reference.complexity-gate",
    version="1.0.0",
    inputs=[Input("complexity_score", type=float, semantic_type="ComplexityScore@1")],
    parameters=[
        Parameter("low_max", type=float, default=5.0),
        Parameter("medium_max", type=float, default=15.0),
    ],
    rules=[
        Rule("inputs.complexity_score <= parameters.low_max", "LOW"),
        Rule("inputs.complexity_score > parameters.low_max && inputs.complexity_score <= parameters.medium_max", "MEDIUM"),
        Rule("inputs.complexity_score > parameters.medium_max", "HIGH"),
    ],
    default="HIGH",
)
