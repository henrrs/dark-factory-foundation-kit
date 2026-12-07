"""Deterministic fake agent for a transit accessibility notice."""

import json
import sys


inputs = json.load(sys.stdin)["request"]["inputs"]
if inputs["lift_available"]:
    reply = {"result": "AVAILABLE", "outputs": {"details": {"alternative_required": False}}}
else:
    reply = {
        "result": "DIVERT",
        "outputs": {
            "details": {"alternative_required": True},
            "notice": f"Lift out of service at {inputs['station']}. Use the signed step-free route.\n",
            "bulletin": {
                "kind": "reference",
                "semantic_type": "ServiceBulletin@1",
                "locator": inputs["bulletin_id"],
                "revision": inputs["revision"],
            },
        },
    }
json.dump(reply, sys.stdout)
