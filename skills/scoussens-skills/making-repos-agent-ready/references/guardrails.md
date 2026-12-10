# Guardrails

A guardrail is a rule the agent cannot skip. Prose and approval prompts are weak guardrails: people approve about 93% of permission prompts, so prompting for every action protects little and slows every task. Prefer controls that fail closed.

When pstack's `correct` skill is installed and the repository has a record of repeated agent mistakes (review comments, reverted commits, corrections in instruction files), load it to turn those mistakes into checks. Otherwise use the ladder below.

## The enforcement ladder

Assume every contributor is an agent that sees only the files it opened, copies the nearest example, and takes the shortest path that compiles. For each rule, use the first rung that can hold it, and record that rung as the plan entry's `mechanism`:

1. **`architecture`**: make the wrong thing impossible to write, such as a module that does not export the internal helper.
2. **`types`**: make the wrong thing fail to compile, such as a branded ID type.
3. **`lint`**: a lint rule or structural test whose error message names the fix: `Import Button from @app/ui, not from @app/ui/internal (see docs/ui.md)`.
4. **`test`**: a test that fails on the violation.
5. **`hook`**, **`permission`**, **`setting`**: block the action itself (a Git or agent hook, an agent deny rule, a hosted setting such as branch protection).
6. **`docs`**: prose, only for judgment calls no check can express.

Run the same check locally and in CI. Put an exception on the offending line with a reason, rather than weakening the rule.

## Prove each guardrail

A guardrail that never triggered is unproven. For each one: run it on clean code and see it pass; plant one violation and see it fail with a useful message; remove the violation and see it pass again. Capture all three outputs for the evidence bundle, and leave no planted violation behind. A check that reads only its input, such as an agent hook script, is proven by one allowed input that exits 0 and one violating input that is blocked.

Examples of a planted violation: stage a file containing a fake key such as `AKIA` followed by 16 placeholder capitals; pipe `{"tool_input":{"command":"git push --force"}}` into an agent hook script and expect exit code 2; add an import that crosses a forbidden boundary.

Some rules only the agent product enforces, such as deny rules in its settings file. Running a script cannot trigger them. Prove them in a live session of that product when you have one. Otherwise, say in the entry's `proof` which rules were not exercised, keep `guardrails.proven` as `unknown`, and name who can run the check.

## Layers, in order

Install neutral layers first, because every agent and every person hits them:

1. `.gitignore` entries for secret files, and a secret scan in the pre-commit hook or CI.
2. Pre-commit hook for fast checks (see [validation](validation.md)).
3. CI running the verify command.
4. Hosted protection: required checks and review on the default branch. This is a shared change; it waits for the owner's approval, and without hosted access it stays a recommendation with the exact setting to change.

Then add agent-specific config only for agents the survey detected (or `harness-discovery` reported). Check each product's current documentation for the file format before writing it.

- **Claude Code**: `.claude/settings.json` with `permissions.deny` for secret reads (for example `Read(./.env)`, `Read(./.env.*)`, `Read(./secrets/**)`) and destructive commands, `permissions.allow` for the repository's verify, test, lint and format commands, and a `PreToolUse` hook that blocks destructive Git commands by exiting with code 2.
- **Amp**: permission rules in the workspace or project settings for the same commands; these live outside the repository, so writing them is a shared change. Inside the repository, rely on the neutral layers.
- **Codex, Cursor, Copilot and others**: use their checked-in rule or permission files when they exist; otherwise rely on the neutral layers and say so.

Leave user-level and workspace-level settings alone unless the owner approves the change at the shared-change gate.

## Destructive commands to block

`git push --force` and `--force-with-lease` to protected branches, `git reset --hard`, `git clean -f`, `git checkout .`, `git branch -D`, `rm -rf` outside the repository's build directories, and database drops or migrations against non-local databases. Block them with a hook or deny rule; a sentence in AGENTS.md is not a block.
