"""Optional execution services injected by the supervised function adapter."""

from pathlib import Path
from typing import Callable

from studio.telemetry_client import Telemetry
from studio.wire import safe_path, need


class _Log:
    def __init__(self, channel):
        self._channel = channel

    def debug(self, message):
        return self._channel.log(message, level="debug")

    def info(self, message):
        return self._channel.log(message, level="info")

    def warn(self, message):
        return self._channel.log(message, level="warn")

    def error(self, message):
        return self._channel.log(message, level="error")


class StepContext:
    """Runtime context. It carries observations and paths, never lifecycle authority."""

    def __init__(self, private, *, cancelled: Callable[[], bool] = lambda: False, telemetry=None):
        self.execution_id = private.get("request", {}).get("execution_id")
        self.attempt_id = private.get("request", {}).get("attempt_id")
        self.deadline = private.get("request", {}).get("deadline")
        self._private = private
        self._cancelled = cancelled
        self._telemetry = telemetry or Telemetry(private)
        self.log = _Log(self._telemetry)

    @classmethod
    def for_test(cls, *, cancelled=False):
        """Create a recording context for direct unit calls, without a runtime."""
        events = []

        class Recorder:
            def log(self, message, *, level="info"):
                events.append({"kind": "log", "level": level, "message": message})
                return True

            def metric(self, name, value):
                events.append({"kind": "metric", "name": name, "value": value})
                return True

            def progress(self, marker):
                events.append({"kind": "progress", "marker": marker})
                return True

        cancelled_check = cancelled if callable(cancelled) else lambda: bool(cancelled)
        context = cls({}, cancelled=cancelled_check, telemetry=Recorder())
        context.test_events = events
        return context

    def metric(self, name, value):
        return self._telemetry.metric(name, value)

    def progress(self, completed, total=None):
        need(type(completed) is int and completed > 0, "context.progress.completed", "positive integer required")
        if total is not None:
            need(type(total) is int and total > 0 and completed <= total, "context.progress.total", "valid total required")
        return self._telemetry.progress(completed)

    def artifact_path(self, name):
        """Return a bound, attempt-local materialized input path."""
        bindings = self._private.get("bindings", {}).get("inputs", {})
        need(name in bindings, "context.artifact_path", "input has no file binding")
        binding = bindings[name]
        need(binding.get("target") in ("file", "json_file"), "context.artifact_path", "input is not materialized")
        relative = safe_path(binding.get("path"), "inputs")
        path = Path.cwd()
        for part in relative.split("/"):
            path = path / part
            need(not path.is_symlink(), "context.artifact_path", "symbolic link rejected")
        need(path.is_file(), "context.artifact_path", "materialized input is unavailable")
        return path

    def cancelled(self):
        """Cooperative hint set by SIGTERM; the watchdog still enforces termination."""
        return bool(self._cancelled())

