# Environment

An agent can verify nothing in a repository it cannot start. Each new agent session often begins in a fresh sandbox or clone, so setup must work from nothing, without a person.

## One setup command

Reuse the existing setup script when there is one; otherwise write `scripts/setup` (or the ecosystem's convention, such as an npm `setup` script or a `make setup` target). It installs dependencies from the lockfile, installs Git hooks, copies the environment template when no local file exists, and starts or prepares local services. Make it idempotent: running it twice converges to the same state.

Prove it from a clean checkout: clone the repository into a temporary directory (not a worktree, which shares the owner's `.git/config` that setup may write), run the setup command, then run the verify command. Record the time and output. Remove the temporary checkout afterwards.

## Pins

Commit the lockfile, and pin runtime versions with the ecosystem's file (`.nvmrc`, `.python-version`, `.tool-versions`, `mise.toml`, `rust-toolchain.toml`) or the `engines` and `packageManager` fields.

## Environment variables

List every required variable in a template such as `.env.example`, with safe placeholder values and a comment on where to get a real one. Setup and the verify command should work with placeholder or test values; checks that need real credentials are named and kept out of the default command.

## Agent runtimes

For each agent the repository uses, make its runtime run the setup command:

- **Amp orbs**: `.agents/setup` runs when an orb starts. Load Amp's `orb-setup` skill when it is available and follow it. A project's pre-setup script lives in Amp project settings, outside the repository, so changing it is a shared change.
- **GitHub Copilot coding agent**: `.github/workflows/copilot-setup-steps.yml` with a single job named `copilot-setup-steps`.
- **Codex cloud and other hosted sandboxes**: their setup script field lives in hosted settings, so name the command to paste and treat the change as shared.
- **Claude Code and local agents**: the documented setup command in the root instruction file is enough.

Setup may install a service's CLI, but it must not sign in to the service or call it. [Access](access.md) covers the credentials and services an agent needs after setup.

## Dev containers and sandboxes

A dev container or OS sandbox makes unattended runs safer, but it is heavy and depends on how the team works. Add one only when the owner approves it in the plan. When the repository already has one, check that it runs the setup command and that the verify command passes inside it.
