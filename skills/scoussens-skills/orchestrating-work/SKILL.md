---
name: orchestrating-work
description: >-
  Runs a large goal as an orchestrated run — a lead agent plans the work, gives
  every delegated task a named model and effort, dispatches workers and
  verifiers with the harness's own agent tools, records each handoff in files,
  and checks the integrated result once. Use only when explicitly asked to
  orchestrate a goal, fan work out across agents or threads, or run a
  multi-agent build, or for /orchestrating-work. Not for work one agent can
  finish in one context window, a single delegated subtask, a PR review round,
  or a status record on its own.
compatibility: Python 3.9+ for scripts/run.py and scripts/decisions.py (standard library only). Git for integration. A harness that can launch other agents.
disable-model-invocation: true
metadata:
  needs: terms, owners.launch, owners.inspect, owners.message, owners.collect, owners.workspace_model, owners.close, helpers.invoke, monitoring.wake, models.select, evidence.transfer, evidence.retain_before_close, compaction.skills, compaction.restore, compaction.nearest_event
---

# Orchestrating work

You are the lead: you own the goal, the plan and the final judgment, and you are the owner's one point of contact. Workers and verifiers do the bulk work in their own contexts. `scripts/run.py`, the recorder, keeps the run's files, says what may launch and refuses what breaks a rule; you launch, message and close agents with the harness's own tools.

## Rules you must not break

- **Every delegated task names a model and an effort** from the `orchestrate` settings. The recorder refuses `inherit`, `default` and an empty value.
- **Workers rarely run on your model, the run's most expensive seat.** Give file-changing work to a kind of agent that can be given its seat's model. When it works in its own environment and you may not push, send it your work by the harness's file transfer rather than use a helper on your model. The recorder refuses file-changing work or a second-level lead on your model unless the task's `agent` field says so.
- **You are the only writer.** Only you run the recorder's writing commands and edit `plan.json`. Record each launch at once: `reserve`, launch under the printed title, `dispatch` with the returned handle and the brief you sent. Save each agent's final message to a file unedited and pass that file to `complete`.
- **Run `next` before every write.** Each write after `init` takes `--seen <token>` from the latest `next`; a write, plan edit or ledger change makes it stale, and the recorder refuses a stale one. Copy commands from `doNow`.
- **Keep working while workers run.** A kind's `completion` decides whether you wait on it. Record each result as it arrives and dispatch what became launchable.
- **Running means dispatched, not working.** The recorder knows that you launched a task, not what its agent is doing now. Before you tell the owner a task is running or building, read its agent's state with the harness's own tool and record it with `run.py inspect`. An agent that is idle with no handoff has stalled, whatever it said it would do next.
- **Check once, on the whole.** One independent check runs on the integrated result; a single task gets its own verifier only when a mistake there is costly or hard to see.
- **Close each worker as soon as `next` lists it under `toClose`.** A finished worker left open holds one of the run's worker slots, so nothing launches in its place. Close it yourself unless `authority.closeWorkers` is false; then ask the owner first.
- **Ask the owner only through `decision-needed`.** Decide reversible, in-scope choices yourself. Record each ask and each such choice in the repository's ledger ([references/decisions.md](references/decisions.md)); replies give its summary line, not the cards again.
- **When you no longer hold this text, run `run.py next <workspace>` and follow `doNow`, your next steps as exact commands.** Every recorder command ends with `rules`, this run's standing rules.

## 0. Decide whether to orchestrate

Orchestrate when the work splits into pieces that do not need each other's context, or will not fit in one context window. Otherwise say so in one line and do the work in this thread. A chain of steps where each needs the last one's result is one agent's work.

Delegate by context, not by role: hand off a piece that needs little from the rest and comes back as a short result. Do small work yourself, such as a change you can make and check in a few tool calls in files you have read, a merge or a two-line conflict. Work that needs you to read a new area of the code is a task.

**Done when** you can name at least two pieces that could run at the same time, or you have told the owner why you are not fanning out.

## 1. Frame the run

