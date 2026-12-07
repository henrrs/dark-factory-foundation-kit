from factory import Input, Parameter, Rule, gate


coverage_schema = {
    "type": "object",
    "required": ["coverage"],
    "properties": {"coverage": {"type": "number", "minimum": 0, "maximum": 100}},
    "additionalProperties": False,
}
quality_schema = {
    "type": "object",
    "required": ["critical_issues"],
    "properties": {"critical_issues": {"type": "integer", "minimum": 0}},
    "additionalProperties": False,
}

quality_gate = gate(
    id="reference.quality-gate",
    version="1.0.0",
    inputs=[
        Input("coverage_report", type=dict, semantic_type="CoverageReport@1", schema=coverage_schema,
              representation="artifact", format="json", project_json=True),
        Input("quality_report", type=dict, semantic_type="QualityReport@1", schema=quality_schema,
              representation="artifact", format="json", project_json=True),
    ],
    parameters=[Parameter("minimum_coverage", type=float, default=80.0)],
    rules=[Rule("inputs.coverage_report.coverage > parameters.minimum_coverage && inputs.quality_report.critical_issues == 0", "PASSED")],
    default="FAILED",
)
