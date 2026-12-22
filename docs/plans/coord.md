<!-- orchestration-plan: coord 13f1108b1549cece07bb5ce0cc0285aee2c7cfa1a574d77549b369994e43555d -->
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
- intake (integrated): Implement phase 3 role mandates, specialist intake, authority observations, scoped controls, and goal directives linked to verified outcomes across runs.
  - Depends on: core, upgrade
  - Replay, forgery, pause and changed-goal negative controls pass.
  - Commit: d972480e5f22f177b848eef3821428740563e8ea
- reviews (integrated): Implement phase 4 proactive decision routing, content-bound review and exclusive presentation receipts with restart and cross-role tests.
  - Depends on: intake
  - An answer leads to the next independent choice, stale or repeated reviews and deliveries are prevented.
  - Commit: 5656101e8a9b5fba8db659630343dbeced695403
- findings (integrated): Implement phase 5 durable verification findings and legacy-safe evidence with triage, rework and exact proof.
  - Depends on: core, upgrade
  - A passing rerun cannot hide an unresolved defect; verified legacy delivery stays accepted.
  - Commit: 7e7662a7aad649f5aedc5c207f024f21a275e7c3
- operations (integrated): Implement phase 6 worker fit, reuse, model assurance, resources, closure and recovery controls, extending the shared preflight.
  - Depends on: gates, upgrade, intake, findings
  - Wrong seats and uncertain actions prevent sends, scoped resource protections and closure checks pass.
  - Commit: fb2259c7efa191f68d2110d2fdf0376dbb36f024
- replay (integrated): Implement phase 7 deterministic restart and interruption comparison including long histories, transfer, recovery and non-code cases. Maintain evaluation instructions and skill entry links.
  - Depends on: core, health, upgrade, gates
  - Replays compare observable results to controls, separate live smoke checks from deterministic assurance.
  - Commit: dbbdfd61b79a3caa426fed0f984d1790aad4085d
- routing (integrated): Close the acceptance gap between known pending specialist input and delivery. Show that an accepted result cannot be delivered past a new actionable request until classified and acknowledged, without erasing independent proof or blocking unrelated work. Check missing and conflicting originals, goal siblings and re-entry. Keep changes focused on coordination.completion, routing and public CLI tests.
  - Depends on: intake
  - Pending specialist requests prevent premature delivery and become satisfied once routed and acknowledged without losing current proof.
  - Commit: 6eba54c6795f42de71b95edfcc58a13017fe20a0
- requests (integrated): Fix check findings 1 and 2 on specialist replacement, member withdrawal, changed original and unresolved clarification. Preserve a recoverable path to resolve each hold. Work in routing, coordination and related commands, with public CLI regressions and relevant reference changes.
  - Depends on: routing
  - No request is lost or falsely cleared, and authentic resolution permits delivery.
  - Commit: cb0b9332c21adb81fba667a64de9d0cb16e80c9d
- controls (integrated): Fix findings 4 and 6: out-of-order pause and release must preserve newer holds, and an ineligible paused decision must not starve a ready sibling. Cover both public controls and resumption. Work in intake.py and presentation.py and related tests.
  - Depends on: reviews
  - The newest applicable pause remains effective, while independent decisions can still be claimed and shown.
  - Commit: 32f951a3063cb1f05fef908f69d4937bb8e29def
- limits (integrated): Fix finding 5 and the overlap portion of finding 7: preflight for existing reservations must enforce changed ceilings and unresolved legacy limits and prevent conflicting shared-path reservations and dispatch across runs. Cover actual shared and isolated cases. Work in lifecycle and launch paths in run.py with public tests.
  - Depends on: operations
  - A reservation gives no bypass around current limits or another member's shared writes.
  - Commit: 079a580043881ef2836f35fd5bec984890dd20cc
