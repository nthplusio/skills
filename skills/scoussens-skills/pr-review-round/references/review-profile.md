# Repository review profile

The review profile is the `review` and `tracker` sections of the skills config, which `configuring-skills` owns: `.nthplusio-skills/config.json` in the target repository (or the caller's explicit `--config` file of the same shape), under any personal config entry that targets the repository. When `.nthplusio-skills/review.json` still exists, the resolver stops and names `review_config.py migrate`, which moves it into `config.json`; it never reads both. With no profile, use the bundled defaults and read applicable repository instructions and existing setup outputs. Do not run setup just to perform a review. If an explicitly requested profile is missing or invalid, report the configuration error; do not silently review with defaults.

Run `python3 <this skill>/scripts/review_config.py --root <repository> [--config <repository-relative-path>]`. Read the returned guidance, tracker policy, execution policy and applicable references before assessing the diff. The resolver validates file selection, not policy semantics or agent behavior. Save its `revision` in the review evidence inputs; it hashes the profile and all directly referenced files, including defaults. Changed rules invalidate affected reused assessments even when code and ticket evidence are unchanged. Follow links inside those files and refresh their evidence separately; the resolver does not crawl transitive links or live systems. `uncommitted` lists the profile and referenced repository files that Git has no committed copy of (untracked, ignored, added or changed). Other clones and CI review without those changes. It is `null` when Git cannot tell.

## Configuration contract

The file's `schema_version` is required and is `1`; the fields below sit under `sections.review`, except `tracker.policy`, which is the shared `sections.tracker.policy`. `personal_overrides` in the output names each repository value a personal entry changed or cleared, and `personal_settings` every key a personal layer set; name both in any report other people read. `ignored` lists `tracker` keys this copy does not declare yet, which a newer skill added; the review leaves them out rather than stopping. Other omitted fields retain defaults; unknown fields are errors, so a misspelled setting cannot silently change review coverage. Paths are repository-relative files within the target repository, not commands, URLs or paths into another repository. Referenced policy files can link to their authoritative external sources. The profile contains pointers and the round's default work level, not credentials, ticket state, tool commands or per-action permission grants.

- `guidance`: a list of existing setup/configuration or repository-wide guidance files.
- `tracker.policy`: a list of existing policy files. They own ticket identity/link formats, hosted or local access, allowed untracked work, transitions, automation and evidence writeback. Empty means discover from repository instructions; it does not mean tickets are forbidden or required. Explicit no-tracker policy is a valid choice. A failed lookup stays unknown.
- `execution.reviewers`: `auto`, `serial` or `parallel`. Default `auto` uses available, authorized helpers, otherwise separate Standards and Spec passes in the current agent. `serial` does not launch helpers. `parallel` requires verified helper support; if unavailable or prohibited, report the limitation and do not claim parallel/independent coverage. Continue safe serial assessment with that limitation. Read the active harness's saved discovery and current tool inventory only for capabilities needed by this run; a harness name is not a capability guarantee.
- `execution.policy`: a list of existing setup or harness configuration files for reviewer/model selection and execution limits. Prefer those outputs over hard-coded agent products, tool names or models. Verify stale capability facts before relying on them.
- `round.level`: the default work level for `pr-review-round`: `assess`, `review`, `moderate` or `major`. Omitted means the round asks. `round.approvals`: `true` adds approvals, each followed by auto-merge; it requires `review` or higher and defaults to `false`. A request that names a level overrides the default for that round. The level caps writes; it does not authorize dismissals, direct merges or stacked landings.
- `round.policies`: an object mapping a decision kind to `auto`, `ask` or `never`, so a round settles these writes once at its start instead of in a chat message per PR. `auto` lets the round make the write within its level, `ask` needs a yes for that PR first, and `never` refuses it. Kinds: `auto-merge-on-approval` (turn on auto-merge right after the round's own approval; default `auto`), `auto-merge-sweep` (turn on auto-merge for a PR someone already approved at the head the round reviewed, with nothing unresolved in its assessment; default `auto`), `dismiss-bot-review` (dismiss a review bot's review after recording each of its inline findings as fixed or overstated at the head; default `ask`), `dismiss-human-review` (dismiss a person's review after verifying its findings are fixed; default `ask`), `own-pr-landing` (land a PR the user authored or last pushed, which the round cannot approve, when its required checks are green at the reviewed head, a review bot reviewed it, nobody requests changes and the round's assessment there has nothing unresolved; default `ask`) `reapprove-base-only` (approve again a PR whose round approval GitHub dismissed, when the new head adds only clean base merges; default `auto`) and `requeue-flake` (put a PR the merge queue removed for a failing check back in the queue once, when the failing test matches a flake ticket in the `flakes` reference; default `ask`). A `flakes` reference lists one flake per line: the ticket key, such as `INT-123`, and the test names in backticks. The auto-merge kinds and `reapprove-base-only` need approvals for `auto`; every kind needs `review` or higher. `review_config.KINDS` is the registry; unknown kinds or modes are errors. An omitted kind takes the registry default, and the user's answers at the start of a round override the profile.
- `references`: an object keyed by category name. Bundled categories are `conventions`, `data-layer`, `integration`, `security` and `verification`. Each category accepts `mode` and `files`. `extend` adds repository references to the bundled file (the default); `replace` uses only the named files; `disable` excludes that category's optional checklist and accepts no files. A new category requires files and extends the set. `replace` requires at least one file. Modes affect review guidance, not higher-priority repository rules, acceptance criteria, source freshness or action-authority gates.

The resolver returns every enabled category. Read each reference's applicability and select checks from the actual changed behavior, not filenames alone. A documentation-only change does not require a database exercise; a renamed persisted field does even if its path looks like UI code. Record which references applied, which did not and why. A broken required reference is a configuration gap, not a completed review.

## Standing owner rulings

A repository can record owner rulings that hold for every round in a file named by `guidance`, so a round does not ask the same question per PR. For example: "An ADR marked Proposed in a PR is acceptable when the PR links a follow-up that flips it to Accepted." The round applies a matching ruling as a waiver on that decision, with the file and section as its `source`, the owner the file names as `actor` and the ruling's conditions as its `scope`. A ruling cannot waive code verification or unfinished review, and it applies only when the PR meets its stated conditions. It needs no JSON key: the file is already a policy input, so editing the ruling changes the profile revision and invalidates reused assessments.

## Report-writing preferences

Reports default to `speak-clearly` first, then `writing-in-voice`, when each helper is available. Keep repository overrides in a file named by `guidance`, reusing existing setup output where possible; no extra JSON field or checklist category is needed. For example, a repository can state: "For review reports, apply speak-clearly and skip writing-in-voice." It can instead select a declared project voice under the voice skill's rules. Preserve the default order when both passes are enabled. An omitted preference retains defaults; a missing helper does not block a review. Keep personal profiles and samples out of shared guidance. The bundled report-writing reference owns the editing and privacy rules; the resolver validates the guidance pointer, not the prose preference's meaning.

## Example: reuse setup and add repository checks

These are illustrative paths, not requirements. Keep tracker details in the policy your existing setup owns; that policy may describe local files, a hosted tracker or no tracker.

```json
{
  "schema_version": 1,
  "sections": {
    "tracker": {"policy": ["docs/agents/issue-tracker.md"]},
    "review": {
      "guidance": ["docs/agents/domain.md"],
      "execution": {"reviewers": "serial", "policy": []},
      "references": {
        "conventions": {"files": ["CONTRIBUTING.md"]},
        "data-layer": {"mode": "extend", "files": ["docs/review/storage.md"]},
        "integration": {"mode": "replace", "files": ["docs/review/contracts.md"]},
        "accessibility": {"files": ["docs/review/accessibility.md"]}
      }
    }
  }
}
```

## Applying the resolved policy

Repository requirements and acceptance criteria override conflicting bundled heuristics; keep source precedence intact. Defaults cannot invent a mandatory ORM, transaction model, integration transport or deployment process. Report a heuristic as nonblocking unless a documented rule or reproduced consequence supports a blocker. Disabling a checklist never waives an actual acceptance criterion or authorizes an unsafe write.

Read ticket bodies and relevant discussion/owner decisions through the configured mechanism. Confirm a link or local path rather than assuming a universal issue-ID regex. For a documented tracking exception, say "no linked ticket" and assess the agreed PR contract. If neither a ticket nor an agreed contract exists, Spec remains incomplete. Do not turn unavailable tracker access into a pass or require a particular setup skill.

Follow the configured lifecycle's definition of done and automation ownership. A forge merge is not automatically ticket completion. For example, one repository may complete work after development merge, another after production validation. Read back supported state at the configured milestones; flag mismatches without duplicating automation-owned transitions. Tracker writes, follow-up creation and publication still need their own authority. No configured tracker means no invented ticket updates.

Keep Standards and Spec separate under both serial and parallel execution. Give helpers the pinned revisions, complete applicable rules and criterion evidence; without helpers, retain equivalent coverage records for each pass and disclose the lack of independent reviewers. Configuration selects execution, not whether unexamined work can pass.

## Tailoring the review section

`configuring-skills` reads this section when it sets up reviews for a repository. Its own steps cover showing each value's source, choosing the layer, confirming the diff and offering to commit. These are the review-specific parts.

**Discover first.** Read the current settings and the repository's instructions. Follow existing setup outputs for ticket policy, conventions, architecture, verification, automation and agent execution, such as `docs/agents/issue-tracker.md` or `.nthplusio-skills/discovery.json`. Reuse them as pointers. Do not write a second tracker policy or copy harness capabilities into the settings. Inspect the source layout, existing review guidance and CI and test entry points. Summarize the current policies, likely review risks and missing information, and cite the files behind each finding. Keep documented rules, inferred practice and unknowns apart.

**Validate, then ask.** Show the summary. Ask whether it is accurate and whether the owner wants to keep the current settings (or the bundled defaults), customize now, or defer. Recommend one. Keeping preserves existing customizations; a reset is a separate, explicit choice. When customizing, ground each question in a finding or a gap:

- Which failure modes matter most here, such as schema compatibility, integration contracts or authorization, and which checks are noisy?
- Which existing documents govern those checks, and which rules have no home yet? Propose references to reuse and categories to extend. Confirm any replacement, disabled category, new blocking threshold or exception.
- Which discovered lifecycle and execution settings need correction? Put review-bot eligibility, such as size or path limits and required human approvers, in a `guidance` file with its workflow source. Do not add JSON keys for it.
- How far should a round go by default, and which writes may it make without asking? Offer `round.level`, `round.approvals` and each `round.policies` kind with its question and default from `review_config.KINDS`.
- Should reports keep the clarity-then-voice passes? Reuse an answered preference. Do not collect voice samples here.

In an unattended run, keep a proposal with the open choices marked unanswered instead of claiming setup is done. If the owner defers, change nothing; reviews still run on defaults.

**Write references, not rules in JSON.** Extend bundled categories by default. Replace or disable one only on the owner's word. Reuse existing files. Create a repository Markdown file only for a rule with no home, and record in it when the rule applies, the rule and its source, the evidence needed, and what makes a finding blocking. Settings select execution; they never grant launch or write authority.

## Ownership and installation

`pr-review-round` owns this contract, `review_config.py`, the `review` section declaration and the bundled defaults. `configuring-skills` owns `skills_config.py`, the file format and the `tracker` declaration, and writes the config files. Each skill carries identical copies of what it uses, because an installed skill cannot import a sibling skill's folder; the shared-file tests check them. A review works when installed alone, with defaults, even if `configuring-skills` or `harness-discovery` is unavailable. Owners edit the repository's config file and reference files, not the skill copies. Repeated setup preserves owner edits and links to current policy rather than duplicating it.
