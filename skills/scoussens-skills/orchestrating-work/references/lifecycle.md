# Worker lifecycle and authority

Read this before you close a worker, act on an owner's permission, hand the run to another lead, or resume after losing your context. `scripts/lifecycle.py` decides and `run.py` records. Nothing in either launches, archives or messages an agent: you do that with the host's tools, then record what the host showed.

The run keeps these records in `lifecycle.json` beside `state.json`. Only the recorder writes it. Plan limits constrain the work. They cannot grant a new external effect. If the file cannot be read, [recover the verified generation](recovery.md). Never start the records again: that would forget grants and pending effects.

## Every entry starts an epoch

`resume` opens an epoch for each run. When entering one run separately, use:

```
run.py reconcile <workspace> --entry --writer <you>
```

Observations from earlier epochs stop counting. An effect you intended and never settled turns `uncertain`: it may have run. Next, list the workers with the host and record the listing:

```
run.py observe <workspace> --writer <you> --seen <token> --source "<the tool you used>" --file <listing.json> [--pages N] [--partial]
```

`listing.json` holds `{"workers": [{"handle", "title", "kind", "model", "effort", "state", "archived", "parent"}]}`. List every page, archived workers included. Pass `--partial` when you could not, because a partial listing never shows that a worker is gone. An observation counts for `--fresh-minutes` (15 by default) and only in its epoch. It also stops counting for a worker once that worker's task changes after the observation.

Fetch a new listing on each entry. Preserve its ISO timestamp with timezone in `observedAt` when transforming the listing. The recorder takes the earliest of that timestamp, `--observed-at` and file modification time. Never refresh cached results by rewriting the file.

Then run `run.py reconcile <workspace>`. It changes nothing and prints:

- `discrepancies`: a model mismatch, a recorded worker missing from a complete listing (`missing`, never a closure), a recorded close the host does not show (`close-unconfirmed`), and a reserved launch the host shows (`unrecorded-launch`).
- `unmatched`: workers the host shows and no record holds, each `related`, `unrelated` or `unknown`. Classify them with `classify --as`. An unknown worker is never closed. Adopt a related one with `adopt`.
- `modelUnverified`: running workers whose model the host did not report. An unreported model does not prove compliance.
- `holds`: uncertain operations and unknown launches, which must not be retried until a lookup settles them.
- `pendingApprovals`: closures that need the owner. Ask once, for all of them, through `decision-needed`.
- `actions`: what you may do now, each with its `command`.
- `wake`: running attempts without a report path. In a seated run, permission to monitor does not schedule a check. Use a bounded wait or set an authorized check before yielding.
- `counts`: open workers, finished workers still open, reservations, pending approvals, retained workers, unknown workers and uncertain operations. They are counted once per handle.
- `capacity`: worker slots every run under the same `.orchestrate/` directory holds. `reserve` and `dispatch` refuse a launch that would overfill the shared pool.
- `checkpoint`: the digest of `state.json` as it stands, which `transfer` needs.

## Check the assignment before sending work

`next.launchable` suggests a batch of new workers that fit together. `ready` alone says nothing about free slots, shared paths, frozen checks or the host inventory. For one task, read `next.preflight[task].fresh` for a new worker or `next.preflight[task].reuse[handle]` for a worker holding a slot. An explicit `null` means that reservation alone passes now. A refusal gives its `kind` and `message`. A missing handle is not a recommendation.

Reserve one assignment at a time. Run `next` after each write. If the host already shows the attempt title, reconcile it before sending any brief. `dispatch` consumes the reserved slot. For seated reuse, observe delivery on the reserved handle before recording it. If a launch check fails under lock, read `reason` in the refusal and refresh `next` before acting.

## Verify the original message or rule

Record each permission the owner gives, with the message it came from:

```
run.py grant <workspace> --writer <you> --seen <token> --principal <owner> --action archive --target T-abc \
  --source-channel owner-direct --authenticated --source-ref <link to the owner's message> [--until <ISO time>]
```

Actions are `publish`, `spend`, `disclose`, `delete`, `change-access`, `archive`, `push`, `open-pr`, `transfer`, `monitor` and `launch`, or `*`. A target ending in `*` covers a prefix. `--deny` records a prohibition, which wins over every grant. `--revoke <grant>` ends a grant.

Follow [original authority](intake.md) before granting, revoking or acting. Only `owner-direct` and `host-rule` with a matching observation carry authority. Refresh the host snapshot before a new effect. A legacy grant without an observation needs a fresh verified grant. A relay, handoff, summary or note stays under `quoted` and authorizes nothing. Determination never grants permission.

## Each effect runs once: intent, check, execute, settle

Check `next.storage.current` before new effects. If recovery is local-only, use `resume --store` with an approved [private store](recovery.md) and observe again. Without one, report the held targets and remaining capacity. For archive, confirm a complete observation shows the worker idle and explicitly unarchived. If already archived, reconcile the receipt without another host call.

```
run.py effect <workspace> --writer <you> --seen <token> --intend archive --target T-abc
run.py effect <workspace> --writer <you> --seen <token> --check <op>        # right before you act
# archive the worker with the host's tool
run.py effect <workspace> --writer <you> --seen <token> --settle <op> --outcome done --evidence "<observation id>"
```