- permissions (integrated): Fix finding 3 and the duplicate effect portion of finding 7. Require verified applicable authority for finding limitations and invalidate it if no longer applicable. Make launch effect checks single-use and recoverable after loss. Work in quality.py and effect paths in run.py and related scripts with public tests and reference changes.
  - Depends on: findings, operations
  - Neither an unrelated or unverified ruling nor a repeated launch check authorizes action.
  - Commit: 91e7cdd02766e0e948c46c3bdd90f0384422f61e
- sources (integrated): Resolve second review findings 1 and 2. Revalidate direct directives and corrections, including unaffected dispositions, on current original facts. Preserve and reconcile incomplete ranges across replacement and withdrawal. Prove safe authentic recovery and protect unrelated work with public CLI regressions. Focus on directives, routing and intake.
  - Depends on: requests
  - A changed directive or interrupted source range cannot cause unsupported acceptance and has a verified recovery path.
  - Commit: bb9432d31eafcaaaadf4d27245330f4cdbb30445
- ceilings (integrated): Resolve second review findings 3 and 4. Use current source authority and the same owner ceiling for all recommendations, reservations, preparations, dispatch and launch effects. Check migrated, missing and superseded sources, safe recovery and exact-slot controls. Focus on launch_policy, lifecycle and run.
  - Depends on: permissions, limits
  - Changed original limits block starts including launch effects until confirmed by applicable current authority.
  - Commit: 2bfd1e94f8e0cbe982808c30056cf65f77e4c130
- claims (integrated): Resolve second review finding 5: confirmed absent claims on withdrawn members cannot hide an eligible question. Check both event orders, uncertain and delivered controls, paused siblings and stale permissions. Focus on presentation and decision queue inputs with public CLI regressions.
  - Depends on: controls
  - Historical absent claims never starve an eligible question and current claims cannot cause duplicate delivery.
  - Commit: 5ff67b43c8d08ef86a16bbe5262f0be0cde7f4aa
- check (failed): Independently exercise the integrated candidate against all seven phases and controls. Identify any requirement not met. Verify claims only against the exact revision.
  - Depends on: core, gates, health, upgrade, intake, reviews, findings, operations, replay, routing, requests, controls, limits, permissions, sources, ceilings, claims
- withdrawals (integrated): Reconcile attached implementation requests with superseding instructions and revalidate pause releases at read and use time. An owner withdrawal must prevent fresh work on the old request. An edited or missing release must not lift its pause. Preserve unrelated work, current valid releases and a recovery path. Own intake.py request and pause handling, run.py pause loading, routing and public CLI controls. Do not edit launch rule/deny handling or quality.py.
  - Depends on: sources, controls
  - Withdrawal and disputed releases prevent affected work across restart, without blocking unrelated work or a new valid release.
  - Commit: f195bf79b922e17130c634c2d44931ea4cf6fd13
- denials (integrated): Apply explicit effective owner denials to ordinary task launches even without a launchRule, through the shared preflight and all start paths including existing reservations and reuse. Keep evidence collection, unrelated work and absent-denial defaults intact. Include reservation guidance in run.py and coordination.py as well as launch grant handling, tests and relevant references. Show authority holds instead of advising dispatch, while preserving inspection of uncertain sends first. Other workers own request and pause logic and budget.
  - Depends on: permissions, limits
  - An explicit applicable launch denial prevents recommendation and start through every route while unrelated allowed tasks can start.
  - Commit: 1df46f0705142cc07902c833314b389f98ea19db
- chronology (integrated): Ensure launch limits and releases reflect current owner chronology regardless of arrival order. An older authorization recorded later must not relax or replace a newer instruction. Cover ambiguity, explicit release, stale originals, replay and recovery. Focus on launch_policy.py, separate CLI tests and relevant documentation. Preserve consumption and reservation accounting.
  - Depends on: ceilings
  - Older permissions cannot override a newer owner ceiling; a valid later ruling can still change it.
  - Commit: ffbc99f33e5b17766c44eaca114c3d06d0a18d10
