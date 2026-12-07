"""Reconcile observed inventory with a declared target and emit a CSV discrepancy report."""

import csv
import io
import json
from pathlib import Path
import sys

from telemetry_client import Telemetry


context = json.load(sys.stdin)
observations = Telemetry(context)
observations.log("Reading inventory counts")
request = context["request"]
observed_path = context["bindings"]["inputs"]["observed"]["path"]
observed = json.loads(Path(observed_path).read_text(encoding="utf-8"))
observations.progress(1)
item = request["inputs"]["sku"]
expected = request["parameters"]["expected"]
delta = observed[item] - expected
observations.metric("inventory_delta", delta)
outputs = {"delta": delta}
result = "BALANCED"
if delta:
    result = "VARIANCE"
    buffer = io.StringIO(newline="")
    table = csv.writer(buffer, lineterminator="\n")
    table.writerow(["sku", "expected", "observed", "delta"])
    table.writerow([item, expected, observed[item], delta])
    outputs["discrepancies"] = buffer.getvalue()
observations.progress(2)
json.dump({"result": result, "outputs": outputs}, sys.stdout)
