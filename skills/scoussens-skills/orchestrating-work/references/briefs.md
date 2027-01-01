# Briefs and handoffs

A worker sees only your brief. It has not read this conversation, cannot ask you a question, and returns one final message. Write the brief so it can start without guessing, and give it the handoff format so the recorder can read what comes back.

Save each brief to a file. Follow the [seated send protocol](lifecycle.md#send-a-seated-assignment-once) for new workers, reuse and retries. `dispatch --brief <file>` keeps the exact text as `<workspace>/briefs/<task>.<attempt>.md`. If delivery is uncertain, reconcile the original send before assigning more work.

When the receiver is a person or the brief is unusually long, the `agent-handoff` skill gives the fuller structure. For an ordinary worker, the parts below are enough.

## What every brief holds, in this order

1. **Who it is and who leads.** "You are a worker in run `<run ID>`. The lead is `<your handle>`." Use `quality.py brief --report` to name the handoff path, the adapter's message tool and your handle as that tool takes it. Each worker saves its exact handoff, then messages the lead once with `run/task@attempt`, status and location, even on a transfer route. Repeat the route on follow-ups. A helper that returns directly uses its native result. The [standing monitor](coordination.md#standing-monitor) sends alerts only.
2. **The run's goal**, quoted from `plan.goal`, marked as context it does not own.
3. **Its task**: `scopedGoal`, then anything in `brief`, and why the task matters to the goal.
4. **Boundaries**: the repository, the exact starting branch or commit, the branch to push its work to, paths it may change, paths it must leave alone. Say that it does not merge, rebase or open a pull request unless the task sets `openPR`.
5. **Done means**: the task's `acceptance` checks and its `verify` recipe. `quality.py brief` adds the rulings and quotes the decisions in force that the task rests on, blockers first, in at most 4,000 characters. A worker cannot see your ledger, so by hand paste `decisions.py for-task <run>/<task>`. A quoted decision that changes makes the brief stale; when `next` says a running worker's brief quotes one, tell that worker.
6. **Results of earlier tasks it builds on**: the branch and the relevant lines of each handoff, not the whole handoff.
7. **Limits that are real**: a time limit, a spend limit, systems it must not touch. Leave out limits that do not exist.
8. **The working rules** below, word for word, with the path filled in.
9. **The handoff format** below, word for word, and the file to save it in: `<workspace>/inbox/<task>.<attempt>.md` when the worker shares your disk, or a path in its own checkout that you fetch. A copy you retype or export from a transcript is not the handoff as written. Add no rule of your own about what a heading's line holds: the recorder reads each line as the format gives it.

Leave out how to do the work. Give the goal, the reasons and the checks, and prescribe steps only where their order matters. When the kind of work has a known method, name its [playbook](plan.md#choosing-a-playbook) in the plan and the generated brief points the worker to it.

## Working rules

Include this in each ordinary worker brief. For the standing monitor use the generated monitor rules and give `--report` the alert route only. The path is a file the worker can write and Git ignores, in your workspace when it shares your disk.

```markdown
Before you start, save this brief unedited to `<path>`. If you are ever unsure what your task is, as after your context was compacted, read that file. It replaces anything earlier in your conversation, including its first message.

Work on this task until it is finished or blocked, then send the handoff. Nothing restarts you once your turn ends, so do not end a turn on what you will do next: keep working, or send a handoff with `partial` or `blocked` that says what is left. A question or a side request from the lead does not end the task: answer it and keep working.

If the lead tells you to pause, start nothing new. Finish or undo the step you are on, save your work where your boundaries allow, then send a `partial` handoff. Name the first action on return under Notes.

If you loosen a check to make it pass, such as raising a limit, adding an exception or skipping a test, say so and why under Notes. It needs independent proof.
```

## A task for an agent you already use

After recording the previous handoff, use `reserve --reuse <handle>` with a fresh brief. An agent can hold only one running assignment.

Any other message you send a working agent, such as a question or a side check, interrupts its task. Say in that message that the task is still open, and inspect the agent once it has answered.

## Worker handoff

Generate both worker and verifier briefs with `quality.py brief` so they include both structured lines. For a manual brief, include the [findings format](findings.md) with the template below. Each handoff needs one `Findings:` line under Notes, `[]` only when there are no defects or advisories. An optional `Decisions:` line proposes what later work would rest on:

```text
Decisions: [{"id":"retention","question":"How long do exports stay on disk?","holds":"Seven days, then the nightly job deletes them.","why":"The disk fills after nine."}]
```

Nothing in a handoff writes the ledger. You [record or reject](decisions.md#account-for-the-whole-plan) each proposal.

```markdown
Your final message is your handoff; the lead reads nothing else. Use exactly these headings, each on its own line with its value on the next line. Choose one value each for Status, Branch and Verification. Put explanations and file locations under Notes, not on the Branch line.

## Status
success | partial | blocked

## Branch
`<the branch you pushed>` or `<your branch> at <its head commit> (not pushed)` or (no branch)

## What I did
- <summary, by file where that helps>

## Verification
live-ui-verified | unit-test-verified | type-check-only | not-verified

## Notes
Findings: <JSON array>
- <assumptions, surprises, anything that broke, your view of how the task was scoped>

## Suggested follow-ups
- <tasks the lead should consider>
```

The verification labels say what evidence exists for the change itself:

- `live-ui-verified`: you used the real result. You ran the program and saw the behavior, or read a document against its sources.
- `unit-test-verified`: a test that exercises the changed code passes.
- `type-check-only`: it builds or type-checks; nothing exercised the change.
- `not-verified`: nothing checked it, or the environment stopped you.

Under `## Branch` a worker that could not push names its branch, `at`, the commit its work ends at and `(not pushed)`, as in `fix-login at 3f2a9c1 (not pushed)`; where a bundle or a file is goes under Notes. `next` then says how to bring that work over.

`complete` returns `ok: true` when it recorded the message. `handoffAccepted: true` means it could read the claim, not that the work passed. Check `resultStatus` for the reported outcome.

Extra prose on the Branch line, a template left in place or conflicting values produce `handoffStatus: "needs-resend"`. For each entry in `next.awaitingResend`, ask the same agent to resend its handoff and record the unedited correction with `complete` for the same attempt. Do not reserve a retry or change models. The recorder keeps both copies.

## Check the handoff before you send it

Give every worker this line with the handoff format. It runs the recorder's own parser on the file, touches no run, and exits 1 with each reason when the lead would not be able to read it:

```markdown
Before you send your handoff, save it to a file and run `python3 -B <run.py> handoff check <file>`; correct what it names and check again. `handoff write --out <file> --status ... --branch ... --verification ... --did ... --findings '<JSON array>'` writes one for you from its values.
```

A handoff the recorder cannot read waits for a resend and costs no launch: the lead sends the worker's agent the failure and records the resend with `complete`. When the agent is gone, `complete --result error` makes the task a retry, which does take a launch.

## Verifier brief and handoff

A verifier's brief adds the target task's `scopedGoal`, `acceptance` and `verify` word for word, the full commit to check, and these rules:

- Run the code. Reading the diff is not a check.
- Use the result the way the person or program it serves would. Under What I ran, list each thing you tried and what happened.
- Do not change the target's source files. Commit only your own scripts and notes.
- If the environment stops you, report `verifier-blocked`. Do not report a weaker pass for a check you could not run. A label below the [evidence the brief asks for](verification.md#evidence-strong-enough-to-pass) does not pass.

A final check's brief also names the integration candidate: the full commit it must check, and the instruction to run against exactly that commit and write it under `## Target`. Its `--candidate COMMIT` option makes `handoff check --verifier` refuse a handoff that names another commit.

When you already ran the full suite on that commit, name the commit, the command and the saved output in the check's `brief`, so the verifier [reads it instead of running it again](verification.md#who-runs-what).

Do not tell a verifier what you expect it to find. Its handoff:

```markdown
## Verification
live-ui-verified | unit-test-verified | type-check-only | verifier-blocked | verifier-failed

## Target
`<task name>` at `<full commit>`

## What I ran
- <command or step> -> <what happened>

## Findings
- <each acceptance check>: met | not met, with the evidence
- <other findings, most serious first>

## Notes
Findings: <JSON array>
- <flaky tests, nearby problems, suggested follow-ups>
```

`verifier-failed` means the check ran and the change does not do what the task asked. Quote the failing check and its output so the worker can act on it. The first word under `## Target` must be the name of the task it checks; when it names another, the recorder discards the verdict. A [stacked merge](integration.md#merge-a-stacked-branch) rests only on the full commit after it. A final check's `## Target` names the integration branch and the commit, as `<integration branch> at <full commit>`: the brief gives that commit, and the verifier writes it back. In a Git repository the recorder keeps the commit and reads the pass as a pass for that commit only; a pass naming none, or naming another, is not taken (see [integration.md](integration.md)). A final check's `## Target` branch is not checked. The recorder reads `not-verified` from a verifier as `verifier-blocked`.

## Second-level lead

Brief it as a worker whose task is to run this skill on one slice: give it the slice's goal, boundaries and acceptance checks, not a plan. Tell it that it is at depth 2, so its own `init` takes `--depth 2 --parent-run <your run's workspace>` once you recorded its dispatch, and holds your authority only while you do, your goal is open and unpaused, and its task stays with it, and that it reports with the worker handoff, with `## Verification` holding the strongest label its slice's evidence supports.

## Follow-up after a failed check

For a narrower retry, put the remaining work, the failed check and its output, and the current verification recipe in `retryScope`. Run `sync`, then generate a full brief. It replaces the original task instructions while retaining the branch, boundaries and frozen criteria. The lead can read the earlier brief at the history path printed in the new one. Never overwrite a sent brief.

The headings and verification labels follow Cursor's `orchestrate` plugin (MIT licence). The structured `Findings:` line is required here even when another tool omits it.
