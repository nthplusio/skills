# Reporting the round

Produce exactly one report artifact, the HTML page `render_round.py` writes, delivered at the authorized
destination. Refresh that same page when reconciling the round; do not create a
parallel document or second report artifact. Accompany it with a brief chat or
terminal summary that links to the page. Retained JSON is supporting evidence,
not another report. Build the page and summary from `round_report.py`'s JSON,
not from memory — by report time the merged PRs have left `queue.py`'s list and
the bodies you posted are hundreds of lines back.

For assessment-only rounds, add the locally verified verdicts as **proposed,
not posted**, with their head SHA and assessment time. Keep those separate from
the API's submitted review bodies and timestamps. A proposed approval is not
an approval on GitHub.

`round_report.py` bounds the round from the ledger's previous `ended_at`. A
fixed clock window is wrong in both directions: too wide and it reports PRs that
landed before the round opened, too narrow and it drops a long round's earliest
merges.

When `authority.json` lists `personal_overrides` or `personal_settings`, name
them near the top of the page and in the summary: for an override, the value
used and the repository's committed value; for another personal setting, the
value used. A teammate reading the report would otherwise assume the repository's
settings governed the round.

## Terminal summary

`render_round.py --out-dir` writes this summary as `summary.md`; paste it. The shape below is what it produces. Group by outcome, because that is the question being asked. Lead with what
landed. One line per PR naming the *finding* — "silently reverts the
shared-config consolidation" is information; "12 files changed" is not.

```markdown
## Merged — N
| PR | Reviewed | What |
| [#NNNN](url) | 16:04 | one-line statement |

## Queued, not landed — N
- **[#NNNN](url)** (16:12) — approved; in the merge queue, not yet on <base>.

## Approved, on the author — N
- **[#NNNN](url)** (16:19) — approved; needs a base merge (conflicting).

## Changes requested — N
(most consequential finding first, not PR order)
- **[#NNNN](url)** (16:31) — one-line statement of the actual defect.
```

Link every PR number and give every row the time its review was submitted;
`round_report.py` returns both as `url` and `reviewed_at`. Terminal clients make
markdown links clickable, so a linked number costs nothing.

**Say plainly what is queued versus merged.** A PR in a merge queue has not
landed. Use the returned `queue_state`: `queued` means an observed
`mergeQueueEntry`, `not_queued` means observed absence, and `unknown` means the
query failed, was unavailable, or saw a different head. `CLEAN` and auto-merge
do not prove membership. Report a PR with auto-merge on as **Auto-merge on · not
merged**, the expected state after an approval, and confirm merges later. Keep approved-but-not-queued and queue-unknown rows
separate from queued rows. Conflicted and closed PRs are not merged.

## Waiting on you

Owner and evidence decisions are asked in one batch, never one chat message at a time. `round_report.py` prints them on stderr under **WAITING ON YOU**, `ledger.py waiting --assessments <f>` prints them on demand, and `render_round.py` adds a **Waiting on you** section above the PR rows. A decision whose `owner_login` is not the round's login (`reviewer` in the round JSON) goes under **Waiting on someone else** instead, with who owes it and no answer forms; set `owner_login` to the author when the author owes evidence such as screenshots or a test run. Each line is one decision key with every PR it gates, the question, the round's recommendation and the short answer forms:

```text
adr:183 · #3614, #3616, #3620 · Product owner: Accept ADR 183, which this PR implements (ADR 183 is accepted)
    Recommended: accept · Mark ADR 183 Accepted
    Answer: "accept adr:183", "waive adr:183", "rescope adr:183 to <follow-up>" or "reject adr:183"
```

A rejected decision still blocks its PRs but is not asked again. Stale assessments are left out; review them again first.

**Follow-up assignees.** When an answer moves criteria to a follow-up ticket, resolve its assignee in the tracker by forge login, then email, then display name, and record which one matched beside the ticket link. A forge login is often not a tracker user name. If none matches, create the ticket unassigned and name the person in its body rather than failing the creation.

