<!-- orchestration-plan: persistence 88b59b4fd2ff3a2de5a90870484b16afc03f247f6676a7ae9ce0d8ed61a8c466 -->
# Persistent orchestration

Implement the complete plan using Poteto mode and orchestrating work

## Acceptance criteria

- Recover leadership without conversation or Git, even after settlement and interrupted writes
- Enforce determination and evidence quality independent of domain
- Reconcile seats, effects and closure across runs without granting authority from summaries
- Exercise deterministic release checks and retain existing contracts

## Work

- storage (integrated): Own A and storage parts of D. Implement persistent lead and goal records by default, parent links, import, durable checkpoint and independent locator, crash safe writes, resume incl idle, cleanup and faults, bounded paged card, hooks. Integrate into run.py. Keep run state schema compatible via sidecars. Expose recovery reference.
  - Recovery, migration, disk loss, hooks, paging and fault injection
  - Verify: Run focused recovery tests
  - Commit: d0f5e63f9c4c6309900a955e51508f75f9f934b2
- policy (integrated): Own B determination and shared decision ledger. Add config default, pure classifier, CLI assessment, structured ledger support and synchronized copies, vetoes, explicit ledger paths outside Git, reference/determination docs. Do not edit run.py. Lead wires settings snapshot, ledger path and plan override into run.py.
  - Every determination cell, ledger roundtrips, vetoes, confidentiality and non git
  - Verify: Run decision and focused policy suites
  - Commit: 8d4fd13bb54dda1c62ff6f820a330f5f481d2e63
- lifecycle (integrated): Own C and authority. Implement reconciliation, epochs, grant provenance, transfer, operations and receipts, seats, cross-run capacity, closure, wake checks and truthful counts in lifecycle.py with focused run.py integration and lifecycle reference. Include anonymized incident replay. Lead owns plan schema (seat and seatReason, model optional with seat), storage owner owns state save, resume, leads, hooks. Use sidecar for observations and grants. Preserve old run fixtures. Provide host command examples.
  - Exercise permission refusal, freshness, duplicate effects, model mismatch and reconciliation
  - Verify: Run targeted lifecycle tests
  - Commit: 90a15ae8d99087ac8638aef84d45bcabce3c4fee
- quality (integrated): Own B criterion versioning and quality gates plus generated canonical briefs, verification coverage, independent evidence, changed results and stale rulings. Implement quality.py plus focused integration into run.py, quality.md usage. Preserve existing plan schema via sidecars and use acceptanceCriteria. Lead handles generic non-Git plans. Do not edit other files.
  - Exercise changing evidence, incomplete coverage, misleading resets and stale briefs
  - Verify: Run focused quality suite
  - Commit: f008fe13b84ee8a84f2bc9460ab26960ff664144
- check (success): Independently exercise integrated recorder against reviewed release gates
  - Depends on: storage, policy, lifecycle, quality, connect, repairs, fence, closeout
  - Verify: Run integrated CLI scenarios
- closeout (integrated): Fix the hook conflict window and restore imported closeout without assigning retroactive seats
  - Reject pre-resume writes and require independent evidence and observed closure for imported runs
  - Verify: Run both CLI regressions and the repository suite
  - Commit: 9f47bd445f90e8ba48167da15298f92a316553de
- fence (integrated): Block writes after discovering a conflicting durable history
  - Conflicting histories block reserve and alert hooks
  - Verify: Exercise recovery CLI
- connect (integrated): Integrate plan schemas, non-Git interfaces, instructions, seat and policy snapshots, distribution artifacts and cross-module acceptance tests
  - Targeted recorder tests and regenerated distribution
  - Verify: Run cross-module tests and validators
- repairs (integrated): Resolve independent verification findings across the integrated recorder, ledger, recovery and tests
  - Targeted recorder tests and regenerated distribution
  - Verify: Run cross-module tests and validators

## Decisions

- D60: answered · Should short assignments use a separate one-shot mode?
- D61: answered · Who decides which questions the owner must answer?
- D62: answered · Should the workflow depend on a particular domain?
- D63: answered · Archive the original four implementation workers and their verifier?
- D64: answered · Where do the plan and decisions live, and what should remain after closeout?
- D65: answered · Remove the lifetime launch cap in favor of goal-driven progress and audit the remaining limits?
- D66: answered · How should the lead maintain the queue as decisions change?
- D67: answered · Should I extend cleanup to fix the two recorder gaps, recheck the result and archive the new verifier?

[Decision ledger](../../.nthplusio-skills/decisions.json)
