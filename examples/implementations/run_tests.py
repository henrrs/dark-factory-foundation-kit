import json
import sys


request = json.load(sys.stdin)["request"]
coverage = request["inputs"]["coverage"]
passed = coverage >= request["parameters"]["minimum_coverage"]
json.dump(
    {
        "result": "COMPLETED",
        "outputs": {"test_report": {"coverage": coverage, "passed": passed}},
        "log": "Report written",
    },
    sys.stdout,
)
print("Trusted fixture completed", file=sys.stderr)
