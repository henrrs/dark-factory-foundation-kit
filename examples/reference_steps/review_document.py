from typing import Literal
from factory import Input, Output, Result, human


review_document = human(
    id="reference.review-document",
    version="1.0.0",
    inputs=[Input("document", type=bytes, semantic_type="TextDocument@1",
                  representation="artifact", format="markdown")],
    fields=[
        Output("comment", type=str, required=False),
        Output("review_notes", type=list[str], required=False),
    ],
    actions=[
        Result("APPROVED", required_outputs=("comment",)),
        Result("REJECTED", required_outputs=("comment",)),
        Result("REQUEST_CHANGES", required_outputs=("comment", "review_notes")),
    ],
    instructions="Read the document, record a comment, add notes when requesting changes, then choose an action.",
    assignee="repository-owner",
)
