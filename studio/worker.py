"""Private worker entry point. The supervisor owns its process group."""

import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.strategies import STRATEGIES
from studio.wire import Problem, canonical
import json


def main():
    ctx = json.loads(Path("request.json").read_bytes())
    if len(sys.argv) == 2:
        ctx["telemetry_fd"] = int(sys.argv[1])
    fault = ctx["fault"]
    if fault in ("hang", "heartbeat_loss", "no_progress"):
        # Fault injections use a real unresponsive process and descendant.
        import signal

        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        child = subprocess.Popen(
            [
                sys.executable,
                "-I",
                "-c",
                "import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); time.sleep(86400)",
            ]
        )
        Path("fault-pids.json").write_text(json.dumps([os.getpid(), child.pid]))
        while True:
            time.sleep(60)
    try:
        if fault == "retry_once":
            raise Problem("attempt", "injected transient failure", "TRANSIENT")
        if fault == "script_error":
            ctx["request"]["inputs"] = {}  # exercise actual fixed script failure
        proposal = STRATEGIES[ctx["definition"]["implementation"]["type"]](ctx)
        if fault == "missing_output" and proposal["kind"] == "Completed":
            for f in Path("outputs").rglob("*"):
                if f.is_file():
                    f.unlink()
            proposal["outputs"] = {}
    except (Problem, ValueError, KeyError, TypeError, OSError) as exc:
        err = (
            exc
            if isinstance(exc, Problem)
            else Problem("executor", "adapter could not produce a result", "ADAPTER_ERROR")
        )
        proposal = {
            "kind": "Failed",
            "error": {**err.public(), "category": "executor", "retryable": err.code == "TRANSIENT"},
        }
    Path("proposal.json").write_bytes(canonical(proposal))


if __name__ == "__main__":
    main()
