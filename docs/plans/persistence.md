<!-- orchestration-outcome: persistence -->
# Persistent orchestration

## Outcome

One lead can carry a goal across short assignments, interruptions and successor runs. The recorder keeps decisions, verification and worker closure separate. An imported run can now prove completion without rewriting its historical assignments.

## Criteria and evidence

The independent verifier checked `9f47bd4`. All four goal criteria and eight task criteria passed.

| Criterion | Evidence |
| --- | --- |
| Recover leadership after interruption or loss of the checkout | Pass. The recovery scenario restored the run from a separate store. The hook alone blocked writes on conflicting histories before resume. |
| Apply determination and require independent evidence across domains | Pass. Policy tests exercised the routing rules. Imported runs rejected unverified evidence, failed reviewers and moved candidates. |
| Reconcile assignments, permissions and closure | Pass. Incomplete observations failed the independent probes. The host confirmed the verifier archive and reconciliation found no open workers, approvals or uncertain effects. |
| Keep release checks deterministic and preserve existing contracts | Pass. `npm run verify` passed all 25 suites, including 398 orchestration tests. The verifier passed 28 scenario checks, 12 probes and 26 distribution checks. Both regressions failed against `5ac792e`. |

## Delivery

The earlier work reached `origin/main` at `5ac792e`. The recovery and closeout fixes were integrated and verified on local `main` only. No push or installation followed. Git preserves the working plan at `02478b1`. Private run evidence remains local to the workspace.

## Follow-ups

The lead should test whether a broad criterion linked to one narrow decision can mask unfinished planning before a worker wait. The checks above establish recorded coverage, not that the lead discovered every design question.

## Decisions

- D60: answered ADR [Persistent goals](../adr/0001-persistent-goals.md) · Use one operating model regardless of expected duration.
- D61: answered ADR [Decision routing](../adr/0002-decision-routing.md) · Configure when the lead decides and when the owner must answer.
- D62: answered ADR [Persistent goals](../adr/0001-persistent-goals.md) · Keep the workflow independent of the product or domain.
- D63: answered local · The owner authorized archiving the five original workers for this run only.
- D64: answered ADR [Repository outcomes](../adr/0003-repository-outcomes.md) · Preserve the plan and decision ledger in Git and condense the plan after closure.
- D65: answered ADR [Persistent goals](../adr/0001-persistent-goals.md) · Reassess stalled work instead of capping lifetime launches.
- D66: answered ADR [Decision routing](../adr/0002-decision-routing.md) · Record independent questions early and revisit dependent choices after rulings.
- D67: answered local · The owner authorized both recorder fixes, a recheck and the additional verifier archive for this closeout.

[Decision ledger](../../.nthplusio-skills/decisions.json)
