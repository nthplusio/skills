---
name: making-repos-agent-ready
description: >-
  Assesses how well a repository supports AI coding agents, plans ranked fixes,
  and implements them with proven agent-neutral guardrails, one verify command,
  a lean AGENTS.md, a one-command setup and an evidence bundle for the owner to
  approve. Runs in Plan (report only), Assisted (owner picks fixes) or Auto mode. Use when asked to make a repo agent-ready or agent-friendly,
  audit agent readiness, set up AGENTS.md or CLAUDE.md, add agent guardrails,
  hooks or permissions, give agents a way to verify their own work, or find CLIs,
  credentials and services that look available to agents but fail in new sessions.
  Not for one failing check, a single CI redesign (use optimize-ci) or writing one ticket.
metadata:
  needs: terms, delegates.launch, delegates.workspace_model
---

# Making repos agent-ready

Make a repository one where an agent does most of the work, checks it itself, and involves the owner only at three gates: the plan, anything shared or irreversible, and the final evidence. Build checks the agent can run and guardrails it cannot skip; write prose last.

## Choose the mode and authority

Use the mode the owner names. Otherwise infer it from the request, and state it before acting. When the request is unclear, use Plan.

- **Plan** shows what the skill would do. It runs Steps 1 to 3 and changes nothing in the repository: the record goes to scratch and the plan goes to the owner. When the owner asks to keep the record, commit it on a branch in a worktree as Step 4 does, never in the owner's checkout. Requests like "how agent-friendly is this?" or "just tell me" mean Plan.
- **Assisted** runs Steps 1 to 3, then asks the owner which plan entries to implement. It implements only those entries, then proves them and presents the evidence (Steps 4 to 6). Requests like "make this repo agent-ready" or "fix our AGENTS.md", which approve no plan, mean Assisted.
- **Auto** runs every step without stopping at the plan gate. It implements each reversible, unshared entry, verifies them, and presents the evidence with the full plan. Requests like "go ahead and implement it" or "I don't need to see the plan" mean Auto.

In every mode, shared or irreversible entries wait for their own approval (gate 2), and pushing or opening a pull request waits for the final evidence (gate 3). Loading this skill grants no authority to push, change hosted settings or write to a tracker.

## The three gates

1. **Plan approval.** In Plan mode, the skill stops here. In Assisted mode, show the ranked plan and ask which entries to implement; the owner can pick entries by ID, say "all", or say "none". In Auto mode, the request is the approval for every reversible, unshared entry. Record the approval in each chosen entry's `approval` field. Auto never approves a shared or irreversible entry, and its evidence bundle shows the full plan.
2. **Shared or irreversible changes.** A plan entry with `shared: true` or `reversible: false` waits for its own approval, recorded in the entry's `approval` field. Examples: branch protection, workspace or user agent settings, `.nthplusio-skills/config.json` sections teammates read, hosted setup scripts, creating or storing a credential, tracker writes. Show the exact change, then read the setting back as proof. When the session cannot write it, give the owner the exact steps.
3. **Final evidence.** The owner approves the evidence bundle before you push or open a pull request.

Between gates, make the approved entries' reversible local changes without asking, and list each one in the evidence bundle so the owner can veto it. When a step needs a decision only the owner can make, finish the work that does not depend on it first.

## Companions

Each companion is optional. Load it when installed; otherwise use the named fallback.

| Work | Companion | Fallback |
| --- | --- | --- |
| Turn repeated mistakes into checks | pstack `correct` | [guardrails](references/guardrails.md) |
| Build a verify skill for an app | pstack `create-verification-skill` | [verification](references/verification.md) |
| Trim instruction files | pstack `no-prose` | [instructions](references/instructions.md) |
| Detect the agents in use | `harness-discovery` | the survey's `agents` field |
| Start a new session to prove access | `harness-discovery` | give the owner the command to run |
| Write tracker settings | `configuring-skills` | list the values in the plan |
| File deferred work as tickets | `working-tickets` | keep it in the record |
| Redesign CI | `optimize-ci` | CI gaps stay recommendations |
| Agent runtime setup in Amp | `orb-setup` | [environment](references/environment.md) |
| Decision trail on long runs | pstack `show-me-your-work` | commit messages and the bundle |

## Step 1: Survey

First save the owner's checkout as it is: its branch, `git status --porcelain --ignored`, and the hashes of its untracked and ignored files outside dependency and build directories such as `node_modules/`. Never print a secret file such as `.env`: record its name, whether Git ignores it and its hash, never its contents. Every later step leaves that checkout alone; the record and all other writes go to scratch or to the worktree in Step 4. Scratch is a directory outside the repository, or the scratch folder the harness names when it has one, such as `.amp/in/orb-backup/` in an Amp orb. When scratch sits inside the checkout, confirm Git ignores it (`git check-ignore`) and leave its files out of the saved status comparison.

