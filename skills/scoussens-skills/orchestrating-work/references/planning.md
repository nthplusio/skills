# Planning the whole goal

Keep a breakdown of every outcome the goal still needs in `plan.outcomes`. The recorder reads it to say what you must plan now, what legitimately waits, and when the goal can be accepted. A decision answers one question. It never plans a criterion by itself.

## Write the breakdown

List each outcome the result must have, in the order you would deliver it. The recorder numbers them O1, O2, ... An outcome has four fields:

- `outcome` (required): one line on what the result will have.
- `criteria` (required): use active run IDs from the frozen criteria and `A1`, `A2`, ... for `decisionAreas`. At kickoff, number `acceptanceCriteria` in order. Retiring R1 leaves R2 named R2. Use that ID in `outcomes` when you update the plan and run `sync`.
- `tasks`: the plan's tasks that deliver it. Order them with their own `dependsOn`. Split a large outcome into tasks rather than inventing phases.
- `after`: for an outcome not yet broken into tasks, the decisions (`D7`) or tasks its design truly waits on.

An outcome has `tasks` or `after`, never both. `sync` refuses unknown fields, criteria, tasks or dependencies.

```json
"outcomes": [
  {"outcome": "Import dated records", "criteria": ["R1"], "tasks": ["import", "check-import"]},
  {"outcome": "The chosen calendar sets the conversion rule", "criteria": ["R1"], "after": ["D7"]},
  {"outcome": "The calendar determines which source edition to cite", "criteria": ["R2"], "after": ["D7"]},
  {"outcome": "Export the original records", "criteria": ["R3"]}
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

`stop-check` refuses to let you stop while `next.planning.actionable` holds anything, however full the worker pool is:

- **An unplanned outcome.** Design it now: add its tasks with `dependsOn`, list them in `tasks` and sync. If its design really waits, name that decision or task in `after`. Do not invent work to fill a slot.
- **Unchecked work.** Add the tasks to the final check's `dependsOn` or give them a verifier.
- **An inconsistent breakdown**, such as `after` naming a decision the ledger lacks.

A wait is legitimate only when every outcome is done, current or names a real blocker, and the rest of [Ending a turn](../SKILL.md#ending-a-turn) holds. `doNow` lists the same planning steps.

## Cover each criterion with real planning

In a seated run, account for each `decisionQueue.areas` entry with `review-decisions --area`. Before citing a `decision` or `conditional` for a run criterion, name its producing tasks or give that criterion a distinct design outcome.

When criteria rely on the same set of decisions, give each a separate outcome even if they share a task. A conditional topic counts as the IDs in `decisionRoutes[].after`. For example, `decision D7` and `conditional Calendar` with `"after": ["D7"]` both cite D7. Explain separately why conversion and citation must wait, as above. If either part can proceed independently, plan it now.

`decisionQueue.unbroken` lists criteria missing this breakdown. The recorder refuses a bare decision for them and reopens old decision-only coverage on resume. Use `research <task>` for a pending investigation or `settled <reason>` when no choice remains. Neither cancels outstanding design work.

Asks named in `after` join the run's decisions, so answering, vetoing or editing one requires a review, as for any scoped decision.

## Review again on progress

`decisionQueue.progressed` flags new results, rework and integration separately. Review partial and failed handoffs too. A first launch alone changes nothing. All runs track tasks named in the breakdown. Seated runs also track producers and support tasks outside it. A separate final check can refresh evidence without reopening design. Each affected outcome's criteria return to `gaps`. A changed ruling reopens linked topics, including outcomes of tasks it held. A new result reopens only the criteria it bears on, not other work under them. A changed goal, authenticated direction or amendment by ruling reaches all the work under the criteria it touches.

At each review, read the finished work's handoff for new questions, design later outcomes that just cleared, and record every new choice before you cover the criteria again.

## The goal waits for the breakdown

In a run with seats, `goalAccepted` stays false until every outcome is `done` with nothing unchecked. This is `next.planning.acceptsGoal`. Remove an outcome only by replanning, with the reason in the review's `--impact`.

## Runs without a breakdown

Without `outcomes`, legacy runs keep their earlier behavior. In seated runs, review new results and break down a criterion before citing a decision for it.
