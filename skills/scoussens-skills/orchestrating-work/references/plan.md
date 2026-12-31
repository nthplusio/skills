# The plan

`plan.json` holds what the run will do. You write it; `scripts/run.py` reads it and refuses a plan it cannot run. `state.json` and `handoffs/` belong to the script.

## Keep the plan in the repository

Use `docs/plans/<rootSlug>.md` as the working record. `plan-record` refreshes it from the synced plan, task results and shared ledger. It never stages or pushes. Keep the slug stable. Reconcile edits if `next.repositoryPlan.state` is `blocked`; the recorder protects human changes and refuses to replace a consolidated result. Start follow-up work under a new slug and link the earlier result.

Keep repository-safe goals, checks and verification instructions in the plan. Review the generated Markdown, configured decision ledger, its repository settings and relevant notes together. Commit them with the corresponding work. Check the whole diff for unrelated or private content before sharing, especially when several runs use the ledger. Keep credentials, grants, raw handoffs, worker handles and `.orchestrate/` out of the commit. Report any files held back. `committed` compares the plan and decision files with HEAD; `backup.lastVerified.planAndDecisionsIncluded` checks them against the verified remote commit.

In a fresh checkout, read the committed working plan, ledger, notes and referenced integrations before continuing. Reconcile against actual results and outstanding work. Restore private state before acting on old assignments or permissions. A plan records intent and progress, never authority or proof of acceptance.

## Run fields

- `goal` (required): the owner's goal, in their words, exactly as the approved `goal.json` beside the plan holds it. Every brief quotes it.
- `summary`: one plain line for a status page.
- `rootSlug` (required): lower-case words joined by hyphens. It names the workspace and prefixes branch names.
- `setup`: the owner's [setup answers](kickoff.md) for this run. `init` applies its models and worker count over the saved settings.
- `determination`: optional owner override for this run only (`low`, `balanced` or `high`). Read `determination` in `next` for the effective level, source and policy version.
- `ledgerRequired`: set true when the workspace must already have a decision ledger. Losing an expected ledger holds launches.
- `decisionIds`: shared ledger IDs such as `["D3", "D8"]` for choices without a task block, including autonomous decisions. The recorder also includes this slug's blocks and IDs cited by amendments, briefs and checks. Retain IDs after vetoes and withdrawals so the outcome can explain them.
- `decisionRoutes`: conditional topics such as `[{"topic":"Delivery windows if delivery is offered","after":["D3"]}]`. Reference open asks. Follow the [decision loop](decisions.md) before drafting dependent questions. Keep the parent ID in scope after removing its route.
- `baseBranch`: for Git work, where tasks start when they set no `startingRef`.
- `prBase`: the branch the final pull request targets, when it differs from `baseBranch`.
- `repoUrl`: the shared repository for Git work. Omit both Git fields for other work. Name the sources, result and checks in the brief instead.
- `authority` (required): start with `{"pushBranches": false, "openPullRequest": false, "offLimits": []}` and record the owner's permissions and restrictions. `"mergeStack": true` lets you [merge stacked branches](integration.md#merge-a-stacked-branch). After `init`, an edit can narrow these, never [widen them](kickoff.md). Omit `closeWorkers` for routine cleanup of this run's finished workers. Set `"closeWorkers": false` to ask first. Adopted workers require owner consent. Denials and host restrictions still apply. When `pushBranches` is false, the recorder refuses an agent that cannot see unpushed work unless you record that the harness's file transfer reached it (`dispatch --route transfer`).
- `acceptanceCriteria`: the checks the whole run must pass, as a list, copied from the approved goal in its order. The final verifier checks these. `decisionAreas` holds at least every topic the approved goal left open.
- `selfAgentId`: your own handle, for a person reading the plan. The recorder knows the lead by the `--writer` that `init` recorded.

## Task fields

