<!-- orchestration-plan: retro 4971145be28886988ea45748a2eaf939e8f9ca0a970efff8fbfe576b102af335 -->
# Orchestration retrospective and fixes from the continuous-coordination run

Improve this design and figure out how this could have been avoided in planning, design, implementation, or verification so we can improve the orchestration. Include the seat-inversion check.

## Acceptance criteria

- A written retrospective traces each failure class of the continuous-coordination run to the stage that could have prevented it (planning, design, implementation or verification), with evidence and the skill change that prevents a repeat.
- Recovery records which brief each worker actually received, and the 14 criteria unmet in round 9 pass independent verification, including release-and-rebrief orders.
- Workers report back by default and the lead never blocks waiting on a child; a standing cheap monitor or equivalent confirmed wake path covers silent or stalled children.
- The lead closes its own finished workers without an up-front owner grant, retention follows supersession, and an archive that already happened can always be recorded.
- Init, sync and reserve warn when a seat ranks above the lead, refuse when most of a run's tasks would, and require a recorded reason for any task above the standard worker seat.
- An owner stop rule such as accept-with-documented-limits has a recorder form that lets a goal close; migrated history does not create review work already covered by later independent checks; the verifier's handoff template and the recorder's parser agree.
- One failure class recurring across two independent reviews triggers an invariant or model redesign instead of another case fix, and the finished coordination run is consolidated.

## Work

- analysis (integrated): Write the retrospective of the continuous-coordination run from .orchestrate/coord (retro-notes.md, all acceptance*-result.md handoffs, plan.json, config.json and the decision ledger). For each failure class say which stage could have prevented it (planning, design, implementation or verification), cite the evidence, and propose the specific skill change and the scoped implementation tasks that follow. Do not change code.
  - Every failure class in retro-notes.md is traced to a preventing stage with evidence and a proposed change and task.
  - Commit: d85d3f0570c9b33fee2443014def2a500c2a7c39
- receipts (running): Bind recovery to the brief actually delivered. At each send record the brief's content digest with the send ID, original terms, attempt and destination, and keep it across release, retry and restart. Recovery and dispatch accept only a brief matching that record or the worker's saved inbox copy; while evidence is missing, keep capacity and write claims, withhold disputed proof, and offer one reconciliation step that passes the same preflight as dispatch. Extend evals/test_invariants.py so the generator releases reservations and covers: late reservation, release and replacement brief with a file change and separately with a veto; draft two of two delivered; observation before any full brief; first listing delayed until after reservation. Reproduce round 9's failures first (docs/plans/orchestration-retrospective.md, first section).
  - Recovery accepts only the sent brief or names the missing evidence; a changed file or ruling needs new proof; a start keeps its own terms; generated orders include every round 9 combination.
- reportback (running): Make report-back the default collection path for dispatch, briefs, the Amp adapter guidance and next's advice, including file-transfer routes; keep --collect wait for short local commands only. Add a standing monitor role on the cheapest configured seat that watches active handles and messages the lead only when a child errors, stalls or finishes without reporting. continuation-check accepts report-back plus a confirmed live monitor as a wake path when no lead action remains. Test silent completion, a stale monitor and normal delivery without duplicate alerts.
  - No default path asks a worker to stay silent; the lead can end its turn on report-back with a live monitor; silent or stalled children reach the lead exactly once.
- seats (running): At init, sync and reserve compare each task's resolved seat with the lead's and the standard worker seat using explicit ranks, not model names. Warn for each seat above the lead, refuse when a strict majority of worker tasks would rank above it (test exactly half and one over half), and require a task-specific escalation reason for any seat above standard. Document the seat guidance: lead strongest, workers usually below, verifier at least as capable as the work, cheapest seat for mechanical work and monitoring.
  - The coordination run's seat plan would be refused, an equal-to-lead plan passes, and each above-standard task needs its own reason.
- closure (pending): Let the lead close its own finished, idle workers without an up-front owner grant once handoffs and unique evidence are preserved; respect explicit denials, host restrictions, adopted and unknown handles. Release retention when every successor of a superseded task no longer needs the context. Record an archive that already happened in one operation from a confirmed identity and fresh archived observation, independent of retention or permission. Show the required uniqueEvidence in the adapter listing and the proposed action. Batch confirmed receipts from one complete observation. First update the four evals/test_capacity.py fixtures that assume a working title alone proves delivery, as the receipts handoff specifies, so seated recovery requires delivery evidence.
  - Depends on: receipts
  - Replaying the six-worker closeout takes one record per worker with no grants or repeated effects; adopted, active and unknown handles are never closed automatically.
