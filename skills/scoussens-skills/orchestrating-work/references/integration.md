# Integrating results

Workers produce branches. You bring them together in one integration branch that only you write. A finished task is not part of the result until it is merged there, the checks after its merge pass, and `run.py integrate` has recorded it. The final check cannot launch before that.

## Set up

Create the integration branch from the observed commit of `baseBranch` before the first dispatch, such as `orch/<rootSlug>/integration`. Start every worker from an exact commit, the base or a commit of the integration branch that already holds what it depends on, and name that commit in its brief.

## Back up committed work separately from private recovery

Commit each checked integration on the lead branch. Before pushing, inspect the outgoing history for private records, credentials and unrelated changes. The kickoff answer covers one named branch of this run, and only commits already there, commits `integrate` recorded and the run's plan record commits. The default and base branches always take a grant. A backup request alone does not select `main`. Without permission, report the local commit and what remains uncommitted.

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
3. Merge into the integration branch, keeping the worker's commits. `integrate` refuses a commit that does not contain the task's branch, so do not squash. It also refuses one that brings commits nobody recorded, those under the task's starting commit included, so record your own fix as a task's work first. It reads no remote; the push does, and a local base ahead of the remote stops it. The recorder proves what Git and its records show, and takes the starting commit as you state it.
4. Run a build or type check and the tests of files both sides changed. Checks that passed on a worker's branch say nothing about the merged result, so run the full suite once after the last merge of the [group](verification.md#who-runs-what).
5. Record it: run `next` for a current token, then `run.py integrate <workspace> --writer <you> --seen <token> --task <name> --commit <merge commit>`.
6. Start dependent tasks from the new integration commit, and pass it to `dispatch` as `--start-commit`.

Resolve a small textual conflict yourself and rerun the checks. When a conflict needs a decision about behavior, make it a task: name both branches, say what each side intended, and give it an owner and acceptance checks. Do not silently keep one side.

## A change that loosens a check

Raising a limit, adding an exception or an allowlist entry, or narrowing what a test covers can turn a failure green without fixing it. The worker who wants the pass cannot approve it.

1. Look for it in every diff you integrate, whether or not the handoff mentions it.
2. If the task does not need it, send the work back to meet the original check.
3. If the task needs it, such as an allowlist entry for a file you asked for, add a verifier task whose `verifies` names the worker's task. Have it show why the looser check is right, and that it still rejects a real failure.
4. Inspect that proof yourself, then integrate. The proof decides it, so do not ask the owner to approve the change. Ask only when it would alter a frozen criterion, a limit the owner set or an approval reserved for a person.

