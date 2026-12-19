# Our own orchestrator skill

Replace the synced Cursor `orchestrate` set with a skill this pack owns. A lead agent owns the goal, the plan and the final judgment; it delegates by context to cheaper seats it chose on purpose; one editor writes the run's files; one independent check runs on the integrated result. The skill is mostly instructions and leans on six skills already in this pack for the record, the page, the briefs, the questions, the harness facts and the settings.

This document holds the design: the philosophy, the operating model and the seams with other skills. The owner ruled on both open decisions on 2026-12-14, and the first version of the skill is in `skills/scoussens-skills/orchestrating-work/`. The acceptance list near the end says what is proven and what still needs a real run.

## Problem

The pack coordinates large work through Cursor's `orchestrate` plugin, adapted for Amp by `pstack-sync`. Three things are wrong with that.

- **It costs a lot to keep.** The adaptation is an 87 KB transform file, a 40 KB runtime adapter, a ported script loop and a bridge plugin. Every upstream change can stale a port.
- **Its model selection is broken on Amp.** The root planner defaults to the retired mode `high`. `inherit` means the CLI default on one spawn path and mode `high` on the other. The catalog has no Fable or Sonnet entry. The root planner never sees the catalog, and native execution ignores `tasks[].model`. Detail is in the audit in the thread that produced this plan and in the research artifact linked under Sources.
- **Its philosophy was written for an older generation of models and for Cursor's cloud agents.** Anthropic's guidance from October to December 2026 argues against several of its rules, and our own runs agree: in `orchestrate-run-feedback-program.md`, a planner that used worktree subagents finished faster than the scripted loop on comparable scope, and the loop needed a manual nudge after its planner went idle.

History sets one constraint. This pack shipped its own `orchestration-run` and `orchestration-setup` and retired them, because two coordinators with two state shapes doubled every dashboard and gate change (`orchestrate-sync-program.md`). The new skill replaces the synced set. It does not sit beside it.

## Philosophy: keep, change, drop

Each row takes a rule from the Cursor skill, the evidence, and the verdict. "Anthropic" rows cite the pages under Sources.

| Cursor rule | Evidence | Verdict |
| --- | --- | --- |
| Planners own scopes and never code. | Anthropic, Dec 2026: "Avoid mandatory delegation" and "Tell Claude when sub-agent delegation is worthwhile"; forcing delegation to a specialist raised cost about 55% on their support benchmark. Oct 2026: when the model that writes the plan also carries it out, it can change the plan mid-turn. Their toolless-orchestrator cookbook is for bulk fan-out only. Our run: the planner with subagents beat the loop. | **Change.** The lead keeps bulk work out of its own context. Delegation is a judgment about context, not a ban on a role. The lead may do small edits and merges itself. |
| Planners do not know who picks up a task. | Anthropic: "Check which model your subagents use by default." An Opus 5.5 lead with Sonnet 5.5 workers cost about a third less than Opus alone at the same score. | **Change.** The lead picks each task's seat (model and effort) and executor (subagent or thread). That choice is the main cost lever. |
| Workers are isolated and return one handoff. | Anthropic: divide work by context; give each agent a piece that needs little from the rest and have it hand back a compact result. | **Keep.** |
| Subplanners recurse with no depth limit. | Managed Agents allow one level. Claude Code allows three layers of subagents and no nested teams. In the 1,000-agent Fable 5.2 run the assigned structure was one lead and 999 helpers; the lead appointed crew captains, and the depth lived in a shared task tree ten levels deep, not in the agent hierarchy. Anthropic publishes no measurement of nested planners. | **Change.** Deepen the task tree, not the agent tree. One lead by default; a second planning level only for a slice that is independently owned and exceeds one context window. Default depth cap 2. |
| Continuous motion: a late handoff can reopen the plan. | Matches resumable, file-backed state. | **Keep.** |
| Propagation, not synchronization: no shared state. | The 1,000-agent run coordinated through a shared task board any agent could claim from. That needed a database and suits hundreds of agents. | **Keep at our scale.** One editor writes the run's files; workers get a read-only mirror. Revisit if runs pass about ten concurrent workers. |
| A script loop is the heartbeat, because agent loops drift. | Anthropic, Dec 2026: fixed process in code now often costs more than it returns; Claude Code removed over 80% of its system prompt with no measured loss. Our runs: two failed loop starts, one idle planner. | **Drop the polling loop.** Keep the files as the source of truth and keep the receipt recorder. Use the harness's own launch, wait and wake tools. |
| Default to a verifier per task. | Anthropic: a reviewer on every tool call raised cost about 89% with no accuracy gain; they moved the evaluator from each build stage to one completion check. "Send specific verification failures back to Claude, and limit retries." | **Change.** One independent check on the integrated result, plus a verifier for each slice the lead marks risky. |
| A fixed catalog supplies a default model per role. | See Problem. | **Change.** Seats are settings; see Seats. |
| The dispatcher is one-shot and passes the goal through. | Our workflow already makes the invoking thread the delivery and approval relay. | **Change.** The thread the owner invoked stays the lead or the lead's relay, and every question to the owner goes through `decision-needed`. |
| No budget and no concurrency cap. | Anthropic: show the model the real time and token limits; a limit that is too small makes it stop early; keep hard limits as backstops. Research leads start with three to five subagents. | **Add.** Bound concurrent work and honor explicit owner budgets. Count launches for reporting only. |
| Push back only when the goal is trivial. | Anthropic: the orchestrator pattern pays on work that fans out across independent pieces or exceeds one context window; on routine work, one model at lower effort came out ahead in every case they measured. Multi-agent designs added latency (one customer saw about 2x). | **Add a gate.** The first step decides whether to orchestrate at all. |

