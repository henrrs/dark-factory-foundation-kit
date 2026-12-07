import json
from pathlib import Path
import sys


context = json.load(sys.stdin)
binding = context["bindings"]["inputs"]["specification"]
data = Path(binding["path"]).read_bytes()
report = {
    "size_bytes": len(data),
    "headings": [line[3:] for line in data.decode().splitlines() if line.startswith("## ")],
}
json.dump({"result": "COMPLETED", "outputs": {"inspection": report}, "log": "Report written"}, sys.stdout)
print("Trusted fixture completed", file=sys.stderr)
