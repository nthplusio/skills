# The plan

`plan.json` holds what the run will do. You write it; `scripts/run.py` reads it and refuses a plan it cannot run. `state.json` and `handoffs/` belong to the script.

## Run fields

- `goal` (required): the owner's goal, in their words. Every brief quotes it.
- `summary`: one plain line for a status page.
- `rootSlug` (required): lower-case words joined by hyphens. It names the workspace and prefixes branch names.
- `determination`: optional owner override for this run only (`low`, `balanced` or `high`). Read `determination` in `next` for the effective level, source and policy version.
- `ledgerRequired`: set true when the workspace must already have a decision ledger. Losing an expected ledger holds launches.
- `baseBranch`: for Git work, where tasks start when they set no `startingRef`.
- `prBase`: the branch the final pull request targets, when it differs from `baseBranch`.
- `repoUrl`: the shared repository for Git work. Omit both Git fields for other work. Name the sources, result and checks in the brief instead.
- `authority` (required): what the owner allowed, as `{"pushBranches": true|false, "openPullRequest": true|false, "closeWorkers": true|false, "offLimits": ["<system>", ...]}`. `closeWorkers` is optional: you close each finished worker yourself unless it is `false`, which means you ask the owner first. When `pushBranches` is false, the recorder refuses an agent that cannot see unpushed work unless you record that the harness's file transfer reached it (`dispatch --route transfer`).
- `acceptanceCriteria`: the checks the whole run must pass, as a list. The final verifier checks these.
- `selfAgentId`: your own handle, for a person reading the plan. The recorder knows the lead by the `--writer` that `init` recorded.

## Task fields

- `name` (required): lower-case words joined by hyphens, unique in the plan. An open question in the repository's decision ledger holds the task when one of its blocks is `<rootSlug>/<name>`, character for character.
- `type` (required): `worker`, `verifier`, or `subplanner` for a second-level lead.
- `scopedGoal` (required): the outcome this task owns, written to stand alone.
- `seat` and `seatReason`: name the configured job class and why it fits. The recorder resolves model and effort. Existing plans with `model` remain readable. If both fields are supplied the model must match the seat.
- `pathsAllowed`: globs the task may change. `**` crosses directories, `*` and `?` stay inside one name, and a bare directory matches only itself, so write `dir/**`. Letter case, a leading `./` and doubled slashes are ignored. A worker with none is treated as changing no files: it has nothing to integrate. Two tasks overlap when one path could match a glob of each, unless either task's `pathsForbidden` covers it. The recorder refuses overlapping tasks that would work in one checkout at the same time, and warns when they work in separate checkouts.
- `pathsForbidden`: globs it must leave alone, usually a sibling's.
- `acceptance`: checks for this task, each one observable.
- `verify`: how those checks will be run. The worker reads it as the target; a verifier of this task reads it as its recipe.
- `brief`: extra context that belongs to this task alone, such as a ticket ID and title or a design decision already made.
- `dependsOn`: tasks that must finish and pass first.
- `startingRef`: the branch or commit to start from, when not `baseBranch`.
- `verifies` (verifier only): the one task it checks. A verifier waits for its target without listing it in `dependsOn`, and its verdict decides whether that task passed. Leave it out for the final verifier, which checks the integrated result and lists every code task in `dependsOn`.
- `maxAttempts`: overrides the settings' retry rounds for this task.
- `openPR`: `true` when this task ships as its own draft pull request.
- `agent`: `owner`, `helper` or `lead`. Set it to `lead` for a file-changing task you do yourself, or `helper` for one you give to a kind that cannot be given a model, when running it on your own model is your choice. Without it the recorder refuses such a dispatch, and a subplanner on your model, because your seat is the most expensive in the run.

## Choosing a seat

Pick the cheapest seat that will pass the task's checks, from `seats` in the settings.

| The task | Seat |
| --- | --- |
| Has clear acceptance checks and a bounded scope | `worker` |
| Mixes code with design judgment, or its spec leaves real choices open | `worker_judgment` |
| Is repetitive, high in volume, and a test or script can check every result | `worker_mechanical` |
| Checks another task or the integrated result | `verifier` |
| Leads an independently owned slice larger than one context window | `sublead` |

Use the `verifier` seat from another vendor's model when the settings name one and the slice is risky; a different model misses different things.

You cannot change your own model. The settings name `lead` as the recommended one and `lead_hard` for a goal that is ambiguous or whose decomposition is the hard part. When you know your model is weaker than the one the goal calls for, tell the owner in one line before you plan.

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
      "seat": "worker",
      "seatReason": "The controls and reload checks are specified.",
      "scopedGoal": "Add a theme toggle to Settings > Appearance that switches the theme at once.",
      "pathsAllowed": ["packages/ui/src/settings/**", "packages/ui/src/theme/**"],
      "acceptance": ["The toggle renders and flips the theme without a reload"],
      "verify": "Run the UI tests for settings, then start the app and flip the toggle."
    },
    {
      "name": "preference-api",
      "type": "worker",
      "seat": "worker_judgment",
      "seatReason": "Migration and rollback choices remain open.",
      "scopedGoal": "Store the theme choice per user and return it with the session.",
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
