# Quality gates

`scripts/quality.py` holds a run to the criteria it started with. It freezes them once, and only a recorded ruling changes them afterward. It generates every brief from the frozen text and says which criteria current evidence covers. The recorder imports handoff findings into `<workspace>/quality.json` alongside the attempt.

`init` freezes the criteria of a seat plan. Use `freeze` after adding tasks. Every quality write takes the latest `next.token` as `--seen`. From then on `run.py` enforces three things:

- No task launches while `plan.json` states criteria the record does not hold, or while the record is lost or unreadable.
- Every new send needs the task’s current criteria block. Recording a start that already happened needs the original brief.
- `next` reports `quality` and gives `goalAccepted: true` only when every live criterion has current passing evidence.

## Criteria

`freeze` takes `acceptanceCriteria` as run criteria `R1`, `R2` and so on, and each task's `acceptance` as `<task>.1`, `<task>.2`. Each criterion keeps its source, version and digest. `originalDigest` never changes. A run criterion also keeps the proof the owner approved with it, and the criteria block quotes both. It keeps the [strength of evidence](verification.md#evidence-strong-enough-to-pass) they approved too. An amendment changes the wording and never the proof or its strength. If the owner wants a different proof, retire the criterion and add a new one under their ruling.

Give every new task a non-empty `acceptance` list in `plan.json`, then run `sync` and `freeze`. If any new task lacks checks, `freeze` names it and adds nothing. It never rewrites a frozen criterion. Edits to frozen criteria show up as drift and stop launches until the plan matches the record again.

