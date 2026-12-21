---
name: triaging-test-feedback
description: >-
  Turns testing recordings and tester feedback into a prioritized, placed and
  deduplicated ticket plan, checked against existing tickets and the code the
  tester actually ran, then files the approved plan in the repository's
  configured tracker and reads every write back. Use when asked to triage a
  test session, audit tickets from a recording, or file tickets from tester
  feedback. Not for a meeting summary or for working a ticket.
---

# Triage test feedback

Turn what a tester said and showed into tickets a developer can pick up. Nothing reaches the tracker until the owner approves one frozen plan, and filing writes only what that plan lists.

The tracker is whatever the repository configured. Read it; never assume one.

## 0. Read the settings

```bash
python3 <this skill>/scripts/skills_config.py get tracker --declaration <this skill>/config/tracker.section.json --root <repository>
python3 <this skill>/scripts/skills_config.py get triage --declaration <this skill>/config/triage.section.json --root <repository>
```

Save the outputs as `$RUN/tracker.json` and `$RUN/triage.json`. Keep the run folder outside the repository, at `${XDG_STATE_HOME:-~/.local/state}/triage/<repository>/<recording>/`. Read every file `tracker.policy` and `triage.placement` point to. If `tracker.kind` or the intake parents are missing, offer `configuring-skills` before going on; do not guess them. Name any `personal_overrides` and `ignored` keys in the plan.

## 1. Settle intake

Confirm, in one message:

- **The recordings and other feedback,** such as chat threads. Each later review recording is an input too: it revises the ledger and needs a new plan.
- **The exact build each tester ran.** Use the environment's `build_lookup` from the settings. If it is unknown, ask its `owner`. Record it as `build.commits` in the ledger. Without it, no finding can be "fixed but not deployed"; the script refuses that verdict.
- **The scope:** which tracker project and teams to search, from the settings.

## 2. Pull out the findings

Read the whole transcript, paging until the source says it ended. Write one finding per distinct problem into `$RUN/ledger.json` (shape in [`references/ledger.md`](references/ledger.md)) with the tester's exact quote, speaker, recording offset, area and kind. Take priority from the tester's own words, mapped by the placement rules; default to medium.

For a UI finding, download the frames at that offset and look at them. Save frame IDs and files in the finding now; IDs can change on a later read. A frame download link may refuse a plain HTTP client; take the image from the tool's reply, or fetch the attachment with the harness's file command (`amp files get` on Amp). Cite only links a tool returned. Never build a link by hand.

## 3. Snapshot what already exists

Collect once into `$RUN/candidates.json` as `{"tickets": [...], "queries": [...]}`, so matching never needs a per-term sweep:

- Tracker tickets in the configured project and teams, open plus closed within `candidates.window_days`, with identifier, title, full description, state, team, parent and url. List any query that failed or hit a limit; an unsearched team is a gap, not a clean result. Tracker tools may truncate descriptions in list results and cap calls per run: list first, then fetch full text in batches under the cap, writing each batch to the run folder so the text never passes through your context. Do not relay ticket data through a third-party sandbox without the owner's yes.
- Changes merged after the tester's build, such as `git log <build>..origin/<branch>` and the forge's PR search.
- Decision meetings within `decisions.window_days`, so a settled question is not raised again. A review meeting held after the session may have filed tickets already; read it too.

Then list the tickets already filed from this recording:

```bash
python3 <this skill>/scripts/triage.py cited $RUN/candidates.json --recording <recording id>
```

## 4. Assign verdicts and verify them

Give each finding exactly one verdict (`new`, `already_filed`, `fold_into`, `fixed_not_deployed`, `tracker_lags`, `merge_tickets`, `conflicts_with_decision`, `needs_decision`, `confirms_fix` or `no_ticket`) and a confidence. A finding a `cited` ticket already holds is `already_filed`, which writes nothing. Use `fold_into` on such a ticket only when the comment adds something the ticket lacks, such as a missing frame, a corrected cause or a scope gap; a recheck that agrees with the ticket is not news. Apply the placement rules: never hang new work under a done parent; use the intake parent and link the done ticket as related.

