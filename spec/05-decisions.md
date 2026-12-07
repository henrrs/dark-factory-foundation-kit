# 05 — Decision ledger & traceability

Consolidation of this chat, not a verbatim export. Earlier proposals evolve; later decisions win when inconsistent. The following cross-reference allows Codex to preserve all major topics without treating exploratory examples as binding syntax.

| Discussion topic | Canonical disposition | Section |
|---|---|---|
| Pedal N:N → transformation cell → instruction-like unit | Encapsulation, not sequential-only; atomic logical commit | S01/F01 |
| OO and four step types | Composition + Strategy + typed union; no AbstractStep; runner wraps | S03/E01 |
| Input/output/parameters/format | Semantic types, value/artifact/reference, JSON public envelope, constraints, bindings | S02/S03/E04 |
| Markdown output, prompts, files, cross-worker transfers | Contract says what; binding says how; ArtifactRef and immutable bytes | S03/E04 |
| Step state/status/outcome | Definition/instance/execution/attempt, derived outcome, business results | S01/E02 |
| Success vs failure, gates and humans | Negative business decision is success if contract met; retry failure only after policy | S02/E02 |
| Metadata, capabilities, UI labels | Shared metadata; identity, policy, measured state separate | S01 |
| EndState / EndEvent | Structural event vs terminal result; all active paths, required result outputs | C03 |
| FBP/CWL/BPMN | Inspiration, not full standards | C01/F01 |
| Handoff | Remove separate component; explicit ports/connections + durable lineage | C04 |
| WorkPlanner and recommendations | Capability recommendations, validated revisioned plans | C04 |
| Double check: branching, merge, absence | Explicit activation, join, data/control, absent vs null | C02 |
| Double check: idempotency, compensation, distributed crash | Effects and reconciliation, transactional state/event commit, orphan handling | S05/E05 |
| Double check: concurrent workspaces, PVC, reusable workers | Versioned workspace, isolated worktrees, resource fencing, affinity | C05 |
| Double check: signals, timers, retry/resume/rerun/replay/replan | Durable waiting, explicit operations, late/early signals | S01/E02/E05 |
| Double check: versioning and provenance | Execution manifest pins artifacts, definitions, agent/model/skills/policies | E05 |
| Double check: security, requirements, scheduling | Least privilege, resource requirements, budgets, no self-grant | S05/C05/E07 |
| Double check: independent quality | Contract/postconditions/evidence; revision-specific test artifacts | S04 |
| Double check: operational control, loops/scatter | State inspection/cancel/retry, activation identity, scoped deferred patterns | E02/C02 |
| Petri Nets, colored/open/hierarchical, soundness | Reference semantics, bounded exploration, no proof claims | F01–F04 |
| Anatomy: ontology/semantics/lifecycle/invariants/composition/correctness | Consolidated across normative sections | S01–S06/E02/C02/F03 |
| Observability push | Control vs telemetry, correlated events, default instrumentation | E01/E06 |
| Heartbeat, self-destruction | Lease, watchdog, hard deadline, fencing, no polling; human wait no process | E03 |
| Universal JSON | Structured inputs/outputs/messages; binary external refs | E04/S02 |
| UI builder, playgrounds, diagrams | Step Studio contract-first editable diagram + execution lab | 06 |

## Decisions added in this package (proposed defaults; verify with owner)

D1: Step-first local lab, no full workflow engine or WorkPlanner; graph semantics documented only. D2: JSON files as canonical editable definition in lab (YAML optional import later); exact type compatibility initially. D3: RETRY_WAIT naming, FINALIZING/CANCELLING explicit; resume uses new compute segment without necessarily using retry quota. D4: failed outputs not published as business data; diagnostics separate; error interface explicit. D5: finite execution deadline includes waiting in lab; fail on wait timeout by default. D6: resource quarantine and conservative expiry, no automatic retry of unknown non-idempotent effects. D7: local trusted script registry and deterministic fake agent default; real agent optional; no credentials. D8: bounded formal checker, not full CPN engine. D9: fixture schemas are a starting lab profile, not complete production schemas; expression grammar and validators need typed implementation. D10: UI mock standalone and offline; actual backend required from Codex. D11: source repo not inspected, no claim of migration fit. D12: first graph profile acyclic and structured joins; loops and dynamic composition deferred.

## Open design questions before production

Choose persistence/durable execution technology only after lab evidence. Define production resource fencing and sandbox guarantees, schema evolution/semantic compatibility registry, reliable external reconciliation protocols, budget allocation, approval/authentication model, multi-tenant quotas, event retention, privacy and observability retention, structured graph profile and proof obligations, true parallel execution and dynamic replan approval. Decide how to handle cleanup that cannot be confirmed. Formalize allowed result/effect abstractions for agent execution. No claim that these are solved by the prototype.
