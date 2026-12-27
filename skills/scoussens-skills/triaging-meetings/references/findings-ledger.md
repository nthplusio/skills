# The findings ledger

`$RUN/ledger.json` is the single record of a triage run. `scripts/triage.py check` validates it, and every count, plan and report comes from it.

```json
{
  "recording": {"id": "3da5f5d4", "source": "thenact", "title": "Testing feedback", "url": "<link a tool returned>"},
  "build": {"environment": "staging", "commits": {"web": "95e0e70", "api": "2a2fa11"}, "source": "System Health, Build tab"},
  "findings": [
    {
      "id": "N1",
      "quote": "the arrows should go left and right",
      "speaker": "Tester",
      "at": "1:02:03",
      "frames": [{"id": "<frame id>", "file": "frames/N1.png", "url": "<link a tool returned, if any>"}],
      "area": "grid",
      "kind": "bug",
      "confidence": "high",
      "evidence": ["<links and file paths a tool returned>"],
      "verdict": {"type": "new", "team": "UI", "parent": "UI-757", "priority": "medium",
                  "title": "Row arrows move the wrong way", "body": "<the developer-ready ticket>"}
    }
  ]
}
```

`build` is `null` until the exact build is known. A finding needs `at`, a recording offset, or `link`, where it was said when the source has no offsets, such as a chat message. `kind` is `bug`, `feature`, `task`, `decision` or `observation`. An optional top-level `attendees` maps each person named in the source to their tracker user, such as `{"Ana Ruiz": "ana@example.com"}`. `confidence` is `high`, `medium` or `low`.

## Verdicts

Each verdict carries exactly these fields; anything else is an error.

| `type` | Fields | Filing writes |
| --- | --- | --- |
| `new` | `team`, `priority` (`urgent`, `high`, `medium`, `low`), `title`, `body`; optional `parent`, `assignee`, `owner`, `status`, `labels`, `related` | Create a ticket; `owner` becomes the assignee through `attendees` |
| `fold_into` | `ticket`, `comment` | Comment on the ticket |
| `tracker_lags` | `ticket`, `pr`, `comment` | Comment, then close |
| `merge_tickets` | `keep`, `duplicate`, `comment` | Mark `duplicate` as a duplicate of `keep` |
| `fixed_not_deployed` | `pr`, `commit` | Nothing; needs `build.commits` |
| `confirms_fix` | `ticket` | Nothing; needs `build.commits` |
| `already_filed` | `ticket` | Nothing; the ticket was filed from this recording, as `triage.py cited` shows |
| `conflicts_with_decision` | `source` | Nothing |
| `needs_decision` | `owner`, `question` | Nothing |
| `decided` | `decision`, one sentence | Nothing; the report lists it |
| `no_ticket` | `reason` | Nothing |

The plan appends `[triage-key: <recording id>/<finding id>]` to every body and comment it writes. The closing bracket keeps one marker from matching inside another, such as N2 inside N20. Before writing, filing reads the target ticket's comments, every ticket under the planned parent, or, for a ticket with no parent, every ticket in the team created since the run began, for that line, so a rerun cannot file twice. The filing log stores the marker, so a revised plan resumes by finding.

Each write's `evidence` lists the recording link at the finding's offset, or the finding's `link`, and its frames, inside the plan's hash. A frame is `attach` (its `file`) when `evidence.frames` is `attach` and `tracker.capabilities.attachment` is `native`, and otherwise a `link` to its `url`. A frame with no `url` cannot be linked; the plan stops and asks for one. Each link the body or comment does not already hold is written into it as an `Evidence:` line. A create writes the tracker's own names: `priority` through `tracker.priority_scale`, `labels` through `tracker.labels` (a verdict's label key such as `needs-info`, plus the label for the finding's `kind` when one is configured), and `tracker.project` when set. A `new` verdict's team must be one of `tracker.teams` when that list is set. A `new` verdict with no `parent` files at the top of the project and lists `parent` in `defaulted`; its readback must show no parent. Any other field the verdict leaves open takes the default for the write's team from `tracker.create.teams`, else `tracker.create`'s default, and is listed in the write's `defaulted`. An `owner` with no entry in `attendees` leaves the assignee open and appears as the write's `unmatched_owner`.

This file is shared with every skill that files through `triage.py`, and `references/filing.md` describes the filing steps.

## Readback

Trackers rewrite Markdown when they store it, so `marked` and `compare` read stored text as a reader sees it: escaped characters unescaped, wrapped links and labelled reference tags reduced to their text, and every bullet mark treated alike. A label read back under its group, such as `Type › feature`, matches the planned `feature`. A comment or body still has to match the plan word for word.

`triage.py compare` reads the JSON you build from the tracker's response: for a create, `title`, `team`, `parent`, `project`, `priority`, `status`, `assignee`, `labels`, `related` and the full `body`; for a comment, close or merge, `comments` (full text), `state` and `duplicate_of`; for any write, `attachments` (the names of the files on the ticket). `compare` checks that every evidence link is in the text and every attached file is on the ticket. Use the tracker's display names for team, priority and status, as the plan does.
