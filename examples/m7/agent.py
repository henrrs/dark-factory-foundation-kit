from typing import Literal
from factory import Artifact, Input, Output, Result, agent

release_brief = agent(
    id="release.prepare-brief",
    version="1.0.0",
    executor="m7.fake-release-agent",
    model="fixture",
    inputs=[
        Input(
            "release",
            type=dict,
            semantic_type="ReleaseCandidate@1",
            schema={
                "type": "object",
                "required": ["version", "change_summary"],
                "properties": {"version": {"type": "string"}, "change_summary": {"type": "string"}},
                "additionalProperties": False,
            },
        ),
        Input("open_findings", type=int, semantic_type="FindingCount@1"),
    ],
    outputs=[
        Artifact("brief", format="markdown", semantic_type="ReleaseBrief@1", constraints={"encoding": "utf-8", "required_sections": ["Release", "Risk"]}),
        Output("risk", type=Literal["LOW", "HIGH"], semantic_type="ReleaseRisk@1"),
    ],
    results=[
        Result("READY", required_outputs=("brief", "risk")),
        Result("REVIEW_REQUIRED", required_outputs=("brief", "risk")),
    ],
    prompt="Summarize the release candidate and its open findings. Return a concise risk brief.",
)
