---
name: making-repos-agent-ready
description: >-
  Assesses how well a repository and its agent runtime support AI coding agents,
  plans ranked fixes, and implements them with proven guardrails, one verify
  command, a lean AGENTS.md, a one-command setup and an evidence bundle for the
  owner to approve. Use when asked to make a repo agent-ready or agent-friendly,
  audit agent readiness, set up AGENTS.md or CLAUDE.md, add agent guardrails,
  hooks or permissions, or give agents a way to verify their own work. Not for
  one failing check, a single CI redesign (use optimize-ci) or writing one ticket.
---

# Making repos agent-ready

Make a repository one where an agent does most of the work, checks it itself, and involves the owner only at three gates: the plan, anything shared or irreversible, and the final evidence. Build checks the agent can run and guardrails it cannot skip; write prose last.

## Choose the mode and authority

Infer the mode from the request and state it before acting.

- **Assess** surveys and writes the checklist. It changes nothing in the repository; write the record only when the owner asks.
- **Plan** assesses, ranks fixes and writes the record. It stops at the plan gate.
- **Implement** plans, then applies the approved fixes on a local branch. Pushing, opening a pull request, hosted settings, settings outside the repository and tracker writes each wait for their gate.

Loading this skill grants no authority to push, change hosted settings or write to a tracker.

## The three gates

1. **Plan approval.** Show the ranked plan and wait for approval before changing files. When the owner approved the work upfront, as in "go ahead and implement it", that approval covers every entry that is reversible and not shared: record it in each such entry's `approval` field and continue without stopping. Upfront approval never covers a shared or irreversible entry, and the full plan then appears in the evidence bundle.
2. **Shared or irreversible changes.** A plan entry with `shared: true` or `reversible: false` waits for its own approval, recorded in the entry's `approval` field. Examples: branch protection, workspace or user agent settings, `.nthplusio-skills/config.json` sections teammates read, hosted setup scripts, tracker writes. Show the exact change, then read the setting back as proof. When the session cannot write it, give the owner the exact steps.
3. **Final evidence.** The owner approves the evidence bundle before you push or open a pull request.

Between gates, make every reversible local change without asking, and list each one in the evidence bundle so the owner can veto it. When a step needs a decision only the owner can make, finish the work that does not depend on it first.

## Companions

Each companion is optional. Load it when installed; otherwise use the named fallback.

| Work | Companion | Fallback |
| --- | --- | --- |
| Turn repeated mistakes into checks | pstack `correct` | [guardrails](references/guardrails.md) |
| Build a verify skill for an app | pstack `create-verification-skill` | [verification](references/verification.md) |
| Trim instruction files | pstack `no-prose` | [instructions](references/instructions.md) |
| Detect the agents in use | `harness-discovery` | the survey's `agents` field |
| Write tracker settings | `configuring-skills` | list the values in the plan |
| File deferred work as tickets | `working-tickets` | keep it in the record |
| Redesign CI | `optimize-ci` | CI gaps stay recommendations |
| Agent runtime setup in Amp | `orb-setup` | [environment](references/environment.md) |
| Decision trail on long runs | pstack `show-me-your-work` | commit messages and the bundle |

## Step 1: Survey

Run the read-only inventory against the target repository, resolving the path relative to this skill:

```bash
python3 <this skill>/scripts/survey.py --root <repository> > <scratch>/survey.json
```

The survey lists instruction files, detected agents, native commands with guessed roles, hooks, CI files and which commands they mention, test layers, setup and environment files, templates, tracker settings, a previous readiness record, and monorepo workspaces with each package's kind and own tooling. Its role guesses are leads. Then clone the repository into a scratch directory outside it, and in that clone run the commands the survey found (setup, verify, test, lint, typecheck), recording exit codes and times, inside a budget of about 15 minutes in total. The clean clone also settles `environment.setup-command` and `flow.worktree`. Running commands there keeps the target unchanged, which Assess mode promises.

Read the hosted facts the survey cannot see (its `not_observed` list) with the access the session already has, following [hosted access](references/hosted-access.md). For each one that a read could not settle, ask the owner now, in one message, for the least-privilege way to read it. Meanwhile, go on with the rest of the survey.

Pick the scopes: `repo`, plus one scope per workspace the survey marks `app` (named by its path). Packages marked `library` inherit the repo scope; name any with `own_tooling` in the assessment, because their checks differ from the root's.

**Complete when** every checklist area has command output, a file or a setting read behind it. Anything still unknown names the failed read and the person who can settle it.

## Step 2: Assess

Read [the checklist](references/checklist.md). Mark every item for the `repo` scope, and the four Verification items for each app scope, as `pass`, `gap`, `unknown` or `n/a`, each with evidence. A hosted fact stays `unknown` only when its read failed and the owner has not yet given access; name the person who can check it.

