# 02 — Universal Step Execution Protocol

## E01 — Authority and envelope

StepRunner wraps the executor using composition/decorators. It owns local input/output adapters, instrumentation and supervision. Control plane holds authoritative persisted lifecycle, activation, policy, lease generations, terminal commit and scheduling. Executor only proposes outcomes. Transport is logical: JSON commands/results/events; physical artifact bytes out of band. Logs/metrics/traces separate from outputs. Push, no continuous per-step polling by control plane. Control plane MUST still track deadlines with durable timers and recover pending actions after restart. Runtime may perform bounded reconciliation on failure, not rely on polling as the ordinary protocol.

Universal correlation: protocol version, event ID, event type, execution ID, attempt/segment ID when applicable, lease generation, sequence within attempt, time, trace context; parent workflow/run/plan IDs where present. Commands: authorize, cancel/revoke, signal/resume. Events: AttemptStarted, Heartbeat, Progress, Suspended, ResultProposed, AttemptFailed, LeaseExpired, ResultCommitted, ExecutionTerminated. Local lab may use in-process durable event store + push stream; distributed transport deferred. Critical event delivery at-least-once/idempotent, dedup by event ID and transition guard; ordering per execution governed by authoritative revision/CAS, not timestamps. Authentication/authorization required for real remote messages. Heartbeat and telemetry may be coalesced; terminal events must not be silently dropped.

## E02 — Lifecycle (normative lab profile)

`PENDING`, `READY`, `RUNNING`, `WAITING`, `RETRY_WAIT`, `FINALIZING`, `CANCELLING`, `SUCCEEDED`, `FAILED`, `CANCELLED`, `SKIPPED`. `RETRYING` in prior sketches is normalized to RETRY_WAIT. `FINALIZING` makes validation and commit explicit. Terminal statuses map to outcomes SUCCESS/FAILURE/CANCELLED/SKIPPED; derive outcome, do not persist separately as mutable field. Business result only on success. Attempt statuses tracked separately (e.g. active, completed, failed, expired, interrupted, suspended). Expiry is attempt-level, not automatically logical failure.

| From | Event/guard | To / action |
|---|---|---|
| PENDING | activation selected, mandatory data available, preconditions valid | READY |
| PENDING | branch definitively inactive | SKIPPED |
| PENDING/READY | definitive invalid precondition or execution deadline | FAILED, structured error |
| READY | atomically authorize and reserve resources | RUNNING, create attempt/lease |
| RUNNING | waiting subscription persisted | WAITING, close segment, release eligible resources/lease |
| WAITING | authenticated matching signal, before deadline, accepted once | READY, resume checkpoint |
| WAITING | wait deadline | FAILED or declared timeout business result via validated resume (lab default FAILED) |
| RUNNING | completed proposal from current lease | FINALIZING, stage artifacts, validate |
| FINALIZING | valid contract/postconditions and current authorization | SUCCEEDED, commit result + event once |
| RUNNING/FINALIZING | retryable error or expiry, safe recovery and budget | RETRY_WAIT, invalidate lease, close attempt |
| RETRY_WAIT | backoff elapsed and recovery safe | READY |
| RUNNING/FINALIZING/RETRY_WAIT | definitive failure or exhausted retries/deadline | FAILED, invalidate authority |
| any nonterminal | cancellation accepted | CANCELLING, revoke authority and request stop |
| CANCELLING | termination acknowledged or isolation confirmed + cleanup disposition recorded | CANCELLED |
| any terminal | any late/duplicate event | same terminal; reject or idempotent ack, audit |

Heartbeat/progress updates do not change lifecycle status. While FINALIZING lease still required. Cancel vs commit serialized: first valid authoritative transition wins; commit is forbidden after revoke. If unable to confirm stop, record unresolved resource cleanup/quarantine; don't represent physical termination as confirmed. Lab must expose such state and not reuse unsafe resources. Retry only on classified error and safe effects. Lease expiry during finalizing handled as above. External unknown outcome triggers reconciliation or manual resolution before retry. Scope choices: no global pause semantics yet; WAITING and cancel supported. Deadline is not a promise of physical termination under arbitrary system faults.

## E03 — Temporal authority

