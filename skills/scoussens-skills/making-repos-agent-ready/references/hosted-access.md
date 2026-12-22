# Hosted access

Some checklist facts live outside the repository: branch rules, required checks, repository secrets and environments, agent settings at the workspace or user level, hosted setup scripts, and the tracker. Settle each one by reading it. Mark it `unknown` only after a read actually failed, and then ask the owner for the access, as a concrete step. For the services agents use in their daily work, follow [access](access.md) instead.

## Try every read you already have

Use whatever the session already holds: an authenticated CLI (`gh`, `glab`), a connected tool or MCP server for the provider, or the harness's own settings tools. Check authentication with `gh auth status` or `glab auth status`; never print a token.

Prefer endpoints that need the least permission. On GitHub, read rulesets first, because they need only read access:

```bash
gh api repos/<owner>/<repo>/rules/branches/<default-branch>
gh api repos/<owner>/<repo> --jq .permissions
gh api repos/<owner>/<repo>/rulesets/<id>                            # bypass actors for each ruleset
gh api repos/<owner>/<repo>/branches/<default-branch>/protection    # classic; needs admin
```

`.permissions` reports the signed-in person's role, not what the token may read. A GitHub App or integration token can show `admin: true` and still get `403 Resource not accessible by integration` on classic protection, because the app was never granted Administration access. Treat that 403 as a token limit, not proof the person lacks access, and use the ask below.

An empty ruleset list combined with a 403 on classic protection is still `unknown`, not "unprotected". Only an explicit "Branch not protected" response proves that classic protection is absent. On GitLab, `glab api projects/:id/protected_branches` and the project's merge-request approval settings play the same role. For other providers, read their documentation for the equivalent endpoints.

Record what each read returned and which identity made it, such as "rulesets via gh as a user with push access: required check `validate`, no force-push, no required review".

## Ask for access only when a read failed

For each fact that is still `unknown`, ask the owner in one message during Step 1, so the assessment is not blocked twice. Write each ask as an action only the owner can take: say which fact it settles, the exact step, and what happens if they skip it. Offer the least-privilege route first:

1. **They run one read-only command** and share its output, such as the `gh api ... /protection` call above run by an admin.
2. **They sign in** a CLI in the session's terminal (`gh auth login`, `glab auth login`), or connect the provider's integration in the harness. Prefer a fine-grained token scoped to this repository with read-only permissions (on GitHub, "Administration: Read" covers classic protection).
3. **They check the settings page** and tell you what it shows.

Never ask the owner to paste a token or secret into the conversation. When the harness has a secret store, ask them to put the token there and reference it by name.

When the owner has no admin rights either, name who does (from CODEOWNERS, the organization, or the owner's answer). Keep the item `unknown` with that person as the one who can close it.

## Writing hosted settings

Reading a setting never authorizes changing it. Every hosted change is a plan entry with `shared: true`, and it waits for the second gate. Show the exact change before applying it: the ruleset JSON or `gh api` call, or the settings path and the values to set. After an approved write, read the setting back and use that output as the entry's `proof`.

When the session cannot make the write (it lacks permission or a tool), mark the entry `approved`. Give the owner the exact command or settings steps, and keep the entry open until they confirm and you have read the setting back.

## What a pass looks like for branch rules

`guardrails.branch` passes when the default branch blocks force-push and deletion, requires the verify checks with the branch up to date, and requires a review or an equivalent automated gate the owner has chosen. Force-push counts as blocked only when no one who can push can force-push: a `non_fast_forward` rule or classic `allow_force_pushes: false`, and no bypass actor in `always` mode. A required pull request with an `always` bypass for an integration or team still lets that actor force-push, so record it as a gap that names the actor. Record any part that is missing as a gap, with the smallest change that closes it, such as adding `non_fast_forward` or changing the bypass to `pull_request` mode.