Then verify by default, before anything is shown. Split the findings by area and give each area to a read-only subagent with the ledger, candidates and placement file, all as file paths; the candidate snapshot is too large to read whole, so each queries it. Write one shared brief to the run folder and have each subagent write `$RUN/verdicts-<area>.json`. Each checks the cause against the code, looks for duplicates and related not-started tickets that should parent it, and makes the ticket clear enough for a developer to pick up. Observations count too: check every PR merged after the build against them, because a value the tester only noticed can be a fixed defect's symptom. Review each area's verdicts yourself before merging them into the ledger. Run `python3 <this skill>/scripts/triage.py check $RUN/ledger.json` until it passes; its counts are the only counts you report.

## 5. Show one frozen plan

```bash
python3 <this skill>/scripts/triage.py plan $RUN/ledger.json --tracker $RUN/tracker.json --triage $RUN/triage.json > $RUN/plan.json
```

Show the owner the plan's hash, each numbered write with its `evidence`, the reported-only findings, the decisions with their owners, and the fields that took a default (`defaulted`). Each write carries the recording link at the finding's offset and the finding's frames, attached when `evidence.frames` is `attach` and `tracker.capabilities.attachment` is `native`, and otherwise linked. Links are written into the body or comment. Before showing the plan, check that the session's tools can add an attachment; if they cannot, set `tracker.capabilities.attachment` to `none` for the run and build the plan again. Keep the long analysis in the run folder; the owner reviews the plan.

Approval names the hash. Any change to the ledger makes a new plan and needs a new approval.

## 6. File the approved plan

Only with an approval of the current hash and `tracker.writes` set to `ask`. First refresh what step 3 collected, because a plan can wait days for approval:

- Refresh the candidate snapshot and recheck each `new` write for a duplicate filed since step 3.
- List the changes merged since step 3, such as `git log <snapshot commit>..origin/<branch>` and the forge's PR search, and check each write's finding against them in the code as it is now, not by title. A fix merged since the snapshot makes a comment or a new ticket stale.

A match goes back to step 4, usually as `fixed_not_deployed`, and the new plan needs a new approval. Record the commit you checked against in the run folder so the next refresh starts there.

```bash
python3 <this skill>/scripts/triage.py pending $RUN/plan.json --approved <hash> --filed $RUN/filed.jsonl --tracker $RUN/tracker.json
```

`pending` refuses unless `tracker.writes` is `ask`.

For each pending write, in order:

1. Read the exact place the write goes into JSON and run `triage.py marked $RUN/plan.json --write W1 --readback <file>`. Do not search the tracker for the marker: search misses text deep in a description, list results cut descriptions short, and trackers escape the marker's brackets when they store it, which `marked` allows for. For a comment, close or merge, read the target ticket with every comment. For a create, list every ticket under the planned parent and fetch each one in full. If `marked` names a ticket, record `existing` and skip to the readback.
2. For a comment, close or merge, read the target's comments posted since the step 3 snapshot. If one already says what the write says, or contradicts it (such as a fix that now covers what the comment calls missing), do not write: record `failed` with a note and take the finding back to step 4. Do the same for any write when a change merged since the refresh touches the code its finding names.
3. Make exactly the planned write through the configured tracker, with every item in its `evidence`: attach each `attach` file to the ticket.
4. Record it: `triage.py record $RUN/filed.jsonl --plan $RUN/plan.json --write W1 --status done --ticket <id> --url <url>`. Record `failed` with a note on an error and continue.
5. Read the whole ticket back into JSON and run `triage.py compare $RUN/plan.json --write W1 --readback <file>`. A difference is fixed now or reported, never left for later.

The log stores each write's marker, so rerunning `pending` resumes from it even after a revised plan renumbers the writes.

## 7. Report

Build the report from `filed.jsonl`: done, existing, failed and remaining writes, each with its link, plus the reported-only findings and open decisions. Update any audit document so it no longer says the tracker is untouched.
