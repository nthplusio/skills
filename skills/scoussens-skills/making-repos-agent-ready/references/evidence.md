# Evidence

The owner approves the result from evidence, not from a description of the work. Every claim in the bundle points to output you captured; anything you did not run is listed as unverified.

## The evidence bundle

Show the owner the bundle in this order. In the pull request, put the same parts under the repository template's sections, as Step 6 says.

1. **Outcome**: one or two sentences on what an agent can now do in this repository that it could not before, and the record's status diff (`record.py diff`). In Assisted and Auto mode, follow it with the plan as approved: each entry in rank order, its state, and which entries still wait for the owner.
2. **Owner's checkout**: the branch it is on and whether its untracked and ignored files match the hashes saved in Step 1, and that the worktree will be removed at hand-off. Name any file that changed.
3. **Commits**: the author identity the commits carry, then one line per commit, with the fix's plan ID, what changed, and why. Name any amended or dropped commits, because their objects stay in the shared Git store until it is pruned.
4. **Guardrail proofs**: for each guardrail, the pass, fail and pass output, trimmed to the lines that show the result. For each access fix, the operation working from a clean home, each refusal it promises, and whether a new session has run it.
5. **Verify from a clean checkout**: the setup and verify commands, their exit codes, and their run times.
6. **Driven evidence**: screenshots, recordings or output from each verify skill run.
7. **Instruction file cuts**: a table of every removed or moved line, with its destination.
8. **Waiting on the owner**: each shared or irreversible fix still pending, with the exact setting or command, and each deferred item with its reason, and its ticket, the offer to file one, or that `tracker.writes` is `never`.
9. **Unverified**: what you could not observe, such as hosted branch protection or an operation no new session has run, and who can check it.

Use the host's way to show files inline (artifacts, attachments, or paths in the pull request). Keep raw logs in files and link them; put only the decisive lines in the bundle.

## Pull request template

A repository's PR template asks future agents for the same evidence. When the repository has none, add one; when it has one, add the missing sections without removing the team's own:

```markdown
## What changed and why

## How it was verified
<!-- Commands run and their result. Screenshots or recordings for visible changes. -->

## Not verified
<!-- What you could not check, and who can. -->
```

## Reviewable checks

Prefer checks that leave something to open: a JUnit or HTML test report, a screenshot directory, a log file. Configure CI to upload them as artifacts when CI already uploads anything; otherwise recommend it in the plan.
