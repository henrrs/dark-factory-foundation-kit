# Implementation mission — Step Studio / Factory Core Lab

Build a working, local-first prototype of the fundamental Step abstraction for the Dark Factory. This is a foundation validation exercise, not a production rollout or a full workflow engine. Read AGENTS.md and every specification and acceptance file before modifying code. Inspect the existing repository if any. Treat the HTML and SVG references as interaction/design guidance, not as a backend implementation.

## Deliverable

A single runnable local application with a component catalog, a graphical Step Builder, versioned JSON definitions, validation, isolated execution and a Step Test Lab. Provide one documented start command and one test command. Provide reproducible examples and evidence for all mandatory acceptance cases. Keep the code modular, typed, testable and framework-independent at the domain boundary.

## Milestones (execute in order; record evidence at each gate)

**M0 — Design alignment:** map each acceptance ID to a module and test; document choices, scope and unresolved deviations. Define schema/version rules and lifecycle transition table in code. Do not silently contradict the specification. If any requirement cannot be satisfied, state the limitation and implement a safe subset.

**M1 — Core:** create identity, metadata, contract, port types, typed implementation union, binding types, result contract, policy/requirements, instance/execution/attempt and signal types. Definition validation, typed value/artifact refs, exact-version registry and tests. Verify all four fixtures. UI-independent core.

**M2 — Execution:** implement StepRunner, registry, four strategies, input/output binding, result/guard validation, artifact store with hashes and commit protocol, durable local state, event sink, telemetry and independent supervisor. Implement trusted local script, fake agent with actual Markdown artifact, human wait/resume, and safe gate. Inject clock and faults. Enforce leases and reject stale results. No arbitrary commands from UI, no external write effects. Provide real OpenCode adapter only if already available and authorized; clearly mark it optional. Keep fake adapter runnable without credentials.

**M3 — Step Studio:** implement visual layout and behaviors from spec/06 and ui/*.svg; use ui/step-studio.html as interaction prototype. Catalog, edit metadata, ports, parameters, results, bindings, strategy-specific configuration, policies, validation, JSON import/export, publish version, test fixtures, run, pause/wait, human response, logs, metrics, lifecycle, heartbeat/deadline and attempt history. Distinguish simulation from real local execution. Forms and diagram must reflect the same typed state, not independent representations.

**M4 — Verification:** deterministic transition tests, rejection vs failure, invalid/missing output, retry/expiry/cancellation race, late response, restart recovery, duplicate completion, stale fencing, artifact integrity, and UI flows. Implement a bounded reference-state explorer or equivalent exhaustive transition checker for the small Step profile; disclose its bounds and show a counterexample for a deliberately broken invariant. Do not claim proof of full distributed system. Run acceptance suite and report exact commands/results. Include limitations and next-step proposals without expanding scope.

## Definition of done

- All four templates can be created, validated, saved, reloaded and exercised through the same UI and runtime protocol.
- A new deterministic/gate/human/agent definition does not require creating a new Step subclass or new screen.
- A Markdown artifact is actually persisted and referenced by validated JSON; a downstream isolated run can materialize it via input binding (no orchestration required).
- Logs and lifecycle events arrive via push from runtime to UI; telemetry failure does not silently lose terminal state. Heartbeat, progress and deadline are distinguishable.
- A human step survives restart in WAITING without retaining a running process. Late signals cannot revive a terminal execution.
- Retry is different from rerun. One committed terminal result per logical execution; obsolete attempts cannot overwrite it.
- End-user can export a definition, inspect validated result and execution evidence, see structured errors, and reproduce a test.
- Tests and a concise verification report are delivered. Any simulation or unsupported functionality is labeled. No fake green results.

Do not build the WorkPlanner, general workflow editor, arbitrary Petri net engine, distributed scheduler, enterprise integrations, or production authentication in this milestone. Keep extension seams explicit, not speculative abstractions. Choose technology only after understanding the semantics; do not choose an orchestration engine as a prerequisite.
