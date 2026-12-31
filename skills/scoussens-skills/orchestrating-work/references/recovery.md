# Recovery

Read this when you set up a lead's storage, come back with an empty context, lose a checkout, or see a recovery fault. `scripts/persistence.py` owns these records and is the only writer that recovers them. `scripts/run.py` and `scripts/recover.py` call it.

## The records

`run.py init` writes three records beside the run workspace, in the `.orchestrate/` folder that holds it. One operation writes them together with the run's `state.json`:

| Path under `.orchestrate/` | Holds |
| --- | --- |
| `leads/<id>.json` | The lead: handle, status, revision, ownership revision, reconciliation epoch, store, and which harness hooks have brought it back |
| `goals/<id>.json` | A goal: its lead, the outcome, criteria with IDs and a digest, and accepted evidence |
| `<slug>/parent.json` | The goal this run belongs to. `state.json` keeps its own schema. |
| `journal/<op>.json` | A write that spans records, saved before any of them changes |
| `migrations/pending.json` | The fenced replacement of a whole generation, including its fallback files |

Each run names its goal and each goal names its lead. New goals also list their contributing runs. Joining a goal records the membership and parent link together, including existing links for older goals. If a contributor disappears, restore its records before delivery. `leads`, `goals`, `journal` and `migrations` are reserved, so no run workspace may use those names.

A new run starts a new goal. Pass `--goal <id>` to `init` when the run continues an open goal of yours.

## Every write survives a crash

`run.py` writes each file beside the live one, flushes and checks it, and copies a valid live file to `<name>.bak`. Then it replaces the live file in one step and syncs the folder. A crash leaves the old file or the new one. A write that spans records goes to `journal/` first, with the digest each file must hold beforehand. `resume`, `init` and `import` finish every pending operation before they read anything. Finishing one twice changes nothing.

An operation stays pending when a file holds neither its expected bytes nor its new ones. `resume` names it as a fault. Compare the file with the journal entry, keep what is right, delete the journal file, then resume again.

## Change runtimes as a whole generation

Resolve the skill directory whose instructions the host loaded. Never select a cache folder by date. Use its `scripts/recover.py` to check the actual commands, including helpers that still run at an old path. The following previews write nothing:

```sh
python3 -B "$skill/scripts/recover.py" binding --root "$root" --handle "$lead" --skill "$skill" --recorder "$run_py" --quality "$quality_py"
python3 -B "$skill/scripts/recover.py" migrate --root "$root" --handle "$lead"
```

Compare `bound`, `expected`, `observed`, `helpers`, `policies` and the hook diagnostics. Use the returned `invocation` for all commands on this host. An adapter can pass `ORCHESTRATE_SKILL`, `ORCHESTRATE_RUN_PY` and `ORCHESTRATE_QUALITY_PY` to identify its paths. Fix an incorrect path before changing the records. `resume` reports a mismatch before advancing the entry epoch. Without hooks, use the matching `run.py resume` manually.

1. Review every affected run and root, active attempt, reservation, grant, remaining budget and changed default. For a schema 7 lead, keep a separate copy of the original skill. Stop hooks and other writers, including ledger edits. With the original recorder, finish ordinary journals, settle outstanding effects, sync the last consistent plan and verify a durable checkpoint. Stop that recorder too. Isolate the old checkout from all writable records and the store. A local fence cannot stop a different copy elsewhere.
2. Preview again. For each lead, use its `source` digest as `$digest`. Confirm isolation with `--cutover` only when no other writer can act:

   ```sh
   python3 -B "$skill/scripts/recover.py" migrate --root "$root" --handle "$lead" --previous-skill "$old_skill" --source "$digest" --apply --cutover
   ```

