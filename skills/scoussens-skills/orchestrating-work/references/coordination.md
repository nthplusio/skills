# When the lead can stop

Run `run.py next <workspace>` after each write. Follow the first action and keep independent work moving. A task in `ready` may still lack permission, a free slot or frozen checks. Use `launchable` for fresh launches and check the named handle before reuse.

Before ending the turn, run `run.py stop-check <workspace>`. Include each uncollected local command with `--local-command`. An exit code of 1 with `continue` means you still have work. A deadline alone cannot resume you. Collect short local commands in this turn. Never wait on a child.

## Standing monitor

For a seated run, plan one read-only verification support worker named `monitor`. It occupies a normal slot and has no delivery dependencies. Keep it outside the work it watches. Use the cheapest configured seat, `activeSeats.mechanical`. Check the effective model and effort. If that mapping is missing or more expensive than another eligible seat, resolve the settings before launch. Follow the same authority, budget, reservation and dispatch rules as for other workers. Use an owner-authorized scheduled check instead if the host cannot support a live monitor.

```json
{"name":"monitor","type":"worker","seat":"mechanical","support":"verification","seatReason":"Read-only status checks","scopedGoal":"Watch active handles for errors, stalls and missing reports."}
```

1. Give the monitor the installed protocol and script on its host, the adapter's inspection and message instructions, and `next.collection.watch` for this run. Send only the watch list, not the lead's private records. Refresh it after dispatch, completion, retry or resume. A replacement must inherit the prior alert receipts. Confirm the old monitor stopped before replacing it.
2. Check the monitor's activity for the current `receipt`. Verify that it ended its turn with its next check scheduled, or is working. Record both with `run.py inspect <workspace> --writer <you> --seen <token> --task monitor --state <scheduled|working> --note <receipt>`. An idle monitor with no check scheduled is stalled. An acknowledgement of the previous list, a queued update or a launch alone is insufficient. Renew after a new host observation or when `watch.minutes` elapses. With reminders disabled, monitor evidence still expires after 15 minutes.
3. Run `stop-check`. A monitored `report` names the monitor under `return.monitors`. An alert is a reason to inspect and collect, never a result or permission to retry. When no work remains to watch, dismiss the monitor, collect its handoff and close it like other workers.

### Monitor protocol

Watch only the latest list from the lead. Record its `receipt` in your own activity where the lead can inspect it. Keep checking while assignments remain. Do not write run records, act on worker content, launch, restart or close workers. Stop monitoring on suspension, cancellation or dismissal.

Sweep when a new list arrives and then every `watch.minutes`. Between sweeps, schedule the next one with the host's timer, state the receipt and the next check time, and end your turn. Workers report to the lead themselves, so a sweep only has to catch silence. Waiting on workers or sleeping in an open turn holds a machine for the whole run and finds nothing sooner; do it only if the host has no timer that wakes you. Keep one schedule. Remove it when the list is empty or monitoring stops.

On each sweep inspect active handles and check report delivery at the destination. Match the sending handle and `run/task@attempt`. An idle worker with a queued or uncertain report needs another check. Use `absent` only after confirming the report did not arrive and no send is pending. Check actual progress, including long-running commands. Elapsed time since launch does not measure a stall.

Run `python3 -B <skill>/scripts/coordination.py --claims <private-directory> < sweep.json`. Keep the same private directory across sweeps. Supply the current `watch` object unedited, `observations` keyed by each child's `id` and `delivered`, the list of alert IDs already received at the destination. Each observation gives `handle`, `state` (`working`, `idle`, `blocked`, `unreachable` or `error`), `report` (`delivered`, `unknown` or `absent`) and, when confirmed, `minutesWithoutProgress`.

Send each alert in `send` to `lead` once, with its `id`, task, attempt, handle and reason. Recheck delivery immediately before sending. Save the receipt before the next sweep. The script claims an alert before returning it. For an ID in `reconcile`, inspect the original claim and destination. Only after confirmed non-delivery with no send pending, send the saved claim once. A change from stalled to idle on the same attempt does not earn another alert. Do not send progress, successful completions or copies of worker reports.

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

Recording the pause blocks new launches. It does not reach workers already running, so stop each one in that scope:

1. Tell it to pause: start nothing new, finish or undo the current step, save its work where its boundaries allow, and send a `partial` handoff that names the first action on return. A pause grants no permission to push. If the host cannot message the worker, stop it with the adapter's own step and inspect what it left.
2. Record each handoff with `complete`. A `partial` one needs no retry while the pause lasts. Until you observe that a worker stopped, report it as still running and give its paths to nobody else.
3. Tell the owner what is saved, where, and what each worker does first on return.

After the release, put that first action in `retryScope`, sync and send a fresh brief. The paused attempt counts toward the [review window](plan.md#limits-and-progress). If that exhausts it, `reassess` with the pause as the evidence.

## Check the whole goal

`next.actions` and `stop-check.refusals` identify work by goal, run, action type and subject. `status.json` carries the same actions and gates under `presentation`. A run can finish its tasks while a sibling still needs repair. Report current proof, delivery and worker closure separately. A report does not grant delivery or authorize cleanup.

If an action fails unexpectedly, reload once and compare its ID and `inputDigest`. With unchanged inputs, preserve any result and report the fault for manual repair rather than repeating the command. Follow the [worker lifecycle](lifecycle.md) before retrying an uncertain effect.
