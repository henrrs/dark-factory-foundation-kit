from factory import StepContext, step

@step(
    id="records.count-instrumented",
    version="1.0.0",
    policy={"progress_timeout_s": 30},
)
def count_records(records: list[int], ctx: StepContext) -> int:
    ctx.log.info("Counting records")
    for index, _record in enumerate(records, start=1):
        ctx.progress(index, len(records))
        ctx.metric("records_seen", index)
    return len(records)
