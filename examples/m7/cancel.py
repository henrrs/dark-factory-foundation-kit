import time
from factory import StepContext, step

@step(id="test.cooperative-cancel", version="1.0.0")
def wait_for_cancel(ctx: StepContext) -> int:
    while not ctx.cancelled():
        time.sleep(0.01)
    return 1
