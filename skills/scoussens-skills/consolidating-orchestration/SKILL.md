---
name: consolidating-orchestration
description: Cleans up the repository when orchestration finishes. Use to condense a finished plan in place, record what shipped and what remains, and turn lasting decisions into linked architecture decision records (ADRs). Not for live progress reports, deciding open questions or deleting run state.
---

# Consolidate orchestration

Leave one permanent result at `docs/plans/<slug>.md`. Git keeps the working plan; the decision ledger keeps the rulings. This is a local documentation change, not permission to commit, push, publish, update trackers or clean up private files.

## Check before editing

1. The lead identifies **every** contributing run, including retries and successor runs. Read live `run.py next <workspace>` from `orchestrating-work` for each. Before replacing an active plan require `repositoryPlan.readyToConsolidate` for each run: settlement, acceptance, worker closure, committed records and no outstanding effects, approvals or scoped questions. A report or a worker's handoff cannot substitute for live state. If a run is missing, stale or blocked, keep the plan active and report the hold.
2. The only exception to acceptance is an explicitly cancelled goal. Verify the owner's cancellation and `delivery: cancelled`, settlement, closure and reconciliation of effects and workers. Record a **partial** result with the cancellation source, unfinished criteria and any abandoned questions. A stopped worker is not a cancelled goal.
3. Compare the plan at `HEAD` with the index and working tree. Read the criteria, independent verification, delivery receipts and relevant rulings and notes in the configured ledger and companion files listed by `next.repositoryPlan.files`. Scope is the `- D1: ...` rows under `## Decisions` in the committed plan, not all entries in the repository. If the plan is uncommitted, scope is incomplete or a ruling conflicts with the result, stop for reconciliation before condensation. Preserve human edits; hold on overlapping changes you cannot safely reconcile.

## Replace working detail with the result

Replace `<!-- orchestration-plan: <slug> <sha256> -->` with `<!-- orchestration-result: <slug> -->` on its own line. Substitute the file stem for `<slug>`. This tells the orchestrator to stop refreshing the file. A plan consolidated before this marker keeps `<!-- orchestration-outcome: <slug> -->` and `## Outcome` until you next consolidate it; then switch both.

Keep the title and use these nonempty level-two sections. Remove obsolete schedules, checklists and progress logs from the narrative, not the evidence or history.

- `## Result`: what changed and for whom. Start with `Cancelled:` for a partial cancellation.
- `## Criteria and evidence`: each original criterion, its verdict and the check result or durable evidence at the revision checked. Identify gaps explicitly.
- `## Delivery`: distinguish verified locally, integrated, pushed, merged and released. Cite only observed receipts. Say what was not delivered.
- `## Follow-ups`: remaining work, known owner and next check, or `None.`
- `## Decisions`: one line per scoped ID using the exact ledger status, disposition and plain-text summary. Keep `- None recorded.` when there were no IDs.

```text
- D1: answered ADR [Store source dates](../adr/0004-source-dates.md) · Keep the original offset for audit exports.
- D2: standing local · The agent chose a temporary fixture for this test only.
- D3: vetoed local · Reverted the proposed retention change.
```

Use `ADR` only for a choice future changes must respect, such as a compatibility constraint or a storage boundary. Verify the actual answer, not the recommendation, or the shown and still standing agent choice within its authority. Attribute it accurately. Keep incidental, superseded, withdrawn, vetoed and unresolved choices `local` with their reason. A replaced answer keeps status `answered`; follow `supersededBy.by` to the current ruling. `open` belongs only in a cancelled partial result. Recheck work affected by vetoes before claiming acceptance.

Reuse the matching ADR or follow the repository's numbering and directory convention (default `docs/adr/`). Keep the relative link on the decision row. Each record needs `Status: Accepted` or `## Status` with `Accepted`, and nonempty `## Context`, `## Decision` (or `## Choice`) and `## Consequences`. Explain the constraint, choice over alternatives and trade-offs. Preserve earlier decisions; link a successor rather than rewriting history. Never invent approval, evidence or rationale to fill a heading.

## Verify locally

From the repository root, run `python3 -B <this skill>/scripts/check.py docs/plans/<slug>.md` (Git and Python 3.9+). For an established alternative ADR directory add `--adr-dir docs/decisions`. The read-only checker compares the working result to `HEAD` and the live ledger. Exit zero checks structure, scope, status and ADR links, not run readiness or the truth of the prose.

Review the diff and new ADRs against the evidence, then recheck live readiness. Report any drift as a hold. Leave the ledger, notes, grants, private recovery, run history and unrelated files untouched. On repeat, update only changed facts in the same files; if nothing changed, leave no new diff. Report paths, verification and remaining work.
