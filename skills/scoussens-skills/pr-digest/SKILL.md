---
name: pr-digest
description: >-
  Builds a themed HTML recap of PRs merged to a branch over a period, optionally
  including ready-for-review PRs, or an open-PR inventory including drafts
  with no time window. Use only for explicit requests for what shipped this
  week, a merged-PR digest, or what's open or in the backlog. Not for one-PR
  explanations or reviews, commit messages, or review-queue assessments or mutations.
disable-model-invocation: true
---

# PR digest

Read [references/pr-family.md](references/pr-family.md) before gathering evidence.
Before drafting the artifact, read [report writing](references/report-writing.md) for repository preferences and the optional clarity-then-voice passes.
Reuse matching ticket and review records from a caller. Keep light passes light.
Hand readiness, execution evaluation, and code teaching to their owning skills.

Produce a single HTML artifact that teaches a reader what actually shipped
to a branch over some window of time — not a raw PR list, but grouped by
theme, with each item explained for two different audiences (what changes
for the person using the product, versus what changes in the codebase and
why), and a synthesis that earns its conclusion from the real grouping
rather than a generic "good week" line. Optionally, it also shows what's
currently sitting open and ready for review, so the reader sees not just
what shipped but what's about to.

**Two shapes, one pipeline.** The default is that digest — a time window,
merged PRs, full-detail cards. The other is an **open-PR inventory**: no
time window at all, *everything* currently open including drafts, at a
deliberately lighter level of detail, answering "what is actually sitting
open, and what of it is still alive." Steps 1–7 cover both; where they
diverge it's marked. Pick the shape in Step 0 and don't mix them — a
reader who asked what the backlog looks like is not served by a
this-week narrative, and vice versa.

## Step 0 — Ask before running

Resolve branch, scope, period, and the page's destination from the request or
authorized caller first. Ask only unresolved consequential choices together,
with an available structured question tool or in the reply; no persistent
discovery is needed for questions. Skip asking
anything already settled; if they said
"digest the last two weeks on `release/foo` including in-review PRs," you
already have the first three answers and should just confirm briefly rather
than re-ask.

- **Branch** — offer the repo's resolved default (see Step 1) as the
  recommended option, plus any other branch the user has mentioned this
  session, and let "Other" cover the rest.
- **Scope** — three options, and this is the question that picks the shape:
  1. *Merged only* (recommended) — the digest.
  2. *Merged + currently ready-for-review* — the digest plus a second,
     live-snapshot section.
  3. *Everything currently open, drafts included* — the **inventory**
     (Step 2c). No merged PRs at all.
- **Time period** — offer "This week so far" (recommended default),
  "Last week," "This sprint/cycle," and let "Other" cover an explicit
  range. Ask for the period only when it is unresolved and the scope involves
  merged PRs; reuse a specified or agreed window rather than asking every run.
- **Depth** — *full detail* (recommended) vs. *light pass* (title + ticket
  ID + one line each, no per-PR "for the user / under the hood" split).
  Ask this only when you already have reason to expect a big result — a
  month-plus window, or an inventory on a long-lived branch. Otherwise let
  Step 2's count-based check ask it later, once you know the real number.
- **Destination** — a setting, and `explain-to` owns settings. Load
  `explain-to` and run its step 1, the settings sheet
  (`references/settings-sheet.md` there), in this same message, passing the
  artifact (a digest of what merged to a branch over a window, or an inventory
  of what is open), the settings this skill fixes (reader: whoever is catching
  up on the branch, with each card written for the user and for the codebase;
  output: one HTML page laid out as Step 6 says; interaction, length, and
  anchor as that layout sets them), and the one open setting, the page's
  destination if unresolved. Carry known settings and publication authority
  into the shared contract; destination availability alone grants no permission.

**A refresh request makes it a running digest.** "Keep it updated," "every
N minutes," "until I stop it," or "since 7 AM and keep going" asks for a
digest whose window starts at a fixed time and ends at each refresh. Confirm
the start and interval, then follow
[references/running-digest.md](references/running-digest.md) for the
schedule, the page's subtitle and refresh log, each refresh and stopping.

