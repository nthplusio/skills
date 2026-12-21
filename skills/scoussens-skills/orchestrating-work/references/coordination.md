# When the lead can stop

Run `run.py next <workspace>` after each write. Follow the first action and keep independent work moving. A task in `ready` may still lack permission, a free slot or frozen checks. Use `launchable` for fresh launches and check the named handle before reuse.

Before ending the turn, run `run.py continuation-check <workspace>`. Include each uncollected local command with `--local-command`. An exit code of 1 with `continue` means you still have work. A bounded `--wake wait --until <time>` can return `awaiting_event` with `canEndTurn: false`: perform the wait in this turn. A deadline alone cannot resume you.

## Fix the entire batch before reviewing it

These cases reproduce the false stops at `3a5537a`. With a fresh, empty worker inventory and four free slots, the recorder returned `blocked`, exit 0, `canEndTurn: true` and no wake in all three cases. None had earned acceptance. The [coordination replays](../evals/test_coordination.py) check the following differences:

| After `sync` | Lead action instead of stopping |
| --- | --- |
| Two new tasks have checks, with no external hold | Freeze both in one `quality.py freeze`. Review the resulting amendments once with `run.py review-decisions`. |
| The same tasks, plus an unrelated device hold | Do the same work. Keep the device hold visible. It blocks only its dependents. |
| Another new task has no checks | Supply observable checks for every missing scope and sync. Only then freeze the batch. |

All three cases return `continue`, exit 1, and qualify for an authorized wake. `resume` lists the affected scopes, including overflow pages. An early review cannot replace the review after freeze. Independent reservations need not wait for review. If a frozen check changed or disappeared, restore it and sync, or obtain a ruling and use `quality.py amend`. Present a question needed for that repair before attempting the blocked freeze.

## Separate a goal pause from suspended monitoring

Read the owner's full instruction. `watchdog.paused` suspends automatic recovery only. Continue authorized work, including corrections. Use `sync --watchdog` only if the owner confirmed continued monitoring.

For a [verified pause](intake.md), use `run.py record --kind pause --scope <goal or member name>` with the principal, source reference and original text. Collect results and reconcile receipts without launching, restarting or delivering in that scope. After a verified release, record `--kind resume --pause-ref <pause-source> --scope <same scope>` with the release's own source reference. The release must name the active pause. Neither control changes the checks, monitoring grants or decision review.

## Check the whole goal

`next.actions` and `continuation-check.refusals` identify work by goal, run, action type and subject. `status.json` carries the same actions and gates under `presentation`. A run can finish its tasks while a sibling still needs repair. Report current proof, delivery and worker closure separately. A report does not grant delivery or authorize cleanup.

If an action fails unexpectedly, reload once and compare its ID and `inputDigest`. With unchanged inputs, preserve any result and report the fault for manual repair rather than repeating the command. Follow the [worker lifecycle](lifecycle.md) before retrying an uncertain effect.