- `name` (required): lower-case words joined by hyphens, unique in the plan. An open question in the repository's decision ledger holds the task when one of its blocks is `<rootSlug>/<name>`, character for character.
- `type` (required): `worker`, `verifier`, or `subplanner` for a second-level lead.
- `support` (optional): `planning`, `decisions`, `integration` or `verification`. Use a read-only worker on a configured seat for a bounded second opinion when it saves lead time. It consumes a normal slot. Give it no writable paths or publication rights. [Review its proposals](decisions.md#account-for-the-whole-plan) against the latest goal. A proposal cannot decide for the owner or replace the independent final check.
- `scopedGoal` (required): the outcome this task owns, written to stand alone.
- `retryScope`: the current instructions and verification recipe for a follow-up. On attempts after the first it replaces `scopedGoal`, `brief` and `verify` until you change or remove it. Keep the [frozen checks and boundaries](briefs.md#follow-up-after-a-failed-check).
- `seat` and `seatReason` (required for every new assignment): name the configured job class and why it fits. The recorder resolves model and effort. Existing plans with `model` remain readable. If both fields are supplied the model must match the seat.
- `pathsAllowed`: globs the task may change. `**` crosses directories, `*` and `?` stay inside one name, and a bare directory matches only itself, so write `dir/**`. Letter case, a leading `./` and doubled slashes are ignored. A worker with none is treated as changing no files: it has nothing to integrate. Two tasks overlap when one path could match a glob of each, unless either task's `pathsForbidden` covers it. The recorder refuses overlapping tasks that would work in one checkout at the same time, and warns when they work in separate checkouts.
- `pathsForbidden`: globs it must leave alone, usually a sibling's.
- `acceptance`: checks for this task, each one observable.
- `verify`: how those checks will be run. The worker reads it as the target; a verifier of this task reads it as its recipe.
- `brief`: extra context that belongs to this task alone, such as a ticket ID and title or a design decision already made.
- `group` (work only): one name for changes that ship together or touch the same feature. [Check advice](verification.md) waits for the rest of the group, and never for work outside it.
- `hardToUndo` (work only): `true` when a mistake is hard to reverse, such as billing, deletion or a data migration. Its check is advised to run without waiting for the group.
- `evidence` (work only): `used`, `tested` or `built`, the [weakest evidence](verification.md#evidence-strong-enough-to-pass) that passes this task's check. Without it, a test must run the work.
- `playbook` (worker or verifier): the method for this kind of work, by its file name in `following-playbooks`, such as `bug-fix`. The generated brief tells the agent to load it. See [choosing a playbook](#choosing-a-playbook).
- `dependsOn`: tasks that must finish and pass first. A task that waits on a check also waits for that check to [cover the latest version](verification.md#work-that-waits-on-a-check) of everything it lists.
- `startingRef`: the branch or commit to start from, when not `baseBranch`.
- `verifies` (verifier only): the one task it checks. A verifier waits for its target without listing it in `dependsOn`, and its verdict decides whether that task passed. Leave it out for the final verifier, which checks the integrated result and lists every code task in `dependsOn`.
- `maxAttempts`: attempts per approach including the first, overriding `1 + retry.rounds` for this task.
- `openPR`: `true` when this task ships as its own draft pull request.
- `hold`: name the outside party or event and the observable release condition, for example `"hold": {"party": "lab operator", "release": "confirms a test window"}`. `next.externalHolds` lists these gates. A text-only hold, a missing party or release, or a step assigned to the lead appears under `leadHolds`. Schedule the work or name the gate. Either form prevents launch until you delete `hold` and run `sync`. A hold spends no attempt, preserves history and leaves running and completed work alone.
- `supersededBy`: the replacement task or tasks, as a list of names. The task never launches again and no longer counts toward `exhausted`, `settled` or `allPassed`; its attempts, handoffs and history stay on record. Whatever waited on it (`dependsOn`, or the final check's coverage) waits for every replacement, following a replacement that is itself superseded. A replacement counts only with passing integrated evidence: it passed, its verdict is not stale, and, when it changes files, its work is recorded as integrated. A task waiting on a replaced check needs only a replacement pass that covers everything the replacement lists. A task may be replaced only by the same kind of task (work by work, a check by a check), a replacement may not point back at the task or at anything that depends on it, and a verifier whose `verifies` names a superseded task must itself be superseded by the check of the replacement. `check` refuses a loop through `dependsOn`, `verifies` and `supersededBy`. `next` lists each superseded task under `superseded`, with its replacements and the ones still to pass.
- `agent`: use a host agent that can run the configured model and effort. Never assign substantive work to the lead.

## Eligibility

A task launches only when all of these hold. `next`, `reserve`, `dispatch` and `effect` for a launch apply the same rules.

1. It is new or has a reason to run again and no outstanding reassessment.
2. It is not superseded, and plan.json sets no `hold` on it.
3. No open decision in the ledger names it, and everything it waits on has passed. A task that waits on a superseded task waits on that task's replacements, passed and integrated.
4. A final check that failed waits for a fix; nothing else keeps it from running again.
5. The run's seats pass their check, including [the limit on workers above the lead](#choosing-a-seat). A failure holds every new launch in the run as `seat-balance`. Work already reserved carries on.

Decision weights follow the same rules: a held task is not ready, and a task that waits on a superseded one is ordered behind its replacements.

### Limits and progress

At every handoff and recovery, compare the current result with the unmet goal criteria. Identify what passed, which dependency cleared, what uncertainty the evidence removed and what remains. If none changed, diagnose the failure before repeating work. A different task name, another launch, a note or a larger model alone does not show progress.

When the same failure recurs or `next.exhausted` names a task, inspect the original handoffs and compare the evidence. Change the method, scope, inputs or assignment. Apply determination to any new choice. For a revised approach to the same task, run `run.py reassess <workspace> --writer <you> --seen <token> --task <name> --evidence 'Both sources omit dates' --approach 'Check the signed originals instead'`. Generate a fresh full brief. For changed task boundaries use `supersededBy` and `sync`. If an external prerequisite is missing, set a hold. Ask only for a ruling or authority the lead lacks.

- Launches: `next.launches.used` counts actual starts, including retries. Old `limits.dispatches` values are readable but ignored. No launch reservation for a final check is needed. The check itself remains mandatory for release.
- Capacity: `concurrent` bounds open workers and reservations across the shared pool. Close retained, finished workers with authority. `depth` bounds recursive delegation. Serialize conflicting paths. `retry.effort_ceiling` bounds model escalation, not work.
- Retries: `retry.rounds` defaults to two retries before mandatory review. `of` is the next review boundary. Reassessment preserves history and starts a new window. A verifier checking revised work gets a fresh window. A resend costs no retry. A new window grants no approval or acceptance.
- Seats: keep the task's seat for narrowed work, an unavailable environment or an ordinary error. Only when the evidence shows the last worker lacked capability, add `--capability-failure` to `reassess` to request one effort step, then `step_up` at the ceiling. Never override an owner's seat choice. A changed seat or profile takes precedence, and verifiers keep their role.
- Time and spend: runs have no default deadline. Positive `hours` is an explicit owner budget from run start. Respect it even across a pause. `task_hours` and `check_minutes` prompt inspection only. Use authorized spend receipts and a reliable meter for an explicit cost ceiling. When you cannot verify remaining funds, hold affected spend and report the gap. Never estimate cost from launch count.
- Recovery: the watchdog compares accepted tasks, integrations, criterion coverage, decisions and worker closures. `watchdog_wakes` bounds recoveries at the same progress point. Reassess before automatic recovery runs out. A stopped hook does not close the goal. Honor owner pauses and host limits.
- Integrity: keep evidence and observation freshness, effect permissions, storage expiry, host wait timeouts and resume page sizes. Refresh stale evidence, reconcile uncertain operations and read all pages. These bounds protect a particular action or view; none proves the goal is finished.

## Naming a model

A seat names a model family and an effort, such as `opus@high` or `astra@medium`. The owner picks those two; the recorder picks the version. It takes the highest one in the model list you give it, so a new release needs no settings change.

1. Before the setup questions, save the harness's current list to a scratch file. The saved harness fact `models.list` says how to get it. The file holds `{"models": [{"id": "vendor/name-5-6", "efforts": ["low", "high"]}]}`; extra fields are ignored. Copy IDs from a source you read in this session and include every family the seats name. A version you remember, infer or find in a skill's examples may already be old. If you can read no source, ask the owner for the list. Leave out `efforts` when the harness does not say.
2. Pass it as `--models <file>` to `kickoff.py questions`, `kickoff.py apply`, `run.py check` and `run.py init`. `init` prints the chosen models under `seats`. Tell the owner the versions, and pass on any warning about a newer one.
3. The run keeps those versions, so a release mid-run changes nothing under running work. To move to newer ones, save a fresh list and run `sync --refresh-settings --models <file>`. Running workers stay on the model they started with. Without `--models`, a refresh keeps the versions already chosen.

- When two providers offer the family, or the name fits several families, the recorder refuses and lists them. Write `provider/family`, or add a word, as in `gemini-flash`.
- A full model ID, such as `vendor/name-5-5@high`, stays on that version. `init` warns once a newer one exists. Ask the owner before changing their pin.
- The recorder refuses an effort the chosen model does not list. Ask the owner which listed effort they want. When the harness lists none, confirm the effort at the first launch.

## Choosing a seat

Give the lead the strongest seat. Workers usually run below it. Pick the cheapest suitable seat for mechanical work and monitoring, and a verifier at least as capable as the work it checks.

Compare the host's actual lead with the active profile's `lead`. If they differ, record the actual `model@effort` in `plan.leadModel`. Update it and sync after a switch. If the backup omits `lead` or `general`, the corresponding primary seat remains the comparison point.

Set `sections.orchestrate.model_ranks` to groups of model families from weakest to strongest, for example `[["haiku"], ["sonnet", "terra"], ["opus", "astra"]]`. Every version of a family shares its rank unless you list a full model ID separately. The group decides first, then effort within a group (`none`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max`, `persistent`). The default `*` groups unlisted models with Sonnet. Replace the list when that tie would misrepresent your models. Omit `*` to refuse unlisted models.

For each assignment above `general`, give its own `seatReason`: name the failed approach or isolated design choice that needs escalation. A repeated reason across escalations fails even when the lead outranks them. Review each warning above the lead. Count every running or reserved assignment with its original role and model, even after a plan edit removes or renames the task. For each remaining task, count the model due for its next launch (including capability retries) or the model that finished it. Verifiers and subplanners get warnings too, but do not count toward the majority.

When adding seats to a model-only run, leave finished launches as recorded. If a finished launch lacks effort and no retry is due, the recorder names it in a warning and excludes it from both sides of the majority check. Never guess its effort. Pending, reserved, running and retry launches still need a rankable `model@effort`.

If more than half the worker tasks outrank the lead, reconcile existing launches and collect their results. Lower seats for future attempts, then sync before reserving more work. When reserved, running or finished work breaks the limit alone, lowering seats cannot clear it and `next` reports a gate for the owner. Switching the lead's model is the owner's decision. After a switch, record the actual model in `plan.leadModel` and sync. Editing a seat cannot change the model that already did the work.

| The task (see [specialist roles and scarce machines](roles.md)) | Seat |
| --- | --- |
| Has clear acceptance checks and a bounded scope | `general` |
| Requires judgment between alternatives within the approved outcome | `judgment` |
| Is repetitive, high in volume, and a test or script can check every result | `mechanical` |
| Checks another task or the integrated result | `verifier`, or `general` or `judgment` when that model suits the check better |
| Leads an independently owned slice larger than one context window | `sublead` |

Every change needs a check by an agent that had no part in writing it. That checker uses the result the way its user would and reports what it tried. No second person is needed.

Prefer a different model for the check, because a model tends to miss its own mistakes. Setup question S5 suggests one. `init`, `sync` and `reserve` also suggest one when a single model both wrote a change and runs every check of it while another configured model is at least as strong. Follow the suggestion on the check you already planned where you can: one check may cover several changes. Otherwise add a verifier with `verifies` set to that task on the seat it names. Prefer another vendor's model when the slice is risky.

Use a separate agent on the same model when no other model is available, when every other model is weaker than the writer's, or when the owner chose it. That check counts in full, so hold nothing for it. Say in the report that one model did both.

Use `lead` for ordinary planning and `lead_hard` when decomposition is the hard part. Compare the recommendation with the actual lead. If the host requires the owner to change it, name the model and effort they need to select. A stopped lead cannot switch itself. After recovery, resume the same run and check the effective model.

## Choosing a playbook

A brief gives the outcome and the checks. A playbook adds a method for the kind of work, such as reproducing a bug before fixing it. Load `following-playbooks` when planning and read its table for the current names. Set `playbook` on a worker task when one matches the result the task owns. Leave it out when none fits or the work is mechanical.

- Split a task that needs two methods, such as a refactor and a bug fix, so each result is checked on its own.
- Confirm the agent's host can load the skill before you rely on it. An agent without it says so and works from the brief.
- Set `verification` on a verifier. Give it the evidence to demand through the target's `acceptance`, such as the reproduction failing before the fix.
- When a handoff carries a `Playbook feedback:` line, treat it like any follow-up. Change the playbook only as its own authorized task.

## Switching model profiles

`sections.orchestrate.seats` is primary. `backup_seats` is optional and uses the same keys, including `lead`, `lead_hard` and `step_up`. Settings saved before the rename may still name `worker`, `worker_judgment`, `worker_mechanical` or `limits.watchdog_continuations`; the run reads them as `general`, `judgment`, `mechanical` and `watchdog_wakes`, and `init` and `sync --refresh-settings` warn about each one, so you can tell the owner which key to rename. A plan task whose `seat` names an old key still runs; `check`, `init` and `sync` warn until you rename it in plan.json. Choose models whose allowance is independent of the exhausted one. Check model and effort support with the host. A profile is a routing rule for the run, never a grant to spend, disclose work to a new provider or change an existing agent. Confirm the owner's authorization for those actions separately.

For example, this partial backup lets standard work and independent checks continue. Other roles wait. For a mixed-provider primary, explicitly repeat any unaffected seats you want to keep using.

```json
{"backup_seats": {"general": "other/general@high", "verifier": "other/review@high", "step_up": "other/general@xhigh"}}
```

1. Check the host's own error, quota scope and retry time. Use a profile change for a confirmed usage cap. An ordinary failure, temporary throttling, a context limit, a worker's claim or an idle turn is insufficient. Respect pauses and pending automatic retries. Preserve partial edits and handoffs, reconcile reservations and leave healthy workers alone.
2. On primary exhaustion run `run.py sync <workspace> --writer <you> --seen <token> --model-event primary-limited --evidence "<host signal, affected allowance and reset if known>"`. Record no credentials. `next.modelProfile` and `activeSeats` persist through resume and settings refresh. `modelHolds` blocks missing roles. Add approved mappings through `sync --refresh-settings`; never substitute an unlisted provider. Legacy model-only runs require a seated plan before using profiles.
3. Collect finished work first. For a confirmed ended attempt with no handoff or pending retry, record `complete --result error`. Generate a fresh brief. The first retry across profiles uses the corresponding role, including the verifier. Later retries follow the [same escalation rule](#limits-and-progress) on the active profile. Switching spends no attempt, resets no review window and adds no capacity.
4. Before reusing an idle worker, confirm the switch took effect. Follow [the seated send protocol](lifecycle.md#send-a-seated-assignment-once) to reserve that handle, prepare the assignment and verify delivery. Never infer non-delivery from the absence of a new title. Hold work that needs owner intervention and continue independent tasks.
5. If the backup also runs out, record `backup-limited` the same way. Both profiles now hold new launches. On host-confirmed recovery, use `primary-restored` to return to primary or `backup-restored` to resume the backup while primary remains unavailable. A predicted reset time is a reason to check, not proof. Never cycle between exhausted profiles.

## Choosing the kind of agent

Plan in the pack's two terms. An **owner** has its own session and can be messaged again. A **helper** runs inside your session and returns its result to you. `terms` in the saved harness facts lists what this harness calls each one. For each kind it says whether you can choose its model (`model`), whether it shares your checkout (`workspace`), and how you learn it finished (`completion`).

Ask these in order.

1. **Can it run on the task's seat?** Yours is the most expensive seat in the run, and the run saves money only when workers run on cheaper ones. A kind with `model: false` runs on your model whatever the plan says. Use it only for short work whose result you consume in the same turn: a search, a check, a second opinion, a verdict on a diff. Give every task that writes code or reads widely to a kind with `model: true`; the recorder refuses file-changing work on your model unless the task's `agent` says so.
2. **Can it see the work?** A kind with `workspace: isolated` starts from what is published. When the starting state is not published, get it across with one of the routes in `integration.md`, and record the launch with `--route transfer`. Do not fall back to a helper on your own model because that is easier. When no route exists, tell the owner in one line what the run will cost on your model, before the first dispatch.
3. **How will you learn it finished?** Prefer `completion: each` when tasks differ in length, so you can collect one, integrate it and dispatch the next while the rest run. Results from a `together` kind reach you when the slowest one finishes: start together only tasks of similar length, and run a short one as a call you wait on. A `pull` kind reports nothing; plan when you will check it.
4. **Otherwise** use a helper when the task ends within your turn and needs the checkout already on disk. Use an owner when the task owns a branch or pull request, outlives a turn or a tool timeout, needs another environment or repository, must be able to fail without ending your turn, or should be inspectable on its own.

## Example

```json
{
  "goal": "Let users switch the app to dark mode and keep the choice across sessions.",
  "summary": "Dark mode with a saved preference",
  "rootSlug": "dark-mode",
  "baseBranch": "main",
  "repoUrl": "https://github.com/example-org/example-repo",
  "authority": {"pushBranches": true, "openPullRequest": true, "offLimits": ["the production database"]},
  "acceptanceCriteria": [
    "Settings > Appearance has a toggle that switches the theme at once",
    "The choice survives a reload and a sign-out"
  ],
  "tasks": [
    {
      "name": "toggle-ui",
      "type": "worker",
      "seat": "general",
      "seatReason": "The controls and reload checks are specified.",
      "scopedGoal": "Add a theme toggle to Settings > Appearance that switches the theme at once.",
      "pathsAllowed": ["packages/ui/src/settings/**", "packages/ui/src/theme/**"],
      "acceptance": ["The toggle renders and flips the theme without a reload"],
      "verify": "Run the UI tests for settings, then start the app and flip the toggle."
    },
    {
      "name": "preference-api",
      "type": "worker",
      "seat": "judgment",
      "seatReason": "Migration and rollback choices remain open.",
      "scopedGoal": "Store the theme choice per user and return it with the session.",
      "hardToUndo": true,
      "pathsAllowed": ["packages/api/src/preferences/**", "packages/api/migrations/**"],
      "acceptance": ["The choice is returned after sign-out and sign-in"],
      "verify": "Run the API tests, then sign out and in against a local database."
    },
    {
      "name": "check-preference-api",
      "type": "verifier",
      "verifies": "preference-api",
      "seat": "verifier",
      "seatReason": "Check the migration independently.",
      "scopedGoal": "Confirm the migration is reversible and the stored choice survives a new session."
    },
    {
      "name": "final-check",
      "type": "verifier",
      "dependsOn": ["toggle-ui", "preference-api"],
      "seat": "verifier",
      "seatReason": "Check the combined result independently.",
      "scopedGoal": "On the integration branch, confirm every run acceptance check by using the app."
    }
  ]
}
```

The migration gets its own verifier because a mistake there is hard to undo. The toggle does not; `final-check` covers it on the integration branch.
