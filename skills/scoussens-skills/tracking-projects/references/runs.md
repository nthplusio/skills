# Refreshing the record from an orchestrated run

An `orchestrating-work` run keeps one generated view in its workspace, `.orchestrate/<slug>/`: `report.md` and `status.json`. Its recorder refreshes both after every write, so they match the run's files without a command. The record's lanes, counts, blockers and next actions come from `status.json` and nowhere else. Do not rebuild them from `state.json` or `plan.json`.

## Refresh the record at a milestone

```bash
python3 -B <this skill>/scripts/record.py run <workspace>/status.json \
  --format markdown   # the Lanes table
python3 -B <this skill>/scripts/record.py run <workspace>/status.json
```

The JSON includes current `publication` status, outstanding follow-ups and missing action links from the status file's repository when it has a ledger. For a copied status file outside the repository, pass `--ledger` with the configured ledger's path.

1. Replace the record's Lanes table with the markdown. Each task is one lane; its State word follows the run's work state:

   | The run says | Lane State |
   | --- | --- |
   | `working` | Working |
   | `waiting`, `blocked`, `needs_decision`, `unknown` | Held |
   | `ready`, `awaiting_acceptance` | Idle |
   | `delivered`, `no_change_needed`, `cancelled`, `deferred` | Ended |

   A pipe in a cell becomes `/` and a question mark becomes `.`, so the row passes `record.py check`.
2. Read `counts`, `blockers`, `nextActions` and `recent` from the JSON, which is what the command prints without `--format`. Rewrite **Where things stand** from them, in the owner's words. Name a blocker only when the owner needs to know it.
3. Add a Done row of Kind `Delivery` only for a task the run shows as `delivered` and that a commit backs. A task that is `awaiting_acceptance` is finished by its worker and not yet accepted: it is not Done.
4. Set `Last updated`, run `record.py check`, and draw the overview again.

## What the view keeps separate

The view's states answer different questions, and the record must not merge them:

- A task whose agent was seen at work is `working`. One nothing has shown at work for `limits.check_minutes` is `unknown`, and one seen idle or blocked is `blocked` (stalled) until it is seen at work again.
- A task the lead will send back is `waiting`, with the next attempt named. Only an open ask, or attempts used up, is `needs_decision`, and only that reaches the owner.
- A finished handoff is not an accepted result. It is `awaiting_acceptance` until its check passes and, for work that changes files, the lead integrates it.

## What stays out

- Owner decisions. They live in the repository's ledger; `run` never reads or copies them.
- The run's own files. `record.py run` only reads `status.json`; the editor of the record does not write to the workspace.
