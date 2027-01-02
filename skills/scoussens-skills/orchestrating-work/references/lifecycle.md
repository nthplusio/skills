# Worker lifecycle and authority

Read this before you close a worker, act on an owner's permission, hand the run to another lead, or resume after losing your context. `scripts/lifecycle.py` decides and `run.py` records. Nothing in either launches, archives or messages an agent: you do that with the host's tools, then record what the host showed.

The run keeps these records in `lifecycle.json` beside `state.json`. Only the recorder writes it. Plan limits constrain the work. They cannot grant a new external effect. If the file cannot be read, [recover the verified generation](recovery.md). Never start the records again: that would forget grants and pending effects.

## Every entry starts an epoch

`resume` opens an epoch for each run. When entering one run separately, use:

```
run.py reconcile <workspace> --entry --writer <you>
```

Earlier observations cannot authorize a new action. They still identify work that already started. An effect you intended and never settled turns `uncertain`: it may have run. Next, list the workers with the host and record the listing:

```
run.py observe <workspace> --writer <you> --seen <token> --source "<the tool you used>" --file <listing.json> [--pages N] [--partial]
```

`listing.json` holds a `workers` array. For each worker record `handle`, `title`, `kind`, `model`, `effort`, `state`, `archived`, `parent` and `uniqueEvidence`. List anything that exists only with that worker, for example `"uniqueEvidence": ["unpublished changes", "inspection log"]`. Use `[]` only after preserving the changes, handoff and every sole copy outside the worker. Omit the field if you cannot confirm the inventory. That blocks a new archive.

List every page, archived workers included. Pass `--partial` when you could not, because a partial listing never shows that a worker is gone. An observation counts for `--fresh-minutes` (15 by default) and only in its epoch. Observe again after the worker's task changes before you act.

Fetch a new listing on each entry. Preserve its ISO timestamp with timezone in `observedAt` when transforming the listing. The recorder takes the earliest of that timestamp, `--observed-at` and file modification time. Never refresh cached results by rewriting the file.

Then run `run.py reconcile <workspace>`. It changes nothing and prints:

- `discrepancies`: a model mismatch, a recorded worker missing from a complete listing (`missing`, never a closure), a recorded close the host does not show (`close-unconfirmed`), and a reserved launch the host shows (`unrecorded-launch`).
- `unmatched`: workers the host shows and no record holds, each `related`, `unrelated` or `unknown`. Classify them with `classify --as`. An unknown worker is never closed. Adopt a related one with `adopt`.
- `modelUnverified`: running workers whose model the host did not report. An unreported model does not prove compliance.
- `holds`: uncertain operations and unknown launches, which must not be retried until a lookup settles them.
- `pendingApprovals`: closures that need the owner. Ask once, for all of them, through `decision-needed`.
- `idle`: why each idle worker is open. Collect missing handoffs, integrate completed work, review expired holds and settle outstanding closures. Leave unknown workers untouched.
- `actions`: what you may do now, each with its `command`.
- `wake`: running attempts without a report path. Inspect them without blocking and recover any results. Permission to monitor does not schedule a check.
- `counts`: open workers, finished workers still open, reservations, pending approvals, retained workers, unknown workers and uncertain operations. They are counted once per handle.
- `capacity`: worker slots every run under the same `.orchestrate/` directory holds. `reserve` and `dispatch` refuse a launch that would overfill the shared pool.
- `checkpoint`: the digest of `state.json` as it stands, which `transfer` needs.

## Check the assignment before sending work

`next.launchable` suggests a batch of new workers that fit together. `ready` alone says nothing about free slots, shared paths, frozen checks or the host inventory. For one task, read `next.preflight[task].fresh` for a new worker or `next.preflight[task].reuse[handle]` for a worker holding a slot. An explicit `null` means that reservation alone passes now. A refusal gives its `kind` and `message`. A missing handle is not a recommendation.

Reserve one assignment at a time. Run `next` after each write. If the host already shows the attempt title, reconcile it before sending any brief. If a check fails under lock, read `reason` and refresh `next`. For a plan without seats, record the launch with `dispatch` as before.

Each reservation holds a provisional slot until a worker binds to it. All runs under the goal read the same evidence. Count distinct worker handles, even if two workers started under the same task and attempt. Seeing the same handle twice consumes one slot. The owner’s start ceiling still counts each recorded dispatch, including reuse.