Every active computational attempt has a short, renewable lease and a nonrenewable attempt deadline; whole execution has a finite deadline including queue, wait, retries in lab. Human waiting is durable with explicit deadline, no heartbeat or compute lease during suspension. Example policy interval 10s, heartbeat timeout 30s, progress timeout 10m optional, attempt timeout 30m, execution timeout 2h; human policy can be days. Distinguish process liveness, evidence of progress, absolute deadline. Activity does not imply meaningful progress. Progress timeout only when reliable progress markers are defined. Lab fake clock makes tests deterministic.

Runner emits heartbeat with sequence and progress marker; control plane renews only current nonrevoked generation before expiry, responds with grant/remaining duration. Use receiver time for expiry and local monotonic watchdog; never trust worker wall clock to grant authority. Duplicate/out-of-order heartbeat cannot resurrect or extend stale lease; no renewal beyond hard deadline. Runner stops if renewal not acknowledged before conservative local expiry. Control plane independently expires absent heartbeat via timer. Supervisor runs independently of supervised code, with graceful stop, bounded grace, forced stop of execution process tree, cleanup. External reaper/infra handles supervisor or host failure. Kill attempt scope, not necessarily reusable worker. Network partition is indistinguishable from failure; expiration revokes authority, not proof process died.

Fencing generation monotonic within protected authority scope, checked on commit and resource gateway (workspace lock epoch must be resource-scoped if shared across executions). Stale writer rejected or isolated in separate worktree. External API may not support fencing; use idempotency/reconciliation or block automatic retry. Never claim exactly-once arbitrary side effect. Stable idempotency key across retries, different across new logical executions. Read-only may observe changed state; pin inputs where relevant.

## E04 — JSON envelopes

Execution request: protocol_version, definition_ref, execution_id, attempt_id, lease_generation, inputs map, resolved parameters map, deadline/authority metadata, optional checkpoint. Keep secret references external. Proposed result: tagged Completed(result, outputs, evidence), Waiting(subscription, checkpoint), Failed(error). Authoritative terminal result: protocol_version, execution_id, attempt_id (nullable if no compute), status, result (nullable), outputs map, error (nullable), evidence; outcome derived. Error structure code, category, retryable hint (runtime decides), sanitized message, optional diagnostic ref. ArtifactRef includes kind=artifact, artifact_id, semantic_type, media_type, filename, size_bytes, checksum sha256. Canonical JSON serialization for messages; canonical hashing algorithm must be specified if comparing serialized bytes. Reject duplicate keys, non-finite numbers; sizes bounded. Schema file is a lab subset. Bindings may use internal formats freely.

## E05 — Durable commit/recovery

Stage artifact bytes, validate digest and contract, then transactionally record terminal status, published refs, evidence and completion event. Downstream activation derives from authoritative commit/event and deduplicates. Durable outbox or equivalent if publishing separately. Retry after crash consult committed state; no double publication. Clean orphan artifacts only after retention/grace and reference checks. Artifact store and state DB are not magically one transaction. Persist wait subscription before releasing attempt; match durable inbox signals even if they arrived early; authorize and consume once; late signals audited. Restart restores deadlines, waits, pending events and reconciliation. Secrets/tokens not recorded. Execution manifest pins definitions, prompt, agent/version/model/profile/skills, image digest, schema/policy versions, source revision, resolved inputs/params. Reproducibility of environment, not deterministic LLM outputs.

## E06 — Telemetry

Telemetry native in runner and adapters, never requires AbstractStep subclass. Correlated structured logs, metrics, traces and lifecycle event stream. Control channel critical durable transitions; telemetry async buffered/batched with bounded queue, drop counts and redaction. Observability failure must not invalidate a valid result or hide authoritative terminal state. User-defined domain metrics optional. Default observations (where measurable): queue/attempt/execution/wait duration, retries, input/output bytes, CPU/memory, outcome, heartbeat lag; agent tokens/cost/tool calls, script exit code/I/O, human response timing, gate rules evaluated/violated. Runtime derives queue/wait duration (not live runner). High cardinality IDs in logs/traces, not metric labels. Don't fabricate unavailable metrics. UI push subscription with reconnect/cursor and initial snapshot; no polling every step. Audit transitions and evidence independent of best-effort telemetry.

## E07 — Security/limits

Trusted scripts only in lab; actual local child process isolated from UI inputs; no shell interpolation of untrusted text; restrict paths, size and time, redact logs, no external mutation/credentials. Production sandbox/network/tool policies and durable infrastructure are later work. State, data, resource, internal checkpoint and external effects are distinct. Never assume physical effects rolled back after failure.
