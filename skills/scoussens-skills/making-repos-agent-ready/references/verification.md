# Verification

Validation shows the code is consistent; verification shows the change works for a user. Agents mark features done after unit tests or a single `curl` call when the feature does not work end to end, and adding a harness the agent drives itself fixes much of that.

## What every repository gets

Every repository gets the verify command from [validation](validation.md). A library with good tests needs nothing more: mark `verification.drive-surface` as `n/a`.

## What an app gets

A scope with a UI, CLI or API also gets a project-local verify skill. When pstack's `create-verification-skill` is installed, load it and let it build the skill; then run the result and record its evidence. Otherwise build a minimal one yourself.

Interview the repository, not the owner, for five facts: the **surface** (UI, CLI, API), how to **run** it locally, how to **drive** it (`agent-browser` or Playwright for a UI, the binary for a CLI, `curl` or a test client for an API), how to **observe** it (logs, screenshots, responses), and how to **isolate** it (ports, test data, temporary directories).

Write `.agents/skills/verify-<app>/SKILL.md` (or the project skill directory of an agent the repository uses) with these sections:

1. **Launch**: the exact commands, with a port and data directory that two checkouts cannot share.
2. **Doctor**: one read-only check that the running instance is worth driving, such as a health endpoint or a `--version` call.
3. **Drive**: one or two core journeys, written as steps and the expected result of each.
4. **Evidence**: where to save screenshots, output or responses, and what to show a reviewer.
5. **Cleanup**: how to stop processes and remove temporary data.

A verify skill that was never run is a draft. Run every section once, capture the evidence, and fix the skill until it passes on the unchanged app. Never weaken a journey to make it pass. Point to pstack's `maintain-verification-skill` for upkeep when it is installed.

## Observability for the agent

The agent must be able to read why a check failed. Make the app write errors and logs to the terminal or a file under the checkout, not only to a hosted service. A request ID or a structured log line the agent can search beats a dashboard it cannot open.

## Isolation

Verification uses local instances and test data. Never point an agent's checks at production, and treat shared staging as a shared change that needs approval. Use test credentials with spending limits for any external service the checks call.
