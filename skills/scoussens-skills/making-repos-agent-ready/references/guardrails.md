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

Examples of a planted violation: stage a file containing a fake key such as `AKIA` followed by 16 placeholder capitals; pipe `{"tool_input":{"command":"git push --force"}}` into the guard script and expect exit code 2; add an import that crosses a forbidden boundary. Prove the guard with one payload in each shape its adapters send. The skill's own tests, `evals/test_guard.py`, show the shapes.

Running the guard by hand proves the policy, not the adapter. Prove an adapter in a live session of its agent: ask the agent to run `git branch -D agent-guard-check`, a branch that does not exist, and see it blocked with the guard's message. Never prove an adapter with a command that would do damage if the adapter failed open. When this session is that agent and it loads the adapter from the worktree, do it now. Some agents load project config only from the checkout they started in; an Amp session started in the owner's checkout does not load `.amp/plugins/` from the worktree, so its live check waits until the branch is merged or checked out. For those, and for any other agent, say in the entry's `proof` which adapters were not exercised, keep `guardrails.proven` as `unknown` for them, and give the owner the one-line check to run.

## Layers, in order

Install neutral layers first, because every agent and every person hits them:

1. `.gitignore` entries for secret files, and a secret scan in the pre-commit hook or CI.
2. Pre-commit hook for fast checks (see [validation](validation.md)).
3. CI running the verify command.
4. Hosted protection: required checks and review on the default branch. This is a shared change; it waits for the owner's approval, and without hosted access it stays a recommendation with the exact setting to change.

Then add one agent guard that every agent shares:

5. **The guard script.** Copy [`assets/agent-guard.py`](../assets/agent-guard.py) into the repository, for example `scripts/agent-guard.py`. It holds the whole policy: destructive commands, secret files, protected branches. Change the policy by editing its lists, never inside an adapter. It needs only Python 3. When the repository has no Python and its contributors may not have it, port the same rules and payload handling to the repository's own runtime, then run the guard tests against the port.
6. **One adapter per agent the repository uses.** An adapter is a few lines of checked-in config that call the guard before a tool runs. "Uses" means the survey's `agents` field: config files, or commits that agent authored or co-authored (`Amp-Thread-ID`, `Co-authored-by: Claude`, `Cursor Agent`, and so on). Write adapters only for those agents, and list any other agent as a one-file addition in the plan.

Claude Code, Codex and Gemini CLI block on the guard's exit code 2 and show its stderr to the agent. Cursor and Copilot read a JSON decision on stdout instead, so their adapters pass `--cursor` or `--copilot`; Copilot treats exit 2 as a warning and runs the tool anyway. Check each product's current documentation for the format before writing it, because these formats change.

| Agent | Checked-in file | Adapter |
| --- | --- | --- |
| Claude Code | `.claude/settings.json` | `hooks.PreToolUse` entry with matcher `Bash\|Read\|Grep\|Edit\|MultiEdit\|Write\|NotebookEdit` running `python3 "$CLAUDE_PROJECT_DIR"/scripts/agent-guard.py \|\| exit 2`, so a guard that cannot run blocks instead of allowing. Also put the verify, test, lint and format commands in `permissions.allow`. |
| Cursor | `.cursor/hooks.json` | `{"version": 1, "hooks": {"beforeShellExecution": [...], "beforeReadFile": [...]}}`, each running `python3 scripts/agent-guard.py --cursor`, because Cursor needs JSON on stdout. |
| Codex | `.codex/hooks.json` | `PreToolUse` handler with matcher `^Bash$` running `python3 "$(git rev-parse --show-toplevel)"/scripts/agent-guard.py \|\| exit 2`. Without the matcher, Codex sends `apply_patch` edits as `tool_input.command` and the guard reads patch text as shell. Codex runs hooks from the session's directory and only after the user trusts them with `/hooks`, so tell the owner. |
| GitHub Copilot (CLI and cloud agent) | `.github/hooks/agent-guard.json` | `{"version": 1, "hooks": {"PreToolUse": [{"type": "command", "bash": "python3 scripts/agent-guard.py --copilot"}]}}`. The PascalCase event sends `tool_input`. |
| Gemini CLI | `.gemini/settings.json` | `hooks.BeforeTool` entry running the guard. |
| Amp | `.amp/plugins/agent-guard.ts` | A plugin whose `tool.call` handler runs the guard with `--json` and returns `{action: "reject-and-continue", message}` on any exit but 0. See the sketch below. |

