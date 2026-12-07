# 04 — Formal semantics & verification

## F01 — Goal

Formalism is a reference semantics, not a requirement to implement a Petri-net engine or expose places/tokens to component authors. FBP/CWL/BPMN are design influences, not claims of compliance. Design by Contract/Hoare-style assertions, assume–guarantee reasoning and automated planning complement state semantics. The Step is an open transformation cell, not one instantaneous transition. A complete implementation may contain many internal events; external observable contract hides them.

A place/transition net N=(P,T,Pre,Post,M0) has places, transitions, input/output incidence functions, initial marking. A marking maps places to nonnegative token counts; t enabled if M >= Pre(t); firing yields M'=M−Pre(t)+Post(t). Colored tokens carry typed values; guards constrain matching; hierarchical/open nets support boundary interfaces. Timed extension represents deadline/expiry events. These are related formalisms; their combination is a proposed domain-specific abstraction, not yet a theorem.

## F02 — Reference abstraction for a single execution

Lifecycle places pending, ready, running, waiting, retry_wait, finalizing, cancelling, succeeded, failed, cancelled, skipped. One logical execution token initially pending; each transition consumes from exactly one lifecycle place and produces into one other. Additional places/variables: active attempt authority, resource availability/reservation, input availability, proposed result, committed result, pending signals, retry budget, time abstraction. Attempt start consumes ready, reserves permit, creates running and active authority; suspend consumes running and closes compute permit, marks waiting; valid signal moves waiting to ready; expiry revokes authority and moves toward retry_wait or failed, not automatically safe to reuse resource; cancellation revokes authority before terminal transition. Finalization checks contract and authorization before commit. Publication and successor control token production modeled as atomic logical transition, not transaction across bytes and DB. See E02 for transition table and guards.

Data tokens model immutable facts/references, not physical file destruction. Read arcs or explicit duplication of immutable reference tokens can represent fan-out; neither implies duplicated resource authority. Control tokens consumed once per activation. Resource token conservation includes quarantined resources not yet safe to release. Signals correlated with execution and subscription. Time abstraction discretized/bounded for explorer; heartbeat renewals not unlimited past deadline.

## F03 — Properties to check

- Lifecycle conservation: sum of tokens over lifecycle places of one execution = 1; terminal places absorbing.
- At most one committed result per execution; no commit without validated outputs/postconditions and live generation; stale attempts and signals cannot revive terminal.
- No compute authority in WAITING or terminal; resource safety: available + reserved + quarantined = capacity. No two active writers for same exclusive resource; stale actual processes must be fenced/isolated outside model.
- Input/output contracts and causal lineage; no activation without conditions. Immutable artifact facts shared without destructive consumption. Logs/metrics are observations, not authoritative control events.
- Boundedness within chosen retry/activation/deadline/resource limits. Reachability of terminal outcomes for permitted paths. No reachable unintended deadlock (waiting for external signal is intentional and modeled with timeout). Proper completion: no outstanding active obligations at final marking. Classical workflow-net soundness: option to complete, proper completion, no dead transitions. Liveness and inevitable termination require assumptions (fair scheduling, signals or timeout, enforcement), not implied by reachability.
- Assume–guarantee: if upstream guarantees and other environmental facts imply downstream precondition, composition semantically eligible. Structural type match alone insufficient. Hoare triple {P}T{Q} models partial correctness; result variants supply distinct Q. Nondeterministic agent relation admits multiple valid outputs; model abstracts them by result/validity classes, not content correctness.
- Substitution: individual soundness does not necessarily imply composition soundness. Open/hierarchical net substitution requires explicit conditions; verify supported composition or prove closure later. No arbitrary LLM program correctness proof.

## F04 — Step-first verification experiment

Enumerate bounded abstract states for one logical execution (two attempts, finite fake clock buckets, one resource permit, early/late/duplicate signals, invalid/valid result, cancel/commit/expiry race). Generate successors using same transition guards as spec or a separate reference checker and compare traces. Check all reachable states against S-I1–I10 applicable abstraction, report counts, bounds, shortest counterexamples, missing modeled dimensions. Include intentionally faulty model (e.g. allow stale commit or double release) to demonstrate checker detects counterexample. A passing bounded exploration is not a proof for arbitrary number of executions, external side effects, actual infrastructure or unbounded time. Later add two competing writers and graph cases (exclusive branch + join; parallel ends; bounded loop), using marking exploration/partial-order reduction if appropriate. Formalize mapping before claiming correspondence to a Petri net. Keep independent of engine choice.

## References (research starting points)

- Baez & Master, Open Petri Nets: https://arxiv.org/abs/1808.05415
- van der Aalst et al., Soundness of workflow nets: classification, decidability, and analysis: https://doi.org/10.1007/s00165-010-0161-4
- Sroka & Hidders, On generating *-sound nets with substitution: https://www.sciencedirect.com/science/article/pii/S0306437913001269
- Jensen & Kristensen, Coloured Petri Nets: Modelling and Validation of Concurrent Systems (2009).
- CWL v1.2: https://www.commonwl.org/v1.2/Workflow.html and https://www.commonwl.org/v1.2/CommandLineTool.html
- BPMN 2.0.2: https://www.omg.org/spec/BPMN/2.0.2/
- NoFlo: https://noflojs.org/documentation/
- Workflow Patterns: https://www.workflowpatterns.com/
- OpenTelemetry: https://opentelemetry.io/docs/specs/otlp/