To change a criterion, record a ruling in the decision ledger. For an owner ruling, [link the original](intake.md) with `run.py link-ruling --purpose amend` first. On Amp and in Claude Code, only an answer to a [requirement card](amp.md#change-a-requirement) can do this. Then use:

```bash
quality.py amend <workspace> --writer <you> --seen <token> --decision D7 --criterion R2 --text "<new wording>"
quality.py amend <workspace> --writer <you> --seen <token> --decision D8 --criterion fix-login.1 --retire
quality.py amend <workspace> --writer <you> --seen <token> --decision D7 --add-to run --text "<new criterion>"
```

Only an answered ask, which is the owner's ruling, changes a run criterion. A task criterion also accepts a standing `decided` entry naming that criterion at the frozen policy level and revision. A veto restores the previous constraint. A missing, open, withdrawn or vetoed decision is refused. After an amendment, edit `plan.json` to match and run `sync`. A task that leaves the plan keeps its criteria until an amendment retires them.

## Briefs

```bash
quality.py brief <workspace> --writer <you> --seen <token> --task <name> [--decision D#]... [--report "<how to report>"] > brief.md
```

Redirect stdout as shown to save the brief. `--save-to <path>` tells the worker where to save its copy; it does not write a file.

For a task with `request`, cite each current answered ask imported from its original message with `--decision`. If the recorder refuses a citation, [link the ruling](intake.md) to the same source and part before retrying. Omitting the flag cannot remove a required citation.

This prints the task's whole brief in the order `briefs.md` gives. It includes the goal, the task, its boundaries and the criteria block, followed by inputs, working rules and the handoff format. The block quotes the run criteria, the task's criteria and, for a verifier, its target's criteria verbatim. Then it lists the rulings that apply. These are the amendments behind those criteria, answered asks that held the task, and any decision you name with `--decision`. Each line gives the decision's question and what holds, such as `- D1 Which export format? Holds: Write CSV files. [3fa2c81b90de]`. An answer by letter, or accepting the recommendation, gives the option's text; other answers give the owner's words, or on version 8 your sentence once shown. The code in brackets changes with the ruling. The block's last line is `Criteria digest:`.

Each issued brief records the format of its block. After an upgrade that rewords these lines, the recorder still compares a brief you already sent in its own format, so do not resend it.

Keep the exact brief you send. The worker’s saved inbox identifies which full brief it received, even if you issued several drafts before reservation. Regenerating the brief cannot change the worker’s assignment. If you corrected a draft before sending it, [record the observed difference](lifecycle.md#record-a-start-that-differed-from-the-plan). Never substitute a later draft, even after an owner veto or an edit to the result.

An amendment, a newly answered ask or a veto of a cited decision changes the block. Start a fresh attempt with the current block to verify changed requirements. Recording the earlier start gives that verifier no credit for a new ruling, file or commit. For a short follow-up on unchanged work, include the `--block-only` output.

## Evidence

```bash
quality.py check <workspace> --writer <you> --seen <token> --criterion R1 fix-login.1 --outcome pass|fail|inconclusive \
  --expected "<what should hold>" --observed "<what was seen>" --method "<how>" --reviewer <verifier handle> \
  [--result-file <path> | --result-revision <sha> --of run|<task> | --receipt <source> --observed-at <time> [--content <file>]] \
  [--fresh-until <time>] [--depends-on Q3] [--decision D#]...
```

In Git, commit the integrated work before generating the final brief. The full brief names HEAD, or the branch you pass as `--candidate-ref`, and puts its commit in the handoff template. `dispatch` uses the brief's ref unless you pass another. A change outside the run records can invalidate the overall verdict even when an individual file still passes.

For work integrated in place, the final verifier's full brief lists each literal file in its dependencies' `pathsAllowed` and the digest of its bytes. If any listed file changes or disappears, send a fresh verifier attempt before recording a pass or delivering the goal. This applies even before the first `check`, after `resume`, and when the check names a different file, folder or revision.

If the sole producer declares one literal file and the brief lists it, omit the result flags to check those exact bytes. Otherwise name the exact result checked. Use `--of run` only when the verifier checked the entire checkout at that commit, not as a substitute for an uncommitted file.

- `--result-file` takes a file's or a folder's bytes.
- `--result-revision` takes a commit. For `--of run` the result is the HEAD of the run's root. For `--of <task>` it is the task's integrated commit, or its head commit when it is not integrated yet.
- `--receipt` takes a timestamped observation of something outside the files, such as a calendar or a search. It requires `--fresh-until`.

For a pass, use the exact handle of a final verifier whose recorded handoff passed on this attempt. The reviewer must not have produced what it judges. That rules out every agent that worked the task and, for a run criterion, every worker and you, since you integrated the result. `--producer` adds anyone else. A producer may record `fail` or `inconclusive`, but never `pass`.

Each criterion follows the answers that held its work or its prerequisites, the decisions in the briefs the workers received and any replacement answers or vetoes. A run criterion covers its contributing tasks even when you omit those decision IDs.

Use `--decision` for additional rulings. A citation applies to every criterion you name with it. If only R1 depends on the answer, cite it when checking R1 alone. A later check of R1 and R2 together inherits that citation for R1 alone, even with a different verifier. Editing the answer reopens R1. Changing the result both criteria share reopens both.

Each criterion's latest check determines its evidence state. [Findings](findings.md) survive later passes: check `blockingFindings` and `allCovered` before claiming coverage. Evidence goes stale for the affected criteria when:

- its result's bytes or revision changed, or can no longer be observed;
- its criterion was amended;
- a ruling changed or the host can no longer confirm the linked original;
- its task or its final verifier started another attempt;
- the owner corrected the goal or added a directive, the planned outcomes changed, or a producer's scope or integration changed;
- its `--fresh-until` passed;
- a check it depends on is stale or did not pass.

Missing, stale, failed and inconclusive evidence all count as gaps. `next` names each requirement citing a superseded decision: amend it, or justify it with `keep-citation`. `quality.py status` lists every criterion with its state and reason. If the owner's original message is unavailable, restore access and check again. If the owner changed the answer, [link the new ruling](intake.md) or [record the original veto](decisions.md) with `reply-card`, supersede the earlier decision and verify the affected work again. A new verifier cannot replace the owner's authority. Keep legacy checks within their recorded limits without inventing an original.

For changed results, send the updated inputs to a fresh final verifier attempt, then record its findings. Reviewing decisions, generating a brief or repeating `check` with the old reviewer cannot verify changed bytes.

## Acceptance across the goal

A goal can have several runs: a run started with `init --goal <id>` contributes to that goal. `goalAccepted` in `next` speaks for its own run only. `goalWide` in `next` speaks for the goal. It lists every run linked to the goal with one state, and accepts the goal only when every run is accepted or withdrawn and at least one is accepted.

| State | Meaning |
| --- | --- |
| `accepted` | The run's own `goalAccepted` is true now. |
| `open` | Something still keeps the run from acceptance; `blockers` says what, such as a task that has not passed, a stale criterion or an unsettled decision queue. A run that has not started, such as later-phase work, is open. |
| `unchecked` | The run cannot be checked now, for example because its `plan.json` was edited and not synced. |
| `withdrawn` | The owner withdrew the run from the goal. It neither blocks nor delivers the goal, and it launches nothing more. |

Each run needs its own current evidence. A pass in one run never covers a criterion of another, even when both use the same IDs. Other goals do not count. A legacy model-only run can still show `allPassed` locally. If it contributes to a seated goal without independent verification, `goalWide` reports it as `unchecked`. Carry its work into a configured seat plan, verify it there and obtain owner approval before withdrawing the old run.

The check reads every run again each time, so a change after integration reopens an earlier run. When a later run's commit moves HEAD past what an earlier run's final verifier checked, that pass and every `--of run` check of that run go stale. Before the goal can be delivered, the earlier run needs a fresh final check and a new check of its criteria.

A passing `--of run` check stays valid at its original candidate through that run's closing records: its generated plan, required decision records with unchanged rulings, and one conversion of the committed plan to a result with any new linked ADRs. The recorder checks every commit. A merge, hand edit or unrelated change invalidates the check even if later reverted. `acceptance.release` stays false at the new revision. After `resume`, observe the workers again before reading goal acceptance and closeout.

Three things require `goalWide` to be accepted:

- `record --kind delivery`, which also requires the run's own `goalAccepted`. It stores the latest check of every live criterion of each accepted run, with its state and run name, and the state of every run.
- A `complete` verdict from `stop-check`. When a sibling has work the lead can do, `continue` names that workspace and the action. Look in `goalWide.actions` before waiting. A genuine external hold does not create work.
- `readyToConsolidate` in `next` for a delivered outcome. Consolidation also requires closeout across runs, including after cancellation.

A delivered goal whose evidence goes stale keeps its status, and `next` adds a notice that the evidence is no longer current.

To stand down a run, such as one a continuation replaced, the owner must authorize the withdrawal:

```bash
run.py record <workspace> --writer <you> --seen <token> --kind withdraw --principal owner --source-ref <message> --authenticated --text "<why>"
```

Withdrawal applies only to an open goal and refuses while a task is running or reserved or an effect remains unsettled. Record the same authorization separately in each run it names. Withdrawal ends production work. Reconcile any remaining workers and effects before releasing the lead. Withdrawal grants no permission to archive a worker. A cancelled goal cannot be delivered.

## Stop after one repair with documented limits

For a goal with a single contributing run, the owner can accept the remaining defects after one repair and a fresh failed final review. A standing decision alone gives no authority. [Link the original answered ask](intake.md) with `run.py link-ruling --purpose limitation`. The trusted observation must bind the goal, member, exact attempts, full reviewed commit and remaining finding IDs. For example, the owner's authorized part could read:

```json
{"kind":"ruling","purpose":"limitation","scope":"goal","goal":"dates","run":"first","condition":{"after":"review@8","repair":"repair@1","review":"review@9"},"reviewedRevision":"<full commit>","exceptions":{"review@9:date":"The second date remains uncertain. Confirm it with the source before publication."}}
```

If the earlier instruction did not name the result and its limits, obtain the owner's confirmation of that scope. Keep both original verifier handoffs. At the exact reviewed commit, record the current decision with `run.py accept-limits <workspace> --writer <you> --seen <token> --decision D7`. Report `accepted-with-limits` with the exceptions and failed criteria. This closes work without changing any checks, granting release authority or claiming delivery. Worker closeout still applies.

Finish decision notes before accepting limits. Commit the closing ruling and its notes from `next.repositoryPlan.files`. If the repository plan is missing or stale, use `plan-record` and commit its exact output. You can commit these files together or the ledger first. Keep the configured ledger path and rulings unchanged. Commit later ledger publication updates separately.

Once `readyToConsolidate` is true, record a partial result with the failed criteria and documented limits, without claiming delivery. Keep the decision rows from the committed plan. A closing ruling without a row stays in the ledger. In the same commit as the result, add only new accepted ADRs linked from those rows under `docs/adr/` or `docs/decisions/`. Reuse existing ADRs without editing them. `next` checks each commit since review. A merge, hand-edited active plan, changed ruling or unrelated file reopens the goal even if you revert it later.

## When the record is missing

If `quality.json` is gone while a `.bak` sits beside it, or stored briefs quote a criteria digest, the run is in fault. No task launches, `next` shows `quality.fault`, and `freeze` refuses. Restore the [verified generation](recovery.md#change-runtimes-as-a-whole-generation) with its matching runtime. Do not freeze again: that would trust `plan.json` as it is now instead of the criteria the run started with.