## HTML artifact

The page and the chat summary always come from the same command, the same template and the same JSON shape
(`assets/round.schema.json`). Never write either by hand, restyle the template, or read the HTML back:

```bash
RUN_DIR=$(mktemp -d "${TMPDIR:-/tmp}/pr-round.XXXXXX")
python3 "$S/round_report.py" <base> --scope <scope.json> --tickets <tickets.json> \
    --assessments <assessments.json> > "$RUN_DIR/round.json" &&
  python3 "$S/render_round.py" "$RUN_DIR/round.json" --base <base> \
    --timezone <IANA-zone> --assessments <assessments.json> --out-dir "$RUN_DIR"
```

It prints three lines: the page path with its size and tier (`full`, `compact` or `folded`), the summary path and a count. Publish `$RUN_DIR/report.html` by path (for
example the artifact tool's `content_path`) to the same artifact every time, and paste `$RUN_DIR/summary.md` as the
chat summary. Neither file needs to enter the conversation. When data changes, rerun both commands; the visual
stays the same because only the JSON changed. A record that fails the schema renders nothing; regenerate the JSON
with `round_report.py` instead of patching it.

Omit `--tickets` or `--assessments` when not supplied. The timezone defaults to
UTC. Use the reader's known timezone when available. Rendering is offline and
makes no forge changes. Retain the JSON beside the HTML for later inspection.

`round_report.py` includes saved ledger assessments by default; `--assessments` overlays the supplied local records. Pass that same file to collection and rendering so request reconciliation and the visible assessment use the same inputs. The collected JSON retains these assessments even for merged/closed PRs. Use **Merged head has no saved local assessment** when the merged source head has no matching retained assessment. This describes this report's records, not whether anyone reviewed the PR. Show observed exact-head reviews with actor/type, verdict, source and time relative to merge. A post-merge assessment is retrospective evidence, not a pre-merge gate. Import linked assessments with their original head, time and owner decisions; keep earlier unposted findings without claiming they apply to unseen code.

Request-event markers, user/team targets, unknown coverage and configured human approval gates follow `references/review-handoffs.md`. Reconcile request counts separately from PR counts and substantive completion. Refresh this same artifact after final action readback; a proposed local assessment never answers a request on the forge.

The optional assessment file is local evidence, never a claim that a review was
posted. Use this shape, with one entry per assessed PR:

```json
{
  "repository": "owner/repo",
  "assessments": [{
    "number": 482, "head": "<full-reviewed-head>", "base": "<full-reviewed-base>",
    "assessed_at": "2026-11-03T15:20:00Z", "risk": "DATA",
    "evidence_inputs": {"forge": "<PR updatedAt>", "issues": "<hash from refreshed round JSON>", "policy": "<resolved review configuration revision>", "target": {"ref": "main", "sha": "<independently fetched target SHA>"}},
    "decisions": [{
      "id": "rollback-filters", "kind": "code", "axis": "Spec", "severity": "blocking",
      "criterion": "Rollback preserves saved filters", "summary": "Rollback drops saved filters",
      "owner": "Author", "unblock": "Restore the persisted filter field on rollback", "effort": "one migration change",
      "proposed_action": "request-changes",
      "evidence": {"source": "<reproduction log URL or retained file>", "at": "2026-11-03T15:20:00Z", "observation": "Saved filter disappears after rollback"}
    }]
  }]
}
```

Add `references: [{"ref": "security", "status": "checked", "note": "Tokens stay server-side at api/auth.py:40"}]` with one entry for every category the resolved profile enables and one `ticket:<KEY>` entry per linked ticket. `status` is `checked`, `na` (the reference does not apply, and `note` says why) or `open` (not checked yet). Give every finding that is not `ready` or `reviewer-incomplete` a `reference` naming the checked entry it came from. The reviewer records only whether a reference was checked; the report derives its chip: failed while a linked finding other than a non-blocking note stands unwaived, waived once an owner answer waives it, otherwise clean. `ledger.py record` refuses an assessment that misses an enabled reference or leaves a finding unlinked, and `ledger.py end` keeps the round open while an open PR's latest assessment has an `open` reference or was made at an earlier head. `render_round.py` shows a reference matrix above the PR rows, a chip strip in each row, each reference's note and its round-by-round history in Details.

`render_round.py` keeps the report under 100 KB in three tiers, each tried only when the one before is over: full history; compact, which links history instead of embedding it; and folded, which also shrinks every merged, closed or clean change to one line and lists changes whose references are all clean or not applicable on one line under the matrix. Changes with open work keep their compact detail in every tier. Only when open work alone exceeds the budget does it stop and name the fallback.

Add `use_check` to every `ready` assessment. It records who used the change, as [technique 14](verification-playbook.md#14-a-separate-agent-uses-the-change) asks:

```json
"use_check": {
  "writer": "Claude Opus 5.5", "checker": "openai/gpt-6.3-astra", "by": "separate-agent", "head": "<full-reviewed-head>",
  "tried": ["orders largest -> 2  2026-03-01  40", "orders largest extra (should fail) -> usage error, exit 2"]
}
```

`writer` names every model the commits name, `a person` or `unknown`. `by` is `separate-agent`, or `reviewer` when you could not start another agent. Add `reason` for `reviewer`, and when the checker's model also wrote the change. Use `{"skipped": "<why>"}` for a change nobody can use. `ledger.py record` refuses a `ready` assessment with a gap here, including a `writer` that leaves out a model the commits name. `review_write.py` and `land.py` hold until it is complete, so complete it on an assessment saved before this field existed.

Add `relations: [{"pr": 490, "kind": "superseded-by", "evidence": "#490 carries both hunks and the test"}]` for every related pair `queue.py` printed. Kinds are `supersedes`, `superseded-by`, `duplicates`, `conflicts`, `depends-on` and `independent`, defined in technique 13 of `verification-playbook.md`. A pair needs a relation on only one of its two assessments. A `superseded-by` or `duplicates` relation requires a blocking, unwaived decision.

Use `code`, `evidence`, `decision`, `reviewer-incomplete` or `ready` as defined in `writing-reviews.md`. A clean assessment has one `ready` record, not an empty decision list. A `ready` record can sit beside a note that does not hold approval, but never beside a decision `ledger.unresolved` returns. Persist it with `ledger.py record <round-id> <assessments.json>`; optional detailed findings remain in `ledger.record`. This extends the round's existing ledger, not a second issue tracker. Legacy SHA-only proposals must be reconciled into this schema before reuse.

`evidence_inputs` comes from a fresh `round_report.py` collection. Include issue descriptions, relevant comments/decisions, criteria and source update times in `ticketEvidence`; its content hash makes external changes invalidate a recommendation. `policy` hashes the resolved profile and all directly referenced policy/checklist contents, including bundled defaults; changed rules invalidate reuse and guarded writes. Files linked from those policies still require source refresh and explicit provenance; this is not a transitive documentation crawler. Supply `round_report.py --review-config <repository-relative-path>` for an alternate profile and carry the same path as top-level `review_config` in the assessment bundle; omit it for the standard profile. Run write helpers from the target repository root so they can recompute the policy revision. Preserve the original `assessed_at` when reusing code checks and describe their scope/limits in `provenance`. `reapprove.py --carry` adds `carried: {from_head, head, check, commits, reason, at}` when it moves a saved assessment to the live head: across clean base merges, or with the head unchanged (`commits` empty) when only the base or the discussion moved. `reason` says why the review still holds. `review_write.py reapprove` accepts only a record carried from the round's approval, and `approve` refuses one. Before dismissing a review bot's review, add `verified_findings: [{comment, status, file, line, observation}]` with one entry per inline finding of that review: `comment` is the inline comment id `findings.py` prints, `status` is `fixed` or `overstated`, and `file`/`line` is where you checked it at this head. `review_write.py dismiss` holds a bot dismissal that leaves any finding without an entry. When a bot's COMMENT review at the head follows its older changes request, `queue.py --next` lists `dismiss-bot`; `findings.py <n> --draft <review-id>` drafts the entries with status `confirm`, which does not validate until you check each finding at the head and set `fixed` or `overstated`. Add `posted_action: {action, url, at}` only after an actual write/readback, never for a proposed action.

Give an evidence or owner decision that gates more than one PR the same `subject` on each, a shared key such as `adr:183` or `ticket:UI-926`; without one its key is `<pr>/<id>`, which matches one PR only. An unanswered decision with a `subject` holds approval at any severity, because it waits on a person. Add `owner_login` when one named person answers the decision, such as the author who owes screenshots or a ticket owner who signs off; `ledger.py waiting` and `queue.py --next` list it under "Waiting on someone else" unless that login is the round's user. Add `recommend` (`accept`, `waive`, `rescope` or `reject`) for the round's recommended answer.

`ledger.py decide <key> --decision-id <ID> --answer <answer> [--scope ...] --assessments <assessments.json>` reads the current answered ask from `decision-needed`. It records `decision_id`, `actor`, the owner's exact ruling as `source` and the recording time `at`. `accept`, `waive` and `rescope` add a `waiver` with `answer`, `scope` and the matching `criterion`; `reject` adds `rejected` and the decision keeps blocking. It appends a new assessment for each PR whose latest saved record carries the key, never rewriting history, updates the round's file to match, and prints each PR as clear or still blocked by the gates it names. It refuses a key on a `code` or `reviewer-incomplete` decision and records nothing. A standing owner ruling in a file the profile's `guidance` names applies as a waiver whose `source` is that file and section, with the ruling's scope. Preserve waivers across new heads only after confirming their scope still applies; they cannot waive code verification or unfinished review.

Before extracting requirements, retain the complete fetched responses: issue description, all fetched comment pages and owner decisions, with source identity, retrieval time, revision and coverage. A full local requirement file or agreed untracked contract uses the same contract. Preserve each response independently of the extracted criteria; never reconstruct the source by joining criterion quotes. Mark partial or failed reads as `partial` or `unavailable`, not as an empty acceptance section.

Run the offline snapshot helper once per response before extraction:

```bash
python3 "$S/requirements.py" <original-response.json> --source <source-URL-or-path> \
    --retrieved-at <ISO-time> --revision <source-revision> --coverage complete \
    --output <snapshot.json>
```

The helper preserves the response's exact UTF-8 bytes and SHA-256 inside an exclusively created JSON file. Include each output object in the PR's `ticketEvidence.source_snapshots`. Each entry in `ticketEvidence.requirements` supplies `source`, `retrieved_at`, `snapshot_sha256`, `acceptance_text`, `criteria: [{id, quote}]` and `matrix: [{criterion_id, result, ...}]`. For a JSON response, `source_path` is an array of object keys/list indexes selecting the original text, such as `["description"]`; omit it for a plain-text response. Optional `section: [start, end]` selects a complete original section by character offsets (end exclusive); otherwise use the entire selected text. Copy that section verbatim into `acceptance_text`. Keep the complete response even when selecting one section. Retain every relevant section or comment and check the selection against the original source, not just the extracted quotes.

Populate matrix rows with the implemented path, evidence/source/time and limit. The collector flags missing/partial snapshots, changed hashes, section mismatches, nonempty acceptance text with no extracted criteria, missing matrix rows and quotes absent from the text. Zero gaps proves retained-source and matrix consistency, **not extraction completeness or acceptance**. Read the complete responses to check for omitted criteria and decisions. Genuine no-criteria sources use empty text/lists with a retained original response. Linked tickets without original-source evidence leave Spec coverage incomplete. Full snapshots participate in the issue-input hash, so a comment-only change invalidates reuse even at an unchanged code head.

Every write additionally takes `--authority authority.json`, which `authority.py init` writes from the user's answers and the review profile. Never write or edit it by hand:

```json
{"version": 2, "repository": "owner/repo", "prs": [3614, 3620], "level": "review", "approvals": true,
 "policies": {"auto-merge-on-approval": "auto", "auto-merge-sweep": "auto", "dismiss-bot-review": "auto",
              "dismiss-human-review": "ask", "own-pr-landing": "ask", "reapprove-base-only": "auto",
              "requeue-flake": "ask"},
 "mode": "watch", "until": "2026-11-25T22:00:00Z",
 "sources": {"level": "answer", "approvals": "answer", "mode": "answer",
             "policies": {"auto-merge-on-approval": "default", "auto-merge-sweep": "profile", "dismiss-bot-review": "answer",
                          "dismiss-human-review": "default", "own-pr-landing": "default", "reapprove-base-only": "default",
                          "requeue-flake": "default"}},
 "instruction": "<the user's exact words, or the profile path for profile defaults>", "profile": "<profile path or null>",
 "personal": "<personal config path or null>", "personal_overrides": ["review.round.approvals"],
 "personal_settings": ["review.round.approvals", "review.references.security.mode"],
 "actions": ["comment", "request-changes", "approve", "enable-auto-merge", "sweep-auto-merge", "dismiss-bot", "reapprove"], "possible_landing": true,
 "grants": [{"pr": 3620, "action": "dismiss-human", "instruction": "dismiss Alex's review on #3620", "at": "<time>"}]}
```

`level` is the work level (`assess`, `review`, `moderate` or `major`) and `approvals` the yes or no on approving. `policies` gives each decision kind in `review_config.KINDS` a mode: `auto` allows its writes within the level, `ask` holds them until `authority.py grant` records a yes for that PR, and `never` refuses them even with a grant. `actions` and `possible_landing` derive from the level, approvals and policies; `check_authority` recomputes them and refuses a file whose values differ, and refuses a file without `version: 2`, or without a mode for every current kind (a file from before `dismiss-review` was split), with a message to regenerate it. A held write names the kind and its question. Writes outside the level table and the kinds (`enqueue`) need a grant. A source is `answer`, `profile` (the repository's committed config), `personal` (your personal config, where the repository set nothing), `personal-override` (your personal config replaced or cleared the repository's value) or `default`. `personal_overrides` lists every `review` and `tracker` value a personal entry changed or cleared against the repository's committed config, and `personal_settings` every key any personal layer set; `authority.py` prints both and the report names them. `mode` is how long the round runs: `once`, `settle`, or `watch` with `until`, the window's end in UTC. It is not a decision kind and adds no action; a file without it ran once. A `land-own-pr` write in the ledger carries `conditions`, what `land.py` observed for each own-PR landing condition. Record exact PRs rather than extending an old batch's authority. Files record permission; they do not grant it. Helpers refresh forge state, but the reviewer must refresh tracker evidence before invoking them.

`evidence_inputs.target` records the actual target branch name and SHA fetched independently of the PR's `baseRefOid`. Collection reads it before and after the round and records a move as `target_moved: {from, to}`, which is information, not a gap; an unreadable target is a gap. `scripts/freshness.py` classifies a saved assessment against live state as Fresh, Benign or Stale, and the write helpers, `land.py` and `round_report.py` all use it. A moved base is benign only when the compare API shows it changed none of the PR's files and GitHub reports the PR mergeable. A stacked PR's target is its own base branch. After GitHub retargets it, or when the compare API cannot show a base change, the move is benign when `git merge-tree --write-tree <target> <head>` changes the target exactly as the reviewed `<base>...<head>` did; the retarget, `removed_from_stack` and GitHub's message-less dismissal on the retarget are then benign too. Unknown mergeability is read again for a few seconds before it holds, except on a PR in the merge queue: GitHub reports UNKNOWN there and the queue runs the merge check, so it does not hold. Moved discussion is benign only when every new timeline event is a bot comment, a bot review that only comments, a label, assignment, request or merge-queue event, or a write this round recorded in the ledger. A new head or policy, overlap, conflict, a person's comment or review, a bot's changes request, or an unreadable or truncated read is Stale. Helpers proceed on Benign and record its reasons as `accepted` on the ledger write; `round_report.py` stores the verdict as `freshness` on each open PR. Do not refresh inputs by hand after a benign move. A target read does not prove integration tests passed. Older assessments without this field remain historical evidence, not current clearance.

Use these labels in both the artifact and chat summary:

- **Merged head has no saved local assessment**: this report lacks a matching local record; reconcile linked assessments and exact-head review evidence.
- **Source review complete · merge checks pending**: local review has no unresolved blocking decisions; this is neither GitHub approval nor permission to merge.
- **Needs code changes**, **Needs evidence**, **Needs owner decision**, **Review incomplete**: name the responsible person and specific next action. Do not replace them with a generic hold.
- **Review again · inputs changed or incomplete**: the saved recommendation cannot supply current clearance.
- **GitHub changes requested**, **GitHub approved · not merged**, **Queued · not merged**, **GitHub approved · queue unknown**: observed forge state, separate from local review and request handling. Keep it visible even when a local recommendation supplies the main label.

A changed head or issue inputs, a Stale freshness verdict, or inconsistent collection makes a proposal stale. Reassess it
before treating it as current. Keep source reviews and proposed assessments in
separate disclosures. A local proposal never acquires a submission timestamp.
For reused assessments, include a `provenance` string that names the earlier
round and says which checks were not rerun. Retain the original head and time.
Label recommendations as "Report recommendation, not posted". Retain GitHub's
status in Details so the reader can distinguish a recommendation from a posted
review. An out-of-date recommendation displays "Review again" and never supplies
the row's next action as if it were verified against the collected code version.

Before rendering, add a `summary` to each saved PR record. Write one short
sentence that says what changes for the user or operator. Keep `title` unchanged.
Write each decision's `unblock` as a plain next action, with its responsible person or role in `owner`. Keep technical findings in the linked evidence.
Follow the language guidance in `references/pr-family.md`. The renderer uses the
original title if no summary is supplied; this fallback is not a language rewrite.

Publish only to a destination and audience the user authorized, using saved
facts or narrow capability inspection as `explain-to`'s `references/formats.md` ("Hand-offs by
harness") describes. Settings, availability, and silence are not publication
consent. If the only available destination is public or its audience is unknown,
hold the upload and return a local draft until disclosure is authorized.

The page answers, for a teammate who was not there: what came in, what landed,
what is blocked and on whose desk, what the notable findings were.

Keep one value sentence, status, named next action and posted/not-posted indicator visible per PR. Count queue coverage separately from substantive review completion; an evidence gap is not verification. Before publishing, enforce both the 100 KB UTF-8 view budget and the destination's actual limit (use the smaller). The renderer replaces oversized embedded history with explicit evidence links and a gap note, preserving every row. If open changes alone exceed the budget even with settled changes folded, split the round by base or scope and render each; never fall back to a hand-written document. Retain full raw JSON separately; no silent truncation or compressed runtime loader. Regenerate timestamps/counts/status from records rather than patching transient states manually.

- Header: base branch, date, counts (reviewed / merged / blocked).
- A dense row per PR: **PR number linked**, plain summary, status, and next
  person/action. Use readable text rather than smaller fonts to achieve density.
- A compact handoff trail and return count in each row. Keep the next action
  separate from the trail so an old request for changes does not look unresolved.
- **Each row expands into lifetime history and review-round detail**, collapsed
  by default. Details holds ticket status, original title, author, technical risk,
  **review timestamp**, code version, the latest return's time and original reason,
  and the source-linked history. Original posted reviews remain separately expandable.
- **An optional teach-me button per row** (below); its absence does not block
  review, reporting, or delivery, and does not require installing `pr-teacher`.
- A section for the substantive findings, each with `file:line` and the
  scenario — the reusable part, and the reason anyone opens the page.
- A short synthesis: patterns worth acting on, gates that failed to catch things.

### Per-PR affordances

**Link.** A verdict a reader cannot act on is one they defer.

**Review timestamp.** The page's own honesty check. A round takes an hour and
the queue moves underneath it, so "reviewed 16:04" is what lets a reader tell a
verdict formed *before* a merge reshuffled the branch from one formed after.
Render a real time, not "recently".

**Details.** The shared renderer shows explicit handoffs in
chronological order. Each return includes the reviewer, timestamp, reviewed head,
original objection, and associated inline findings. Its nested review-attempt
summary counts submissions, not developer rework. Missing tracker history and
incomplete forge evidence remain visible. Full history is not restricted to the
round's acting reviewer or start time. Follow `references/pr-family.md` for
handoff semantics and tracker enrichment.

**Original review body.** `render_round.py` renders original posted reviews and
comments using the bundled Markdown renderer at build time. `review_write.py`
posts the round's comments as `COMMENT` reviews, which have a submitted-review
timestamp and reviewed head. An issue comment has only a comment timestamp, not
a submitted-review timestamp. Keep historical findings
separate from a head-bound current assessment. A resolved thread flag alone is
not a verified code fix.

The template owns scoped review styles and overflow handling. Inline its shared
CSS rather than loading external resources. Native disclosures support pointer
and keyboard use without runtime scripts.

Before delivery, open the generated HTML in a browser. Check a collapsed row,
expanded history, nested review attempts, original reviews, a local proposal,
and an evidence-gap row. Check narrow width, keyboard expansion, and browser
errors. Inspect screenshots of the affected states. Verify every fetched PR
appears once and that queued, merged, unknown, and proposed states stay distinct.

**Optional teach-me prompt.** The other three point backwards, at what was decided. This
one points forward, at the code. A round report is read by people who own two or
three of its rows, and their next question after "why is this blocked" is "what
do I have to understand to unblock it".

Keep favicon and title stable across rounds so redeploys stay recognisable.

## The teach-me button

A round report already knows the verdict, the head SHA, and the open findings,
so the prompt can ask for a deep-dive *shaped by the review* rather than a
generic walkthrough. On a merged PR the reader wants the mechanism; on a blocked
one they are usually the author, and their real question is what to fix.

```
/pr-teacher — build an interactive teaching artifact for
<owner/repo> PR #<N> — "<title>".

  Author: <author> · Risk tier: <tier> · <stats>
  Reviewed at <sha> on <date>: <VERDICT>
  Open findings: <one line per blocking item, file:line where the review had one>

Cover the mechanism first, then use the findings above as the spine of the
"what would break" section — I want to understand why each one is a problem in
this code, not just that it was flagged.

If `/pr-teacher` isn't installed: read the PR with `gh pr view <N> --repo
<owner/repo>` and `gh pr diff <N>` (that API caps at 20,000 diff lines — above
it, fetch the branch and use `git diff $(git merge-base origin/<base> <head>)
<head>`), read the changed files and the code around them, then prepare one
self-contained HTML artifact covering the problem it solved, a map of where each
changed file sits and why, how the mechanism works (mermaid where a diagram
beats prose), before/after on the decisive hunks, the open findings above traced
to the code that causes them, and 6-10 self-check questions with revealable
answers grounded in the real code. Prefer real paths and line numbers over
illustrative ones. Publish only to an authorized destination and audience.
```

**Build it from data attributes, not duplicated markup.** Put the row's identity
on the `<article>` (`data-num`, `data-repo`, `data-title`, `data-author`,
`data-tier`, `data-stats`, `data-sha`, `data-date`, `data-verdict`, and
`data-findings` as a `|`-delimited list) and have one function assemble the
prompt. The visible row and the copied prompt then cannot drift. **Skip the
`Open findings:` line when the attribute is empty** — an empty label reads as a
bug.

### Copying reliably

Read [teacher-button.md](teacher-button.md) before writing the copy handler.
Artifact frames reject `writeText` even when capability checks pass.
