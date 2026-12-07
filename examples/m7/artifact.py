from factory import Artifact, step

@step(
    id="report.render-coverage",
    version="1.0.0",
    outputs=[Artifact("report", format="markdown", constraints={"encoding": "utf-8", "nonempty": True})],
)
def render_coverage(component: str, coverage: float) -> str:
    return f"# Coverage report\n\nComponent: {component}\n\nCoverage: {coverage:.1f}%\n"
