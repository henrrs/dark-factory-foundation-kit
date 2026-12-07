# Acceptance matrix

Each item must have reproducible test or explicit NOT IMPLEMENTED reason. For milestones M1–M4, lab mandatory (L); composition/production deferred (D). No claim of verification merely from a checkbox.

| ID | Scope | Scenario / expected result |
|---|---|---|
| A01 | L | Create all four definitions with one common model, register exact immutable version; duplicate version with changed digest rejected. |
| A02 | L | Invalid metadata/port/binding/unknown strategy or missing parameter rejected at field path; optional absent distinct from null. |
| A03 | L | JSON round-trip values, artifact/ref and arrays; reject extra/missing/invalid ports; variant required outputs enforced. |
| A04 | L | Script executes trusted local fixture; captures stdout/stderr and output JSON; failed process classified; no arbitrary command from UI. |
| A05 | L | Fake agent produces actual UTF-8 Markdown + metadata, contract-derived prompt preview, validates sections/hash, rejects missing file. |
| A06 | L | Artifact persisted and later materialized by another run; changed bytes rejected; path escape/symlink blocked. |
| A07 | L | Human task goes WAITING without active process; restart retains subscription; valid answer resumes, late/duplicate/unauthorized answer rejected or idempotent. |
| A08 | L | Gate at threshold and below: APPROVED vs REJECTED both SUCCEEDED; invalid expression/input technical failure. |
| A09 | L | Missing output/false enforced postcondition cannot commit success even if executor exits 0. |
| A10 | L | Retryable failure then success, same execution different attempts; failure routed only after exhausted budget; rerun fresh ID. |
| A11 | L | Heartbeat renews only valid generation; missing heartbeat expires; heartbeat forever cannot exceed hard deadline; stale heartbeat rejected. |
| A12 | L | Cancel/revoke vs commit race serialized; late result and late signal do not resurrect; cleanup disposition recorded. |
| A13 | L | Independent watchdog stops hung trusted child process tree, not reusable worker; disclose platform limitations. |
| A14 | L | Duplicate terminal event idempotent; restart between artifact staging and commit, and after commit before notification; recover or safely discard orphan. |
| A15 | L | Push events to UI with cursor/reconnect; logs/metrics correlated; telemetry failure doesn't lose authoritative terminal state. |
| A16 | L | Stale attempt completion after retry cannot overwrite result; fake external effect reconcile scenario prevents duplicate logical effect. |
| A17 | L | Permission/path violation fails safely; secrets redacted, no untrusted execution or external mutations. |
| A18 | L | Manifest pins definition, prompt, implementation version, resolved parameters, inputs and available evidence; no fake metrics. |
| A19 | L | UI create/edit/import/export/validate/publish all 4; diagram reflects editor; run fixtures and inspect outputs/artifacts/logs/metrics/attempts. |
| A20 | L | Bounded reference-state checker reports bounds, states, properties, deliberately broken counterexample. |
| A21 | D | Cross-worker push and persisted outputs, distributed crash with outbox, durable timer recovery and external reaper. |
| A22 | D | Sequential/parallel composition, conditional route, absent vs null, all-active join, impossible join rejected. |
| A23 | D | EndState variant requires outputs; no success while path active; terminate coordinates cancellation and resource disposition. |
| A24 | D | Composite workflow exposes public contract; handoff no artificial executor; lineage recorded. |
| A25 | D | Shared workspace exclusive writer, separate worktrees for concurrent changes; stale resource fencing. |
| A26 | D | WorkPlanner recommendations/replan validates new graph revision; history immutable; invalidated results rerun. |
| A27 | D | Bounded iteration/scatter multiple activations; separate retry vs business loop; composition soundness analysis. |

Report format: ID, test path/name, command, actual result, evidence, limitations. For A13/A14/A16 use local fault injection; distinguish that from proof of production recovery. The offline HTML alone does not satisfy runtime acceptance criteria.
