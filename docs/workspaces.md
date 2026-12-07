# Workspaces and resources · M8 RC

## Implemented profile

The OpenCode `workspace-fs` adapter accepts a verified binary Artifact snapshot, extracts it into a private per-attempt directory, and returns a new binary Artifact containing the resulting UTF-8 files. It does not accept a host path from the Step input. Archive paths, links, hidden names, duplicate entries, total size, text encoding, and credential-like text are checked before use. The underlying ArtifactStore verifies and commits the returned bytes through the existing Step transaction.

This is isolated snapshot editing, not a shared workspace resource. The public contract has no `WorkspaceRef`, `WorkspaceRevision`, allocation, or lease. Attempts do not share writable files, and the adapter does not create Git worktrees or commit revisions. Its scratch directory is removed with the attempt.

## Not implemented

- Runtime-owned workspace identity or host-path resolution.
- Read-only and exclusive-write resource leases across Steps.
- Git worktree provisioning, revision fencing, quarantine, or orphan recovery.
- Operator credential resolution or per-Step credential grants.
- Runtime enforcement of declarative permissions or resource requirements.
- A generic external-effect protocol, idempotency-key lifecycle, or reconciliation registry.

The local SQLite execution lease fences Step attempts and terminal commits. It does not fence writes to shared files or remote services. Do not pass absolute paths or secrets as Step inputs. The adapter's ZIP profile rejects credential-like text, but that filter is pattern-based and is not a secret-management system.

## Evidence and limits

`verification/check_opencode_tools.py` uses a real OpenCode CLI and Bubblewrap with a deterministic fake provider to write a file into a disposable snapshot. The test exercises the actual StepRunner, ArtifactStore, and telemetry channel. Bubblewrap provides a read-only host root with a writable scratch directory and hides home directories, but the adapter shares the network namespace for its loopback provider. It is not a network-egress boundary, and no host-level production sandbox is claimed. See [the OpenCode adapter profile](../adapters/opencode/README.md).