**The period question is moot in inventory scope, so don't ask it there.**
An inventory is a live snapshot with no window. Offering a period anyway
invites the user to answer a question you're about to ignore — on the first
run of this mode the user typed their actual scope into the period slot,
because the period options didn't fit what they wanted. If you can't tell
from their words which scope they mean, ask scope first and alone; a second
turn is cheaper than a digest of the wrong shape.

**Also default to inventory when their words point there** rather than
offering it as one option among three: "what's open," "what's in flight,"
"the backlog," "what's sitting there," "all open PRs," "how many PRs do we
have open," "what can we close." None of those describe a time window.

## Step 1 — Resolve the branch and the time window

**Repository**: resolve `owner/repo` from the user's request, or run
`gh repo view --json nameWithOwner -q .nameWithOwner` in the target checkout.
Resolve `SKILL_DIR` separately to this installed skill's absolute directory.
Pass the repository to every helper and forge detail call; the skill's own
checkout is not the target. If the target is ambiguous, ask before gathering.

**Branch**: default to whatever the current repo treats as the PR-merge target —
check the agent instructions (`AGENTS.md` or `CLAUDE.md`) for SDLC/branching
notes, or the session's git status if the harness shows one, first;
fall back to `gh repo view <owner/repo> --json defaultBranchRef -q .defaultBranchRef.name`
if neither is available. This is the *recommended* option in Step 0's
question, not a silent decision — only skip asking if the user already
named a branch.

**Period**: *inventory scope has no period — skip straight to Step 2c.*
Otherwise, once Step 0 settles on a period, convert it to explicit UTC
ISO-8601 instants before doing anything else. With GNU date, put the zone
inside the `-d` string as a `TZ="..."` prefix:

```bash
date -u -d 'TZ="America/Chicago" 2026-11-30 07:00' +%Y-%m-%dT%H:%M:%SZ
# 2026-11-30T13:00:00Z
```

A zone name after the time (`-d "2026-11-30 07:00 America/Chicago"`) fails
with `invalid date`. BSD/macOS `date` has no `-d`; there, use
`python3 -c 'from datetime import datetime; from zoneinfo import ZoneInfo as Z; print(datetime(2026,11,30,7,0,tzinfo=Z("America/Chicago")).astimezone(Z("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"))'`.
Use the current calendar week (Monday through now) as
the concrete shape of "this week so far" rather than a trailing "last 7
days" — a trailing window drifts across weekday boundaries and produces a
different-shaped digest depending on what day someone happens to run it,
which makes two runs a week apart hard to compare. For "this sprint" or
"this cycle," use the active cycle's real start and end dates from the
tracker — if the tracker is Linear, its MCP server's `list_cycles` tool; otherwise its
equivalent, or ask the user for the dates. A guessed week boundary lands on
the wrong sprint.

This isn't pedantry: GitHub's `mergedAt` timestamps are always UTC, and
the detection script in Step 2 matches directly against them — passing a
bare `YYYY-MM-DD` and hoping the timezones work out is exactly the kind of
assumption that produces a digest silently missing PRs at the edges of the
window. Decide once, upfront, whose clock defines "this week" (the user's
local time is usually right), then do the UTC conversion so the rest of
the pipeline never has to think about timezones again.

## Step 2 — Find every PR that actually merged (digest scopes only)

