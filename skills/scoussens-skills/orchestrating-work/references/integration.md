# Integrating results

Workers produce branches. You bring them together in one integration branch that only you write. A finished task is not part of the result until it is merged there, the affected checks pass, and `run.py integrate` has recorded it. The final check cannot launch before that.

## Set up

Create the integration branch from the observed commit of `baseBranch` before the first dispatch, such as `orch/<rootSlug>/integration`. Start every worker from an exact commit, the base or a commit of the integration branch that already holds what it depends on, and name that commit in its brief.

## Back up committed work separately from private recovery

Commit each checked integration on the lead branch. Before pushing, inspect the outgoing history for private records, credentials and unrelated changes. Confirm the owner's grant covers the destination, branch and frequency. A backup request alone does not select `main`. Without permission, report the local commit and what remains uncommitted.

For an authorized backup, follow [the effect protocol](lifecycle.md) with `--intend push --target <remote>/<branch> --commit <full SHA>`. Push only that SHA after `--check`. A pending push blocks another to the same target. After settlement, a different SHA can have its own intent if permission still applies. After a push or an interrupted attempt, read back the branch before settling:

```
run.py backup <workspace> --writer <you> --seen <token> --remote <name> --branch <branch> --commit <full SHA>
```

This reads the remote and records the time and exact branch tip only when it matches local HEAD and contains the recorded integration commits. A mismatch needs investigation, never an automatic repush. `next.backup` compares the last receipt with local HEAD and the configured destination without contacting the remote. Recheck before claiming the remote still matches. Report uncommitted changes separately. A branch receipt cannot restore private run state, grant permission, accept the result or mark delivery.

## Where the code lives

Decide this from what the harness facts say about workspaces, not from the harness's name.

- **Workers share your disk.** Give each worker that writes code its own Git worktree and branch, and never let a worker check out or reset the checkout you integrate in. Let agents write in your checkout itself only when the kind cannot be given a worktree. Then give them paths that do not overlap and tell them to run no Git command that changes the tree or index. There is no branch to merge, so the result is recorded in place (below).
- **Workers have their own environments.** They see only what is published. Push the starting commit when you have that authority. Without it, use the harness's file transfer: have the worker pull your changed files where the harness offers that, or send a Git bundle, and record the launch with `dispatch --route transfer`. Have the worker confirm the commit it started from in its handoff. Fetch its branch, or have its bundle sent back, before you integrate. A worker that could not push says so under `## Branch`, as `<branch> at <commit> (not pushed)`, and `next` then gives the steps for bringing its files over. Keep credentials out of bundles.

## Merge one result at a time

Take tasks from `toIntegrate` in dependency order.

1. Fetch the task's branch.
2. Run `run.py receipt <workspace> --task <name>`, with `--ref` when the work is not on the task's branch. It confirms the ref descends from the commit the task started from, and that every changed path is inside `pathsAllowed` and outside `pathsForbidden`. A failed receipt goes back to the worker with the list it prints.
3. Merge into the integration branch, keeping the worker's commits. `integrate` refuses a commit that does not contain the task's branch, so do not squash.
4. Run the checks that cover what changed. Checks that passed on a worker's branch say nothing about the merged result.
5. Record it: run `next` for a current token, then `run.py integrate <workspace> --writer <you> --seen <token> --task <name> --commit <merge commit>`.
6. Start dependent tasks from the new integration commit, and pass it to `dispatch` as `--start-commit`.

Resolve a small textual conflict yourself and rerun the checks. When a conflict needs a decision about behavior, make it a task: name both branches, say what each side intended, and give it an owner and acceptance checks. Do not silently keep one side.

## Work with no branch

Work written in your checkout, or files you copied in from a worker's environment, has no branch. `run.py receipt <workspace> --task <name> --in-place` compares the working tree with what `init` recorded. It cannot tell which task changed a path, so it does not blame a task for a path another task allows, and it lists a changed path that no task allows as `unowned`. Give an `unowned` path to a task in `plan.json` and run `sync` when the change is wanted, or undo it. Then record the task with `integrate --in-place`.

Before you copy a worker's files in, fetch them into a scratch directory and copy only the paths the task allows.

A task that reported success with no branch, from an agent that did not work in your checkout, is listed under `unlocated` and kept out of `toIntegrate`: nobody knows where its work is. Ask the agent or look in its workspace, bring the work over, then record it with `integrate --commit` or `--in-place`.

## Work a pull request landed

When the owner's process lands each task through its own pull request, the base branch is where the result comes together, and a squash or rebase merge leaves no commit there that contains the task's branch. Merging a pull request takes the authority you settled in step 1. Once it is merged, fetch the base branch and run `run.py receipt <workspace> --task <name> --merged <the commit it landed as>`, then `integrate` with the same `--merged`. A rebase merge lands several commits: pass the last one as `--merged` and the commit just before the first as `--after`.

The receipt compares the paths those commits changed with the task's `pathsAllowed` and `pathsForbidden`, and refuses a commit that is not on the base branch or that the task already started from. It cannot show that all of the branch landed, so read the pull request's own state for that. Start dependent tasks from the landed commit.

## Finish

Run the final check on the integration branch (step 7 of the skill). Update the branch against the base under the repository's own policy and rerun what that touched. Opening the pull request, merging it and deleting worker branches are separate actions; do each only with the authority you settled in step 1, and confirm no agent still has work on a branch before you delete it. Close worker agents as `toClose` lists them (step 6 of the skill), after fetching what `closing.retain` names.
