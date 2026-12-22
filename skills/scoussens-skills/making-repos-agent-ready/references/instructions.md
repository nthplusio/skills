# Instruction files

Agent instruction files are read on every task, so every line costs attention and tokens. In a controlled study of AGENTS.md files, LLM-generated files lowered task success slightly and raised cost 20 to 23%; developer-written files raised success about 2 points (not significant) and cost up to 19%. Repository overviews did not help. Keep the root file to what changes behavior.

When pstack's `no-prose` skill is installed, load it for the trimming pass and apply its result here. Otherwise use the sort below.

## Sort every line three ways

Read each instruction file line by line and put each claim in one bucket:

1. **Restates the code or the environment.** A directory tour, the framework name, what `package.json` already says, generic advice ("write clean code", "add tests"). Delete it; the agent finds it by looking.
2. **Could be enforced.** Formatting, import order, banned APIs, layer boundaries, "always run X before committing". Move it to a formatter, linter, type, test or hook through the enforcement ladder in [guardrails](guardrails.md), then delete the line. A rule that stays in prose because no check exists yet becomes a planned fix.
3. **Real judgment the agent needs.** Commands, traps where the code misleads, decisions made outside the repository, rules corrected more than once. Keep it, as short as it can be while staying exact.

Record every cut line with its bucket and destination for the evidence table: `line → deleted (restates package.json)`, `line → lint rule no-restricted-imports`, `line → docs/architecture.md`.

## Shape of the root file

Write the result in this order, and stop when there is nothing true to add:

1. The verify command and the single-test command, exactly as they run.
2. The setup command, if setup is not obvious from the lockfile.
3. Traps: places where the obvious change is wrong, each with the right move.
4. Pointers: one line per `docs/` file or nested instruction file, saying when to read it.
5. Rules that remain judgment calls.

Aim for about 100 lines or fewer. Write the positive instruction ("Import UI primitives from `@app/ui`") rather than only the ban.

## One canonical file

Make `AGENTS.md` canonical when the agents the repository uses read it (Amp, Codex, Cursor, Copilot and others do). Claude Code v2.1.277 and later reads `AGENTS.md` directly, but only when no `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` sits in the working directory or above it ([Claude Code memory docs](https://code.claude.com/docs/en/memory#agents-md)). So add no `CLAUDE.md` for Claude Code. Add a `CLAUDE.md` containing `@AGENTS.md` only when the owner says the team runs older versions or needs lines just for Claude Code; prefer that import to a symlink, which Windows clones check out as a one-line text file. An existing `CLAUDE.md` symlinked to `AGENTS.md` can stay. Never create `AGENTS.md` beside an existing `CLAUDE.md` without folding the content into one file first; after folding, delete the `CLAUDE.md`, or reduce it to `@AGENTS.md` when the owner needs one, because while it holds its own text Claude Code reads it instead of `AGENTS.md`. Note in the plan that a personal `CLAUDE.local.md` also stops Claude Code from reading `AGENTS.md` for that person, unless they set Claude Code's Project instructions setting to `claude-md-and-agents-md`. Put a rule that applies only under one directory in a nested `AGENTS.md` there; some agents load only the root file, so anything universal stays in the root.

## Stale references

Check every command, path, script and tool the files name. Run each command; open each path. For a command that calls an outside service, check only that the tool and subcommand exist, from its help output. The call itself belongs to the Access items, under the ask-first rule in [access](access.md). A reference that does not resolve is a `instructions.fresh` gap, and its fix updates or deletes the line.
