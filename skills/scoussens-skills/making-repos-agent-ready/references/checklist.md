# Readiness checklist

Each item has a fixed ID, so a rerun compares like with like. `scripts/record.py` reads the IDs from the bold code spans in this file; add or rename an item here and nowhere else.

Mark each item `pass`, `gap`, `unknown` or `n/a` for each scope, with evidence: a file and line, a command with its observed output, or a setting you read. A name in the survey is a lead, not evidence; run the command before you mark it `pass`. Use `unknown` only after a read failed or a check could not run, and say what access would settle it and who has that access. A check that exists but needs credentials or services the session lacks, such as a drive surface behind a private developer profile, is `unknown`, not `pass`. The `repo` scope gets every item, including the four Verification items for the repository as a whole; an app scope gets only the four Verification items. Use `n/a` only for Verification items in a scope with nothing to run or drive, and for Access items when the repository asks agents to use nothing outside its own code.

## Instructions

Read [instructions](instructions.md) before planning fixes in this area.

- **`instructions.canonical`** One root instruction file is canonical, normally `AGENTS.md`. Other agent files (`CLAUDE.md`, `GEMINI.md`, Copilot instructions) are absent where the agent reads `AGENTS.md` itself, or are a symlink or one-line import of it, never diverging copies.
- **`instructions.lean`** The root file is about 100 lines or fewer and holds only what an agent cannot find by looking: commands, traps where the code misleads, decisions made outside the repository, and rules corrected more than once. No repository overview, no style rules a formatter or linter owns.
- **`instructions.commands`** The root file names the verify command and the single-test command near the top, and both commands work exactly as written.
- **`instructions.map`** Longer material lives in `docs/` or path-scoped files, and the root file points to it. Nested instruction files exist only where rules differ from the root.
- **`instructions.fresh`** Every command, path and tool the instruction files name exists. A stale command counts as a gap. For a command that calls an outside service, help output showing that the tool and subcommand exist is enough evidence here; do not make the call. Whether it works belongs to the Access items.

## Guardrails

Read [guardrails](guardrails.md) before planning fixes in this area.

- **`guardrails.secrets`** Secret files are ignored by Git, no real secret is tracked, and the shared agent guard blocks reading them for every agent the repository uses.
- **`guardrails.destructive`** Destructive commands (force-push, `reset --hard`, `clean -f`, dropping databases) are blocked by the shared agent guard, wired into every agent the repository uses through a checked-in adapter, not only by prose.
- **`guardrails.allowlist`** The repository's safe, frequent commands (verify, test, lint, format) are pre-allowed for every agent the repository uses whose product supports an allowlist, so routine work raises no approval prompt.
- **`guardrails.invariants`** Each rule the repository must never break (layer boundaries, generated files, migrations) is enforced by a check whose failure message names the fix. Rules that live only in prose count as a gap.
- **`guardrails.branch`** The default branch blocks force-push and deletion for everyone who can push, including bypass actors, requires the verify checks, and requires a review or an owner-chosen automated gate before merge. Read it as [hosted access](hosted-access.md) describes before you mark it `unknown`.
- **`guardrails.proven`** Every guardrail above has been seen to fail on a violation. A hook or rule never triggered counts as `unknown`. When the guardrails above are missing, mark this `gap` and let the plan entry that adds them close it too.

## Validation

Read [validation](validation.md) before planning fixes in this area.

- **`validation.verify-command`** One command runs every fast deterministic check (format, lint, typecheck, unit tests) and exits non-zero on any failure. Mark it `pass` only when the command runs those checks in a clean checkout after the setup command; a command that exits 127 because its tools are not installed is still a `gap`.
- **`validation.single-test`** A documented command runs one test file or one test by name.
- **`validation.fast`** The verify command finishes in about five minutes or less on a warm checkout. Record the measured time.
- **`validation.pre-commit`** A pre-commit hook runs the fast checks on changed files, so the agent sees failures in seconds, not after CI.
- **`validation.actionable-errors`** Failures name the file and line and, for custom checks, the fix. Output is short enough to read: no thousands of lines of noise on a single failure.
- **`validation.ci-parity`** CI runs the same verify command, not a different set of checks.

## Verification

Read [verification](verification.md) before planning fixes in this area.

- **`verification.agent-runnable`** An agent can prove a behavior change end to end without a person: a test, a script, or a harness it runs itself and reads the result of.
- **`verification.drive-surface`** For a scope with a UI, CLI or API, a project-local verify skill or script starts the surface, drives it and captures evidence (screenshots, output, responses). `n/a` for libraries.
- **`verification.observable`** The running app writes logs or errors the agent can read locally, so a failed check can be diagnosed without a person.
- **`verification.isolated`** Checks run against test data or a local instance, never shared production or staging state.

## Planning and tracking

Read [planning and tracking](planning-tracking.md) before planning fixes in this area.

- **`planning.tracker-config`** The `tracker` section of `.nthplusio-skills/config.json` names the tracker kind and its policy files, or the repository's instructions name them unambiguously.
- **`planning.ticket-template`** The ticket template asks for the problem, acceptance criteria, and how to verify.
- **`planning.decisions`** Decisions an agent needs and cannot infer from code (architecture choices, rejected approaches) are recorded in files the instructions point to.

## Implementation flow

- **`flow.worktree`** Setup and verify work in a fresh Git worktree or clone, with no hidden state from the main checkout.
- **`flow.parallel-safe`** Two checkouts can run verify at the same time: no fixed ports, shared temp paths or shared databases that collide.
- **`flow.small-commits`** Recent history shows small, focused commits with descriptive messages, or the instructions ask for them.

## Environment

Read [environment](environment.md) before planning fixes in this area.

- **`environment.setup-command`** One documented command installs dependencies and prepares local services from a clean checkout, and it succeeds when run.
- **`environment.pinned`** Tool and runtime versions are pinned (lockfile plus a version file or `engines`/`packageManager`).
- **`environment.agent-runtime`** Each agent the repository uses has a runtime that can set the repository up without manual steps, such as Amp's `.agents/setup` or Copilot's setup workflow.
- **`environment.env-template`** Required environment variables are listed in a template with safe placeholder values, and setup works with test credentials.

## Access

Read [access](access.md) before trying an operation or planning fixes in this area. An operation is one thing the repository expects an agent to do through an outside tool or service, such as reading staging logs. Each item takes the status of its worst operation; only `access.works-fresh` depends on running it.

- **`access.works-fresh`** Every operation the repository expects of an agent succeeds in a new session, in each environment its agents use, with only committed files and named stored credentials. An installed CLI, a present token or a passing login check is not evidence; run the operation itself.
- **`access.limits`** For each operation, the docs say what its credential can reach, which uses need approval, and whether the credential enforces that or only a written rule does. No command defaults to production, and no setup or resume script signs in to a service.
- **`access.documented`** The instruction files name the command to use. A runbook names each credential, where it is stored, who owns it, how to revoke it, and the likely failure with its fix.

## Evidence

Read [evidence](evidence.md) before planning fixes in this area.

- **`evidence.pr-template`** The pull request template asks for the commands run, their output, screenshots or recordings for visible changes, and what is not verified.
- **`evidence.reviewable`** Checks leave artifacts a reviewer can open (test reports, screenshots, logs) instead of only a pass or fail line.
