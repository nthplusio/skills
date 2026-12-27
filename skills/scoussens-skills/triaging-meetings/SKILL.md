---
name: triaging-meetings
description: >-
  Turns one meeting's action items, defects, requests, decisions and open
  questions into a researched, placed and deduplicated ticket plan, checked
  against existing tickets and the code, then files the approved plan in the
  repository's configured tracker and reads every write back. Use when asked
  to triage a meeting, file tickets or action items from a call, or turn
  meeting notes into work. Not for test sessions (use triaging-test-feedback),
  digests across many meetings (use meeting-index), or minutes.
---

# Triage a meeting

Turn what a meeting asked for into tickets a developer can pick up, and keep what it decided out of the tracker. Nothing reaches the tracker until the owner approves one frozen plan, and filing writes only what that plan lists.

The tracker is whatever the repository configured. Read it; never assume one.

## 0. Read the settings

```bash
python3 <this skill>/scripts/skills_config.py get tracker --declaration <this skill>/config/tracker.section.json --root <repository>
python3 <this skill>/scripts/skills_config.py get meetings --declaration <this skill>/config/meetings.section.json --root <repository>
```

Save the outputs as `$RUN/tracker.json` and `$RUN/settings.json`. Keep the run folder outside the repository, at `${XDG_STATE_HOME:-~/.local/state}/triage/<repository>/<meeting>/`. When the home directory does not survive the session, use the harness's persistent folder instead. Read every file `tracker.policy` and `meetings.placement` point to. If `tracker.kind` is missing, offer `configuring-skills` before going on; do not guess it. Intake parents are optional: when one is unset, new tickets of that kind file at the top of the project. Name any `personal_overrides` and `ignored` keys in the plan.

## 1. Settle intake

Confirm, in one message:

- **The meeting,** by its source and id, and any notes, chat thread or later meeting on the same topic. A later meeting revises the ledger and needs a new plan.
- **The attendees,** each mapped to a tracker user. Start from `meetings.attendees`, and ask about anyone who owns an item and has no mapping. Record the map as the ledger's `attendees`. An owner with no mapping stays unassigned; never guess a user from a spoken name.
- **The scope:** which tracker project and teams to search, from the settings.

Read the source the way `meeting-index` describes in its source contract: find the meeting by id or date, then read its content by id.

## 2. Pull out the items

Read the whole transcript, paging until the source says it ended. Write one finding per distinct item into `$RUN/ledger.json` (shape in [`references/findings-ledger.md`](references/findings-ledger.md)) with the speaker's exact quote, speaker, and recording offset (`at`), or a `link` to where it was said when the source has no offsets.

| Item | `kind` | Usual verdict |
| --- | --- | --- |
| Someone agrees to do something | `task` | `new` with an `owner`, or `fold_into` an existing ticket |
| Something is broken | `bug` | `new`, `fold_into` or `already_filed` |
| Something is asked for | `feature` | `new` under the request parent, or `fold_into` |
| A choice is made | `decision` | `decided`, which writes nothing |
| A question stays open | `observation` | Research it (step 3); `needs_decision` if it stays open |

Take a due date only when someone said one, and write it in the body. Take priority from the speakers' own words, mapped by the placement rules; default to medium. Most talk is neither an item nor a decision: leave it out.

## 3. Research the open questions

Before any verdict, check every claim and open question against the code, docs and tickets. Give each area to a read-only subagent with the ledger, the transcript and the placement file as file paths, and have it write `$RUN/research-<area>.json` with the answer and its source for each finding. An answered question folds into the item it belongs to, or becomes `no_ticket` with the answer as its reason. A question that stays open becomes `needs_decision` with an owner from the meeting.

## 4. Snapshot what already exists

Collect once into `$RUN/candidates.json` as `{"tickets": [...], "queries": [...]}`. Read the `tracker.kind` section of [`references/trackers.md`](references/trackers.md) first; when the tracker can search ticket text, search it for the meeting id before any sweep.

- Tracker tickets in the configured project and teams, open plus closed within `candidates.window_days`, with identifier, title, full description, state, team, parent and url. List any query that failed or hit a limit; an unsearched team is a gap, not a clean result. List first, then fetch full text in batches, writing each batch to the run folder.
- Changes merged since the meeting, such as `git log <commit at the meeting>..origin/<branch>` and the forge's PR search.

Then list the tickets already filed from this meeting:

```bash
python3 <this skill>/scripts/triage.py cited $RUN/candidates.json --recording <meeting id>
```

## 5. Assign verdicts and verify them

Give each finding exactly one verdict and a confidence. A finding a `cited` ticket already holds is `already_filed`. Use `fold_into` only when the comment adds something the ticket lacks. A `decision` finding is `decided`: the plan reports it and the tracker gets nothing. When the repository enables `maintaining-business-rules`, offer each decision to that registry after the report; write nothing there without the owner's yes. A fix merged since the meeting makes a bug `no_ticket` with the PR as its reason.

Apply the placement rules: never hang new work under a done parent, and file a `task` only when the rules say it deserves a ticket. A new `task` goes under `meetings.intake.task`, a `bug` under `intake.defect` and a `feature` under `intake.suggestion`, unless the placement rules name a better open parent. When that key is unset, file it with no parent, at the top of the project; never borrow another kind's parent. Have read-only subagents check each `new` and `fold_into` for duplicates and related not-started tickets, and review their verdicts yourself. Run `python3 <this skill>/scripts/triage.py check $RUN/ledger.json` until it passes; its counts are the only counts you report.

## 6. Freeze, approve, file and report

Follow [`references/filing.md`](references/filing.md): show one frozen plan, file it once the owner approves its hash, read every write back, and report from the filing log. The snapshot step there is step 4, and the verdict step is step 5. The report also lists every `decided` finding and every question still open, with its owner.
