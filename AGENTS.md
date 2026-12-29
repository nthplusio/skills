# nthplusio/skills

A skills.sh pack and Claude Code plugin marketplace. Each skill under `skills/scoussens-skills/<name>/` installs as one directory.

## All skills share one vocabulary

When adding or changing a skill, describe the workflow in the pack's terms, such as `owner` and `helper`. Declare the harness capabilities it uses in `metadata.needs`. Use `harness-discovery` to resolve the current harness's terms, capabilities and adapters. Keep native tool names, hook events and invocation details in the adapter, outside the shared workflow. If a mapping is missing, check the live tools and report the gap rather than assuming another harness's behavior.

Read settings through the `configuring-skills` resolver. Reuse existing sections before declaring new ones. Discovery tells a skill what the harness can do; shared configuration tells it which choices to make.

## Commands

- Setup from a fresh clone: `bash .agents/setup` (installs locked dependencies and the pre-commit hook).
- Verify before you hand work back: `npm run verify` (validator, distribution contracts, every skill's tests). Share the JSON result it prints. Reuse a passing run only for the same clean commit and environment; still run independent acceptance checks.
- One skill's tests: `python3 -B -m unittest discover -s skills/scoussens-skills/<skill>/evals`.
- After changing what a skill tells agents to do, run its trials if it has `evals/trials.py`: `python3 scripts/trial.py prepare --out /tmp/trial --skill <skill>`, then follow `distribution/agent-evaluation.md`.
- Fast checks only: `npm run validate` (under a second; the pre-commit hook runs it with `npm run check:private`).
- After adding, renaming or describing a skill: `npm run distribution:sync`, then commit the regenerated `README.md`, `.claude-plugin/*.json` and `agents/openai.yaml` files.

`check:builder`, `check:upstream-pins` and `check:installed` fetch packages or upstream sources; run them when you change packaging or pinned upstreams. `test:plugins` calls the `claude` CLI; when it is a stub, use the fallback in `docs/installation.md`.

## Traps

- A `description` containing `": "` parses as a YAML mapping, and the pack builder silently drops the skill. Introduce trigger phrases with a dash; `npm run validate` catches it.
- `scripts/agent-guard.py` blocks destructive Git commands and secret-file reads for Amp, Claude Code and Cursor through `.amp/plugins/`, `.claude/settings.json` and `.cursor/hooks.json`. It is a copy of `making-repos-agent-ready/assets/agent-guard.py`; change the asset, copy it over, and the distribution tests check they match.
- Links in a skill must stay inside its own directory. To share a file, copy it and add a test that the copies match; `configuring-skills` owns `scripts/skills_config.py` and `config/tracker.section.json`, and its tests fail on a stale copy.
- `scripts/tests/distribution.test.mjs` hard-codes skill counts; raise them when you add a skill.
- `npm run build:distribution` reads only Git-tracked files: stage new files first.
- Never commit names of employers, clients, people or private trackers; `npm run check:private` scans for them when `.private-terms` or `PRIVATE_TERMS` is set.
- Keep `__pycache__/` and other binaries out of skill folders; the builder omits them.

## Where things are

- Skill layout, validation and adding a skill: `README.md` (Layout, Adding a skill, Validation).
- Writing descriptions that trigger: `docs/writing-good-descriptions.md`.
- Review references and portability checks: `docs/review/`, configured in `.nthplusio-skills/config.json`.
- Requirements and plans: `docs/plans/` (start from `docs/plans/TEMPLATE.md`); tracker policy in `docs/agents/issue-tracker.md`.
- Packaging contract and agent evals: `distribution/README.md`, `distribution/agent-evaluation.md`.
- Agent readiness record: `.nthplusio-skills/agent-readiness.json`, owned by `making-repos-agent-ready`.

## Working rules

- One logical change per commit, with a conventional subject such as `feat(<skill>): …`.
- Fill in the pull request template's verification sections with the commands you ran and their output.