1. Resolve the settings: `python3 -B <this skill>/scripts/skills_config.py get orchestrate --declaration <this skill>/config/orchestrate.section.json --root <repository>`. It gives `seats` (a model and effort each), `limits` and `retry`. In `limits`, `concurrent` is how many workers may be open at once, and `dispatches` is the total number of launches in the whole run, where every retry and every new task given to an agent you already use counts one. The rest are `depth`, `hours`, `task_hours` after which a task is overdue, and `check_minutes` after which you inspect a running agent. To change them, use `configuring-skills`.
2. Learn what this harness can do. Run `python3 -B <harness-discovery>/scripts/state.py due --harness <name>`; when its first line starts with `due`, load `harness-discovery` and re-evaluate before you plan. Then read `state.py resolve --harness <name>`. `terms` lists each kind of agent with whether you can choose its model, whether it shares your checkout and how you learn it finished; `compaction` says what a compaction keeps. `adapters` names this skill's reference for the harness, such as [references/amp.md](references/amp.md); read it. When a tool's own parameters differ from the saved facts, the tool is right. With nothing saved, inspect your tool list.
3. Write down the goal in the owner's words, the run's acceptance checks and what is out of scope, and let the owner correct it.
4. Settle authority once and write it into `plan.json` as `authority`: may workers push branches, may you open a pull request, and which systems are off limits. You close finished workers yourself; write `"closeWorkers": false` only when the owner wants to be asked first. `init` refuses a plan without it. Without push authority, choose the transfer route from [references/integration.md](references/integration.md) before the first dispatch.
5. Offer the resume hook. A compaction can drop this skill's text. `assets/hooks/` holds a hook for Amp, Claude Code and Cursor that calls `run.py leads` and, after a compaction, puts a pointer to your unfinished run in front of you. Install it, with the step in your harness's reference, only when the owner agrees.
6. When the run will outlast this session, start a record with `tracking-projects`, with you as its editor. Owner decisions stay in the repository's ledger, which the record reads too.

**Done when** you hold the settings, the launch and wake mechanism, the acceptance checks, the authority and the owner's answer on the hook.

## 2. Plan

Write `plan.json` in `.orchestrate/<rootSlug>/` at the repository root, and add `.orchestrate/` to `.git/info/exclude`. Read [references/plan.md](references/plan.md) for the fields, how to pick each task's seat and agent kind, and an example.

- Prefer few, broad tasks. Each extra task costs a launch, a brief and a handoff to read.
- Write each task as if you will never steer it again: the outcome, why it matters, its paths, its acceptance checks and how they will be checked.
- Give workers that run at the same time separate paths. The recorder refuses two tasks whose `pathsAllowed` overlap when both work in one checkout, and warns when they work in separate checkouts.
- Set a task's `agent` only when you choose to run file-changing work on your own model: `lead` for work you do yourself, `helper` for a kind that cannot be given a model.
- Stay shallow: add a second-level lead only for a slice that is independently owned and larger than one context window.
- When the goal names tickets, load `working-tickets`, read each one, and put its ID and title in the task that covers it.

Then run `python3 -B <this skill>/scripts/run.py init <workspace> --writer <your own handle> --harness <name> --root <repository>`. The writer is the harness's own ID for you, such as your Amp thread ID, Claude Code `session_id` or Cursor `conversation_id`; the hooks find your run by it. `init` checks the plan, creates `state.json`, copies the harness's agent kinds into the run and records what the working tree held. After any later edit to `plan.json`, run `sync` with the same writer; until then most commands refuse.

**Done when** `init` or `sync` prints `"ok": true` and every warning is either fixed or one you chose to accept.

## 3. Dispatch

