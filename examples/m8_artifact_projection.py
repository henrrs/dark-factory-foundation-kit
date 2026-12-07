"""Public SDK example: two JSON artifacts projected into a typed Gate."""

from factory import Artifact, Input, Rule, gate, step


@step(
    id="engineering.test-reports",
    version="1.0.0",
    outputs=[
        Artifact("coverage", format="json", semantic_type="CoverageReport@1"),
        Artifact("sonar", format="json", semantic_type="SonarReport@1"),
        Artifact("invalid_coverage", format="json", semantic_type="CoverageReport@1"),
    ],
)
def publish_reports(coverage_value: int, critical_issues: int) -> dict[str, bytes]:
    return {
        "coverage": f'{{"coverage": {coverage_value}}}'.encode(),
        "sonar": f'{{"critical_issues": {critical_issues}}}'.encode(),
        "invalid_coverage": b'{}',
    }


quality_gate = gate(
    id="engineering.quality-gate",
    version="1.0.0",
    inputs=[
        Input(
            "coverage",
            type=dict,
            semantic_type="CoverageReport@1",
            schema={
                "type": "object",
                "required": ["coverage"],
                "properties": {"coverage": {"type": "number"}},
                "additionalProperties": False,
            },
            representation="artifact",
            format="json",
            project_json=True,
        ),
        Input(
            "sonar",
            type=dict,
            semantic_type="SonarReport@1",
            schema={
                "type": "object",
                "required": ["critical_issues"],
                "properties": {"critical_issues": {"type": "integer", "minimum": 0}},
                "additionalProperties": False,
            },
            representation="artifact",
            format="json",
            project_json=True,
        ),
    ],
    rules=[
        Rule(
            "inputs.coverage.coverage > 80 && inputs.sonar.critical_issues == 0",
            "APPROVED",
        )
    ],
    default="REJECTED",
)
