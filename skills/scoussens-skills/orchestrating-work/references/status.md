# The run's one generated view

Every write the recorder makes also refreshes two files in the run's workspace, from the run as it is on disk:

- `report.md`, the lead's and owner's reading of where the run stands.
- `status.json`, the same facts in the `dashboard` skill's schema 3 shape.

The refresh runs once, when the command releases the run lock, after the checkpoint. It uses recorded facts, as `next` does.

Both come from one pass over the run (`overview`), so they count a task the same way. Nobody runs a command to keep them current. `run.py report` and `run.py status` still exist: `report` gives the owner the report and moves their cursor, and `status --link-prefix URL` sets the link prefix.

A write that cannot refresh a view (a file is not writable, say) prints `warning:` on stderr and keeps the write. Run `report` once the cause is fixed.

## What a reader may rely on

| Question | Where it is answered |
| --- | --- |
| How many workers are open? | `next`'s `workers.running`, split in `agentStates` into `working`, `unknown` and `stalled`; the report's Totals line says the same |
| Is a task running or just dispatched? | An inspectable agent starts as `unknown`. Only a recent inspection confirms `working`. |
| What if nothing has shown an agent at work for that long? | `unknown`: the row's work state is `unknown`, the agent is `unreachable`, the task is under `toInspect`, and the next action is to inspect it |
| What if the lead saw the agent idle, blocked or unreachable? | `stalled`: the row's work state is `blocked`, and it stays so until the lead sees the agent at work again |
| What if the lead sent the task back? | `waiting`, with the next attempt named; the report says Retry. A restarted attempt that is at work is `working` and says it is attempt N |
| What needs the owner? | `needs_decision`: an open ask holds the task. The lead replans exhausted work. |
| Is it overdue? | A task running past `limits.task_hours` stays `working`, says it is overdue, and has a next action to check it |
| Did the worker finish, or was the work accepted? | A finished handoff is `awaiting_acceptance` until its verifier passes and, for a task that changes files, the lead integrates it. Only then is it `delivered` |

`status.json` carries, beyond the dashboard's minimum, each row's `blocker` and `next_action`, the worker's `last_checked_at`, and the record's `history`: the latest changes, newest first. The dashboard schema is unchanged.

## The owner's cursor and the link prefix

`report-cursor.json` holds `reportedAt`, the moment `run.py report` last ran, and `linkPrefix`, the last `--link-prefix`. `next`'s `sinceReport` counts from `reportedAt`, so an automatic refresh never hides what the owner has not heard. A workspace from before the file takes the old `report.md` time once, as the cursor.

## Refreshing the durable project record

The run's files are the run's own. The project's durable record belongs to `tracking-projects`, and its editor refreshes it from this view:

1. `run.py status <workspace>` once with `--link-prefix`, if thread handles should link.
2. `python3 -B <tracking-projects>/scripts/record.py run <workspace>/status.json --format markdown` prints the Lanes table. Replace the record's Lanes table with it.
3. Read the same command's JSON (`--format json`) for the counts, blockers, next actions and recent changes. Put what the owner needs in **Where things stand**; leave the rest in the view.
4. Owner decisions stay in the repository's ledger. The view never copies them.

Do these at each milestone, with the same edit rules as any change to the record.