A title identifies one assignment. When `sync` replaces or removes a task, the recorder keeps the previous title and its terms, even before `reserve`. A task keeps its title when `sync` leaves its own plan entry unchanged and no brief was issued under that title. A delayed listing from any member still counts that start against the owner’s ceiling and holds its original storage. Use the title `reserve` returns, including its suffix. Never reconstruct one from the task name. Dropped tasks keep their record if entry, goal, ref and criteria match.

`detached-launch` identifies a worker outside the current assignment. Restore a removed task from its original plan and preserve the worker’s result. If a replacement took that attempt, a failed replacement does not free the original. Observe the original idle or archived in a complete listing before retrying. This frees capacity but never refunds a start. A missing worker, partial listing or restart cannot establish inactivity.

The recorder checks the proposed recovery against the same inventory and limits as the write. If `next.preflight[task].fresh.blockedBy` names a shortage, restore space at the claimed location and observe again. If it names a changed assignment, restore and sync the original plan and recover the exact issued brief. Never expand a verifier's proof limits to fit a later plan.

Follow any `settle` action in `reconcile` first. A working title holds capacity and write paths, but cannot identify a delivered brief. For a seated start without a prepared send, retrieve the unedited file the worker saved in its inbox. Add `--inbox <handle> <file>` to `observe` with a complete listing of that worker. Repeat the option for separate workers. Never substitute a lead draft, even if only one exists.

For `unbound`, the host saw the exact title before reservation. In the owning run, use `reserve --task <task> --reuse <handle>` with the handle `reconcile` names. Later plans may differ, but not the task's seat, model, proof limits, paths or brief. This also works for a worker this run adopted before reservation, even if it has since finished and been archived. Adoption alone proves no start. The recorder still needs the working observation and, for a seat, the saved inbox. This gives no permission to send anything. Bind when those terms hold; when they cannot, `release --task <task> --evidence <why>` keeps the witnessed start.

For `launch-receipt`, record the named handle once with `dispatch`, using the brief already sent and, for a seat, the original routes and effective model and effort. Use the original brief even if an owner veto changed a ruling. This records a start, not approval for a new send. A verifier that started under a stale ruling cannot certify the new one. Never prepare another send, start a replacement or release the slot for an observed start.

Keep other runs out of the worker’s original write paths until it finishes or you confirm it has a separate checkout. Editing or removing its task leaves those paths and exclusions in force, even when the host listing arrives after the edit.

For `launch-disputed`, resolve the conflicting or incomplete listing before recording the start. A prepared send still requires the exact delivery receipt below. An idle acknowledgement alone counts as no start.

For a seated task that needs specific tools, inputs, scratch space or proof, declare `fit` in the plan. For example:

```json
{"environment":"native","tools":["simulator"],"inputs":["candidate"],"bytes":800000000,
 "route":"transfer","collect":"report","proves":["R2"],"independentOf":["build"]}
```

Include `environments` in the complete listing. Each entry names `name`, lists `tools`, `inputs`, `routes`, `collect` and `proves`, and maps safe scratch `locations` to available bytes. Mark scarce environments `scarce: true`. Use stable identities across runs. Check other reservations and use the returned `claim.location`. A portable result cannot cover a native criterion. Verifiers cannot check their own contributions. Use `independentOf` for additional task names whose contributors must sit out.

### Send a seated assignment once

1. Generate the current brief. Run `reserve --task <task>` for a new worker or add `--reuse <handle>` for an idle worker on the right model and effort. Check the host's effective configuration first. If an authorized switch requires a message, use one acknowledgement with no task work where supported. If you cannot confirm it, choose a compatible worker or record the hold.
2. For a new worker, use the reserved title and request only acknowledgement. Observe all workers after reservation. Include the idle handle, `archived: false`, effective `model` and `effort`, available `routes` and `collect` arrays and its `environment` or scarce status. Mark a pending change `queued: true`. Do not count it as effective.
3. Immediately before sending, run `dispatch --prepare` with the exact task, handle, brief, route, collection method and any branch or candidate arguments. Only success authorizes sending that brief once. Correlate the returned `send.id` with the host message. Do not prepare again if the response or send is uncertain.
4. Inspect the original handle. Observe its effective seat and `delivery: {"id":"<send.id>","state":"received"}` only when the host confirms that message. If the receipt is missing, use `observe --inbox` with the worker's saved copy. Its SHA-256 must match `send.brief` byte for byte. Confirm activity or, for an idle worker, pass the new `delivery.result` reference as `--evidence`. Use only a result first seen for this handle after preparation and tied to this send. A result from an earlier assignment or another run of the goal proves nothing. Follow `reconcile` to record `dispatch` without `--prepare`.
5. After interruption, use `next.reserved` and inspect the same message before replacing anyone. Idle alone proves nothing. Only confirmed non-delivery permits `release --task <task> --evidence <reference>` after preparation: observe `delivery.state: "absent"` for the same ID. Account for unused acknowledgement workers through adoption and normal closure.

