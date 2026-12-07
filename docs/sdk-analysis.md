# M7.1 · Step SDK analysis

## Current authoring cost

The six executable definitions currently installed as examples occupy 764 lines of StepDefinition JSON. Four fixture envelopes and two operator manifests add 71 more lines. A new script author must understand identity, metadata, port schemas, result variants, bindings, policy, trusted registration, private request JSON, proposal JSON and telemetry. Agent, Human and Gate authors face the same port and policy structure even when the behavior is a prompt, a form or one expression. These are valid runtime contracts, but they are too much surface for routine component authorship.

| Strategy | Required author knowledge today | Repeated declarations |
|---|---|---|
| Deterministic | StepDefinition schema, script protocol, output binding, trusted registry, execution policy | metadata, port schema, result, binding and implementation ID |
| Agent | Agent protocol, response field aliases, artifact bindings and trusted adapter | metadata, port schema, result, binding and adapter/model |
| Human | signal envelope, form fields, actions as result variants and wait policy | output fields, bindings, results and assignee |
| Gate | restricted expression grammar, result variants and output expressions | result names, branch outputs and bindings |

The M7 SDK keeps the JSON Definition as the only canonical contract and delegates all validation to `studio.domain.definition`. It emits explicit values for every default, binding, result and policy before validation. No default is resolved later by a different executor.

## Public API chosen

- `@step(id, version)` decorates a normal, directly callable function. Function parameters infer data inputs. A Python default means optional input; it never creates a parameter. Use `Annotated[T, Parameter(default=...)]` to make configuration explicit. `StepContext` is injected by annotation and omitted from the data contract.
- A scalar or generic object return becomes one `result` output. A dataclass or TypedDict return expands to named output ports. Explicit `outputs=[Output(...)]` declares a named output mapping and removes ambiguity. `Artifact(...)` selects immutable artifact materialization.
- `Input`, `Output`, `Artifact`, `Parameter`, `Result`, `Rule` and `StepOutcome` are immutable authoring values. Semantic type and JSON Schema overrides are explicit fields. Python annotations provide structural schemas only.
- `agent`, `human` and `gate` produce the same `StepDefinition` shape as deterministic functions. Agent adapters must already be trusted by the selected runtime. Human actions become result variants and use the existing persisted signal/resume path. Gates use the existing restricted expression parser and a unique-hit policy.
- Defaults are copied into canonical JSON. The resolved Definition contains policy, bindings and outputs even when the author uses conventions.
- `factory.testing.run_step` creates an isolated temporary registry and state directory, publishes a temporary immutable revision, then invokes `StepRunner`. It returns the runtime's terminal result or its durable WAITING state.
- `python -m factory step validate|inspect|build|test|publish` is the dependency-free CLI. `publish` may add a generated package to an operator-owned implementation manifest under a file lock. The browser API cannot register code.

## Safe inference boundary

Inference supports JSON primitives, generic list/dict, Optional, Enum, Literal, dataclasses and TypedDict. Missing and null remain separate. Unsupported unions, sets, arbitrary classes and unresolved forward references fail with a field-specific error. A semantic type defaults to a documented coarse `name@1`; authors override it for domain meaning. Artifact types default to `<component-id>.<port>@1`.

Generated deterministic packages embed the exact authored source and the digest of their local SDK/runtime adapter. Local imports outside the standard library and `factory` are rejected so an unpublished sibling file cannot silently change the implementation. The environment still trusts the operator-installed Python runtime and its pinned requirements; this is not a sandbox. Publication and execution accept only trusted registry entries, and remote browser requests cannot submit code.

## Deliberate limits

- Function Steps are synchronous, single-file trusted Python. They cannot declare arbitrary packages, use async functions, or claim isolation from host effects.
- A Gate uses a bounded ordered list with `UNIQUE` hit policy. Zero matches select the explicit default; multiple matches and evaluation errors are technical failures. Full DMN is out of scope.
- Human forms are defined by output port schemas and accepted through existing signals. This milestone does not redesign the Studio UI.
- Agent quality is not inferred or asserted by the SDK. A fake agent remains labeled; real model quality is outside the execution evidence.
- Operational declarations are emitted only where the local runtime enforces them. Permissions, effects, requirements, sandbox claims and distributed policy remain unavailable.
