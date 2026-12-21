<!-- orchestration-plan: coord d463108fa24c8ca36d201fe4ee39e5b5bb23316dee0157eb26b92fc23b18924b -->
# Continuous coordination across seven phases

Start the orchestration and implement all seven phases through verified completion

## Acceptance criteria

- All work views, reservations, pause controls and wake routes distinguish actionable repairs from genuine waits without loops.
- Runtime binding and staged upgrades protect current and fallback generations through interrupted recovery.
- Scoped specialist intake, original authority and changed requirements govern goal-wide acceptance.
- Decision planning tracks changed inputs, presentation, independent choices and affected descendants.
- Findings survive reruns and legacy delivery remains intact.
- Operational checks guard configured seats, reuse, resources and worker closure.
- Deterministic public-interface replays and independent integrated verification cover the seven phases and controls.

## Work

- core (running): Implement phase 1 central coordination, finite quality repairs, goal aggregation and scoped pause/resume, action priorities, per-action wake eligibility and projections in all consumers including entry, resume and status. Preserve existing public contracts; add regression tests before the fix. Other assignments handle launch predicate, hook failures and runtime binding.
  - All views agree on repairs, holds, pause, cross-run obligations and eligible wakes; finite controls pass.
- gates (running): Implement phase 1 shared typed launch predicate across candidates, reserve and dispatch, including pooled slots, time, paths, reuse, unseated drift and inventory. Test parity on disposable copies with baseline controls.
  - Each suggested reservation passes on a copy, every refusal has an actionable reason or named gate.
- health (running): Implement all phase 1 and 7 hook health, persistent local fault diagnostics, bounded retries, timeout and silent fault controls including adapter files and recorder integration. Exercise actual hooks with disposable large histories.
  - Unhealthy hooks report scoped faults, unrelated work survives and only unchanged failing retries stop.
- upgrade (running): Implement phase 2 runtime binding, reproducible migration and rollback, stable identifiers and policy provenance with explicit old limits, legacy safety, helper/hook mismatch diagnostics and fault-injected CLI tests. Use isolated fixtures.
  - Incompatible writers cannot mix generations or fallbacks, approved constraints survive and repeated migration is safe.
- intake (pending): Implement phase 3 role mandates, specialist intake, authority observations, scoped controls, and goal directives linked to verified outcomes across runs.
  - Depends on: core, upgrade
  - Replay, forgery, pause and changed-goal negative controls pass.
- reviews (pending): Implement phase 4 proactive decision routing, content-bound review and exclusive presentation receipts with restart and cross-role tests.
  - Depends on: intake
  - An answer leads to the next independent choice, stale or repeated reviews and deliveries are prevented.
- findings (pending): Implement phase 5 durable verification findings and legacy-safe evidence with triage, rework and exact proof.
  - Depends on: core, upgrade
  - A passing rerun cannot hide an unresolved defect; verified legacy delivery stays accepted.
- operations (pending): Implement phase 6 worker fit, reuse, model assurance, resources, closure and recovery controls, extending the shared preflight.
  - Depends on: gates, upgrade, intake, findings
  - Wrong seats and uncertain actions prevent sends, scoped resource protections and closure checks pass.
- replay (pending): Implement phase 7 deterministic restart and interruption comparison including long histories, transfer, recovery and non-code cases. Maintain evaluation instructions and skill entry links.
  - Depends on: core, health, upgrade, gates
  - Replays compare observable results to controls, separate live smoke checks from deterministic assurance.
- check (pending): Independently exercise the integrated candidate against all seven phases and controls. Identify any requirement not met. Verify claims only against the exact revision.
  - Depends on: core, gates, health, upgrade, intake, reviews, findings, operations, replay

## Outcomes

- O1 · current (planned) · R1 · Continuing and stopping · core, gates, health
- O2 · current (planned) · R2 · Safe generations · upgrade
- O3 · upcoming (planned) · R3 · Scoped instructions · intake · waits on core, upgrade
- O4 · upcoming (planned) · R4 · Decision flow · reviews · waits on intake
- O5 · upcoming (planned) · R5 · Evidence and findings · findings · waits on core, upgrade
- O6 · upcoming (planned) · R6 · Worker fit and cleanup · operations · waits on gates, upgrade, intake, findings
- O7 · upcoming (planned) · R7 · Behavioral evidence · replay, check · waits on core, health, upgrade, gates, intake, reviews, findings, operations, replay

## Decisions

- None recorded.

## Planning coverage

- R1 · All work views, reservations, pause controls and wake routes distinguish actionable repairs from genuine waits without loops. · settled: The reviewed priority order separates work from wake authority.
- R2 · Runtime binding and staged upgrades protect current and fallback generations through interrupted recovery. · settled: The reviewed design requires migration only on disposable copies.
- R3 · Scoped specialist intake, original authority and changed requirements govern goal-wide acceptance. · settled: Verified source linkage and distinct control events are specified.
- R4 · Decision planning tracks changed inputs, presentation, independent choices and affected descendants. · settled: The existing ledger remains canonical with private claims.
- R5 · Findings survive reruns and legacy delivery remains intact. · settled: A passing rerun cannot dispose of an open finding.
- R6 · Operational checks guard configured seats, reuse, resources and worker closure. · settled: The existing role configuration and opt-in backups remain authoritative.
- R7 · Deterministic public-interface replays and independent integrated verification cover the seven phases and controls. · settled: Run deterministic checks and integrated review only.
