from typing import Literal
from factory import Input, Output, Result, human

review_change = human(
    id="governance.review-change",
    version="1.0.0",
    inputs=[
        Input(
            "change",
            type=dict,
            semantic_type="ChangeProposal@1",
            schema={
                "type": "object",
                "required": ["title", "impact"],
                "properties": {"title": {"type": "string"}, "impact": {"type": "string"}},
                "additionalProperties": False,
            },
        )
    ],
    fields=[
        Output("comment", type=str, required=False),
        Output("risk", type=Literal["LOW", "MEDIUM", "HIGH"], required=False),
    ],
    actions=[
        Result("APPROVED", required_outputs=("risk",)),
        Result("CHANGES_REQUESTED", required_outputs=("comment",)),
        Result("REJECTED", required_outputs=("comment", "risk")),
    ],
    instructions="Review the change, record a risk rating, and choose the action that best matches your assessment.",
    assignee="repository-owner",
)
