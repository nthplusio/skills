# Filing a frozen plan

This file is shared. `triaging-test-feedback` owns it, and every skill that files through `scripts/triage.py` carries an identical copy; a test fails when a copy differs. `$RUN/settings.json` is the calling skill's own section, such as `triage` or `meetings`, from `skills_config.py get`. The ledger's shape and verdicts are in `references/findings-ledger.md`.

## Show one frozen plan

```bash
python3 <this skill>/scripts/triage.py plan $RUN/ledger.json --tracker $RUN/tracker.json --settings $RUN/settings.json > $RUN/plan.json
```

Show the owner the plan's hash, each numbered write with its `evidence`, the reported-only findings, the decisions with their owners, and the fields that took a default (`defaulted`). Each write carries the source link at the finding's offset, or the finding's own `link`, and the finding's frames, attached when the skill's `evidence.frames` is `attach` and `tracker.capabilities.attachment` is `native`, and otherwise linked. Links are written into the body or comment. Before showing the plan, check that the session's tools can add an attachment; if they cannot, set `tracker.capabilities.attachment` to `none` for the run and build the plan again. Keep the long analysis in the run folder; the owner reviews the plan.

Approval names the hash. Any change to the ledger makes a new plan and needs a new approval.

## File the approved plan

Only with an approval of the current hash and `tracker.writes` set to `ask`. First refresh what the snapshot step collected, because a plan can wait days for approval:

- Refresh the candidate snapshot and recheck each `new` write for a duplicate filed since the snapshot.
- List the changes merged since the snapshot, such as `git log <snapshot commit>..origin/<branch>` and the forge's PR search, and check each write's finding against them in the code as it is now, not by title. A fix merged since the snapshot makes a comment or a new ticket stale.

A match goes back to the verdict step, usually as `fixed_not_deployed`, and the new plan needs a new approval. Record the commit you checked against in the run folder so the next refresh starts there.

```bash
python3 <this skill>/scripts/triage.py pending $RUN/plan.json --approved <hash> --filed $RUN/filed.jsonl --tracker $RUN/tracker.json
```

`pending` refuses unless `tracker.writes` is `ask`.

For each pending write, in order:

1. Read the exact place the write goes into JSON and run `triage.py marked $RUN/plan.json --write W1 --readback <file>`. Do not search the tracker for the marker: search misses text deep in a description, list results cut descriptions short, and trackers escape the marker's brackets when they store it, which `marked` allows for. For a comment, close or merge, read the target ticket with every comment. For a create, list every ticket under the planned parent, or, with no parent, every ticket in the write's team created since the run began, and fetch each one in full. If `marked` names a ticket, record `existing` and skip to the readback.
2. For a comment, close or merge, read the target's comments posted since the snapshot. If one already says what the write says, or contradicts it (such as a fix that now covers what the comment calls missing), do not write: record `failed` with a note and take the finding back to the verdict step. Do the same for any write when a change merged since the refresh touches the code its finding names.
3. Make exactly the planned write through the configured tracker, with every item in its `evidence`: attach each `attach` file to the ticket.
4. Record it: `triage.py record $RUN/filed.jsonl --plan $RUN/plan.json --write W1 --status done --ticket <id> --url <url>`. Record `failed` with a note on an error and continue.
5. Read the whole ticket back into JSON and run `triage.py compare $RUN/plan.json --write W1 --readback <file>`. A difference is fixed now or reported, never left for later.

The log stores each write's marker, so rerunning `pending` resumes from it even after a revised plan renumbers the writes.

## Report

Build the report from `filed.jsonl`: done, existing, failed and remaining writes, each with its link, plus the reported-only findings and open decisions. Update any audit document so it no longer says the tracker is untouched.

List every create whose `defaulted` names a field, and every `unmatched_owner`, so the owner sees what went out without an assignee.
