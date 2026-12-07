# Agentic execution · M8 RC

The runtime remains independent of OpenCode. An operator registration pins the adapter source and configuration. The optional adapter verifies the OpenCode and Bubblewrap binary digests on invocation and communicates through the existing registered-Agent JSON contract. It stages artifact bytes directly into the declared private output binding; the terminal response carries only the staged-file marker and structured result. The runtime still validates the contract and commits terminal state.

## Demonstrated

- Real OpenCode CLI process, pinned to the tested local executable.
- A deterministic OpenAI-compatible local provider fixture (simulated model; no LLM-quality claim).
- A tool-enabled profile limited to `read`, `write`, `edit`, `glob`, and `grep`; shell and unlisted tools are denied.
- Bubblewrap filesystem/process namespace profile with read-only host root and writable per-attempt snapshot.
- Tool activity events sent through the existing bounded, non-blocking telemetry channel while the process runs.
- Adapter-observed tool names, changed paths, duration, and before/after archive digests; prompt and file contents are not copied into terminal evidence.
- StepRunner supervision, timeout/termination, artifact validation, and atomic terminal publication.

Reproduce with:

```bash
.venv/bin/python verification/check_opencode.py /absolute/path/to/opencode
.venv/bin/python verification/check_opencode_tools.py /absolute/path/to/opencode
```

## Limits

The tool profile edits immutable ZIP snapshots. It does not expose a shared Git workspace, execute shell commands or tests, grant credentials, or reach a real Azure DevOps service. Network access remains shared for the local provider endpoint; no egress isolation is claimed. The provider response and repository files are untrusted. A real model smoke was not run because no authorized provider configuration was available. Tool events and changed-file evidence are adapter observations, not proof that the requested engineering change is correct.