Run `bash "$SKILL_DIR/scripts/find_merged_prs.sh" <owner/repo> <branch> <start-utc> <end-utc>`
from any directory. It shells out to `gh pr list --search "merged:X..Y"`
rather than walking git history — read the comment block at the top of
that script if you want the full story, but the short version: three
different git-log strategies were tried while building this skill (grep
the default merge-commit title, `--first-parent` traversal, `--merges`
with `--since`/`--until`) and each one silently **under-counted** real
merged PRs, for structural reasons a better regex or a wider date window
can't fix — squash-merged PRs collapse to a single-parent commit invisible
to `--merges`, and stacked PRs (one person's PR opened against a
teammate's still-open feature branch) only ever show a base ref of that
feature branch, not this one, which git ancestry alone can't distinguish
after the head ref is deleted on merge. GitHub's own PR search knows the
real base ref and real merge time directly, so it doesn't have either
problem. If `gh auth status` fails, the script exits with an explanation
rather than quietly falling back to a git-log approach that's already been
shown to undercount — tell the user to run `gh auth login` and stop there;
a degraded answer that *looks* complete is worse than a clear error.

Both list helpers stop with exit code 2 and no JSON if the raw result reaches
the requested limit (300 merged, 200 open by default), before draft filtering.
Treat this as unknown coverage, not zero PRs. Increase the final limit argument
up to 1000; if it still saturates, split the merged window and deduplicate PR
numbers, or use a fully paginated forge API for open PRs. Disclose any remaining
gap and withhold completeness claims and inventory totals. Other fetch failures
also stop the run; never replace them with an empty list. If staging evidence,
use a run-specific `mktemp -d` directory rather than shared filenames.

Handle the two edge cases up front:

- **Zero PRs.** Say so plainly and move on to Step 2b if in-review PRs
  were requested — an empty merged list doesn't mean an empty digest.
- **A very large result** (rule of thumb: 50+ PRs — a month-long or
  whole-sprint window on an active repo can get there fast). Full-detail
  treatment means one `gh pr view` and often one tracker lookup per PR;
  before burning that, tell the user the count and ask whether they want
  the full treatment or a lighter pass (title + ticket ID + one line,
  no per-PR "for the user / under the hood" split).

## Step 2b — Find PRs ready for review (only if requested)

Run `bash "$SKILL_DIR/scripts/find_open_prs.sh" <owner/repo> <branch>`. Unlike the merged list, this is a
**live snapshot, not bound to the time window** — a PR opened three weeks
ago that's still sitting ready for review today belongs in the digest
precisely because it's stale, so filtering it out by open-date would hide
the thing worth noticing. The script excludes drafts by default, which is
what this step wants; `--include-drafts` is Step 2c's business.

Read `references/review-status.md` and derive the two pills for each result:
one CI pill from `statusCheckRollup`, and one review pill that must survive the
`reviewDecision` trap — a comment-only review, however thorough, leaves
`reviewDecision` at `REVIEW_REQUIRED`, and reading that as "nobody has looked"
once told a PR author their own just-finished review was "awaiting review" in
the same paragraph that quoted it.

Same large-result guidance as Step 2 applies here independently — a
long-lived branch can easily have 20+ PRs sitting open.

## Step 2c — Take inventory of everything open (inventory scope only)

Run `bash "$SKILL_DIR/scripts/find_open_prs.sh" --include-drafts <owner/repo> <branch>`. Without that flag
the script filters drafts out, which for this scope would discard most of
the answer: on a long-lived branch **drafts are often most of what is open**,
and they are the entire point.

This replaces Steps 2 and 2b — there is no merged set and no time window.
Everything open counts, however old, because age is the finding rather than
a reason to filter.

**Then read `references/backlog-health.md` before writing anything.** A
backlog is not a long digest, and the reason is specific: drafts are not one
population. They are dead work, deliberate environment-provisioning
placeholders, and genuine work-in-progress, mixed together and
indistinguishable from a flat list. That reference carries the checks that
separate them — the cheap bulk tracker status sweep that finds PRs whose
ticket is already closed, how to spot a zero-file PR versus a
one-file-but-load-bearing one, the duplicate-PRs-per-ticket count, and why
an empty `statusCheckRollup` is not "CI passing."

Two guardrails specific to this scope:

- **Report the count before you spend on it.** 50+ open PRs is normal on a
  long-lived branch, and full-detail treatment is one `gh pr view` plus a
  tracker lookup each. State the count and confirm depth (Step 0's fourth
  question, if you didn't already ask it) before enriching. Light pass is
  usually right for an inventory: the value of an inventory is the shape of the whole,
  not the detail of any one row.
- **Reconcile the rendered set against the fetched set before publishing.**
  Write both PR-number lists to files and `comm` them — every open PR
  appears exactly once, nothing invented, nothing dropped. An inventory's
  whole claim is completeness, so a silently missing row is the one defect
  that discredits the entire artifact, and it costs one command to rule out.

## Step 3 — Enrich each PR

For each PR — merged, ready-for-review, or draft — pull the detail that
actually explains it:

- `gh pr view <n> --repo <owner/repo> --json title,body,author,mergedAt,additions,deletions,changedFiles,files` —
  the PR's own account of what changed and how it was tested. **Skip this
  call entirely on a light pass**: Step 2/2c already returned title, author,
  branch, dates and diffstat in bulk, and that is everything a one-line
  entry needs. One `gh pr view` per PR across dozens of PRs buys nothing a
  light pass will print.
- Resolve ticket identity using `references/pr-family.md`. Verify title and
  branch candidates with the tracker. Reuse verified caller context when it
  matches this PR instead of fetching the same ticket again.
- **Not every PR has a ticket** — dependency bumps and some infra chores
  won't, and that's fine; it means the PR is routine housekeeping, not
  that something went wrong. Give it a compact one-line entry instead of
  forcing a full card with invented context.
- For every PR with a surviving ticket ID, look the ticket up — if the
  tracker is Linear, use its MCP server's `get_issue` tool; otherwise use its
  equivalent, or skip ticket enrichment and say so. Batch all of these
  lookups in parallel in one turn rather than one at a time. This is where
  the *why* actually lives: a PR body says what files changed, but the
  ticket says what problem it was solving and what was deliberately left
  out of scope. Explain from the ticket; a paraphrased diff stat is not an
  explanation.
- **On a light pass, spend ticket lookups selectively rather than uniformly.**
  Two things make a lookup earn its cost: the title is opaque, or the ticket
  *state* is the finding. Opaque titles are common and obvious once you look
  — a branch-name dump like "jdoe/api endpoint validation"
  tells the reader nothing, whereas "fix(api): compress responses" is
  already a one-line entry. Skip the lookup where the title already explains
  the change, and say in the artifact which subset you verified rather than
  implying you checked all of them.
- **When you need ticket *state* across many PRs, sweep, don't poll.**
  If the tracker is Linear, its MCP server's `list_issues` tool takes a `fields`
  allowlist (`["id","status","completedAt"]`) and a `state` filter, so a
  handful of per-team calls returns every closed ticket compactly — versus
  one multi-KB `get_issue` per candidate; other trackers usually have an
  equivalent bulk search. A handful of calls replaces dozens.
  `references/backlog-health.md` has the exact query and, importantly, the
  three ways the intersection goes wrong.

## Step 4 — Group into themes, not merge order

Read across everything you just gathered before writing a word. Several
PRs merged the same week are often chapters of one larger thing — an epic
closing across 2-3 PRs, a multi-PR migration — and belong in one themed
section together, in the order they logically build on each other, not in
raw chronological/PR-number order. A one-off bug fix or a routine
dependency bump doesn't need a theme invented for it; group truly small,
mechanical items (dependabot bumps, one-line fixes with no ticket) into a
short "housekeeping" section as compact single-line entries rather than
padding them into full cards.

The ready-for-review set (if requested) doesn't need this same thematic
treatment — there are usually far fewer of them, and the reader's question
is "what's in flight and is it stuck," not "how does this fit the week's
narrative." A flat list ordered oldest-open-first is normally enough; only
group them if two or more are visibly part of the same stack.

**In inventory scope, group by workstream and flag health separately.** The
grouping answers "what is this team actually building"; a badge on each row
answers "is this one alive." Don't collapse the two by sorting into
dead/stale/active buckets — if, say, forty drafts fall into nine
workstreams and five of them hold most of the work, that reads as *five real
programmes plus residue*, and that shape **is** the finding. Bucketing by
health would have destroyed it.

Order within each group by age, and say in one line that you did. Age is
the signal this scope exists to surface, so leaving the ordering
unexplained wastes it.

## Step 5 — Write it for two audiences (or one line, on a light pass)

For each PR that gets a full card, write two short, separate call-outs
instead of one blended paragraph — the split forces honesty about what
actually changed:

- **For the user** — the visible or eventual effect on someone using the
  product. If there genuinely isn't one yet (foundational/plumbing work,
  a change behind a feature flag), say that plainly instead of inflating
  it with vague "improves reliability" language. For a ready-for-review
  PR, this is necessarily anticipated ("once this merges...") rather than
  observed — say so.
- **Under the hood** — the technical why, grounded in the ticket's
  stated goal/background and the PR's own testing notes, not a rephrasing
  of which files changed.

For each ready-for-review card, add the CI-status pill and the review-status
pill from Step 2b (`approved` / `changes requested` / `reviewed; no formal verdict` /
`awaiting review` — four visually distinct states, not the same pill
recolored) plus, whenever Step 2b surfaced one, the excerpt from the latest
review body as a third, short element — a status pill or line is enough, it
doesn't need its own paragraph. If a review has no body, attribute its state
and author without inventing a quote. If history could not be retrieved, show
`review status unknown` and disclose the retrieval gap instead of inferring
clearance or lack of review.

**On a light pass, one line per PR replaces both call-outs** — what the
change is and, where it matters, why it's stuck. Don't write a thinner
version of the two-audience split; write the one sentence a reader needs to
decide whether to open it. Reserve two or three sentences for the handful
of rows that genuinely carry a finding (the mergeable one, the accidental
thousands-of-files diff, the duplicate), and keep every other row to one.

Write one synthesis paragraph covering the merged set: what the whole
window adds up to. Earn this from the actual grouping you did in Step 4 (a
consolidation week? a feature push? routine maintenance plus one big
migration?). The test: a synthesis that would fit any other week has not
earned its conclusion.

Under the paragraph, add two short lists when they have entries; omit an
empty one. **Needs action**: operator steps and owner decisions the PRs ask
for, from their Tenant Impact, Rollout, migration and "please confirm" text,
each with its PR number. **Changes users will notice**: behavior a user sees
differently, one line each. On large windows these are the parts readers use.

**In inventory scope the synthesis answers a different question** — not
"what did this window add up to" but "what is this backlog, really." A
typical answer: a large backlog is *not* a review-throughput problem,
because most of the ready PRs already have written findings, so nothing is
unlooked-at, and a sizeable share of the drafts are dead or are provisioning
placeholders rather than work-in-progress. Reach for that kind of
conclusion — a count reframed into what it means — and state plainly which
numbers are misleading and why (**the draft count is not a
work-in-progress count**). The equivalent failure to "a synthesis that
would fit any other week" is a synthesis that just recites the tile
numbers back.

## Step 6 — Build and publish

Before writing any HTML, if an artifact-design skill is available, load it
to calibrate treatment. This is a utilitarian report, not a landing page —
real typographic hierarchy, a considered palette, grouped sections, PR cards
linking out to GitHub and the tracker — not an oversized hero or heavy
animation.

**Layout, top to bottom:**

1. Masthead with the stat tiles (PR count, unique tickets touched,
   contributor count, lines changed — computed from the data you actually
   gathered, not an estimate).
2. The synthesis paragraph(s), placed here at the top — but **collapsed by
   default** (a native `<details>`/`<summary>` is enough; no need for
   custom JS). The reader who wants the takeaway first can open it in one
   click; the reader who wants to browse PR-by-PR isn't forced past a wall
   of prose to get to the list.
3. A sticky **filter bar**: a search box and multi-select category chips
   built from the section `<h2>` headings, with an "All" chip, per-category
   counts, a "Showing N of M PRs" line and an empty state. Read
   [references/filter-bar.md](references/filter-bar.md) and use its markup,
   styles and script as written; it lists what to check before publishing.
   Put every card, compact rows included, in an `<article>` under an `<h2>`
   so the bar can filter it. When the reader asks to track validation, add
   [accepted marks](references/accepted-marks.md); when they give deployed
   commits or ask what's live where, add
   [deployment badges](references/deployments.md).
4. If in-review PRs were requested, **two tabs** — "Merged" and "Ready for
   review" — plain buttons toggling which panel is visible (a few lines of
   vanilla JS; track the active tab with a class, no framework needed).
   Skip the tabs entirely when the digest is merged-only; a single
   always-visible section doesn't need tab chrome.
