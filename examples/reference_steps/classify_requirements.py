from factory import Input, Output, Result, agent


classification_schema = {
    "type": "object",
    "required": ["items"],
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["requirement", "category"],
                "properties": {
                    "requirement": {"type": "string", "minLength": 1},
                    "category": {"type": "string", "minLength": 1},
                },
                "additionalProperties": False,
            },
        }
    },
    "additionalProperties": False,
}

classify_requirements = agent(
    id="reference.classify-requirements",
    version="1.0.0",
    executor="m8.reference-agent",
    model="fixture",
    inputs=[
        Input("requirements", type=list[str]),
        Input("categories", type=list[str]),
    ],
    outputs=[Output("classification", type=dict, schema=classification_schema)],
    results=[
        Result("CLASSIFIED", required_outputs=("classification",)),
        Result("INSUFFICIENT_INFORMATION", required_outputs=("classification",)),
    ],
    prompt="Classify each requirement into one of the supplied categories. If either list is empty, report insufficient information.",
)
