# layout-rebuild: work done and remaining

The orchestrator thread ([T-orchestrator](https://example.org/threads/T-orchestrator)) is the only editor of this page. Lane threads read the mirror before starting a piece and report changes to the orchestrator by message instead of editing this page.

Lanes read the mirror with:

```bash
git fetch --quiet origin layout-rebuild-status && git show origin/layout-rebuild-status:STATUS.md
```

Last updated: 2026-11-05

## Where things stand

- **Outcome so far:** the walk menu and the JSON-driven drum work on the plan branch. Saved layouts are designed and waiting on two rulings.
- **Delivery head:** `layout-rebuild-plan` at [`ab5d078`](https://example.org/commit/ab5d078). [Hosted CI](https://example.org/runs/42017580376) green on the first run.
- **Mirror:** `STATUS.md` on branch `layout-rebuild-status`, committed only by the orchestrator. It has no pull request and is never merged.
- **Feedback:** manual review. Comment on this record naming the decision's id, such as `D1`, then [ask the editor to review it](https://example.org/threads/T-orchestrator). Comments alone do not start review.

## Lanes

| Lane | Worker | Branch | State | Now |
| --- | --- | --- | --- | --- |
| 1, integrator | [T-lane-1](https://example.org/threads/T-lane-1) | layout-rebuild-plan | Idle | Plan green at `ab5d078` |
| 2, data | [T-lane-2](https://example.org/threads/T-lane-2) | layout-rebuild-data | Held | Write-back held on the ID question |
| 3, look | [T-lane-3](https://example.org/threads/T-lane-3) | layout-rebuild-look | Working | Header walk, ticket 60 |

## How open questions get answered

The owner's rule, 2026-11-04: answers come from these sources, in this order:

1. Meeting recordings and transcripts (the project's meeting tools)
2. The design reference app
3. The existing web and API apps
4. When necessary: the development database, read only

Each open question first goes to a research thread with its sources, which returns a recommendation. Only a question the sources cannot settle goes to the owner, as an ask in the decisions ledger with what it is holding up and the sources checked in its notes file. The orchestrator decides reversible, in-scope questions itself and records them in the ledger as choices open to the owner's veto.

## Remaining work

### Decisions

The owner's decisions are entries in this repository's decisions ledger, `.nthplusio-skills/decisions.json`, kept with `decisions.py`. The overview above shows them: what waits on the owner and what each holds up, the answers open to veto, and every ruling. This record holds none of them.

### Lane work

- [ ] **Lane 2:** identity rows built locally and uncommitted; held on D1, the ID question, before it can freeze.
- [x] **Lane 3:** ticket 60 delivered at `084daf3`, hosted CI green.

## Done

| Date | Kind | What | Where |
| --- | --- | --- | --- |
| 2026-11-05 | Delivery | Ticket 27: the importer registers each delivery through the atomic apply. Checks: check 476, DB 306, importer 16, fixture 429, gitleaks clean. CI green on the first run ([run 42017580376](https://example.org/runs/42017580376)) | [`ab5d078`](https://example.org/commit/ab5d078) |
| 2026-11-05 | Delivery | Lane 3: ticket 60 live walk and the drum order fix. Checks: check 476, DB 286, fixture 429. CI green on the first run ([run 41995484614](https://example.org/runs/41995484614)) | [`084daf3`](https://example.org/commit/084daf3) |
| 2026-11-05 | Delivery | The fill-down rule pushed (docs only). Checks: check 470, DB 286. Hosted lab-1 failed on a known startup flake; the one authorized rerun failed the same way, so it is pushed but not CI-green | [`a4cbe1e`](https://example.org/commit/a4cbe1e) |
| 2026-11-04 | Other | Lane 3 started ticket 96 | Lane 3 |
