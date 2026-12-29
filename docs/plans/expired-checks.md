# An expired check releases nothing

## Problem

The recorder let a check's pass count after the work under it had changed, and let a check that was no longer in the plan count against the run. Each case was reproduced through the real commands:

- Work was added to a check that had already passed. `next` said the pass did not cover the new work, yet offered the task waiting on the check, and `reserve` accepted it.
- A checked task was reworked. Work waiting on the check could start before anyone checked the second attempt. The same happened through a replaced check, and through a check that lists only other checks.
- A check of one task that also listed other work was never offered again when that other work changed.
- A check was removed from the plan after passing, and other work finished later. Committing the closing records then turned an accepted run back to not accepted and asked for the final review again.
- Work waiting on a replaced check was held when unrelated work landed after the replacement passed.

## Design

`verification.covers` says what a check answers for: the task it verifies, everything it lists, and the work under any check it lists. `Run.stale` names the covered work that finished after a passing check started. A final check still answers for every task in the run. The reason to repeat a check, its attempt limit and the views all read `stale`, so a check that holds a task is always offered again.

`Run.unmet` asks `Run.vouches` whether a check releases the work waiting on it. The pass must cover the latest attempt of all the check covers.

Closing a run ignores checks that were removed from the plan.

## Acceptance criteria

- [x] Adding work to a passed check, or reworking what it covers, holds the tasks waiting on it. Running the check again frees them.
- [x] Repeated rounds of added work do not use up the check's attempts.
- [x] A replaced check, and a check that lists only checks, follow the same rule.
- [x] Unrelated work never holds a task that waits on a check.
- [x] A removed check does not undo acceptance at closeout.

## How to verify

`npm run verify`. The tests are `WaitingWork` in `test_verification.py` and `test_a_check_removed_from_the_plan_does_not_undo_acceptance_at_closeout` in `test_acceptance.py`.

## Decisions

The owner agreed to all of these on 28 December 2026.

| Decision | Alternative rejected |
| --- | --- |
| Hold a waiting task until the check covers the latest version of all it lists | Trust the first pass, which may describe work that no longer exists |
| Unrelated work leaves the waiting task free | Hold on any stale pass, which would repeat a check whose answer has not changed |
| Checks removed from the plan stop counting at closeout | Ask for the final review again |
| Keep task standing in `Run` | Move it to its own module. Most of the repeated conditions differ on purpose |

## Out of scope

A commit that moves the candidate, with no recorded task behind it, does not hold waiting work. It still makes a final check stale for acceptance.
