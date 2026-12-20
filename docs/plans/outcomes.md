<!-- orchestration-outcome: outcomes -->
# Goal-driven orchestration

## Outcome

The lead keeps planning while workers run. It can wait when a named dependency blocks the remaining work and a reliable event will bring it back. A failed final check puts a repair plan on the lead’s list, even after a restart.

## Criteria and evidence

The independent verifier replayed six failures in a clean checkout of `c93fe9b`. All five goal criteria and nine task criteria passed. `npm run verify` passed all 25 suites, including 458 orchestration tests.

| Criterion | Result |
| --- | --- |
| R1. Distinguish premature and legitimate waits after context loss | Pass. Missing worker observations and failed verification required action. Fresh evidence of a working reporter allowed a bounded wait. |
| R2. Plan independent work and revisit affected decisions | Pass. Independent design forced continuation even at full capacity. Citing the same decision directly and through a conditional topic could not settle two designs. |
| R3. Track obligations, capacity and wake paths | Pass. Unplanned work survived resume, an unrelated question could not excuse worker closure, and a deadline alone could not wake the lead. |
| R4. Verify the integrated result across runs | Pass. An unfinished sibling, stale evidence or an edit to either declared file before the first check blocked delivery. Restoring the reviewed files allowed acceptance. |
| R5. Preserve role, recovery and authorization boundaries | Pass. Simulated quota changes preserved worker slots and history. An idle model switch did not count as a retry. Recovery preserved filenames with spaces and excluded checkpointed notes. A second writer could not reserve work. |

## Delivery

The changes are integrated on local `main`. Git preserves the working plan at `0bf837c`. The lead restored the candidate from a private backup in the same orb and confirmed all 11 worker threads were archived. No push, release or skill installation followed.

## Follow-ups

None required for this run. For file deliverables, declare the files and integrate them before review. The recorder cannot detect an earlier edit to an undeclared external copy supplied for the first time after review.

## Decisions

- D68: withdrawn local · Switching existing workers avoided closing interrupted threads to free slots.
- D69: withdrawn local · The owner resumed the original threads without increasing the five-worker limit.
- D70: answered local · The owner approved a private checkpoint outside the checkout in this orb and archiving only finished, recovered workers in this run.
- D71: standing ADR [Require a configured backup for each role](../adr/0004-explicit-backup-seats.md) · The lead kept backup roles opt-in so a quota limit cannot silently select a provider.

[Decision ledger](../../.nthplusio-skills/decisions.json)