When `.nthplusio-skills/agent-readiness.json` exists, copy it to scratch before you write anything, keep an item's earlier status unless new evidence changes it, and compare the copy with the new record:

```bash
python3 <this skill>/scripts/record.py diff <scratch copy> <repository>/.nthplusio-skills/agent-readiness.json
```

Name every regression. In Assess mode, report the checklist and stop.

**Complete when** every item has a status and evidence, and regressions are named.

## Step 3: Plan

For each gap, read the area's reference and write one plan entry. Rank entries by impact for effort: a working verify command and setup come first, because every later fix is proven with them. Then the pre-commit hook, the instruction file, guardrails, verification for apps, templates and tracker settings, and hosted settings last.

A plan entry has: `id`, `scope`, `items` (the checklist IDs it closes), `fix` (what changes, in one sentence), `mechanism` (the enforcement ladder rung: `architecture`, `types`, `lint`, `test`, `hook`, `permission`, `setting`, `script`, `template` or `docs`), `reversible`, `shared`, `state` (`planned`), and later `proof`, `approval`, `reason` or `ticket`. A gap you choose not to fix gets an entry with state `deferred` or `dropped` and a reason.

For an instruction-file entry, list in the plan each block of lines to cut and where it goes (deleted, a named check, or a named `docs/` file), so the owner approves the cuts with the plan. Write the record (see [The record](#the-record)) and validate it. Show the owner the plan: each entry in rank order with what it changes, which entries are shared or irreversible, and what stays `unknown`. This is the first gate; in Plan mode, stop here. In Implement mode with upfront approval, mark the reversible, unshared entries `approved` and go on to Step 4.

**Complete when** the owner has approved the plan, or approved the work upfront, and approved entries are marked `approved`.

## Step 4: Implement

Create a local branch. Work through approved entries in rank order, one entry or a tight group per commit:

1. Make the change with the repository's own tools and conventions.
2. For a guardrail, prove it: pass on clean code, fail on a planted violation with a useful message, pass again after removing it. See [guardrails](references/guardrails.md).
3. Run the verify command. Commit with the plan ID in the message.
4. Set the entry's `state` to `done` and its `proof` to the decisive output.

A shared or irreversible entry waits at the second gate; keep going with the others. When an entry turns out wrong or too large, mark it `deferred` with a reason rather than widening the change. Cut the instruction file in its own commit, keeping the table of cut lines from [instructions](references/instructions.md).

**Complete when** every approved entry is `done` with proof, or `deferred` with a reason.

## Step 5: Prove

Rerun setup and verify from a clean checkout of the branch. Reassess the items each fix closed, update the record, validate it, and diff it against the record you wrote at the plan gate. Write the evidence bundle in the order [evidence](references/evidence.md) gives.

**Complete when** every claim in the bundle points to captured output, and everything not run is listed as unverified.

## Step 6: Hand off

Show the owner the bundle. This is the third gate. After approval, push the branch and open a pull request using the repository's template. For deferred work that spans sessions, offer to file tickets through `working-tickets` under the repository's tracker policy; filing waits for approval. Point the owner to the record for the next rerun.

**Complete when** the delivery state is stated plainly: proposed, committed locally, pushed, or opened as a pull request, with what remains and who owns it.

## The record

The record lives at `.nthplusio-skills/agent-readiness.json` in the target repository and is committed with the fixes. This skill owns that file; other files in `.nthplusio-skills/` have other owners.

```json
{
  "schema_version": 1,
  "revision": "<commit assessed>",
  "assessed_at": "2026-12-10",
  "scopes": ["repo", "apps/web"],
  "items": [
    {"id": "validation.verify-command", "scope": "repo", "status": "gap", "evidence": "package.json has lint and test but no command runs both; CI runs them as separate steps"}
  ],
  "plan": [
    {"id": "P1", "scope": "repo", "items": ["validation.verify-command"], "fix": "Add npm run verify composing format:check, lint, typecheck and test", "mechanism": "script", "reversible": true, "shared": false, "state": "planned"}
  ]
}
```

Validate it after every write; the validator names each bad field in one line:

```bash
python3 <this skill>/scripts/record.py validate <repository>/.nthplusio-skills/agent-readiness.json
```

Keep secrets and personal paths out of evidence; quote the decisive line, not a whole log.

## Scope

This skill covers the repository and the setup each detected agent runtime runs. It does not change user-level or workspace-level agent settings, hosted repository settings or trackers without the owner's approval at the second gate, and it does not redesign CI beyond adding the verify command; hand that to `optimize-ci`.