- dependencies (integrated): Make affected verification automatically depend on applicable owner answers, including a run-level check of work blocked by an answered task decision without explicit --decision. A changed original must reopen dependent acceptance; a fresh check or rerun cannot restore it until reconciled. Preserve unrelated evidence and legitimate legacy records. Own quality.py, directives design logic if needed, and relevant public CLI tests and quality reference. No changes to launch_policy.py or intake.py.
  - Depends on: reviews, findings, claims
  - Uncited but applicable changed answers block old and fresh acceptance until resolved; independent proof remains usable.
  - Commit: 5242a67e97a4a0b0ebc5a5b482de5cc71344fba8
- revocations (integrated): Preserve a prohibition until its issuer validly lifts it. Revalidate revocations against the original at every use, including effects, recommendation, reconciliation, dispatch and restart. A host rule cannot lift owner denial, nor can a disputed, misdirected or older release. Protect prior grants and valid later recovery. Own intake and grant handling including necessary lifecycle and run.py grant changes. Another worker owns reservation guidance and confirmed receipts. Add focused public CLI regressions and reference updates.
  - Depends on: withdrawals, denials
  - An edited or unauthorized revocation never lifts an owner denial on any launch path, and valid releases remain effective.
  - Commit: daa6f0bf3366f5a9f252ff46117d61d59a526b34
- receipts (integrated): Unify reservation guidance with preflight across notices, reconciliation and work views. A disputed release or pause must never suggest preparing a send. Record a confirmed unseated start exactly once after a later denial, without bypassing current authority for new starts. Cover seated and unseated controls, wrong or ambiguous handles, uncertain sends, release and subsequent reservations. Own reservation and receipt logic in lifecycle, coordination and run, tests and reference. A separate worker owns revocation validity.
  - Depends on: withdrawals, denials, chronology
  - A confirmed launch can be accounted for once under a later hold. All views distinguish recovery from permission to send.
  - Commit: daa6f0bf3366f5a9f252ff46117d61d59a526b34
- citations (integrated): Keep dependencies identified only by a prior explicit decision citation from disappearing on replacement checks. The same reviewer repeating the same check without --decision must not restore acceptance after an answer edit. Also test a fresh verifier, criterion subsets, recovery by authenticated replacement, unrelated work and legacy data. Own quality.py, its tests and reference.
  - Depends on: dependencies
  - Disputed cited decisions remain binding on affected criteria when omitted from subsequent checks until reconciled.
  - Commit: daa6f0bf3366f5a9f252ff46117d61d59a526b34
- provenance (integrated): Give evidence one provenance model so every check depends on exactly the owner answers that govern each of its criteria, however the dependency arose: a task block, an explicit citation, an inherited citation or a replacement. A veto or replacement answer that supersedes a blocking answer must itself be verified against its original, and editing it later must reopen dependent acceptance and refuse delivery. A combined check must track dependencies per criterion, so an edited answer reopens only the criterion that relied on it. Remove case-specific branches that this model subsumes. Reproduce the three failures in handoffs/acceptance.3 first, then add public CLI regressions with independence controls. Own quality.py, its tests and the quality reference.
  - Depends on: citations
  - Every check's acceptance depends on each governing answer, including replacement vetoes, per criterion; an edit reopens only affected criteria.
  - Commit: 87277e02ac161481ea1656512ebee704780e39ab
- starts (integrated): Make a reservation have one lifecycle: no start, uncertain, or one observed start. Once the host shows a working agent under the reserved title, no launch check may authorize another start for it, and its slot cannot be released while that agent is active, with or without a seat and under any later denial, pause or ceiling. Recording that existing start must count exactly once and permit no new send. Route preflight, effect checks, release, reconcile and every view through that one state. Reproduce the failures in handoffs/acceptance.3 first, then add public CLI regressions covering seated and unseated, denial, pause and a one-start ceiling. Own reservation logic in lifecycle, coordination and run, tests and lifecycle reference.
  - Depends on: receipts, revocations
  - An observed start is counted once and never followed by another authorized start or a released slot while active.
  - Commit: 87277e02ac161481ea1656512ebee704780e39ab
