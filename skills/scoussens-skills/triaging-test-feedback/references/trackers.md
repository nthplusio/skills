# Tracker notes

What a run learned about each tracker's connection. Read the section for `tracker.kind` before the snapshot step. The workflow never depends on these notes; they save the calls a wrong guess costs. Add a section when a run learns something about another tracker, and say which harness's connection it came from, since tool names differ between harnesses.

This file is shared with every skill that files through `triage.py`.

## Linear

Learned through the Linear MCP connection on Amp, whose tools are `ListIssues`, `RetrieveEntities`, `PostComment` and `CreateIssue`.

- **Find the cited tickets first.** `ListIssues` with view `All` and the filter `{"description": {"$contains": "<recording id>"}}` returns every ticket whose text names the recording, in one call. A full sweep is then needed only for findings those tickets do not cover.
- **Text filters** take only `$contains` and `$notContains`, and they match case. Search `Image` and `image` separately.
- **Date filters** take `$after` and `$before` with a calendar date, such as `{"updatedAt": {"$after": "2026-10-15"}}`. `$gt` and `$lt` are refused.
- **No filter by identifier.** Fetch known tickets with `RetrieveEntities`, passing `{"type": "Issue", "id": "UI-997"}` for each and the fields under `selectByType: {"Issue": {...}}`. It refuses `select`.
- **Field names** differ from the ledger's: the parent is `parentIssue`, the state is `status` with its kind in `statusType`, and the team's short name is `team.key`.
- **Descriptions are cut** in list results unless the selection asks for more, as in `"description": {"limit": 30000}`. A page holds at most 50 tickets; use `skip` for the next page. One `code_exec` run on Amp allows about 50 calls, so list first and fetch full text only for the tickets a finding may match.