Check that Git tracks each adapter file before you plan it: `git check-ignore -v <file>` prints the rule that decides, and a rule starting with `!` means the file is tracked. A repository that ignores `.claude/*` to keep personal tool state out also ignores `.claude/settings.json`, which Claude Code treats as the team's shared file; personal settings belong in the ignored `.claude/settings.local.json`. Plan the adapter with a `!.claude/settings.json` line after the ignore rule, and ask the owner at the plan gate, because it reverses a choice someone made. Git cannot re-include a file inside an ignored directory, so first rewrite a `.claude/` or `.claude` rule as `.claude/*`, and check the result with `git check-ignore -v` again. When the owner declines, drop the entry and say in the plan that Claude Code runs without the guard.

Amp has no command permission rules in `.amp/settings.json`; its checked-in guard is a project plugin, which Amp loads from `.amp/plugins/` and runs with Bun:

```ts
import type { PluginAPI } from '@ampcode/plugin'

export default function (amp: PluginAPI) {
	amp.on('tool.call', async (event, ctx) => {
		const root = ctx.system.workspaceRoot ? amp.helpers.filePathFromURI(ctx.system.workspaceRoot) : '.'
		const shell = amp.helpers.shellCommandFromToolCall(event)
		const input = event.input as Record<string, unknown>
		const cwd = shell?.dir ?? (typeof input.workdir === 'string' ? input.workdir : root)
		// Send only what the guard reads: file contents in edit calls can exceed the argv size limit.
		const paths = Object.fromEntries(
			['file_path', 'path', 'filePath', 'notebook_path', 'target_file', 'absolute_path', 'glob']
				.filter((key) => typeof input[key] === 'string')
				.map((key) => [key, input[key]]),
		)
		const payload = JSON.stringify({ command: shell?.command, cwd, tool_input: paths })
		try {
			const result = await ctx.$`python3 ${root}/scripts/agent-guard.py --json ${payload}`
			if (result.exitCode === 0) return { action: 'allow' }
			// Exit 2 is a block; any other exit means the guard could not decide, so block rather than fail open.
			const message = result.exitCode === 2
				? result.stderr.trim()
				: `agent-guard could not run (exit ${result.exitCode}): ${result.stderr.trim()}. Install python3 or fix scripts/agent-guard.py.`
			return { action: 'reject-and-continue', message }
		} catch (error) {
			return { action: 'reject-and-continue', message: `agent-guard could not run: ${error}. Install python3 or fix scripts/agent-guard.py.` }
		}
	})
}
```

A guard that cannot run must block, not allow. When `python3` is missing, the shell exits 127, which Claude Code, Codex and Gemini CLI treat as a warning and then run the tool; end their hook command with `|| exit 2` so they block instead. The Amp sketch blocks on any exit but 0, and Cursor blocks when no JSON decision arrives. Copilot runs the tool on any failure, so the hook layers above still matter there. Keep the guard at the path its adapters name, and check it in the verify command. Leave user-level and workspace-level agent settings alone unless the owner approves the change at the shared-change gate.

## Destructive commands to block

`git push --force` and `--force-with-lease` to protected branches, `git reset --hard`, `git clean -f`, `git checkout .`, `git branch -D` and `--delete --force`, remote branch deletes (`git push --delete`, `git push origin :branch`, `--mirror`, `--prune`), `rm -rf` outside the repository's build directories, and database drops or migrations against non-local databases. Block them with a hook or deny rule; a sentence in AGENTS.md is not a block.
