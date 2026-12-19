# Planning the whole goal

Keep a breakdown of every outcome the goal still needs in `plan.outcomes`. The recorder reads it to say what you must plan now, what legitimately waits, and when the goal can be accepted. A decision answers one question. It never plans a criterion by itself.

## Write the breakdown

List each outcome the result must have, in the order you would deliver it. The recorder numbers them O1, O2, ... An outcome has four fields:

- `outcome` (required): one line on what the result will have.
- `criteria` (required): the criteria it serves, `R1`, `R2`, ... for `acceptanceCriteria` and `A1`, `A2`, ... for `decisionAreas`.
- `tasks`: the plan's tasks that deliver it. Order them with their own `dependsOn`. Split a large outcome into tasks rather than inventing phases.
- `after`: for an outcome not yet broken into tasks, the decisions (`D7`) or tasks its design truly waits on.

An outcome has `tasks` or `after`, never both. `sync` refuses unknown fields, criteria, tasks or dependencies.

```json
"outcomes": [
  {"outcome": "Players can dig and roof a trench", "criteria": ["R1"], "tasks": ["trench-build", "trench-check"]},
  {"outcome": "Night raids test the trench", "criteria": ["R1", "R2"], "after": ["D166", "trench-build"]},
  {"outcome": "Save and load a session", "criteria": ["R3"]}
]
```

List later outcomes at kickoff, before you can design them. An outcome with neither field is unplanned work you owe.

## Read where each outcome stands

`next.planning.outcomes` gives each outcome a `horizon` and a `state`:

| Horizon | State | Means |
| --- | --- | --- |
| `done` | `planned` | Every task passed, and file-changing tasks are integrated. |
| `current` | `planned` | A task runs, is reserved or can start now. A full pool still counts as current. |
| `upcoming` | `planned` | Its tasks wait. `blockers` names the tasks and open decisions in the way. |
| `remaining` | `blocked` | It has no tasks yet, and something in `after` has not cleared. |
| `remaining` | `unplanned` | It has no tasks, and nothing in `after` is in its way. |

`next.planning.blockers` maps each waiting outcome to what it waits on. `unchecked` lists its working tasks that no verifier covers: a verifier's `verifies` target, or anything a final check lists in `dependsOn`.

## Plan before you wait

`continuation-check` refuses to let you stop while `next.planning.actionable` holds anything, however full the worker pool is:

- **An unplanned outcome.** Design it now: add its tasks with `dependsOn`, list them in `tasks` and sync. If its design really waits, name that decision or task in `after`. Do not invent work to fill a slot.
- **Unchecked work.** Add the tasks to the final check's `dependsOn` or give them a verifier.
- **An inconsistent breakdown**, such as `after` naming a decision the ledger lacks.

A wait is legitimate only when every outcome is done, current or names a real blocker, and the rest of [Ending a turn](../SKILL.md#ending-a-turn) holds. `doNow` lists the same planning steps.

## Cover each criterion with real planning

In a run with seats, each criterion is a planning area in `decisionQueue.areas`, and `review-decisions --area` accounts for it. A `decision` or `conditional` covers a criterion only when an outcome lists that criterion. Otherwise `review-decisions` refuses it, and `next` drops such coverage recorded before this rule, so the criterion returns to `decisionQueue.gaps`. `decisionQueue.unbroken` lists the criteria no outcome serves. Cover those with `research <task>` or `settled <reason>`, or break them down first.

Asks named in `after` join the run's decisions, so answering, vetoing or editing one requires a review, as for any scoped decision.

## Review again on progress

The review records whether each task an outcome names has passing, integrated evidence. When one passes, is integrated or is reworked, `decisionQueue.progressed` names it, `reviewRequired` turns true, and the criteria of every outcome naming it return to `gaps`. Answering an ask in `after` reopens its criteria too. A launch is not progress. A change to the plan, the goal or an owner ruling reopens everything, as before.

At each review, read the finished work's handoff for new questions, design later outcomes that just cleared, and record every new choice before you cover the criteria again.

## The goal waits for the breakdown

In a run with seats, `goalAccepted` stays false until every outcome is `done` with nothing unchecked. This is `next.planning.acceptsGoal`. Remove an outcome only by replanning, with the reason in the review's `--impact`.

## Runs without a breakdown

A plan with no `outcomes` keeps its earlier behavior, except that a decision alone no longer covers a criterion. `next.planning.outcomes` is empty and blocks nothing.
