from factory import Artifact, Input, Result, agent


summarize_document = agent(
    id="reference.summarize-document",
    version="1.0.0",
    executor="m8.reference-agent",
    model="fixture",
    inputs=[Input("document", type=bytes, semantic_type="TextDocument@1",
                  representation="artifact", format="markdown")],
    outputs=[Artifact("summary", format="markdown", semantic_type="DocumentSummary@1",
                      constraints={"encoding": "utf-8", "nonempty": True})],
    results=[Result("COMPLETED", required_outputs=("summary",))],
    prompt="Summarize the supplied document into a concise Markdown summary.",
)
