from factory import Artifact, StepContext, step


@step(
    id="reference.generate-report",
    version="1.0.0",
    outputs=[Artifact("report", format="markdown", semantic_type="TextDocument@1")],
)
def generate_report(data: dict, ctx: StepContext) -> bytes:
    lines = ["# Data Report", ""]
    for name, value in sorted(data.items()):
        lines.append(f"- **{name}**: {value}")
    lines.append("")
    ctx.log.info("Markdown report rendered")
    return "\n".join(lines).encode("utf-8")
