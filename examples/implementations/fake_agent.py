import json
import sys


item = json.load(sys.stdin)["request"]["inputs"]["work_item"]
markdown = (
    f"# Technical Specification\n\n## Overview\n{item['title']}\n\n"
    f"## Requirements\n- Review work item {item['id']}.\n\n"
    "## Acceptance Criteria\n- Validate the published specification.\n"
)
json.dump(
    {
        "result": "GENERATED",
        "outputs": {"specification": markdown, "metadata": {"work_item_id": item["id"]}},
    },
    sys.stdout,
)