Run the read-only inventory against the owner's checkout, resolving the path relative to this skill. It only reads, and it must see untracked files such as an unignored `.env`, which a clone lacks:

```bash
python3 <this skill>/scripts/survey.py --root <repository> > <scratch>/survey.json
```

The survey lists instruction files, the agents the repository uses (from their config files and from commit authors and trailers), native commands with guessed roles, hooks and their named jobs, CI files and which commands and hook jobs they run, test layers, setup and environment files, templates, tracker settings, a previous readiness record, and monorepo packages (from JS or uv workspaces, or by convention under `apps/` and `services/`) with each one's kind, manifests, lockfiles and own tooling. Its role guesses are leads. Before you run a setup or resume script, read it for calls to outside services, and apply the ask-first rule in [access](references/access.md) to them. Then clone the repository into a scratch directory outside it, and in that clone run the commands the survey found (setup, verify, test, lint, typecheck), recording exit codes and times, inside a budget of about 15 minutes in total. When the verify command alone would run past the budget, run its parts one at a time with the fastest first, stop at the budget, and record each part's time. Mark `validation.fast` a `gap` with the measured times, and mark checks you did not reach `unknown`, never `pass`. When the verify command fails before it runs any check, such as a hook filter that finds nothing to run, mark `validation.verify-command` a `gap` with that output, then run the checks it wraps directly so the other items still get evidence. The clean clone also settles `environment.setup-command` and `flow.worktree`. Running commands there keeps the target unchanged, which every mode needs. When the checkout has uncommitted changes, assess `HEAD`, because the worktree in Step 4 starts from it, and list the uncommitted files as unverified.

Read the hosted facts the survey cannot see (its `not_observed` list) with the access the session already has, following [hosted access](references/hosted-access.md). For each one that a read could not settle, ask the owner now, in one message, for the least-privilege way to read it. Meanwhile, go on with the rest of the survey.

List the operations the repository expects of agents through outside tools and services, and try each one as [access](references/access.md) describes. Make read-only calls outside production with the access the session already has. Ask once, in the same message as the hosted facts, before a call that reaches production, opens a shell on a running service, touches a customer's system or writes anything. The repository's own stricter rules win.

Pick the scopes: `repo`, plus one scope per workspace the survey marks `app` (named by its path). Packages marked `library` inherit the repo scope; name any with `own_tooling` in the assessment, because their checks differ from the root's. Folders marked `other`, such as database init scripts, get no scope.

**Complete when** every checklist area has command output, a file or a setting read behind it. Anything still unknown names the failed read and the person who can settle it.

## Step 2: Assess

Read [the checklist](references/checklist.md). Mark every item for the `repo` scope, and the four Verification items for each app scope, as `pass`, `gap`, `unknown` or `n/a`, each with evidence. A hosted fact stays `unknown` only when its read failed and the owner has not yet given access; name the person who can check it.

When `.nthplusio-skills/agent-readiness.json` exists, copy it to scratch before you write anything, keep an item's earlier status unless new evidence changes it, copy ticket links from the last readiness pull request's body into the scratch copy's matching plan entries and carry each `ticket` forward to the same entry when Step 3 writes the new plan, and compare the copy with the new record:

```bash
python3 <this skill>/scripts/record.py diff <scratch copy> <scratch>/agent-readiness.json
```

Name every regression.

**Complete when** every item has a status and evidence, and regressions are named.

## Step 3: Plan

For each gap, read the area's reference and write one plan entry. Rank entries by impact for effort: a working verify command and setup come first, because every later fix is proven with them. Then the pre-commit hook, the instruction file, guardrails, verification for apps, access, templates and tracker settings, and hosted settings last.

A plan entry has: `id`, `scope`, `items` (the checklist IDs it closes), `fix` (what changes, in one sentence), `mechanism` (the enforcement ladder rung: `architecture`, `types`, `lint`, `test`, `hook`, `permission`, `setting`, `script`, `template` or `docs`), `reversible`, `shared`, `state` (`planned`), and later `proof`, `approval`, `reason` or `ticket`. A gap you choose not to fix gets an entry with state `deferred` or `dropped` and a reason.

For an instruction-file entry, list in the plan each block of lines to cut and where it goes (deleted, a named check, or a named `docs/` file), so the owner approves the cuts with the plan. For guardrail entries, plan the shared guard and one adapter for each agent the survey's `agents` field lists, as [guardrails](references/guardrails.md) describes. Never plan config for only the agent running this session.

