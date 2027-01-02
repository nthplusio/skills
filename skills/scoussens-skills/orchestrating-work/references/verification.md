# When to run a check

An independent check costs about as much as the work it reads, so run one when its answer is unknown and someone will act on it. `next.verification` gives advice for each check that may launch now: `run`, `wait` or `reuse`, with the reason and the tasks it waits for.

This is advice. It never refuses a launch, and the check stays in `launchable`. While you have other work to do or workers running, a check advised to wait is listed in `heldChecks` and does not stop you ending a turn. Run it anyway when the owner is waiting for the answer or you know something the plan does not. `reserve` then prints the advice as a warning and reserves it.

## Group related changes

Set the same `group` on tasks whose changes ship together or touch the same feature. Work outside the group never holds its check. Without a group, a check cannot wait for related work missing from its `dependsOn`, so its advice is usually `run`. `sync` and `next.doNow` name each check that covers several unfinished tasks with no group, except the check of the whole run. Give tasks that ship together the same group, and a task that ships alone a group of its own. You can do this while the tasks are running.

A check covers the task it `verifies` and everything in its `dependsOn`, including the work covered by any check listed there. The advice counts all of it.

Give a group one verifier with no `verifies`, whose `dependsOn` lists the group's tasks. It launches after all of them are merged, so it reads the combined change. Give a task its own `verifies` check only when a mistake there is costly, and set `hardToUndo` on that task when the damage is hard to reverse, such as billing, deletion or a data migration.

When the group is merged on a branch other than your checkout's, pass that branch to `quality.py brief` as `--candidate-ref`. `dispatch` then uses the same one.

Keep a whole-run final check as well when the run holds any work outside the group. Its `dependsOn` lists the group's tasks and the rest. The group's check may then read a branch that lacks the other work. Without a wider final check, the recorder refuses that branch, because no check would cover what it lacks. Keep that wider check in the plan: if you remove it, the group's pass stops counting. The group's pass never accepts the run.

## Work that waits on a check

A task that lists a check in `dependsOn` starts only while the check's pass covers the latest version of everything the check covers. If you add work to the check, or rework something it covers, the task appears under `next.waiting` and the check under `next.retry` once that work is finished. Run the check again to free the task. Work outside the check never holds the task, even when it makes the check's pass stale for the run as a whole.

## Evidence strong enough to pass

Each criterion needs evidence of a set strength. A verdict below it does not pass.

| Evidence | The verifier did this | Label |
| --- | --- | --- |
| `used` | Used the real result, or read a document against its sources | `live-ui-verified` |
| `tested` | Ran an automated test that exercises it | `unit-test-verified` |
| `built` | Built or type-checked it, and nothing ran it | `type-check-only` |

The owner approves the strength of each run criterion on the goal page. You cannot lower it. Set `evidence` on a task when its check needs more, or when a build is all it can show. Without it, a test must run the work, unless the owner approved `built` for every run criterion.

The verifier's brief says which label it needs. When the verdict is weaker, `complete` records the check as blocked and `next` offers it again. The work is not at fault, so do not send it back. Give the check what it lacked, such as a browser, an account or data. When nothing can produce that evidence, tell the owner. `quality.py check` refuses a pass on the same terms, which also covers a group's check that is cited for a run criterion.

## Five questions

The first "no" decides.

1. **Is the answer unknown?** The recorder never offers the same check twice on unchanged work. When only unrelated work landed after a group's check passed, the advice is `reuse`: set `supersededBy` on that check to the final check, which covers the group again on the finished result.
2. **Will someone act on it?** Name the merge, release, waiting task or owner decision that needs the answer. If nothing does, leave the check until something will. You judge this one.
3. **Are the known failures fixed in this version?** Fix every finding of a round before the next check. Triage each one to its fix task, because the advice cannot tell which later change repaired a defect found in several tasks.
4. **Can it run properly?** Confirm the environment, the test data and the script before launch. You judge this one. A check that ends `verifier-blocked` spends a launch and tells you nothing about the work.
5. **Is the group complete?** If not, wait. The advice is still `run` when a mistake is hard to undo, when a task can start only after this check, when five related changes already wait, or when one worker slot is left and the finished worker keeps its own until the check passes.

A running check finishes. New work joins the next check, and no second check of the same group starts beside it. Stop one only when you have abandoned the version it reads.

## Who runs what

| When | Who | What |
| --- | --- | --- |
| While building | The worker | Tests for the code it changes, and the feature's known failure cases |
| After each merge | You | A build or type check, and the tests of files both sides changed |
| After the group's last merge | You | The full suite once, as a plain command |
| Then | The verifier | Uses the result and tries to break it |

Save the suite's output under the workspace with the exact commit and command. Name that file, commit and command in the check's `brief`. The verifier reads the result and runs the suite itself only if the commit differs or the output looks wrong. If the suite fails, fix that before you launch the verifier.

Set `playbook` to `verification` on the check when `following-playbooks` is installed.

## After a failed check

1. Triage every finding, then fix them in one round. Give each fix the group's name.
2. Add the fixes to the check's `dependsOn`. Write its `retryScope`: the points that failed, what the fixes touched, and nearby cases of the same rule. Sync.
3. When the whole-run final check failed, give the fixes one narrow check of their own first, then run the final check in full. A release needs one full pass on the final commit.
4. When the same guarantee breaks twice, stop repairing. Record the [recurrence](findings.md) and reconsider the design.

## What the advice cannot see

It reads tasks, groups, paths and findings. It does not know that two ungrouped tasks share a feature, that a file outside every task's paths matters, or that the owner is waiting. The limit of five is a first guess. Compare tokens per shipped change and defects found late before you change it or treat the advice as a rule.