3. If interrupted, repeat the same command with the same runtime. Keep `.history-conflict` and `migrations/pending.json` in place. Never move the intent into `journal/`, copy a single `.bak` over a live file, or start a writer against a mixed generation. On conflict, preserve both sets and reconcile the named bytes against the verified checkpoint. Unknown versions, damaged backups or missing history require recovery of the whole set.
4. Compare the receipt's obligations and preserved facts before any new write. Read `recover.py rollback --root "$root" --handle "$lead"` for the available generation. To reverse the cutover, keep writers isolated and repeat that rollback command with `--apply --cutover`. Switch to its returned original invocation. The store pins the verified prior checkpoint across rotation. **The first subsequent write or external effect closes rollback**, including a normal `resume`. After that, reconcile forward.
5. [Rehearse a reservation](#rehearse-a-reservation-before-resume) before resuming live work. After a successful rehearsal, check `binding`, then `resume` on the original root. Compare obligations across entries. Repeat the verified steps with fresh observations and tokens. Migration disables monitoring. Recheck each host independently before enabling it.

The recorder maps area and outcome labels to permanent keys from the last synced plan. A changed or ambiguous subject needs review. Keep existing criterion, decision and attempt IDs. A settings refresh records the previous policy and does not release an owner constraint.

`limits.dispatches` no longer sets a launch ceiling. If `launchBudget.clarify` shows a previous value or increase, explain the changed premise and ask the owner once for the goal. Keep unrelated work moving. Record the owner's answer in the decision ledger and link the original with `link-ruling --purpose budget`. The goal-scoped source part must specify an integer `ceiling` or `ceiling: null` for an explicit release. Use `run.py budget <workspace> --writer <lead> --seen <token> --decision D# --ceiling N` or `--unlimited` for that release.

Read `launchBudget` after recording or replaying an answer. The owner's latest original message governs, even if an older answer arrived last. A new goal-wide budget directive holds launches until you link the ruling and record it with `budget`. If rulings at the same instant disagree, ask for a later ceiling or explicit release. If `launchBudget.reservationHold` names a disputed ruling, restore the original observation or link and record a later answer under a new decision ID. Never fall back to an earlier permission.

Confirmed starts, retries and outstanding reservations count across all member runs. A successor uses `init --goal <id>` to continue that budget. Collect receipts for work already sent without launching again.

## Rehearse a reservation before resume

Keep live writers and hooks stopped. Run `python3 -B "$skill/scripts/recover.py" rehearse --root "$root" --handle "$lead"`. This checks the rollback window and copies the migrated records, settings and ledger into a private temporary directory with a separate store. Set `$trial_root` and `$trial_store` to the returned `root` and `store`. Choose an existing run name from `runs` and the next intended task. Perform the following in a separate shell with the same authenticated lead, using only the copy:

```sh
export ORCHESTRATE_STORE="$trial_store"
workspace="$trial_root/.orchestrate/$run"
python3 -B "$skill/scripts/run.py" resume --root "$trial_root" --handle "$lead"
python3 -B "$skill/scripts/run.py" next "$workspace"
```

Stop on any fault. Use `--writer "$lead" --seen <token>` on each write, reading `next` again for each token. Verify and link each required original ruling using the host adapter, including [earlier Amp answers](amp.md#link-a-card-reply). Record any verified limit with `budget`. Account for pending requests, [observe the workers](lifecycle.md) and complete [decision review](decisions.md) in the copy. Generate `quality.py brief <workspace> --task <task> --decision D7` with each required decision, then actually run `run.py reserve <workspace> --task <task>`. Check the returned task, attempt and seat. **Never launch, dispatch, send, publish or enable hooks from the copy.** A read-only check or a refused reservation does not pass the rehearsal.

Exit the trial shell. Verify `python3 -B "$skill/scripts/recover.py" rollback --root "$root" --handle "$lead"` still reports `ok: true`. If the trial failed, keep the original isolated. To roll back, run the same command with `--apply --cutover`, then use the returned original invocation. Otherwise correct the cause and rehearse again from a fresh copy. Discard the private trial directory and store after inspection. Never copy trial records back.

## Recover forward after an earlier resume

If `resume` already closed rollback on `461be1f`, keep that generation as the source. Set `$old_skill` to its matching skill directory, `$skill` to the replacement, `$root` to the original repository and `$lead` to the current handle. Stop other writers and hooks, settle effects and journals and sync any plan changes with the bound recorder. Checkpoint **the current state**, then stop the old recorder and preview the replacement:

```sh
python3 -B "$old_skill/scripts/recover.py" save --root "$root" --handle "$lead"
python3 -B "$skill/scripts/recover.py" migrate --root "$root" --handle "$lead"
```

Check the preview as in [change runtimes](#change-runtimes-as-a-whole-generation). Set `$digest` to its `source`. With the old runtime isolated, run `python3 -B "$skill/scripts/recover.py" migrate --root "$root" --handle "$lead" --previous-skill "$old_skill" --source "$digest" --apply --cutover`. This opens a **new** rollback window to the checkpoint just saved. Rehearse, verify rollback, then repeat the successful steps on the original as above. Never restore the stale pre-resume backup.

## Match the worker's copy before recording a start

After restart, follow [launch reconciliation](lifecycle.md) for the original handle. A prepared send retains its ID, destination, attempt, exact digest and assignment terms across release. For an unprepared seated start, `observe --inbox <handle> <file>` records the digest of the worker's saved brief. Keep the file for `dispatch --brief`; changing even the trailing whitespace changes the receipt.

If `next` names missing full brief terms, recover the issue record for that digest and title from the verified generation. It must predate or coincide with the first sighting. A newer draft cannot fill the gap. If the original terms are missing or disputed, keep the slot and write paths held and report the missing evidence. Recheck changed files and rulings with a fresh verifier attempt.

## A store makes the role survive losing the workspace

Without a store, recovery is local-only: losing the workspace loses the role. `next` and `resume` say so under `storage`. Then hold any effect whose intent you could not recover, except archiving a [finished, safe worker](lifecycle.md#each-effect-runs-once-intent-check-execute-settle).

Configure `ORCHESTRATE_STORE` on the receiving host and hook environment, outside the workspace. A one-time `--store` cannot guide a replacement host. Without that setting or a supplied locator, total-loss recovery is not automatic. If local history conflicts with the checkpoint, restore into an empty root before reconciling. Never merge the two by file age.

To use a store, pass `--store <folder>` to `init` or set `ORCHESTRATE_STORE`. The folder must be one the owner approved, on a disk that outlives the workspace. In Amp, `.amp/in/orb-backup/` survives a replaced orb. Every recorder write then checkpoints the lead's records to `<store>/checkpoints/<lead>/<generation>.json`. Once the checkpoint reads back intact, `run.py` advances `<store>/locators/<lead>.json`, which names the generation, the checkpoint and its digest. The store keeps the three newest checkpoints. A checkpoint holds:

| Saved | From |
| --- | --- |
| The lead and its goals | `.orchestrate/leads/` and `.orchestrate/goals/` |
| Each run's plan, state, link, quality and lifecycle records, decision weights, report cursor, pause marker, briefs and handoffs | `.orchestrate/<run>/` |
| The decision ledger the repository's `decisions` settings name, with its notes folder | By default `.nthplusio-skills/decisions.json` and `decisions/` |

A checkpoint is complete or it is not written. `run.py` refuses to checkpoint while an operation is pending in `journal/`, while a goal or run link cannot be read, or while a run lacks its `plan.json`, `state.json` or `parent.json`. The locator keeps naming the last complete checkpoint. A removed pause marker or decision note is not damage, so a later checkpoint may leave it out.

`storage` reports `class`, the last verified `generation`, `verifiedAt`, `expiry` (`unknown`: no store here states one) and `current`. `current` is false when the live records differ from the checkpoint. Run `run.py checkpoint --root <root> --handle <you>` to try again.

## Committed work travels as a bundle

A checkpoint holds no source. To carry the committed work of one branch, run:

```sh
python3 -B <this skill>/scripts/recover.py save --root <repository> --handle <you> --branch <integration branch> --base <commit it started from>
```

It checkpoints, then writes the commits of `BASE..BRANCH` as a Git bundle to `<store>/branches/`. It names the bundle in `<store>/branches/<lead>.json` only once the bundle verifies. `uncommitted` lists every change that neither the bundle nor the checkpoint carries; commit it first or accept that it is lost. Leave out `--branch` and `--base` when nothing is committed yet. Run `save` after each integrated task and before a long wait.

In a fresh clone that holds the base commit:

1. Restore the repository's `decisions` settings first when they name a ledger other than `decisions.json`. Restore refuses a checkpoint whose ledger the settings do not name.
2. Run `recover.py check --root <clone> --handle <you>`. It runs every test restore runs and writes nothing.
3. Run `recover.py restore --root <clone> --handle <you>`. It restores the records the way `run.py restore` does, then the branch under its own name. When that name holds other work, the branch comes back as `recovered/<name>-<short commit>`, and the existing branch stays where it is.
4. Run the commands it prints under `next`: `resume`, then `sync --root <clone>` for each run the lost checkout recorded, with the token from `next`.
5. Inspect each task `next` lists as running or reserved before you tell the owner anything about it. Agents are not saved.

## Coming back

Run `run.py resume --root <root> --handle <you>` first, whether a hook pointed you here or you only suspect you lead something. It finishes pending operations, starts a new reconciliation epoch, checkpoints, and prints a card of at most 4,096 bytes. The card holds your role, open goals, the ownership revision, each run's launch count and policy revision, storage health, faults, and `next`, the one step you may take now.

- **Obligations** are counted and paged. If `obligations.count` exceeds the inline item count, read `--page N` from 1 through `obligations.pages`, even for a single page. Read each page's top-level `items` before acting. Restart if `listDigest` differs from the card's `obligations.listDigest`.
- **A long outcome** is never shortened. The card gives the goal record's path instead. Read the full record before acting on it.
- **An idle lead** gets a card too. Its `next` says to wait for the owner's next request and classify it before attaching it to a goal.
- **`unattached`** lists your runs from before lead records. Link them with `run.py import --root <root> --handle <you>`. It writes a lead, an imported goal with no evidence, and each run's `parent.json`. It moves nothing and changes no run file, and repeating it changes nothing. It refuses while a run's files sit in a reserved folder.

## Faults

A missing or damaged record never starts a lead, a goal or a run over. `init` refuses when your lead record cannot be read. It also refuses when your latest checkpoint holds a run at that path whose `state.json` is gone.

- **A damaged or missing file.** Run `run.py restore --handle <you>`, with `--store` unless `ORCHESTRATE_STORE` is set, and `--root` when the workspace moved. It checks the checkpoint against its locator's digest. Then it writes back each file that is missing or damaged and keeps the damaged copy as `<name>.damaged`. A valid file that differs from the checkpoint is newer, so restore keeps it and lists it under `keptNewer`. Running restore again changes nothing.
- **The whole workspace is gone.** `leads` and `resume` find the locator through the store and report the fault. Restore, then resume.
- **A checkpoint that fails its digest or lacks a run's records.** Restore refuses and writes nothing. An older generation may still be in the store; check it before you use it.
- **A bundle that does not match its digest, or a checkout without its base commit.** `check` and `restore` refuse before writing anything. Restore in a clone that holds the base.

## Hooks

The hooks in `assets/hooks/` run `run.py leads --hook <harness>`. For each active lead with a record, idle or not, it prints one pointer to `resume`. For a lead whose record is damaged, or gone while a store names it, it prints a recovery fault. A run without a lead record still gets its own pointer to `next`. When a hook cannot run `run.py`, it reports that as a fault instead of staying silent.

The pointer's command carries `--hook <harness>`, so running it records that harness's hook as `exercised` on the card. The card's `hooks` lists every harness that harness-discovery saved in `.nthplusio-skills/discovery.json`, by its own name, plus every host whose hook has run:

- **`exercised`**: a hook brought this lead back there.
- **`untested: <event>`**: discovery found the event to hook, but no hook has brought the lead back yet.
- **`none`**: discovery found no event. Offer the owner explicit resume there: run `resume` at the start of each session.

If the card has `hookFacts`, the saved file could not be read, so `hooks` lists only the hosts whose hook has run. Do what `hookFacts` says, then resume again.

A harness that discovery has not saved, such as Codex before you run harness-discovery for it, is not listed. Run harness-discovery for it.

An installed hook calls `run.py` at a path. `recover.py restore` reports the installed Amp hook as `hooks.amp.ok`. When it is `false`, disable the stale adapter and check both its protocol and its target against `recover.py binding`. Restore never edits a hook. Record the actual coverage on each host with `recover.py hooks --root <root> --handle <lead> --host <host> --entry installed --turn-end disabled --reason 'manual recovery'`. Each stage accepts `installed`, `exercised`, `disabled` with a reason, or `unavailable`. Only record `exercised` after observing that stage on this host.

Check a hook after you install or upgrade it. Run it by hand with the event payload its harness sends, as `evals/test_run.py` does under `Hooks`. Expect the pointer for your handle and nothing for another handle. A skill alone cannot intercept every edit or compaction. Where the harness has neither a hook nor a store, tell the owner that automatic role recovery cannot be guaranteed.
