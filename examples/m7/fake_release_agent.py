"""Deterministic fake provider for the M7 Agent acceptance example."""

import json
import sys

context = json.load(sys.stdin)
request = context["request"]
release = request["inputs"]["release"]
findings = request["inputs"]["open_findings"]
risk = "HIGH" if findings else "LOW"
result = "REVIEW_REQUIRED" if findings else "READY"
brief = f"# Release\n\nVersion: {release['version']}\n\n{release['change_summary']}\n\n## Risk\n\nRisk level: {risk}\nOpen findings: {findings}\n"
json.dump({"result": result, "outputs": {"brief": brief, "risk": risk}}, sys.stdout)
