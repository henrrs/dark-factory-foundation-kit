"""Independent local watchdog. A pipe EOF, lease expiry or STOP revokes the child group."""

import ctypes
import json
import os
from pathlib import Path
import resource
import selectors
import signal
import subprocess
import sys
import time


def group_alive(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False


def stop_group(proc, grace):
    def reap():
        proc.poll()
        if proc.returncode is not None:
            try:
                while os.waitpid(-1, os.WNOHANG)[0]:
                    pass
            except ChildProcessError:
                pass

    for sig, seconds in ((signal.SIGTERM, grace), (signal.SIGKILL, 1)):
        reap()
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            break
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            reap()
            if not group_alive(proc.pid):
                break
            time.sleep(0.015)
    reap()
    return "released" if not group_alive(proc.pid) else "quarantined"


def emit(msg):
    try:
        print(json.dumps(msg), flush=True)
    except BrokenPipeError:
        pass


def main():
    if sys.platform == "linux":
        ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)  # adopt orphan descendants for waitpid
    lease, hard, interval, grace = map(float, sys.argv[1:5])
    heartbeat = sys.argv[5] == "on"
    telemetry_fds = tuple(map(int, sys.argv[6:]))
    with selectors.DefaultSelector() as sel:
        sel.register(0, selectors.EVENT_READ)
        if time.monotonic() >= min(lease, hard):
            report = {"type": "stopped", "reason": "deadline", "cleanup": "released", "exit_code": None}
            Path("cleanup.tmp").write_text(json.dumps(report))
            os.replace("cleanup.tmp", "cleanup.json")
            emit(report)
            return
        proc = subprocess.Popen(
            [sys.executable, "-I", str(Path(__file__).with_name("worker.py")), *map(str, telemetry_fds)],
            pass_fds=telemetry_fds,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        for fd in telemetry_fds:
            os.close(fd)
        seq = 0
        due = time.monotonic() + interval
        reason = "completed"
        pending = b""
        try:
            emit({"type": "started"})
            while proc.poll() is None:
                now = time.monotonic()
                if now >= min(lease, hard):
                    reason = "deadline"
                    break
                if now >= due:
                    seq += 1
                    if heartbeat:
                        emit({"type": "heartbeat", "seq": seq})
                    due = now + interval
                if sel.select(max(0, min(0.05, due - now, lease - now, hard - now))):
                    chunk = os.read(0, 4096)
                    if not chunk:
                        reason = "revoked"
                        break
                    pending += chunk
                    lines = pending.split(b"\n")
                    pending = lines.pop()
                    if b"STOP" in lines:
                        reason = "revoked"
                        break
                    if time.monotonic() >= min(lease, hard):
                        reason = "deadline"
                        break
                    for line in lines:
                        lease = min(hard, float(line))
        finally:
            disposition = stop_group(proc, grace)
            usage = resource.getrusage(resource.RUSAGE_CHILDREN)
            report = {
                "type": "stopped",
                "reason": reason,
                "cleanup": disposition,
                "exit_code": proc.returncode,
                "child_cpu_s": usage.ru_utime + usage.ru_stime,
                "child_maxrss_kib": usage.ru_maxrss,
            }
            Path("cleanup.tmp").write_text(json.dumps(report))
            os.replace("cleanup.tmp", "cleanup.json")
            emit(report)


if __name__ == "__main__":
    main()
