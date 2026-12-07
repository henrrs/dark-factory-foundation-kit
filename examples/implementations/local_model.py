"""Loopback bridge for the original optional model integration."""

import http.client
import json
import sys


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


ctx = json.load(sys.stdin)
port = ctx["options"].get("port")
if port is None:
    sys.exit(78)

payload = {"model": ctx["model"], "prompt": ctx["prompt"], "stream": False, "format": "json"}
conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
try:
    conn.request("POST", "/api/generate", json.dumps(payload), {"Content-Type": "application/json"})
    response = conn.getresponse()
    if response.status != 200:
        sys.exit(78)
    raw = response.read(1_048_577)
    if len(raw) > 1_048_576:
        sys.exit(1)
    # Keep strict response parsing in the worker, including duplicate-key rejection.
    answer = json.loads(raw, object_pairs_hook=unique)["response"]
    value = json.loads(answer, object_pairs_hook=unique)
    if isinstance(value, dict) and set(value) == {"markdown", "metadata"}:
        # Compatibility for the original specification adapter. New replies use the shared protocol.
        answer = json.dumps(
            {
                "result": "GENERATED",
                "outputs": {"specification": value["markdown"], "metadata": value["metadata"]},
            },
            allow_nan=False,
        )
    sys.stdout.write(answer)
except (OSError, http.client.HTTPException):
    sys.exit(78)
finally:
    conn.close()
