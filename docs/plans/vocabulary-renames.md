# Saved files and commands use the glossary's terms

## Problem

[`GLOSSARY.md`](../../GLOSSARY.md) gives each concept in the pack one word, but the code still uses the old words. "Owner" names the person, a kind of agent, a task's current agent and a follow-up's assignee. "Outcome" names both the plan's intended parts and the record written after the run. "Continuation" names both a new run and a lead's turn going on. `worker` names both the agent holding a task and a seat. On a tracker, a task's "Owner" column shows an agent next to the owner decision queue, where "owner" means the person, so a reader cannot tell who has to act.

Other repositories have already saved these keys, so the renames need a migration. [ADR 0005](../adr/0005-rename-saved-vocabulary.md) records why the keys change instead of staying as legacy names.

## Renames

| # | Old | New | Where |
|---|-----|-----|-------|
| 1 | Agent kind `owner`: `terms.owner`, `owner_term`, the `owners.*` capability block, `owners.*` in `metadata.needs` and `distribution/catalog.json`; in orchestrating-work's run state, the `owner` term of each agent kind and dispatch, the plan task `agent` value, and `ownerWait` | `delegate`: `terms.delegate`, `delegate_term`, `delegates.*`, term `delegate`, `delegateWait` | `harness-discovery` (state.py, template, three registries, evals, SKILL.md), `pstack-sync` dialects and tests, `orchestrating-work` and `designing-questionnaires` `metadata.needs` and references, `distribution/catalog.json`, `orchestrating-work` run.py, lifecycle.py, state and plan schemas (run state schema 8 to 9), this repository's own `.nthplusio-skills/discovery.json` |
| 2 | Task `owner`; the tracking record's `Lane \| Owner` column | `worker`; `Lane \| Worker` (the old header still parses) | `dashboard` status contract, renderer, page template and fixtures; `tracking-projects` record.py, template, example and tests; `orchestrating-work` status.json writer |
| 3 | `discussion.owner_id` | `discussion.worker_id` | `dashboard` status contract, renderer and fixtures |
| 4 | `follow_ups[].owner` | `follow_ups[].assignee`; "Owned by" becomes "Assigned to" and "Needs an owner" becomes "Needs an assignee" | `dashboard`; `pr-review-round` follow-up wording |
| 5 | `<!-- orchestration-outcome: … -->` and `## Outcome` | `<!-- orchestration-result: … -->` and `## Result` | `consolidating-orchestration` SKILL.md, check.py and tests; `docs/plans/outcomes.md`; "Outcome so far" in `tracking-projects` becomes "Result so far" |
| 6 | `run.py continuation-check` | `run.py stop-check` | `orchestrating-work` run.py, SKILL.md, references and evals |
| 7 | Setting `watchdog_continuations` | `watchdog_wakes` | `orchestrating-work` settings declaration, state schema, run.py, `stop.md` |
| 8 | Seat keys `worker`, `worker_judgment` and `worker_mechanical`, in `seats` and `backup_seats` | `general`, `judgment` and `mechanical` | `orchestrating-work` settings declaration, `plan.md` examples, run.py, lifecycle.py, coordination.py, quality.py, planning.py, plan and state schemas (run state schema 9 to 10), evals; the settings resolver's `renamedFrom` in `configuring-skills` and its copies |

Prose that uses "owner" for an agent, such as "work owner" in `harness-discovery` and `dashboard/references/dashboard-layout.md`, changes in the same commit as the key it describes. "Owner" for the person stays everywhere.

## Acceptance criteria

- [x] `rg -n 'terms\.owner|"owners"|owners\.(launch|inspect|message|collect|close|resume|workspace_model)' skills` finds nothing outside migration code and its tests.
- [x] `state.py migrate` upgrades a schema 1 `discovery.json` to schema 2 with `terms.owner` moved to `terms.delegate` and `owners` moved to `delegates`, and leaves every other field unchanged. The step is added to `UPGRADES`; the existing `orchestration` fixture is the schema 1 shape.
- [x] `state.py check` on a schema 1 file refuses it with "run state.py migrate".
- [x] A legacy copy and a current copy that match once both are upgraded count as duplicates, and the kept copy is upgraded too.
- [x] orchestrating-work refuses a schema 1 `discovery.json` with the migrate command, and `sync` brings run state from schema 8 to 9 with every `owner` term and `ownerWait` renamed.
- [x] The dashboard renders a schema 3 status record with `tasks[].worker`, `discussion.worker_id` and `follow_ups[].assignee`, and renders the same record written with schema 2's names to the same page.
- [x] `tracking-projects record.py run` reads a schema 3 status record, and refuses schema 2 with a message naming the refresh command.
- [x] A follow-up without an assignee shows "Needs an assignee".
- [x] `consolidating-orchestration check.py` passes a plan with the new marker and `## Result`, and still passes the existing `docs/plans/outcomes.md`.
- [x] `run.py stop-check` behaves exactly as `continuation-check` did, and `run.py continuation-check` exits with an error naming `stop-check`.
- [x] The settings resolver accepts `seats.general`, `seats.judgment`, `seats.mechanical` and `watchdog_wakes`. Given `seats.worker`, `seats.worker_judgment`, `seats.worker_mechanical` or `watchdog_continuations`, it uses the value and reports the new name to rename it to.
- [x] `sync` brings run state from schema 9 to 10 with the frozen seat and watchdog keys renamed, and without recording a policy change.
- [x] `npm run verify` passes.

## How to verify

- One skill at a time: `python3 -B -m unittest discover -s skills/scoussens-skills/<skill>/evals` for `harness-discovery`, `pstack-sync`, `orchestrating-work`, `dashboard`, `tracking-projects`, `consolidating-orchestration` and `pr-review-round`. Each criterion above gets a test case that fails before its rename.
- Migration on real data: copy this repository's `.nthplusio-skills/discovery.json` to a scratch directory, run `state.py migrate --dry-run --root <dir>`, then without `--dry-run`, and diff the two files. The only differences are the renamed keys and `schema_version`.
- The whole pack: `npm run verify`. Then `npm run distribution:sync`, and commit any regenerated `README.md`, `.claude-plugin/*.json` and `agents/openai.yaml` files.

## Order of work

Each step is one commit and leaves `npm run verify` passing.

1. Rename 1, with the discovery schema 2 migration step. Everything else reads discovery, so it goes first.
2. Renames 2 to 4 together, as dashboard status schema 3. The dashboard, `tracking-projects` and `orchestrating-work` share that record.
3. Rename 5.
4. Renames 6 to 8 in `orchestrating-work`.

## Decisions

The owner decided each term in a domain-modeling session, and `GLOSSARY.md` records them:

- "Owner" means only the person. The addressable agent kind is a **Delegate**, and the bounded one stays a **Helper**.
- A task's current agent is its **Worker**, including in a decision's discussion. A follow-up's responsible person or ticket is its **Assignee**, and an unassigned follow-up is not the owner's by default.
- An **Outcome** is intended. The record written back in place of the plan is the **Result**. A worker's report is its **Handoff**.
- A **Continuation** is a new run toward the same goal, so the turn-level check becomes `stop-check`.
- **Seat**, **Primary** and **Backup** replace "role" and "profile". The seat keys are named by the work they do, so that `worker` means only the agent holding a task.
- Saved keys change and older files are upgraded, rather than kept as legacy names ([ADR 0005](../adr/0005-rename-saved-vocabulary.md)).