Send back a check that was disabled, skipped or set to pass on failure. It guards nothing. A frozen criterion changes only through [an amendment](quality.md#criteria).

## Work with no branch

Work written in your checkout, or files you copied in from a worker's environment, has no branch. `run.py receipt <workspace> --task <name> --in-place` compares the working tree with what `init` recorded. It cannot tell which task changed a path, so it does not blame a task for a path another task allows, and it lists a changed path that no task allows as `unowned`. Give an `unowned` path to a task in `plan.json` and run `sync` when the change is wanted, or undo it. Then record the task with `integrate --in-place`.

Before you copy a worker's files in, fetch them into a scratch directory and copy only the paths the task allows.

A task that reported success with no branch, from an agent that did not work in your checkout, is listed under `unlocated` and kept out of `toIntegrate`: nobody knows where its work is. Ask the agent or look in its workspace, bring the work over, then record it with `integrate --commit` or `--in-place`.

## Work a pull request landed

When the owner's process lands each task through its own pull request, the base branch is where the result comes together, and a squash or rebase merge leaves no commit there that contains the task's branch. Merging a pull request takes the authority you settled in step 1. Once it is merged, fetch the base branch and run `run.py receipt <workspace> --task <name> --merged <the commit it landed as>`, then `integrate` with the same `--merged`. A rebase merge lands several commits: pass the last one as `--merged` and the commit just before the first as `--after`.

The receipt compares the paths those commits changed with the task's `pathsAllowed` and `pathsForbidden`, and refuses a commit that is not on the base branch or that the task already started from. It cannot show that all of the branch landed, so read the pull request's own state for that. Start dependent tasks from the landed commit.

## Merge a stacked branch

Moving a task's branch to work its worker did not hand off, or any of a pull request's commits to its base, is a merge, even by push. The recorder takes your plan edits and local branches as your word, and checks pushes, openings and merges against them. With `authority.mergeStack`, merge a branch into one this run pushed once `integrate` has recorded every task on it, passed independent checks that name full commits hold everything it brings, and CI passed on its head. After a merge into it, check its new head. Follow [the effect protocol](lifecycle.md) with:

```
--intend merge --target <integration branch> --source <branch> --commit <its head SHA> \
  --ci-passed '{"commit": "<its head SHA>", "source": "<link>", "checks": {"tests": "passed", "lint": "passed"}}'
```

Read the results for that commit from your CI service, or run its commands and name the saved log as `source`. List every check with its real result; only `passed` counts.

After `--check`, merge exactly that commit and push the result under this effect.

## Bind the final check to a commit

A final check passes for one commit, not for a branch. When the run's root is in a Git repository, `dispatch` records the commit the check was sent to check, its candidate, and the recorder judges the pass against that commit.

1. Commit everything that is to be released on the integration branch. The check reads the commit, so work left uncommitted in your checkout is not in it.
2. Write the full commit, from `git rev-parse HEAD` or the ref you pass as `--candidate-ref`, into the final check's brief, and tell the check to write `<integration branch> at <that commit>` under `## Target`. `dispatch` refuses a brief that does not name it, and a candidate that does not contain the commit of every task recorded as integrated with a merge. The check of one [group](verification.md) may lack work outside its `dependsOn` that a wider final check covers.
3. A pass counts only while the candidate is still the result. `next` takes the pass away, lists the check under `retry` and keeps `allPassed` false when any of these happens: the ref moves and any path outside the run's own records changed; a file a task may change is edited in your checkout after the check was sent; the handoff names a different commit than the brief did; the handoff names none. A later commit that changes only the run's records or the ledger changes nothing. Run the check again on the new commit.
4. Do not edit a stale verdict or relabel it. Merging another task moves the ref, so the check runs again on the merged commit.

| What happens | `next` shows |
|---|---|
| The ref still names the candidate, and the handoff names it | the pass counts; `acceptance.release` is true once every file-changing task is integrated |
| You commit one more fix on the integration branch | the final check under `retry`, with the old and new commit; `allPassed` is false |
| The handoff names an older commit (the check ran on an old head) | the pass is discarded with the two commits named |
| The handoff names no commit | the handoff is unreadable; its agent resends it, which takes no launch |
| A Git run recorded before candidates, with no evidence on its final check | `acceptance.legacyFinalCheck` is true. Verify the current candidate before release. |

## Accepted is not the same as every task passing

`next` prints `acceptance`: `state` is `accepted`, `not-accepted` or `investigated`, with `release` true only for `accepted`. A run whose tasks all passed but changed no files is `investigated`: it has findings and nothing to release, and you report it as an investigation. A run that changed files is `accepted` only when every such task is integrated, a final check covers the integrated result, and that check passed on the candidate as it stands now. Report a run as released or ready only when `release` is true; otherwise say what `blockers` lists.

## Finish

Run the final check on the integration branch (step 7 of the skill). Update the branch against the base under the repository's own policy and rerun what that touched. Opening the pull request, merging it and deleting worker branches are separate actions; do each only with the authority you settled in step 1, and confirm no agent still has work on a branch before you delete it. Record an opening with `--intend open-pr --target <head branch> --base <base branch>`; it counts, with every head on record, until the head branch is deleted from the remote. Close worker agents as `toClose` lists them (step 6 of the skill), after fetching what `closing.retain` names.
