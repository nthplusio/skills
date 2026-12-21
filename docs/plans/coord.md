<!-- orchestration-plan: coord bb7c2d477497ddc860ec667ee36cc8e7602adffb5f73e3a681907b236af034fd -->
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

- core (integrated): Implement phase 1 central coordination, finite quality repairs, goal aggregation and scoped pause/resume, action priorities, per-action wake eligibility and projections in all consumers including entry, resume and status. Preserve existing public contracts; add regression tests before the fix. Other assignments handle launch predicate, hook failures and runtime binding.
  - All views agree on repairs, holds, pause, cross-run obligations and eligible wakes; finite controls pass.
  - Commit: 53e696e611f56a12f70914a90eed97ab47b60a27
- gates (integrated): Implement phase 1 shared typed launch predicate across candidates, reserve and dispatch, including pooled slots, time, paths, reuse, unseated drift and inventory. Test parity on disposable copies with baseline controls.
  - Each suggested reservation passes on a copy, every refusal has an actionable reason or named gate.
  - Commit: 922020e477b08fa9151c04899abae6ab24d6fd1a
- health (integrated): Implement all phase 1 and 7 hook health, persistent local fault diagnostics, bounded retries, timeout and silent fault controls including adapter files and recorder integration. Exercise actual hooks with disposable large histories.
  - Unhealthy hooks report scoped faults, unrelated work survives and only unchanged failing retries stop.
  - Commit: 8729fdc0c3e326525c51dd40b6cb4f362aeab29e
- upgrade (integrated): Implement phase 2 runtime binding, reproducible migration and rollback, stable identifiers and policy provenance with explicit old limits, legacy safety, helper/hook mismatch diagnostics and fault-injected CLI tests. Use isolated fixtures.
  - Incompatible writers cannot mix generations or fallbacks, approved constraints survive and repeated migration is safe.
  - Commit: 9121583dc3310426b96b9a010a7f219a46c66a94
- intake (running): Implement phase 3 role mandates, specialist intake, authority observations, scoped controls, and goal directives linked to verified outcomes across runs.
  - Depends on: core, upgrade
  - Replay, forgery, pause and changed-goal negative controls pass.
- reviews (pending): Implement phase 4 proactive decision routing, content-bound review and exclusive presentation receipts with restart and cross-role tests.
  - Depends on: intake
  - An answer leads to the next independent choice, stale or repeated reviews and deliveries are prevented.
- findings (running): Implement phase 5 durable verification findings and legacy-safe evidence with triage, rework and exact proof.
  - Depends on: core, upgrade
  - A passing rerun cannot hide an unresolved defect; verified legacy delivery stays accepted.
- operations (pending): Implement phase 6 worker fit, reuse, model assurance, resources, closure and recovery controls, extending the shared preflight.
  - Depends on: gates, upgrade, intake, findings
  - Wrong seats and uncertain actions prevent sends, scoped resource protections and closure checks pass.
- replay (running): Implement phase 7 deterministic restart and interruption comparison including long histories, transfer, recovery and non-code cases. Maintain evaluation instructions and skill entry links.
  - Depends on: core, health, upgrade, gates
  - Replays compare observable results to controls, separate live smoke checks from deterministic assurance.
- check (pending): Independently exercise the integrated candidate against all seven phases and controls. Identify any requirement not met. Verify claims only against the exact revision.
  - Depends on: core, gates, health, upgrade, intake, reviews, findings, operations, replay

## Outcomes

- O1 · done (planned) · R1 · Continuing and stopping · core, gates, health
- O2 · done (planned) · R2 · Safe generations · upgrade
- O3 · current (planned) · R3 · Scoped instructions · intake
- O4 · upcoming (planned) · R4 · Decision flow · reviews · waits on intake
- O5 · current (planned) · R5 · Evidence and findings · findings
- O6 · upcoming (planned) · R6 · Worker fit and cleanup · operations · waits on intake, findings
- O7 · current (planned) · R7 · Behavioral evidence · replay, check

## Decisions

- None recorded.

## Planning coverage

- R1 · All work views, reservations, pause controls and wake routes distinguish actionable repairs from genuine waits without loops. · settled: The evaluation and preflight align on all four combinations with and without seats and device holds.
- R2 · Runtime binding and staged upgrades protect current and fallback generations through interrupted recovery. · settled: Binding, interruption and rollback verified on disposable data; broader implementation waits for combined core checks.
- R3 · Scoped specialist intake, original authority and changed requirements govern goal-wide acceptance. · settled: Verified source linkage and distinct control events are specified.
- R4 · Decision planning tracks changed inputs, presentation, independent choices and affected descendants. · settled: The existing ledger remains canonical with private claims.
- R5 · Findings survive reruns and legacy delivery remains intact. · settled: A passing rerun cannot dispose of an open finding.
- R6 · Operational checks guard configured seats, reuse, resources and worker closure. · settled: The existing role configuration and opt-in backups remain authoritative.
- R7 · Deterministic public-interface replays and independent integrated verification cover the seven phases and controls. · settled: Run deterministic checks and integrated review only.
