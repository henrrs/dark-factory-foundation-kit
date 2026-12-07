from pathlib import Path
from factory import Artifact, Input, Output, Parameter, StepContext, step
from transformations.normalizer import normalize_csv


PROJECT = Path(__file__).resolve().parent.parent

@step(
    id="reference.transform-csv",
    version="1.0.0",
    inputs=[Input("source_csv", type=bytes, semantic_type="CSVData@1",
                  representation="artifact", format="csv")],
    outputs=[
        Artifact("transformed_csv", format="csv", semantic_type="CSVData@1"),
        Output("records_processed", type=int),
    ],
    parameters=[Parameter("uppercase_column", type=str, default="")],
    source_root=Path(__file__).resolve().parent,
    support_root=PROJECT,
    dependencies=("attrs==26.1.0",),
)
def transform_csv(source_csv: dict, uppercase_column: str, ctx: StepContext) -> dict:
    source = ctx.artifact_path("source_csv").read_bytes()
    transformed, count = normalize_csv(source, uppercase_column)
    ctx.log.info("CSV normalization complete")
    ctx.metric("records_processed", count)
    ctx.progress(1)
    return {"transformed_csv": transformed, "records_processed": count}