### What the research says about a stronger model in the lead seat

The premise that a higher model should orchestrate cheaper ones holds, with one qualification. On Anthropic's defect-search benchmark, Fable 5.2 in the orchestrator seat cost 19% more than Opus 5.5 in that seat and scored about the same. The planning there was trivial: one subagent per part. Working alone on the same benchmark, Fable 5.2 at `high` scored about 8 points above Opus 5.5 at `medium`, for 2.8 times the cost. So the measured gain from Fable comes from hard work, and (an inference, not a measurement) from hard planning. The lead seat defaults to Opus 5.5 at `high` and moves to Fable 5.2 when the goal is ambiguous or the decomposition is the hard part.

Anthropic also describes the reverse arrangement, an advisor: a cheaper model drives and consults a stronger one. In their coding measurement it gained 1.7 points for 2.1 times the cost. Amp exposes no advisor setting that the research found. Leave it out.

## How it works for us

### Seats

Every delegated seat names a model and an effort. Nothing inherits silently, which removes the `inherit` trap. The values are settings with these defaults, so a model release changes a settings file and not the skill.

| Seat | Default | When to move | Basis |
| --- | --- | --- | --- |
| Lead | The thread the owner invoked. Recommended: Opus 5.5 at `high`. | Fable 5.2 at `high` for an ambiguous goal or a hard decomposition. | Anthropic's orchestrators ran at `high`. |
| Worker, well-specified slice | Sonnet 5.5 at `high`, its default | Opus 5.5 at `medium` when the slice mixes code and judgment. | The Opus and Sonnet pairing above. |
| Worker, mechanical and checkable | Haiku 5.5 at `medium` | Only for high-volume work a test can check. | On coding, Haiku subagents did no better than lower effort. |
| Verifier | Opus 5.5 at `medium`, its default | A second vendor for a risky slice. | A black-box check needs little context. The second-vendor option is our inference. |
| Second-level lead | Opus 5.5 at `high` | Used rarely; see the depth cap. | `xhigh` cost 2.5 times `high` for 1.4 points. |

On a failed check, raise the same worker's effort before changing its model. After the configured number of rounds, review the evidence and change the approach before retrying. Anthropic measured running at `low` and re-running only failures at `high` as about 40% cheaper than everything at `high` for the same pass rate.

### The run, step by step

1. **Gate.** Orchestrate only when the work fans out across independent pieces or exceeds one context window. Otherwise say so and do the work in the current thread.
2. **Frame.** Record the goal, the acceptance checks, the budget and the scope reference. Resolve settings and harness facts. Start the run record when the run will span sessions or carry owner decisions.
3. **Plan.** Write tasks with path ownership, acceptance, a check recipe, dependencies, a seat and an executor. Prefer few, broad tasks. A subagent suits a task that ends within a turn and returns something the lead consumes; a thread suits a task that owns a branch, outlives a turn or needs another environment.
4. **Dispatch.** Brief each worker with goal, reasons, boundaries, completion criteria and the handoff format. Respect the concurrency cap. Record each returned handle at once.
5. **Collect and integrate.** Store each handoff as a file. Integrate through one branch with one writer. The lead may merge small results itself; a conflict that needs a code change becomes a task.
6. **Verify once.** Run the independent check on the integrated candidate. Send a specific failure back to the worker that owns the code.
7. **Decide and deliver.** Put each owner question on a decision card. Open the pull request, refresh the status page and report the actual delivery state.

### State

Keep the three files the pack already reads: `plan.json` for work definitions, `state.json` for the task lifecycle, and `handoffs/` for results. `state.json` is the only lifecycle authority. The run record, the status page and any tickets are projections of it.

