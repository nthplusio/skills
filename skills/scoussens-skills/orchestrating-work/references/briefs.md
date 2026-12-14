# Briefs and handoffs

A worker sees only your brief. It has not read this conversation, cannot ask you a question, and returns one final message. Write the brief so it can start without guessing, and give it the handoff format so the recorder can read what comes back.

When the receiver is a person or the brief is unusually long, the `agent-handoff` skill gives the fuller structure. For an ordinary worker, the parts below are enough.

## What every brief holds, in this order

1. **Who it is and who leads.** "You are a worker in run `<run ID>`. The lead is `<your handle>`." Then how to report: reply to the lead, or simply end with the handoff when you collect it yourself.
2. **The run's goal**, quoted from `plan.goal`, marked as context it does not own.
3. **Its task**: `scopedGoal`, then anything in `brief`, and why the task matters to the goal.
4. **Boundaries**: the repository, the exact starting branch or commit, the branch to push its work to, paths it may change, paths it must leave alone. Say that it does not merge, rebase or open a pull request unless the task sets `openPR`.
5. **Done means**: the task's `acceptance` checks and its `verify` recipe.
6. **Results of earlier tasks it builds on**: the branch and the relevant lines of each handoff, not the whole handoff.
7. **Limits that are real**: a time limit, a spend limit, systems it must not touch. Leave out limits that do not exist.
8. **The handoff format** below, word for word, and the file to save it in: `<workspace>/inbox/<task>.<attempt>.md` when the worker shares your disk, or a path in its own checkout that you fetch. A copy you retype or export from a transcript is not the handoff as written.

Leave out how to do the work. Give the goal, the reasons and the checks, and prescribe steps only where their order matters.

## Worker handoff

Include this in every worker's brief:

```markdown
Your final message is your handoff; the lead reads nothing else. Use exactly these headings, each on its own line with its value on the next line.

## Status
success | partial | blocked

## Branch
`<the branch you pushed>` or (no branch)

## What I did
- <summary, by file where that helps>

## Verification
live-ui-verified | unit-test-verified | type-check-only | not-verified

## Notes
- <assumptions, surprises, decisions you made, anything that broke, your view of how the task was scoped>

## Suggested follow-ups
- <tasks the lead should consider>
```

The verification labels say what evidence exists for the change itself:

- `live-ui-verified`: you ran the real program and saw the behavior.
- `unit-test-verified`: a test that exercises the changed code passes.
- `type-check-only`: it builds or type-checks; nothing exercised the change.
- `not-verified`: nothing checked it, or the environment stopped you.

The recorder takes a value only when the line under its heading is exactly one allowed value. A template line left in place, such as `success | partial | blocked`, or two different values under one heading make the handoff unreadable, and you ask the worker to resend it.

## Verifier brief and handoff

A verifier's brief adds the target task's `scopedGoal`, `acceptance` and `verify` word for word, the exact branch or commit to check, and these rules:

- Run the code. Reading the diff is not a check.
- Do not change the target's source files. Commit only your own scripts and notes.
- If the environment stops you, report `verifier-blocked`. Do not report a weaker pass for a check you could not run.

Do not tell a verifier what you expect it to find. Its handoff:

```markdown
## Verification
live-ui-verified | unit-test-verified | type-check-only | verifier-blocked | verifier-failed

## Target
`<task name>` at `<branch or commit>`

## What I ran
- <command or step> -> <what happened>

## Findings
- <each acceptance check>: met | not met, with the evidence
- <other findings, most serious first>

## Notes
- <flaky tests, nearby problems, suggested follow-ups>
```

`verifier-failed` means the check ran and the change does not do what the task asked. Quote the failing check and its output so the worker can act on it. The first word under `## Target` must be the name of the task it checks; when it names another, the recorder discards the verdict. A final check's `## Target` names the integration branch and is not checked. The recorder reads `not-verified` from a verifier as `verifier-blocked`.

## Second-level lead

Brief it as a worker whose task is to run this skill on one slice: give it the slice's goal, boundaries and acceptance checks, not a plan. Tell it that it is at depth 2, so its own `init` takes `--depth 2`, and that it reports with the worker handoff, with `## Verification` holding the strongest label its slice's evidence supports.

## Follow-up after a failed check

Send the worker the task name, the failed check quoted from the verifier's handoff with its output, and the branch to keep working on. Ask for the same handoff format again. Do not restate the whole brief.

The handoff headings and verification labels follow Cursor's `orchestrate` plugin (MIT licence), so handoffs written under either tool read the same way.
