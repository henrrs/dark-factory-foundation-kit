# OpenCode Step adapter

This adapter is an operator-registered Agent implementation. The Step runtime does not import or depend on OpenCode. The pinned implementation invokes a verified OpenCode CLI and returns the ordinary terminal JSON proposal for runtime validation.

## Reproduce the text-only integration

```bash
.venv/bin/python verification/check_opencode.py /absolute/path/to/opencode
```

This runs the real OpenCode CLI 1.19.5 against a local OpenAI-compatible test provider. It uses no model credentials and denies all tools. It verifies the provider request, response parsing, and Step contract only.

## Workspace filesystem tool profile

An operator can enable the `workspace-fs` profile by registering both OpenCode and Bubblewrap executable paths and hashes:

```json
{
  "adapter.opencode": {
    "kind": "agent",
    "entry": "entry.py",
    "models": ["studio/fixture"],
    "logs": ["OpenCode workspace tool activity"],
    "metrics": ["opencode_tool_calls"],
    "options": {
      "binary": "/absolute/path/to/opencode",
      "binary_sha256": "DIGEST_HEXADECIMAL",
      "bubblewrap": "/usr/bin/bwrap",
      "bubblewrap_sha256": "DIGEST_HEXADECIMAL",
      "provider_port": 8080,
      "tool_profile": "workspace-fs",
      "workspace_input": "workspace",
      "workspace_output": "changes",
      "adapter_version": "opencode-adapter:1"
    }
  }
}
```

The definition binds `workspace` as a binary Artifact input at `inputs/workspace.zip` and `changes` as a binary Artifact output at `outputs/changes.zip`. The adapter verifies and extracts the input archive into a private attempt workspace. It rejects traversal, links, hidden paths, duplicate entries, oversized files, non-UTF-8 files, and credential-like text. The OpenCode provider can use only `read`, `write`, `edit`, `glob`, and `grep`; shell and other tools remain denied. Its output archive contains only the resulting text files. It writes the archive to the attempt's private output binding, outside terminal JSON.

Bubblewrap mounts the host root read-only, hides the host home and root directories, isolates user/process/IPC/UTS namespaces, and mounts only the attempt directory writable. The attempt workspace is disposable. The profile shares the host network namespace because this adapter uses a fixed loopback provider endpoint; it is not a network-egress sandbox. The model-provider response and workspace content are untrusted. Do not include credentials in snapshots. The profile does not authorize shell commands, run test suites, or provide a shared mutable workspace resource.

The adapter emits non-blocking runtime telemetry when OpenCode completes a filesystem tool call: a fixed log message, a monotonically increasing activity marker, and `opencode_tool_calls`. The runtime heartbeat remains independent. Evidence records the registered model/adapter, observed tool names, changed relative paths, duration, and before/after archive digests; it does not include prompts, tool arguments, or file contents.

## Reproduce the isolated tool smoke

```bash
.venv/bin/python verification/check_opencode_tools.py /absolute/path/to/opencode
```

This uses the real OpenCode CLI and Bubblewrap with a deterministic local fake provider. It directs one `write` tool call into a controlled snapshot, returns the changed archive through the normal ArtifactStore, and checks persisted telemetry. The model is simulated; this is not evidence of LLM quality or a remote provider. A real model smoke is opt-in and was not run because no authorized provider configuration was established for this task.

## Adapter boundaries

- The OpenCode and Bubblewrap executable hashes are checked at invocation. The registry pins the Python adapter bytes and its options.
- OpenCode never receives the workflow, runtime database, credentials, host home, or control-plane authority.
- Bubblewrap is a local filesystem/process boundary, not a production sandbox. The provider endpoint remains operator-controlled.
- Tool events and file changes are adapter-observed. The model's final `result` remains a claim until the runtime validates its declared result and outputs.
- The current profile edits isolated UTF-8 text snapshots. Shared workspace leases, command execution, external credentials, and network policy remain outside this adapter profile.