The file names, task fields, status values and handoff headings match the synced set. The files are not interchangeable with it: `model` is required on every task, the Slack and measurement fields are gone, and `state.json` gains a `run` block (writer, depth, the settings in force) and a per-task `history` of attempts with the handle and model of each. One workspace belongs to one of the two tools.

### Carried over and left behind

| Carried over | Left behind |
| --- | --- |
| Our workflow reference (`pstack-sync/references/orchestration.md`) | The polling loop and the kickoff CLI |
| The recorder's job, rewritten as `scripts/run.py` in standard-library Python | The Cursor SDK ports and `transform.json` |
| The handoff format and its verification labels | The bridge plugin; native thread creation already nests children |
| The dashboard producer, as `run.py status` | The Slack mirror, the Slack stop signal and the comment retry queue |
| The plan check before a run starts, as `run.py check` | The fixed model catalog |
| | `native.ts` and `git-work.ts`: they import the synced set's `schemas.ts` and `zod`, so they cannot ship in a skill that installs alone |

Leaving `git-work.ts` behind drops the tested merge into a detached candidate; `references/integration.md` gives the lead that step as instructions. The checked receipt that a worker started from the assigned commit and changed only its allowed paths is code again, as `run.py receipt`.

## How it leans on the rest of the pack

A skill installs as one directory and may link only inside it, so each seam below is a named companion skill or a copied file with a match test, never a cross-skill link.

| Skill | The orchestrator gives it | It gives back | Change needed there |
| --- | --- | --- | --- |
| `harness-discovery` | Declares `metadata.needs` for `terms`, `owners.launch`, `owners.collect`, `helpers.invoke`, `monitoring.wake` and `models.select`; passes `--harness` to the recorder | `terms`: each of the harness's own agent kinds under our `owner` or `helper`, with whether a launcher can choose its model and effort and whether it shares the checkout. How to launch, inspect, message and collect agents, whether a wake-up exists, how to select a model. `due` says whether the saved evaluation is still good | Done: the term map, `due` and `stamp`, the `discovery.max_age_days` setting, the adapter list, and an Amp entry re-evaluated on 2026-12-14 with `model` and `effort`. This repository's `.nthplusio-skills/discovery.json` is saved for Amp. |
| `configuring-skills` | A new `orchestrate` section: seats, concurrency cap, depth cap, budget, retry rounds | Resolved settings with their source layer | None. The orchestrator carries a copy of `skills_config.py`, checked by that skill's tests. |
| `tracking-projects` | Project slug, owner, editor (the lead), record location, source ladder | The owner-facing record: lanes, decision queue, Done table; `record.py parse` as data | None. It already names an orchestrating skill as a caller. |
| `dashboard` | `status.json` under its status contract | The rendered page at the owner's destination | Done: its producers table lists the new skill beside the synced set. |
| `agent-handoff` | The receiver (subagent or thread) and the task | The brief's structure: preflight, context, decisions, actions with completion criteria | None. The orchestrator carries its own short brief format in `references/briefs.md` and names `agent-handoff` for a brief to a person or an unusually long one. |
| `decision-needed` | Each question for the owner | A self-contained decision card | None. |
| `working-tickets` | Ticket IDs named in the goal | Ticket policy and updates; an epic's children map to tasks | None. Tickets stay a projection of `state.json`. |
| `pr-review-round` | The run's pull request | A review round under the repository's review settings | None. Optional final step. |
| `pstack-sync` | Nothing at run time | Nothing | Done on 2026-12-15: the `orchestrate` set, its Amp adapter and its transforms are removed, and the workflow reference the `pstack` set installs into `poteto-mode` names the new skill. |

One overlap needs a rule. A run can have three status stores: `state.json`, the tracking record and tickets. `state.json` holds lifecycle. The tracking record holds what the owner reads, and is required only for runs that span sessions. What the owner decides is in the repository's decisions ledger, `.nthplusio-skills/decisions.json`, which the record's overview page and the run recorder both read ([decision ledger](decision-ledger.md)). Tickets are updated from `state.json` and never edited as a second task list.

## Decisions

Ruled by the owner on 2026-12-14, in the thread that produced this plan:

- **The lead may do small work itself.** It keeps bulk work out of its own context and does small edits, merges and two-line conflicts in its own checkout. Rejected: Cursor's rule that planners never code, which the research thread recommended keeping. Anthropic's December 2026 guidance says to avoid mandatory delegation, and forcing it raised cost about 55% on their benchmark.
- **The scripted polling loop is dropped.** The skill ships a recorder and no executor, and relies on the harness to launch agents and wake the lead. Rejected: keeping the loop as a fallback for harnesses without agent tools, at the cost of the adapter and its ports.