5. The themed merged-PR sections (Step 4) inside the "Merged" tab/panel;
   the flat ready-for-review list inside the other.

**Layout in inventory scope** — same skeleton, four substitutions:

1. Tiles count what an inventory reader needs: open total, drafts vs.
   ready, authors, tickets touched, how many are stale past 30 days, and
   **how many are closable now**. That last tile is the one that turns a
   survey into something actionable.
2. Synthesis stays at the top, still collapsed, still first, with the
   filter bar under it; workstreams become its chips.
3. Tabs become "Ready for review" and "Drafts" — put ready first, it's the
   actionable half even though it's the smaller one.
4. Inside the drafts panel, lead with **one callout listing the PRs that
   can close today**, each with its one-phrase reason (`ticket already Done`,
   `0 files changed`), then the workstream groups. Rows stay in their
   groups as well, so nothing lives in only one place — the callout is a
   shortcut for the reader who wants only the to-do list, not a separate
   grouping.

Two things to state rather than quietly print: the diff totals when one PR
dominates them (if most of the inventory's files come from a single
accidental commit, every unqualified repo-wide number is misleading), and
which subset of tickets you actually verified when
a light pass verified some but not all.

If this skill gets run repeatedly, keeping a consistent favicon across
runs (a single emoji, e.g. 📰) helps the reader recognize the series in
their browser tabs — but if an artifact-design skill is loaded, defer to it
for the rest of the visual treatment.