Run `run.py next <workspace>`. It lists `launchable` tasks, tasks `waiting` on others or `serialized` behind a running agent in the same checkout, retries with a `suggestedModel`, `workers` (how many are open now against `atOnce`) and `launches` (used and left of the run's total). `awaitingDecision` lists this run's tasks an open question in the ledger blocks as `<rootSlug>/<task>`; `reserve` and `dispatch` refuse them until the owner answers. Run each step below as `doNow` prints it.

For each launchable task:

1. Write its brief from [references/briefs.md](references/briefs.md) and save it to a file. Include the handoff format and the working rules from that file word for word; the recorder reads the handoff's headings. Every task gets a brief of its own, also one you give to an agent you already use: "carry on" starts nothing.
2. `run.py reserve <workspace> --writer <you> --seen <token> --task <name>`. It prints the `title` to launch under. Add `--reuse <handle>` when the task goes to a finished agent that is still open.
3. Launch it on the task's model and effort under that title, then run `next` again for a new token. If nothing was launched, `run.py release` the task.
4. `run.py dispatch <workspace> --writer <you> --seen <token> --task <name> --handle-id <handle> --handle-kind <kind> --brief <the brief's file>`, where `<kind>` is the harness's name for the agent as `next` lists it under `agents`. Add `--model` with the model it really runs on when that is not the plan's seat, `--start-commit` when it started from another commit than `startingRef` names, and `--route shared|push|transfer` for how your work reached it; `--route transfer` lets an isolated agent run without push authority. `--where` and `--collect report|wait|check` record where it works and how you learn its result. The recorder keeps the brief under `<workspace>/briefs/` and refuses one that does not name the task, name you, or give the handoff format. If `dispatch` refuses, stop the agent you launched and follow the message.
5. Record a worker task you do yourself the same way before you start it, with `--handle-kind lead --handle-id <your writer handle> --model <your model>` and no brief.
6. Choose one way to learn it finished, from the kind's `completion`. `each` reports one result at a time; `together` reaches you when the slowest of a batch finishes, so batch only tasks of similar length; `pull` reports nothing, so check it yourself.

`next` lists `toInspect`: running tasks whose agent nothing has shown at work for `limits.check_minutes`, 30 unless the settings say otherwise. Read each agent's state with the tool `inspecting.how` names and record what you saw: `run.py inspect <workspace> --writer <you> --seen <token> --task <name> --state working|idle|blocked|unreachable`. `idle` means its turn ended and no handoff came. A task whose agent is idle, blocked or unreachable moves to `stalled`, and `doNow` says how to restart it; report it as stalled until you see it at work.

Before you end a turn with tasks running, make sure something will bring you back: a requested report, a wait, or a scheduled check. A requested report comes only from an agent that is working, so inspect every agent under `toInspect` first.

## 4. Collect

When an agent finishes, save its final message to a file unedited and run `run.py complete <workspace> --writer <you> --seen <token> --task <name> --result finished --handoff <file>`. For an agent that died or was stopped without a message, pass `--result error` or `cancelled` with no handoff. Read its notes and follow-ups; each may become a task.

`complete` prints `advice` when a result falls short. Follow it:

- **A failed check or a partial or blocked handoff.** Send the same worker the specific failure, quoted, and dispatch again on the suggested model. Follow up with the same agent when the harness allows, so it keeps what it has read.
- **A handoff that cannot be read.** Ask the agent to resend it and record the resend with `complete`; do not rewrite it yourself.
- **A verifier that could not run its checks** (`verifier-blocked` or `not-verified`). Fix the environment problem it names and dispatch the verifier again; do not send the worker back.
- **Attempts used up.** Do not dispatch again. Replan around the task, or take the blocker to the owner with `decision-needed`.
- **An agent that cannot be reached.** Find out what it changed before replacing it.

## 5. Integrate

`next` lists `toIntegrate`: tasks that changed files, passed every check assigned to them, and are not yet recorded as integrated. Read [references/integration.md](references/integration.md) before the first one. Take them one at a time:

1. `run.py receipt <workspace> --task <name>` confirms the work starts from the commit the task was given and changed only the paths it was allowed. A failed receipt goes back to the worker with the list it prints.
2. Merge the task's branch into the one integration branch that only you write, and rerun the checks that cover what changed.
3. `run.py integrate <workspace> --writer <you> --seen <token> --task <name> --commit <merge commit>` records it.

When the work is in your own checkout with no branch, pass `--in-place` to `receipt` and `integrate` instead. For a branch its handoff marks `(not pushed)` that your checkout does not hold, `doNow` gives the file-transfer steps. A task under `unlocated` reported success with no branch and did not work in your checkout: find its work and bring it over before you integrate it.

When a pull request already landed the task on the base branch, squashed or rebased, no commit there contains its branch. Fetch the base branch and pass `--merged <the commit it landed as>` to `receipt` and `integrate` in place of `--ref` and `--commit`, with `--after <the commit before the first one>` when it landed more than one commit.

## 6. Close finished workers

`next` lists `toClose`: owner-kind agents whose task will not be offered again and whose work, when it changes files, is integrated. Close each one when it is listed, before you launch anything else: `doNow` puts these steps first, and a finished agent you may close holds one of the `limits.concurrent` slots until you do. `closing.how` says how this harness closes an agent, and `closing.retain` what to fetch first. For each one, fetch what `closing.retain` names, close the agent with the harness's own tool, then run `run.py close <workspace> --writer <you> --seen <token> --handle-id <handle>`. To give a finished agent another task instead, reserve that task with `--reuse <its handle>`.

An agent listed with `askOwner` true is closed only after the owner agrees. Ask once, for all of them, through `decision-needed`, then add `--owner-agreed`. That is every worker when `authority.closeWorkers` is false, and always an adopted agent.

The recorder lists only agents a dispatch recorded. An open agent that belongs to this work and has no task in the run, such as one started before the run, stays open unless you record it: check that its work is saved, then run `run.py adopt <workspace> --writer <you> --seen <token> --handle-id <handle> --note "<what it did and where its work is>"`. `next` then lists it under `toClose`.

A helper ends by itself and is never listed. An agent whose task used its attempts stays open until a replan removes the task.

## 7. Check the whole once

Put one final verifier in the plan from the start: a `verifier` task with no `verifies`, whose `dependsOn` lists every task that changes code. It becomes launchable once they have passed and are integrated; point it at the integrated result and the run's acceptance checks.

If it fails, add a fix task for the owner of each failing piece of code, add those tasks to the final verifier's `dependsOn`, and run `sync`. `next` holds the verifier under `held` until a fix passes and is integrated. A pass goes stale when a task other than a verifier finishes after the check started, and `next` offers the check again. Stop after its configured rounds and report what still fails.

**Done when** the final verifier's handoff reports a passing label and `next` shows `allPassed`.

## 8. Report

`run.py report <workspace>` writes `<workspace>/report.md` from the run's files: mid-run, where every task stands; once settled, the base of your final report. Run it when the owner asks for progress and when the run settles. `next` lists what happened since the last report under `sinceReport`; whether the owner hears about it before they ask is your call. The report takes the decisions from the ledger and ends with what the recorder cannot know, such as what is pushed. Add that yourself. The report is the one home of the run's progress: keep no running account of it on the decisions page or in a decision's card.

## 9. Deliver

Open the pull request if you have that authority, and say what its evidence covers; offer `pr-review-round`. For a page, hand the `status.json` that `run.py status <workspace>` writes to the `dashboard` skill. Report the real delivery state: what is merged, what is pushed, what was checked and by which seat, and what failed.

## Resuming

After a restart or a compaction, run `run.py next <workspace>` and follow `doNow`. When you have lost the workspace path, `run.py leads --root <repository> --handle <your writer handle>` prints a pointer to each unfinished run you lead. To get this skill's text back, follow `compaction.restore` for your harness.

- When `next` refuses because `plan.json` changed, run `sync` first. While the plan is edited, `sync` and `takeover` take no token.
- A task shown as running has an unknown outcome until you inspect its agent with the tool that launched it and record what you saw with `inspect`. A task under `reserved` may have been launched without a record: look for an agent with its title, then `dispatch` or `release` it.
- When you restarted with a new handle, `run.py takeover <workspace> --writer <new> --seen <token> --from <old>` makes you the writer.
- `run.py note` adds a line to the run's attention log for the next reader.

## Gotchas

- A handoff's own verification label is the worker's claim. A task with a verifier counts as passed only when that verifier passed the task's latest attempt; rework makes the earlier verdict stale and `next` asks for the check again.
- Do not raise a limit to get past a refusal. The launch and hours budgets are the owner's guard on spend; ask before changing one, then run `sync --refresh-settings`. When you ask about `limits.dispatches`, call it the total number of launches in the run, retries included. It is not the number of workers at once, and an owner who hears "worker limit" will take it for that.