Made in the draft and accepted with the same answer:

- The lead seat defaults to Opus 5.5 at `high`, with Fable 5.2 for ambiguous goals. It is a setting; Anthropic measured no gain from Fable in the orchestrator seat on fan-out work.
- The skill is named `orchestrating-work`, following the pack's gerund names. The synced set held `orchestrate` until it was retired.
- The skill is written portably from `harness-discovery` facts and verified on Amp first, with Claude Code second.
- The skill loads only on explicit invocation, as the Cursor skill does.
- The synced set was to be retired only after a side-by-side run and the owner's yes. The owner retired it on 2026-12-15 without that run.

Made while building, by the agent, open to the owner's veto:

- The recorder is new Python, not the carried-over `native.ts`. See Carried over and left behind.
- The recorder refuses `inherit` and `default` as a task's model, refuses two tasks whose allowed globs overlap when both would work in the lead's checkout at once (and warns when they work in separate checkouts), and treats a task with a verifier as passed only when that verifier passed its latest attempt.
- A retry raises effort one step up to `retry.effort_ceiling` (default `high`), then moves to the `step_up` seat (default Opus 5.5 at `high`). A verifier that runs again keeps its seat.
- Defaults: five workers at once, unlimited launches, two retries before reassessment, two levels of leads, no time budget.

## Acceptance criteria

- [x] The owner has answered the two open decisions. Evidence: the rulings under Decisions.
- [x] `skills/scoussens-skills/orchestrating-work/SKILL.md` exists, passes `npm run validate`, and loads only on explicit invocation. Evidence: `validate` reports 31 catalog entries; the catalog lists it as `manual-only` and the distribution tests check that against its frontmatter.
- [x] A run cannot start or dispatch with a seat that names no model. Evidence: `test_a_seat_that_names_no_model_stops_the_run`, `test_the_model_that_ran_is_recorded`.
- [x] A run records each worker's handle and model per attempt. The recorder enforces concurrency, depth and explicit time budgets, and requires reassessment after repeated failures. Evidence: the `Dispatch` and `PlanRules` cases and `test_worker_slots_recycle_past_twenty_launches_and_the_final_check_is_still_required` in `evals/test_run.py`.
- [x] A failed check returns the task to its worker at higher effort, and dependent work waits for the re-check. Evidence: `test_a_failed_check_sends_the_worker_back_at_higher_effort_then_checks_again`.
- [x] The dashboard renders from the run's `status.json` with no contract change. Evidence: `test_the_status_file_renders_with_the_dashboard_skill` runs the real renderer.
- [ ] A lead agent that loads the skill declines to fan out a goal that fails the gate, gives every task a seat from the settings, and runs one independent check on the integrated result. These are the lead's judgment, not the recorder's; `evals/evals.json` holds the four prompts and no agent has run them yet.
- [ ] One real run on Amp completes under the skill.
- [x] The synced `orchestrate` set is removed. The owner chose this on 2026-12-15 before any side-by-side run, so the two were never compared on one milestone.

## How to verify

- `npm run verify` passes, with the skill's own tests under `evals/` covering the settings declaration and the recorder.
- A gate case: give it a three-file change and confirm it declines to fan out.
- Planned and not run: a side-by-side run on one real milestone of three to five tasks, first under the synced set and then under the new skill, comparing wall time, threads spawned, operator interventions, and the final check's result. The synced set was retired on 2026-12-15 before it took place.

## Sources

Read for this plan and checked against the claims above:

- [Optimizing for cost and intelligence](https://platform.claude.com/docs/en/about-claude/models/optimizing-for-cost-and-intelligence), Anthropic docs, runs to November 2026: the orchestrator, advisor, effort and Haiku measurements.
- [Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/), Dec 8 2026: mandatory delegation, review cadence, fixed process, visible limits.
- [When to fold subagents into your main agent loop](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop), Oct 22 2026: when a separate agent is still justified.
- [Safely scaling multi-agent teams with Fable 5.2](https://claude.dev/blog/safely-scaling-multi-agent-teams-with-fable-5-2/), Nov 9 2026: team structure and the shared task board.
- Cursor's `orchestrate` plugin at `cursor/plugins` commit `0a7e681`, and this pack's adapter, transforms and plans.

Taken from the research thread's reading and not re-read here: the depth limits of Managed Agents and Claude Code, the three-to-five starting fan-out, the toolless-orchestrator cookbook, and the Fable 5.2 release post. The research comparison is the artifact "Orchestrator vs Anthropic approach" in the thread that produced this plan.

Not established by anyone: which model Amp's retired `high` mode resolves to, and any measurement of nested planners.
