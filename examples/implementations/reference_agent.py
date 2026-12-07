"""DETERMINISTIC FAKE for local Step Foundation examples; no model is called."""

import json
from pathlib import Path
import sys


private = json.load(sys.stdin)
request = private["request"]
definition = private["contract"]
inputs = request["inputs"]
outputs = {}
result = "COMPLETED"

if "summary" in definition["outputs"]:
    binding = private["bindings"]["inputs"]["document"]
    text = Path(binding["path"]).read_text(encoding="utf-8")
    words = text.split()
    summary = " ".join(words[:80])
    outputs["summary"] = summary or "No document text was provided."
elif "classification" in definition["outputs"]:
    requirements = inputs.get("requirements", [])
    categories = inputs.get("categories", [])
    items = []
    for requirement in requirements:
        normalized = requirement.lower()
        selected = next((category for category in categories if category.lower() in normalized),
                        categories[0] if categories else "Unclassified")
        items.append({"requirement": requirement, "category": selected})
    outputs["classification"] = {"items": items}
    result = "CLASSIFIED" if requirements and categories else "INSUFFICIENT_INFORMATION"

json.dump({"result": result, "outputs": outputs}, sys.stdout)