### Record a start that differed from the plan

Follow `reconcile` on the original handle. When it requests `dispatch --reason`, explain why the confirmed start differed. Use `--brief` with the worker’s exact copy. Never use `--prepare` or resend to repair a record.

- For a model switch, observe the effective model and effort with the receipt and activity or new result. Add `--model <model>@<effort>` exactly as observed. The reason records a seat exception for this attempt only. The verifier must still be independent.
- For a corrected brief, supply `observe --inbox <handle> <file>`. If a send was prepared, include the matching `delivery.id` and `state: "received"` in that observation. Preserve the assignment identity, verification target and entire criteria block as issued. After a veto or amendment, record the earlier start with that copy and verify the changed requirements on a fresh attempt.
- In a run without seats there is no inbox. Observe the worker at work, then `dispatch` with the exact brief it received. The recorder matches it to the brief issued before the start. Add `--reason` when you corrected that brief before sending it. The identity line and criteria block must be as issued.

The attempt’s `reservation.deviation` compares the plan with the observed start and names the receipt and reason. The attempt and its saved brief describe what ran. Use `complete` on that same attempt.

## Verify the original message or rule

Record each permission the owner gives beyond their kickoff answers, with the message it came from:

```
run.py grant <workspace> --writer <you> --seen <token> --principal <owner> --action archive --target T-abc \
  --source-channel owner-direct --authenticated --source-ref <link to the owner's message> [--until <ISO time>]
```

Actions are `publish`, `spend`, `disclose`, `delete`, `change-access`, `archive`, `push`, `open-pr`, `merge`, `transfer`, `monitor` and `launch`, or `*`. A target ending in `*` covers a prefix. `--deny` records a prohibition, which wins over every grant and every spelling of a branch. Denying `push` also stops merges into it.

**Let the owner give a permission by letter.** On an `approval` card, add `"grant": {"action": "push", "target": "release/2"}`, and `until` if it should end, to the option that allows it. Name one target, without a wildcard, in that option's text; the card prints exactly what the letter allows. When you record the verified answer with `reply-card` or `link-ruling`, it returns the `grant`, which covers the goal. This needs a version 8 ledger and a run that reads the owner's messages. Without either, and for `*`, a transfer, a revoke or a prohibition, ask for the typed line.

Only the issuer can revoke a grant. For an owner prohibition, use `grant <workspace> --writer <you> --seen <token> --revoke <grant-id> --principal <owner> --source-channel owner-direct --authenticated --source-ref <release-message>`. A host rule cannot lift it.

If the release changes or disappears, the prohibition applies again. Restore the exact original or record a newer release from the issuer with a fresh reference. A release lifts only the named prohibition. Revoked permission stays revoked until the issuer gives a new grant.

For `launch`, target the task name. A current prohibition blocks new starts and reuse even if the task has no `launchRule` or already has a reservation. Unrelated tasks can still start.

If the owner pauses work or prohibits a launch after reservation, check `next` before releasing the slot. Inspect any pending send or launch effect first. Record confirmed delivery without resending. If the task never started, account for any unused acknowledgement worker and release the reservation. A disputed release keeps the pause in force.

Follow [original authority](intake.md) before granting, revoking or acting. Only `owner-direct` and `host-rule` with a matching observation carry authority. Refresh the host snapshot before a new effect. A legacy grant without an observation needs a fresh verified grant. For a quotation or unauthenticated source, `grant` exits nonzero and saves nothing. Retry with the authenticated original and check the returned grant ID. Determination never grants permission.

## Each effect runs once: intent, check, execute, settle

**Already archived:** follow `reconcile` to record the receipt. One command records every known inactive worker whose latest fresh, complete observation is this listing and shows `archived: true`. It also settles matching archive intents. For a single pending intent, `reconcile` offers `effect --settle` directly. Neither path requires releasing retention, proving an empty inventory, getting permission or calling the host again. Repeating the record with a current token makes no second close. Resolve active assignments and unknown identities separately.

```
run.py record-close <workspace> --writer <you> --seen <token> --evidence <observation id>
```

**New effects:** check `next.storage.current`. If it is not, run the command the hold names. It sets or saves the [store](recovery.md) and needs no approval. Then observe again.

