# Step Foundation reference library

All eight examples use the public Python SDK and the canonical runtime. They are general-purpose examples, not application-specific behaviors.

| Step | Strategy | Demonstration |
|---|---|---|
| `calculate_statistics.py` | Deterministic | Numeric list, precondition, four value outputs |
| `transform_csv/src/step.py` | Deterministic | CSV Artifact in/out, parameter, auxiliary modules, `attrs` dependency, progress/log/metric |
| `generate_report.py` | Deterministic | Structured JSON input to Markdown Artifact |
| `summarize_document.py` | Agentic | Markdown Artifact in/out and declared prompt |
| `classify_requirements.py` | Agentic | Structured JSON output and two business results |
| `review_document.py` | Human | Markdown Artifact, multiple response fields and action-specific requirements |
| `quality_gate.py` | Gate | Two projected JSON Artifacts, AND rule, default result |
| `complexity_gate.py` | Gate | Numeric classes with explicit boundaries and conflict detection |

The Agent examples use the reproducible fake `m8.reference-agent`. It is registered in `examples/implementations/registry.json`; it does not demonstrate model quality.

## Publish into a local Studio catalog

The examples are not silently published by starting the service. To make them visible in a local catalog, stop Step Studio and publish each version with the trusted local SDK. This writes to the chosen local data directory and operator registry:

```bash
for source in \
  examples/reference_steps/calculate_statistics.py \
  examples/reference_steps/transform_csv/src/step.py \
  examples/reference_steps/generate_report.py \
  examples/reference_steps/summarize_document.py \
  examples/reference_steps/classify_requirements.py \
  examples/reference_steps/review_document.py \
  examples/reference_steps/quality_gate.py \
  examples/reference_steps/complexity_gate.py
do
  .venv/bin/python -m factory step publish "$source" \
    --registry .factory/reference-implementations.json \
    --data .studio
done
.venv/bin/python -m studio \
  --implementations .factory/reference-implementations.json
```

Provision `attrs==26.1.0` from the local requirements before building/running Transform CSV. The SDK never installs it during an execution. After publication, select a reference component in Build/Test/Versions like other locally published definitions.

## Reproduce

`verification/tests/test_m8_rc2.py::test_RC2_reference_library_runs_eight_steps_through_one_runtime` builds each definition, persists its package, executes it through one StepRunner, and checks results, artifacts, invalid contracts, Human restart/resume, Gate boundaries, and conflicts. `test_RC2_reference_library_publishes_through_the_public_cli` verifies the documented authoring publication path. The Chromium harness seeds a separate temporary registry/store with these eight packages and verifies that every one is selectable from the Studio catalog; it cleans the temporary state on exit.