- authority (pending): Build and refresh the private ORCHESTRATE_OBSERVATIONS snapshot in the trusted Amp adapter from the lead thread's export, verifying owner, message revision, scope and current lead; reject relays, edits and incomplete observations without exposing private text to workers. Make grant fail with a nonzero exit when it records no authority, and explain how to supply the original.
  - Depends on: reportback
  - An owner cancel or grant needs no hand-built snapshot; a quoted grant exits nonzero and records nothing; a verified retry records exactly one grant.
- findings (running): Give an owner stop rule a recorder form: bind the original owner decision to the goal, reviewed revision, stop condition and documented exceptions so a goal can close as accepted with limits, distinct from passing proof, reopening on changed authority or scope. Match migrated legacy contributions to current independent evidence so migration queues only uncovered work and unresolved failures, once. Group findings by the guarantee they break across tasks and revisions and, on the second independent review of one class, require a revised invariant, a counterexample and a generated negative control before another repair. Round-trip generated verifier templates through the handoff parser for pass, blocked and failed verdicts.
  - A D73-style rule closes a goal as accepted with limits while failed criteria stay visible; repeated migration creates no covered reviews; a second recurrence blocks case fixes; every verifier template parses.
- bookkeeping (pending): Reuse one fresh host observation for reconcile and inspect, and carry forward unchanged review-decisions areas so only changed areas and their dependents need resubmission. Stale host evidence still requires a refresh and an edited ruling still reopens dependents. Count recorder writes for the closeout replay and for a routine dispatch cycle before and after. Also wire the seat check into run.py: check_plan passes settings and surfaces warnings from planning.check_seats(plan, settings, lifecycle, overrides=None), which returns (errors, warnings), and cmd_reserve calls it with the reservation launch model as an override. The seats task supplies check_seats. Land every call site the earlier handoffs specify outside their own paths: run.py accept-limits --decision through findings.accept_limits and findings.current_limits, the quality.py triage fix/investigate branch calling findings.repair, and any quality.py cmd_brief change the receipts handoff requests for durable lookup of issued briefs by digest. Use each handoff's exact wiring and its tests.
  - Depends on: closure, findings, receipts, reportback, seats
  - An unchanged inspection costs no new review, a routine cycle needs measurably fewer writes, and stale evidence still refreshes.
- verify (pending): Independently check the integrated result against every retrospective criterion. Replay the original round 9 event orders for all 14 failed IDs, recreate the six-worker closeout both as a partial cancellation and as acceptance with scoped limits, and exercise report-back with a silent and a stalled child. Use disposable runs only.
  - Depends on: receipts, reportback, seats, closure, authority, findings, bookkeeping, analysis
  - The original round 9 orders pass for all 14 IDs, the closeout replays both ways, and every retrospective criterion has independent evidence.

## Outcomes

- O1 · done (planned) · R1 · Retrospective written · analysis
- O2 · current (planned) · R2 · Recovery knows the brief sent · receipts
- O3 · current (planned) · R3 · Lead stays free · reportback, bookkeeping
- O4 · upcoming (planned) · R4 · Closure without friction · closure, authority · waits on receipts, reportback
- O5 · current (planned) · R5 · Seats below the lead · seats
- O6 · current (planned) · R6 · Stop rules, migration and handoffs · findings
- O7 · current (planned) · R7 · Escalate recurring failures · findings

## Decisions

- None recorded.

## Planning coverage

- R1 · A written retrospective traces each failure class of the continuous-coordination run to the stage that could have prevented it (planning, design, implementation or verification), with evidence and the skill change that prevents a repeat. · settled: The retrospective is written and integrated
- R2 · Recovery records which brief each worker actually received, and the 14 criteria unmet in round 9 pass independent verification, including release-and-rebrief orders. · research: receipts
- R3 · Workers report back by default and the lead never blocks waiting on a child; a standing cheap monitor or equivalent confirmed wake path covers silent or stalled children. · research: reportback
- R4 · The lead closes its own finished workers without an up-front owner grant, retention follows supersession, and an archive that already happened can always be recorded. · research: closure
- R5 · Init, sync and reserve warn when a seat ranks above the lead, refuse when most of a run's tasks would, and require a recorded reason for any task above the standard worker seat. · research: seats
- R6 · An owner stop rule such as accept-with-documented-limits has a recorder form that lets a goal close; migrated history does not create review work already covered by later independent checks; the verifier's handoff template and the recorder's parser agree. · research: findings
- R7 · One failure class recurring across two independent reviews triggers an invariant or model redesign instead of another case fix, and the finished coordination run is consolidated. · research: findings