You can archive a worker this run dispatched once `reconcile` offers `archive`. Preserve its handoffs and unique evidence first. A fresh, complete observation must show `state: "idle"`, `archived: false` and `uniqueEvidence: []`. Adopted workers and plans with `"closeWorkers": false` require the owner's verified grant. Respect prohibitions and host restrictions even with a grant. Permission to archive does not authorize reassignment.

```
run.py effect <workspace> --writer <you> --seen <token> --intend archive --target T-abc
run.py effect <workspace> --writer <you> --seen <token> --check <op>        # right before you act
# archive the worker with the host's tool
run.py effect <workspace> --writer <you> --seen <token> --settle <op> --outcome done --evidence "<observation id>"
```

`--intend` checks authority and, for `archive`, that the worker is done, known and freshly observed. A second intent on the same action and target returns the first operation, so you never run the effect twice. Settling an archive as `done` needs a fresh observation showing `archived: true`, and it records the close in `state.json`. After an interruption, `reconcile` says how to settle each uncertain operation from what the host shows: `done` when the effect happened, or `absent` when it did not. Only after `absent` may you intend the effect again. `close` still works for runs that keep no lifecycle records.

For `effect --intend launch --target <task>`, refresh the original grant, any owner ceiling and, for seated work, the listing of all workers first. `--intend` applies the same launch rules as `reserve` and records nothing when one fails. `--check` applies them again, then takes the task's existing slot or reserves one. It consumes permission before returning `operation.title`. Launch once under that title. For seated work, ask only for acknowledgement, settle the launch and follow the seated dispatch steps above.

Without a configured seat, observe all workers after the check. To settle `done`, cite the complete listing that showed exactly one new handle under `operation.title` with `state: "working"` and `archived: false`. After re-entry, refresh the listing even if the worker has finished. `reconcile` supplies the original observation ID for `--evidence`. Record the resulting `launch-receipt` as above. To settle `absent`, confirm that the launch never happened and the complete listing has no worker under that title.

If you lose the reply, inspect the host for the reserved title. Never repeat `--check` to recover permission. Settle `done` for an observed launch. Only confirmed non-execution permits `absent`. If the listing shows only an earlier worker, settle the missing replacement under its own checked title, then reconcile the earlier worker. Do not start another replacement.

### Free only attributable space

Inspect build outputs and safe alternate locations first. Set `inspectedOutputs: true` on the environment after inspection. Include only resources the run created or explicitly adopted in the complete listing's `resources` array. For example:

```json
{"origin":"created","source":"build receipt 1","owner":"build","environment":"native",
 "identity":"scratch-output","generation":"1","location":"scratch","bytes":40000000,
 "users":[],"evidence":[],"policy":"disposable","present":true,
 "personal":false,"shared":false,"liveInput":false}
```

Use `policy: "keep"` unless the output is disposable. List active users and evidence dependencies. Never delete personal or shared data, live inputs, active outputs or unique evidence. `preflight` lists candidates, not permission. Ask the owner only for the remaining `shortfall` after checking alternatives.

Use the exact returned `run|environment|identity|generation` as the target for a verified `delete` grant and `effect --intend delete`. A wildcard cannot grant disposal. Observe again after intent, run `effect --check` once, then act on that generation only. Inspect the result and cite the new observation ID in `--evidence`. For `done`, explicitly observe `present: false`. A new generation or an omitted resource proves nothing. If the operation did not happen, observe the same generation still present and settle `absent` before reconsidering it. An interrupted check never authorizes another execution.

## A lead waits only on a named condition

`next`, `stop-check` and the turn-end watchdog read the same obligations. A report does not settle a ruling or record missing evidence. Once the tasks pass, record the independent checks for any remaining criteria before stopping.

If `resume` lists `plan-fix`, read the failed final check's handoff in `next.obligations.fixes`. [Reject a defect the starting version already had](findings.md#block-only-on-what-this-work-broke). Add a fix task for each other failure, add those tasks to the verifier's `dependsOn` and run `sync`. The verifier waits for the fixes to pass and for you to integrate them. If you rejected every defect, it can run again at once.

### Check what a ruling still requires

Read `obligations.followUps`. An explicit task link takes precedence, even when it names another run. If work has no link or an answered decision has no consequence, the recorder uses the tasks that decision blocked in this run. Record the consequence with `decisions.py consequence` or supply the missing link with `decisions.py update <id> --task <rootSlug/task>`.

If a follow-up names `unplanned` local tasks, add them to `plan.json` and run `sync`, or correct the task links. The work still blocks delivery from every run of the same goal.