- observations (integrated): Make the reservation lifecycle derive its state from every complete host observation of the attempt title, regardless of when it arrived or what the worker is doing now. A matching active worker observed before reservation must stop recommendation, reservation and launch authorization with or without seats. A start observed working once stays a start after the worker goes idle, archives or disappears from later listings: dispatch must be able to record it exactly once, the slot stays counted, and no instruction loops. Keep confirmed absence and genuinely unused reservations releasable. Reproduce both failures in handoffs/acceptance.4 first, then add public CLI regressions covering both event orders, seated and unseated, denial, pause and a one-start ceiling. Own reservation logic in lifecycle, coordination and run, tests and lifecycle reference. Do not touch quality.py.
  - Depends on: starts
  - Any complete observation of a matching worker, before or after reservation and whatever its later state, counts as one start and never permits another or a stuck reservation.
  - Commit: 904df83835fe329bbc697ee8ac3bc6f22b5e6f3b
- identity (integrated): Redesign start identity so one rule covers every event order. A start is a worker handle bound to exactly one run, task and attempt, recorded in lead-wide records that every run under the goal reads. Binding happens only through a reservation, which carries the brief, seat, routes, resource claims and criteria limits. An unreserved matching worker must never count as a start with weaker restrictions: hold the task and give one finite recovery, such as reserving with --reuse for that handle so the full reservation applies, or classifying it. Once bound, the handle keeps its slot whenever any run later observes it active, including after a release, and no run may authorize a second start or new send for that task while it is active. Replace earlier special cases this model subsumes instead of layering on them. Reproduce the three failures in handoffs/acceptance.5 first, then add public CLI regressions covering every observation order (before, after, late after release, sibling run), seated and unseated, verifier criteria and resource limits, denial, pause and a one-start ceiling. Own reservation and start logic in lifecycle, coordination and run, tests and lifecycle reference. Do not touch quality.py.
  - Depends on: observations
  - Every start is one handle bound through a reservation with its full restrictions; no observation order, release or sibling run can lose those restrictions, double-count it, or authorize another start.
  - Commit: af0a70115074abe669343024b7eaf8509d9bca00
- capacity (integrated): Replace per-task start accounting with two invariants. First, launch and storage capacity equal the distinct active worker handles bound anywhere under the goal, with their claims attached to the handle, so removing, renaming or replacing a task, or a late original appearing beside its replacement, never frees a slot or claim while that handle is active, and a replacement settles even when only the original is seen. Second, every command the recorder recommends (in next, reconcile, notices and continuation-check) is dry-run through the same preflight that would accept or refuse it, and a refused command is never recommended; show the hold and its recovery instead. Remove special cases these invariants subsume. Reproduce every failure in handoffs/acceptance.6 first, then add public CLI regressions including two- and one-start ceilings, plan edits, sibling runs, storage shortages and changed verifier limits. Own lifecycle, coordination, resources, launch_policy and run reservation logic, tests and lifecycle reference. Do not touch quality.py.
  - Depends on: identity
  - Capacity and claims follow active handles across task edits and replacements, and no recommended command is one the recorder refuses.
  - Commit: a0abc02a14b742b1b51248c8e1447fda3e73fd04
- invariants (integrated): Stop fixing start accounting case by case. First write a deterministic, seeded state-machine test that drives the public CLI on disposable runs through randomly ordered events: reserve, launch check, host listings (complete, partial, late, sibling run), worker state changes, dispatch, release, replacement after failure, plan edits (remove, rename, scope or storage change), vetoes and rulings, denials, pauses, ceilings and restart. After every step assert these invariants: active handles never exceed the launch ceiling or storage budget; a handle keeps the brief, seat, criteria and storage limits it was reserved with, whatever later plan edits say; no second start or send is authorized for a task while an original or replacement handle is active; every recommended command is accepted when run; every held reservation has a finite recovery. Reproduce all failures in handoffs/acceptance.7 and both failing suite tests (an unused reservation held by a new decision must show how to release it). Then change the model until the property test passes for at least 2,000 seeded sequences, keep a fast default run in the suite, and print the failing seed and minimal sequence on failure. Remove special cases the model makes redundant. Own lifecycle, coordination, resources, launch_policy and run reservation logic, tests and lifecycle reference. Do not touch quality.py.
  - Depends on: capacity
  - A seeded state-machine test over at least 2,000 generated event sequences holds every start-accounting invariant, and the seventh review's cases and both failing suite tests pass.
  - Commit: d952bec85c5777fdfb3b0cf04ea4bc2a04381677