Publish only with authority for the content and audience at the destination
agreed in Step 0, using saved facts or narrow capability inspection as
`explain-to`'s `references/formats.md` ("Hand-offs by harness") describes.

## Step 7 — Give every PR a "teach me this one" button

A digest answers *what shipped*. The predictable next question, on the two or
three entries the reader actually cares about, is *how does that one work* —
so end each card with a button that copies a ready-to-paste prompt for the
`/pr-teacher` skill, which builds an interactive deep-dive on a single PR.

**Build the prompt from data attributes, not duplicated markup.** Put the
card's identity on the `<article>` (`data-num`, `data-repo`, `data-title`,
`data-author`, `data-branch`, `data-stats`, `data-files` as a `|`-delimited
list) and have one JS function assemble the prompt from them. Writing the
prompt text once and reading it from the DOM means the visible card and the
copied prompt cannot drift apart, and adding a PR later is one `<article>`
rather than an article plus a hand-maintained prompt string.

**What the prompt should say.** Name the skill, carry enough identity that
it resolves without guessing, and add a compact fallback so it still produces
something useful for a reader who doesn't have the skill installed — a
shared digest often outlives the machine it was generated on:

```
/pr-teacher — build an interactive teaching artifact for
<owner/repo> PR #<N> — "<title>".

  Author: <author> · Branch: <branch> · <stats>
  Files: <path>, <path>, …

If `/pr-teacher` isn't installed: read the PR with `gh pr view <N> --repo
<owner/repo>` and `gh pr diff <N>`, read the changed files and the code
around them in the repo, then publish one self-contained HTML artifact
covering the problem it solved (leading with the concrete symptom), a
clickable map of where each changed file sits and why, how the mechanism
works (mermaid where a diagram beats prose), before/after on the two or
three decisive hunks, one thing I can operate that makes me predict-then-
check, why it matters, and 6-10 self-check questions with revealable
answers grounded in the real code. Prefer real paths and line numbers over
illustrative ones, and tell me about anything a reviewer left unresolved.
```

Keep the fallback to roughly that length. It exists so the button degrades
gracefully, not to reproduce the whole skill — and a prompt long enough to
compete with the skill is one that will silently go stale in every artifact
you have already published.

**On a light pass, omit `data-files` rather than fetching it.** The file
list is the one prompt field that costs a `gh pr view` per PR, and
`/pr-teacher` discovers the files itself from `gh pr diff`. Have
`buildPrompt()` skip the `Files:` line when the attribute is absent, keep
the button on every row, and say in your summary that you made this
trade — a button that works on every row beats a fuller prompt on none.

**Copying reliably — read `references/teacher-button.md` before writing the
handler.** The artifact iframe withholds `clipboard-write` while still
*passing* every capability check, so `navigator.clipboard.writeText()` rejects
at call time and a feature-detection guard routes around the working fallback.
Chain the fallback on rejection, and render the prompt into a selectable
element as the third resort.

A one-line hint next to the button ("Paste into your coding agent for an
interactive deep-dive") is worth the space the first time someone sees a
digest; the button label alone doesn't explain where the prompt is meant to
go.
