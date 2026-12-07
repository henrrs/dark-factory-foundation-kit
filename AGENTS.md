# Dark Factory — repository instructions

- Read `spec/01-step.md` through `spec/06-step-studio.md`, `verification/acceptance.md`, and `CODEX_PROMPT.md` before implementation. Treat MUST/MUST NOT requirements as normative; deferred features must not be silently implemented or claimed complete.
- Preserve the domain/runtime boundary: StepDefinition is immutable by version; StepInstance, StepExecution, StepAttempt are distinct. Use composition and executor strategies, not an AbstractStep inheritance hierarchy. Do not create a Handoff service or an EndEvent executor.
- JSON is the canonical public interface, not the physical format of all artifacts. Validate both envelopes and individual port contracts. Never trust executor exit code, LLM assertions, or filenames alone as proof of success. Only the runtime commits terminal state.
- Implement vertical slices with tests and evidence. A mock must be visibly labeled. Do not claim a real agent, durable storage, fencing, formal proof or sandbox exists if it is only simulated.
- Never expose tokens/secrets in logs, prompts, artifacts or UI. No arbitrary script execution from browser inputs. No corporate credentials or external mutations in tests. Use a fixed trusted script registry in the lab.
- Preserve existing repository architecture when present; do not overwrite unrelated work. If the repo is empty, choose a simple local stack, record the choice and rationale. Keep domain semantics independent of framework.
- Use fake clock and deterministic fixtures for timing, retries, human signals and race tests. Persist authoritative transitions; make terminal commit idempotent and reject stale attempts. Do not add hidden global context or implicit file dependencies.
- Record deviations, uncovered acceptance cases, and unresolved risks. Do not implement the macro workflow engine or WorkPlanner in the Step-first milestone.
