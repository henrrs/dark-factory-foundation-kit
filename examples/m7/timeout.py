from factory import step

@step(
    id="test.watchdog-timeout",
    version="1.0.0",
    policy={
        "heartbeat_interval_s": 1,
        "heartbeat_timeout_s": 2,
        "attempt_timeout_s": 4,
        "execution_timeout_s": 5,
        "max_attempts": 1,
        "graceful_timeout_s": 0,
    },
)
def bounded(value: int) -> int:
    return value
