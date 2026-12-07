import queue
import socket
import sqlite3
import threading
import time

from .domain import envelope
from .telemetry_client import MAX_FRAME
from .wire import parse, Problem


class TelemetryPublisher:
    def __init__(self, store, clock, sink=None):
        self.store, self.clock = store, clock
        self.sink = sink
        self.queue = queue.Queue(maxsize=256)
        self.dropped = 0
        self.drop_lock = threading.Lock()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def put(self, key, attempt, channel, name, data):
        try:
            self.queue.put_nowait((key, attempt, channel, name, data))
        except queue.Full:
            self.note_drop()

    def note_drop(self):
        with self.drop_lock:
            self.dropped += 1

    def _loop(self):
        while True:
            msg = self.queue.get()
            try:
                if msg is None:
                    return
                key, attempt, channel, name, data = msg
                if self.sink:
                    self.sink(msg)
                with self.store.transaction():
                    r = self.store.load(key)
                    # Correlate buffered observations to their originating segment.
                    view = {**r, "attempts": [a for a in r["attempts"] if a["id"] == attempt]}
                    self.store.event(view, self.clock(), name, data, channel)
                    r["sequence"] = view["sequence"]
                    self.store.save(r)
            except Exception:
                self.note_drop()
            finally:
                self.queue.task_done()

    def close(self):
        self.queue.put(None)
        self.thread.join()


class AttemptTelemetry:
    """An anonymous, non-blocking datagram channel separate from watchdog IPC and stdout."""

    def __init__(self, observe, on_drop):
        self.receiver, self.sender = socket.socketpair(type=socket.SOCK_DGRAM)
        self.receiver.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 16_384)
        self.sender.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 16_384)
        self.receiver.settimeout(0.025)
        self.sender.setblocking(False)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._receive, args=(observe, on_drop), daemon=True)

    def _receive(self, observe, on_drop):
        window = -1
        count = 0
        # Process a bounded final batch when the supervisor confirms process-group cleanup.
        draining = False
        remaining = 64
        while remaining:
            if self.stop.is_set():
                draining = True
                remaining -= 1
            try:
                raw = self.receiver.recv(MAX_FRAME + 1)
            except TimeoutError:
                if draining:
                    break
                continue
            except OSError:
                on_drop()
                break
            current = int(time.monotonic())
            if window != current:
                window, count = current, 0
            count += 1
            if count > 64 or len(raw) > MAX_FRAME:
                on_drop()
                continue
            try:
                event = parse(raw)
                envelope("program_event", event)
                if not observe(event):
                    on_drop()
            except (Problem, sqlite3.Error):
                on_drop()

    def close(self):
        self.sender.close()
        self.stop.set()
        if self.thread.ident is not None:
            self.thread.join()
        self.receiver.close()
