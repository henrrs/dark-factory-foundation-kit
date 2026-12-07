from factory import Input, Parameter, Rule, gate

quality_gate = gate(
    id="release.quality-decision",
    version="1.0.0",
    inputs=[
        Input(
            "quality",
            type=dict,
            semantic_type="QualityReport@1",
            schema={
                "type": "object",
                "required": ["coverage"],
                "properties": {"coverage": {"type": "number", "minimum": 0, "maximum": 100}},
                "additionalProperties": False,
            },
        ),
        Input("critical_findings", type=int, semantic_type="FindingCount@1"),
    ],
    parameters=[Parameter("minimum_coverage", type=float, default=85.0)],
    rules=[
        Rule("inputs.quality.coverage >= parameters.minimum_coverage && inputs.critical_findings == 0", "APPROVED"),
        Rule("inputs.critical_findings > 0", "REJECTED"),
    ],
    default="REVIEW_REQUIRED",
)
