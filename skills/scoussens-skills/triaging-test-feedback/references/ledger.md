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
      "frames": [{"id": "<frame id>", "file": "frames/N1.png"}],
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

`build` is `null` until the exact build is known. `kind` is `bug`, `feature` or `observation`. `confidence` is `high`, `medium` or `low`.

## Verdicts

Each verdict carries exactly these fields; anything else is an error.

| `type` | Fields | Filing writes |
| --- | --- | --- |
| `new` | `team`, `parent`, `priority` (`urgent`, `high`, `medium`, `low`), `title`, `body`; optional `assignee`, `status`, `labels`, `related` | Create a ticket |
| `fold_into` | `ticket`, `comment` | Comment on the ticket |
| `tracker_lags` | `ticket`, `pr`, `comment` | Comment, then close |
| `merge_tickets` | `keep`, `duplicate`, `comment` | Mark `duplicate` as a duplicate of `keep` |
| `fixed_not_deployed` | `pr`, `commit` | Nothing; needs `build.commits` |
| `confirms_fix` | `ticket` | Nothing; needs `build.commits` |
| `already_filed` | `ticket` | Nothing; the ticket was filed from this recording, as `triage.py cited` shows |
| `conflicts_with_decision` | `source` | Nothing |
| `needs_decision` | `owner`, `question` | Nothing |
| `no_ticket` | `reason` | Nothing |

The plan appends `triage-key: <recording id>/<finding id>` to every body and comment it writes. Filing searches for that line before writing, so a rerun cannot file twice. A field the verdict leaves open takes `tracker.create`'s default and is listed in the write's `defaulted`.

## Readback

`triage.py compare` reads the JSON you build from the tracker's response: for a create, `title`, `team`, `parent`, `priority`, `status`, `assignee`, `labels`, `related` and the full `body`; for a comment, close or merge, `comments` (full text), `state` and `duplicate_of`. Use the tracker's display names for team, priority and status, as the plan does.