Write the record (see [The record](#the-record)) to `<scratch>/agent-readiness.json` in every mode, and validate it. Show the owner the checklist and the plan: each entry in rank order with what it changes, which entries are shared or irreversible, and what stays `unknown`. This is the first gate:

- **Plan**: stop here and report.
- **Assisted**: ask which entries to implement, mark those `approved`, and go on to Step 4.
- **Auto**: mark every reversible, unshared entry `approved` and go on to Step 4 without stopping.

**Complete when** the plan is shown, and in Assisted or Auto mode the chosen entries are marked `approved`.

## Step 4: Implement

Work in a separate Git worktree on a new local branch (`git worktree add <scratch>/work -b <branch>`), never in the owner's checkout. Installs and planted violations then touch only the worktree, and the owner's checkout keeps its branch and its untracked and ignored files, such as `.env`. The first change in the worktree is copying the scratch record to `.nthplusio-skills/agent-readiness.json`. From then on that worktree file is the record you update and validate; leave the scratch copy untouched as the plan-gate baseline for Step 5. Never delete, move or overwrite a file the owner had before the run. A worktree shares `.git/config` with the owner's checkout, so `git config` there changes the owner's settings too; pass a setting for one command instead (`git -c core.hooksPath=.githooks commit ...`), and run the setup command in a scratch clone of the branch, never in the worktree. Work through approved entries in rank order, one entry or a tight group per commit:

1. Make the change with the repository's own tools and conventions.
2. For a guardrail, prove it: pass on clean code, fail on a planted violation with a useful message, pass again after removing it. See [guardrails](references/guardrails.md).
3. For an access fix, prove that it works from a clean home and refuses what it should. See [access](references/access.md).
4. Run the verify command. Commit with the plan ID in the message.
5. Set the entry's `state` to `done` and its `proof` to the decisive output.

A shared or irreversible entry waits at the second gate; keep going with the others. When an entry turns out wrong or too large, mark it `deferred` with a reason rather than widening the change. Cut the instruction file in its own commit, keeping the table of cut lines from [instructions](references/instructions.md).

**Complete when** every approved entry is `done` with proof, or `deferred` with a reason, and the owner's checkout matches the status and hashes saved in Step 1: same branch, same untracked and ignored files. Report any difference in the bundle.

## Step 5: Prove

Rerun setup and verify in a fresh clone of the branch. Run each access fix in a new session when the harness can start one on the branch; otherwise mark `access.works-fresh` `unknown` if the operation works here, and keep it a `gap` if it still fails. Reassess the items each fix closed, update the record, validate it, and diff it against the record you wrote at the plan gate. Write the evidence bundle in the order [evidence](references/evidence.md) gives.

**Complete when** every claim in the bundle points to captured output, and everything not run is listed as unverified.

## Step 6: Hand off

Show the owner the bundle. This is the third gate. In the same ask, unless `tracker.writes` is `never`, offer to file tickets for deferred work that spans sessions, through `working-tickets` under the repository's tracker policy. After approval, file the approved tickets first, write each link to its plan entry's `ticket` field, validate the record and commit it, so the pushed branch already carries the links; list that commit with the others in the pull request body. A ticket filed after the push goes in the pull request body instead. Then push the branch and open a pull request. Write its body in the repository's pull request template and put the bundle under the template's sections, or the nearest ones when its headings differ: outcome and commits under what changed, proofs, verify runs, driven evidence and cuts under how it was verified, and items waiting on the owner and unverified items under what was not verified. Leave the owner's checkout out of the body, because it describes the owner's machine. Use the bundle's own order only when the repository has no template. Then run `git worktree remove <scratch>/work` so the owner can check the branch out. When the owner keeps the branch local, remove the worktree all the same and name the branch. Point the owner to the record for the next rerun.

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

Validate it after every write: the scratch copy until Step 4, then the worktree copy. The validator names each bad field in one line, and on success prints the status counts. Quote those counts to the owner rather than counting by hand:

```bash
python3 <this skill>/scripts/record.py validate <record>
```

Keep secrets and personal paths out of evidence; quote the decisive line, not a whole log.

## Scope

This skill covers the repository and the checked-in config of every agent the repository uses. It stays agent-neutral: policy lives in repository files every agent and person hits, and per-agent files are thin adapters to them. It does not change user-level or workspace-level agent settings, hosted repository settings or trackers without the owner's approval at the second gate, and it does not redesign CI beyond adding the verify command; hand that to `optimize-ci`.
