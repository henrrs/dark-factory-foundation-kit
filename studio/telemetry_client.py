"""Private JSON datagram client for registered implementations. No external dependencies."""

import json
import socket

MAX_FRAME = 2048


class Telemetry:
    def __init__(self, context):
        channel = context.get("telemetry")
        self.socket = None
        if channel is not None:
            self.socket = socket.fromfd(channel["fd"], socket.AF_UNIX, socket.SOCK_DGRAM)
            self.socket.set_inheritable(False)
            self.socket.setblocking(False)

    def _emit(self, **event):
        if self.socket is None:
            return False
        try:
            frame = json.dumps({"protocol_version": "1.0", **event}, allow_nan=False).encode("utf-8")
            if len(frame) <= MAX_FRAME:
                return self.socket.send(frame) == len(frame)
        except (OSError, ValueError, TypeError):
            pass
        return False

    def log(self, message, *, level="info"):
        return self._emit(kind="log", level=level, message=message)

    def progress(self, marker):
        return self._emit(kind="progress", marker=marker)

    def metric(self, name, value):
        return self._emit(kind="metric", name=name, value=value)