`--intend` checks authority and, for `archive`, that the worker is done, known and freshly observed. A second intent on the same action and target returns the first operation, so you never run the effect twice. Settling an archive as `done` needs a fresh observation showing `archived: true`, and it records the close in `state.json`. After an interruption, `reconcile` says how to settle each uncertain operation from what the host shows: `done` when the effect happened, or `absent` when it did not. Only after `absent` may you intend the effect again. `close` still works for runs that keep no lifecycle records.

## A lead waits only on a named condition

`next`, `continuation-check` and the turn-end watchdog read the same obligations. A report does not settle a ruling or record missing evidence. Once the tasks pass, record the independent checks for any remaining criteria before stopping.

If `resume` lists `plan-fix`, read the failed final check's handoff in `next.obligations.fixes`. Add a fix task for each failure, add those tasks to the verifier's `dependsOn` and run `sync`. The verifier waits for the fixes to pass and for you to integrate them.

### Check what a ruling still requires

Read `obligations.followUps`. An explicit task link takes precedence, even when it names another run. If work has no link or an answered decision has no consequence, the recorder uses the tasks that decision blocked in this run. Record the consequence with `decisions.py consequence` or supply the missing link with `decisions.py update <id> --task <rootSlug/task>`.

If a follow-up names `unplanned` local tasks, add them to `plan.json` and run `sync`, or correct the task links. The work still blocks delivery from every run of the same goal.

An outside party's work is `referred`. Work that an unfinished task still carries is `deferred`. Once its local tasks finish, a follow-up is `blocked` if an open owner question holds it, otherwise `actionable`. Both keep `goalAccepted` false. Check actionable work even while another worker runs. Record the change with `implemented`, then the independent check with `verified`, or `drop` it with the owner's reason. A change awaiting proof needs only the check.

### Keep a worker only while a condition holds

For a finished, open worker, use `classify --as retained --until task:<name>|decision:<id>|follow-up:<id>`. Repeat `--until` for multiple pending conditions. A review time alone cannot keep a worker open. While any condition holds, `obligations.retained` lists it, `toClose` and `reconcile` omit it from closures, and even a grant cannot authorize an archive. Once the last condition clears, revisit the worker in `toClose`.

A referral only holds closure when you explicitly retain a worker for it. The lead waits on the named party, records the answer with `decisions.py resolve <id> --outcome <evidence>`, then revisits the worker.

A retained worker still occupies a slot. If it holds the only slot for its own review, preserve the evidence and use `classify --handle-id <id> --as related --note <why>` to end retention. This releases no slot by itself. Follow the usual approval and closure steps, then launch an independent verifier. An unseated run with only classifications in `lifecycle.json` can still use `close`.

For legacy `close`, use one owner question with `--block` for each `closureBlock` in `toClose` that still needs a question. For example, `--block close:demo/look/1` identifies the first attempt of `look` without putting its worker handle in the ledger. Only a shown, open question with that exact block lets you wait for the answer. Wait for the owner's agreement before closing.

### Confirm how the lead will return

After `resume`, observe the workers again. A seated run uses the newest observation by capture time in this epoch, including a single-worker lookup. An inspection after that lookup can confirm a restart. It cannot explain away a missing or archived worker or a model conflict. Resolve `obligations.workerChecks` and recover stalled workers before waiting.

Only a working agent dispatched with `--collect report` on a reporting route can bring the lead back by report in a seated run. Its `deadline` is advisory. No clock resumes the lead then. Otherwise keep the turn open with `--wake wait --until <time>` within `limits.check_minutes`, or set an owner-authorized `--wake schedule`. Run `continuation-check` again when the wait returns.

## Models and seats

`lifecycle.resolve_seat(task, settings)` turns a task's `seat` (`mechanical`, `standard`, `judgment`, `verifier` or `sublead`, or a settings key) into the model, effort and reason from the run's frozen settings. A task with only `model` keeps that model. When the host shows a worker on another model than the one recorded, stop it and launch on the seat, or keep it with `run.py except --task <name> --reason "<why>"`.

## Transfer needs a grant, a checkpoint and a new epoch

Knowing the writer's handle grants nothing. The owner grants `transfer` with `--target <lead id> --recipient <new handle>` for the whole leadership, including every run. Require a verified durable checkpoint. The new lead verifies the state, then runs:

```
run.py transfer <workspace> --writer <new> --seen <token> --from <old> --grant <grant id> --checkpoint <reconcile's checkpoint>
run.py reconcile <workspace> --entry --writer <new>
```

The ownership revision goes up by one, and the old handle is fenced: `takeover` refuses it from then on. No effect runs until the new writer has opened its own epoch.

## Host commands

How to list workers, read their models, archive or stop them and wake yourself depends on the harness. Use the "Worker lifecycle" entry in your harness's adapter ([Amp](amp.md), [Claude Code](claude-code.md), [Codex](codex.md) or [Cursor](cursor.md)). Check each tool's own parameters before you rely on those names. When a host cannot list workers or report models, say so to the owner and treat its workers as unverified.