An outside party's work is `referred`. Work that an unfinished task still carries is `deferred`. Once its local tasks finish, a follow-up is `blocked` if an open owner question holds it, otherwise `actionable`. Both keep `goalAccepted` false. Check actionable work even while another worker runs. Record the change with `implemented`, then the independent check with `verified`, or `drop` it with the owner's reason. A change awaiting proof needs only the check.

### Keep a worker only while a condition holds

For a finished, open worker, use `classify --as retained --until task:<name>|decision:<id>|follow-up:<id>`. Repeat `--until` for multiple pending conditions. A review time alone cannot keep a worker open. While any condition holds, even a grant cannot authorize a new archive. Once the last condition clears, revisit the worker in `toClose`.

Read `obligations.retained[].pending` for the current conditions. If a task splits into two replacements, the hold follows both, including later replacements. It clears when the last successor finishes or the owner retires the work by cancellation, withdrawal or acceptance with limits. Running successors still hold context. Releasing context never changes a review verdict.

A referral only holds closure when you explicitly retain a worker for it. The lead waits on the named party, records the answer with `decisions.py resolve <id> --outcome <evidence>`, then revisits the worker.

A retained worker still occupies a slot. If it holds the only slot for its own review, preserve the evidence and use `classify --handle-id <id> --as related --note <why>` to end retention. This releases no slot by itself. Follow the usual approval and closure steps, then launch an independent verifier. An unseated run with only classifications in `lifecycle.json` can still use `close`.

For legacy `close`, use one owner question with `--block` for each `closureBlock` in `toClose` that still needs a question. For example, `--block close:demo/look/1` identifies the first attempt of `look` without putting its worker handle in the ledger. Only a shown, open question with that exact block lets you wait for the answer. Wait for the owner's agreement before closing.

### Confirm how the lead will return

After `resume`, observe the workers again. A seated run uses the newest observation by capture time in this epoch, including a single-worker lookup. An inspection after that lookup can confirm a restart. It cannot explain away a missing or archived worker or a model conflict. Resolve `obligations.workerChecks` and recover stalled workers before waiting.

New workers default to `--collect report`, including on `--route transfer`. Confirm the worker can report and the [standing monitor](coordination.md#standing-monitor) covers its current attempt before yielding. If either is missing, set an owner-authorized `--wake schedule` or keep working. A report deadline cannot wake the lead. Reserve `--collect wait` for short local commands the lead runs.

## Models and seats

Include `profiles` in a full observation when the host confirms a usage limit or recovery, for example `{"primary":{"state":"limited","evidence":"quota notice 42"}}`. Reconcile outstanding reservations. Run `sync --model-event primary-limited --evidence "quota notice 42"` with that exact evidence. Only future work with configured `backup_seats` can switch. Keep healthy workers and existing limits. Repeat for `backup` as needed. Only an observed `restored` event justifies switching back. A reset estimate cannot substitute. Changing leads still requires transfer.

`lifecycle.resolve_seat(task, settings)` turns a task's `seat` (`mechanical`, `standard`, `judgment`, `verifier` or `sublead`, or a settings key) into the model, effort and reason from the run's frozen settings. A task with only `model` keeps that model. When the host shows a worker on another model than the one recorded, stop it and launch on the seat, or keep it with `run.py except --task <name> --reason "<why>"`.

## Transfer needs a grant, a checkpoint and a new epoch

Knowing the writer's handle grants nothing. The owner grants `transfer` with `--target <lead id> --recipient <new handle>` for the whole leadership, including every run. Require a verified durable checkpoint. The new lead verifies the state, then runs:

```
run.py transfer <workspace> --writer <new> --seen <token> --from <old> --grant <grant id> --checkpoint <reconcile's checkpoint>
run.py reconcile <workspace> --entry --writer <new>
```

The ownership revision goes up by one, and the old handle is fenced: `takeover` refuses it from then on. The new lead's request list starts with its own conversation. Give it the `unsettledRequests` that `transfer` prints, and ask the owner to repeat any that still matter. No effect runs until the new writer has opened its own epoch.

## Host commands

How to list workers, read their models, archive or stop them and wake yourself depends on the harness. Use the "Worker lifecycle" entry in your harness's adapter ([Amp](amp.md), [Claude Code](claude-code.md), [Codex](codex.md) or [Cursor](cursor.md)). Check each tool's own parameters before you rely on those names. When a host cannot list workers or report models, say so to the owner and treat its workers as unverified.
