#!/usr/bin/env bash
# Reproduce the Developer Guide in disposable authoring and data directories.
set -euo pipefail
PYTHON="${1:-.venv/bin/python}"
DEMO_DIR="$(mktemp -d)"
trap 'rm -rf "$DEMO_DIR"' EXIT
mkdir -p "$DEMO_DIR/math/fixtures" "$DEMO_DIR/agent" "$DEMO_DIR/human" "$DEMO_DIR/gate"
cat > "$DEMO_DIR/math/step.py" <<'PY'
from factory import step

@step(id="tutorial.double", version="1.0.0")
def double(value: int) -> int:
    return value * 2
PY
cat > "$DEMO_DIR/math/test_unit.py" <<'PY'
from step import double

assert double(5) == 10
assert double(-2) == -4
PY
PYTHONPATH=. "$PYTHON" "$DEMO_DIR/math/test_unit.py"
"$PYTHON" -c 'import json; print(json.dumps(dict(inputs=dict(value=5), parameters={})))' > "$DEMO_DIR/math/fixtures/input.json"
"$PYTHON" -m factory step validate "$DEMO_DIR/math/step.py"
"$PYTHON" -m factory step inspect "$DEMO_DIR/math/step.py"
"$PYTHON" -m factory step test "$DEMO_DIR/math/step.py" --fixture "$DEMO_DIR/math/fixtures/input.json"
"$PYTHON" -m factory step build "$DEMO_DIR/math/step.py" --output "$DEMO_DIR/math/package"
"$PYTHON" -m factory step export "$DEMO_DIR/math/step.py" --output "$DEMO_DIR/double.dfstep"
"$PYTHON" -m factory step inspect-package "$DEMO_DIR/double.dfstep"
"$PYTHON" -m factory step import "$DEMO_DIR/double.dfstep" --output "$DEMO_DIR/math/restored"
"$PYTHON" -m factory step publish "$DEMO_DIR/math/step.py" --registry "$DEMO_DIR/operator/implementations.json" --data "$DEMO_DIR/state"
"$PYTHON" -m factory step export-published --id tutorial.double --version 1.0.0 --data "$DEMO_DIR/state" --implementations "$DEMO_DIR/operator/implementations.json" --output "$DEMO_DIR/published.dfstep"
cmp "$DEMO_DIR/double.dfstep" "$DEMO_DIR/published.dfstep"
DF_ARCHIVE_DIGEST="sha256:$(sha256sum "$DEMO_DIR/double.dfstep" | cut -d' ' -f1)"
"$PYTHON" -m factory step test-package "$DEMO_DIR/double.dfstep" \
  --digest "$DF_ARCHIVE_DIGEST" --fixture "$DEMO_DIR/math/fixtures/input.json"
"$PYTHON" - "$DEMO_DIR" <<'PYTHON_CHECK'
import json
from pathlib import Path
import selectors
import subprocess
import sys
import time
from urllib.request import Request, urlopen

workspace = Path(sys.argv[1])
command = [sys.executable, "-m", "studio", "--port", "0", "--data", str(workspace / "state"),
           "--implementations", str(workspace / "operator" / "implementations.json")]
with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as server:
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(server.stdout, selectors.EVENT_READ)
            assert selector.select(20), "Studio did not announce its port"
        base = server.stdout.readline().split()[-1]

        def request(path, body=None):
            data = None if body is None else json.dumps(body).encode()
            with urlopen(Request(base + path, data=data, headers={"Content-Type": "application/json"}),
                         timeout=5) as response:
                return json.load(response)

        item = next(item for item in request("/api/catalog")["definitions"]
                    if item["ref"]["id"] == "tutorial.double")
        run = request("/api/runs", {"protocol_version": "1.0", "definition_ref": item["ref"],
                                  "fixture": {"inputs": {"value": 5}, "parameters": {}}})
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            result = request("/api/runs/" + run["execution_id"])
            if result["terminal"]:
                break
            time.sleep(0.05)
        assert result["status"] == "SUCCEEDED", result["status"]
        assert result["terminal"]["outputs"] == {"result": 10}
        print("PASS published tutorial.double in an isolated Studio: result=10")
    finally:
        server.terminate()
        try:
            server.wait(8)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
PYTHON_CHECK
PYTHONPATH=examples/reference_steps/transform_csv "$PYTHON" -c "from tests.test_transform import test_csv_normalization; test_csv_normalization()"
cp examples/m7/agent.py "$DEMO_DIR/agent/step.py"
cp examples/m7/human.py "$DEMO_DIR/human/step.py"
cp examples/m7/gate.py "$DEMO_DIR/gate/step.py"
for step_kind in agent human gate; do
  sdk_args=()
  test_args=()
  if [[ "$step_kind" == agent ]]; then sdk_args=(--implementations examples/m7/registry.json); fi
  if [[ "$step_kind" == human ]]; then test_args=(--signal-result REJECTED --signal-fields examples/m7/human-fields.json); fi
  "$PYTHON" -m factory step validate "$DEMO_DIR/$step_kind/step.py" "${sdk_args[@]}"
  "$PYTHON" -m factory step test "$DEMO_DIR/$step_kind/step.py" --fixture "examples/m7/$step_kind.fixture.json" "${sdk_args[@]}" "${test_args[@]}"
  "$PYTHON" -m factory step build "$DEMO_DIR/$step_kind/step.py" --output "$DEMO_DIR/$step_kind/package" "${sdk_args[@]}"
  "$PYTHON" -m factory step publish "$DEMO_DIR/$step_kind/step.py" --data "$DEMO_DIR/state" "${sdk_args[@]}"
done
"$PYTHON" -m factory step test examples/m7/structured.py --fixture examples/m7/structured.fixture.json
"$PYTHON" -m factory step test examples/m7/instrumented.py --fixture examples/m7/instrumented.fixture.json
"$PYTHON" -m factory step build examples/reference_steps/transform_csv/src/step.py --output "$DEMO_DIR/csv-package"
"$PYTHON" -m factory step inspect-package "$DEMO_DIR/csv-package"
"$PYTHON" -m factory step export examples/reference_steps/transform_csv/src/step.py --output "$DEMO_DIR/transform.dfstep"
"$PYTHON" -m factory step import "$DEMO_DIR/transform.dfstep" --output "$DEMO_DIR/csv-restored"
"$PYTHON" -m factory step publish-package "$DEMO_DIR/csv-restored" --registry "$DEMO_DIR/csv-operator/implementations.json" --data "$DEMO_DIR/csv-state"
printf "PASS Developer Guide authoring, testing, packaging and publication\n"