- terms (integrated): Freeze a worker's assignment terms at the first brief actually sent to it: criteria and proof limits, governing rulings, result or file it verifies, write paths and resource claims. Regenerating a brief or editing or removing its task in the plan must never change those terms for an existing worker; changed inputs need a fresh attempt. Recovery advice and dispatch must accept exactly the brief that was sent and refuse a brief the worker never received. Sibling runs must keep respecting the frozen write paths of an active worker whose task changed or disappeared. Reproduce the four handoffs/acceptance.8 failures first and add each as a state-machine event (brief regeneration, plan edit before listing) so the generator covers them. Also fix test_two_new_scopes_without_a_gate, whose assumption is stale: the removed first task is correctly cancelled. Own lifecycle, coordination, resources, launch_policy, run and the quality brief and verifier binding paths as needed, tests and references.
  - Depends on: invariants
  - A regenerated brief or plan edit never changes what an existing worker may verify, write or be recorded with, and recovery accepts only the brief actually sent.
  - Commit: 380ea036321c9acdf164f284d2c524884a0195e8
- acceptance (failed): Independently check all seven phases against docs/plans/continuous-coordination.md on the exact integrated revision. Exercise the public CLI, including normal and negative controls, edited answers and replaced directives, with disposable fixtures. Report each requirement in plain language. Keep detailed diagnostics and reproduction steps in your own thread.
  - Depends on: core, gates, health, upgrade, intake, reviews, findings, operations, replay, routing, requests, controls, limits, permissions, sources, ceilings, claims, withdrawals, denials, chronology, dependencies, revocations, receipts, citations, provenance, starts, observations, identity, capacity, invariants, terms
  - A changed answer reopens only affected proof, and a replaced directive no longer permits new starts or excuses an unresolved finding.

## Outcomes

- O1 · done (planned) · R1 · Continuing and stopping · core, gates, health
- O2 · done (planned) · R2 · Safe generations · upgrade
- O3 · done (planned) · R3 · Scoped instructions · intake
- O4 · done (planned) · R4 · Decision flow · reviews
- O5 · done (planned) · R5 · Evidence and findings · findings
- O6 · done (planned) · R6 · Worker fit and cleanup · operations
- O7 · upcoming (planned) · R7 · Behavioral evidence · replay, acceptance · waits on acceptance

## Decisions

- D72: answered · May I archive the stopped reviewer and start a fresh independent review of all seven phases?

[Decision ledger](../../.nthplusio-skills/decisions.json)

## Planning coverage

- R1 · All work views, reservations, pause controls and wake routes distinguish actionable repairs from genuine waits without loops. · settled: The terms fix pass under D73 is a reserved repair in the accepted design; no owner choice remains before round 9.
- R2 · Runtime binding and staged upgrades protect current and fallback generations through interrupted recovery. · settled: The terms fix pass under D73 is a reserved repair in the accepted design; no owner choice remains before round 9.
- R3 · Scoped specialist intake, original authority and changed requirements govern goal-wide acceptance. · settled: The terms fix pass under D73 is a reserved repair in the accepted design; no owner choice remains before round 9.
- R4 · Decision planning tracks changed inputs, presentation, independent choices and affected descendants. · settled: The terms fix pass under D73 is a reserved repair in the accepted design; no owner choice remains before round 9.
- R5 · Findings survive reruns and legacy delivery remains intact. · settled: The terms fix pass under D73 is a reserved repair in the accepted design; no owner choice remains before round 9.
- R6 · Operational checks guard configured seats, reuse, resources and worker closure. · review needed
- R7 · Deterministic public-interface replays and independent integrated verification cover the seven phases and controls. · review needed
