# Recovery

Read this when you set up a lead's storage, come back with an empty context, or see a recovery fault. `scripts/persistence.py` owns these records; `scripts/run.py` calls it.

## The records

`run.py init` writes three records beside the run workspace, in the `.orchestrate/` folder that holds it. One operation writes them together with the run's `state.json`:

| Path under `.orchestrate/` | Holds |
| --- | --- |
| `leads/<id>.json` | The lead: handle, status, revision, ownership revision, reconciliation epoch, store, and which harness hooks have brought it back |
| `goals/<id>.json` | A goal: its lead, the outcome, criteria with IDs and a digest, and accepted evidence |
| `<slug>/parent.json` | The goal this run belongs to. `state.json` keeps its own schema. |
| `journal/<op>.json` | A write that spans records, saved before any of them changes |

Each record names its parent: a run names its goal and a goal names its lead. Nothing records the reverse; `resume` derives it. `leads`, `goals` and `journal` are reserved, so no run workspace may use those names.

A new run starts a new goal. Pass `--goal <id>` to `init` when the run continues an open goal of yours.

## Every write survives a crash

`run.py` writes each file beside the live one, flushes and checks it, and copies a valid live file to `<name>.bak`. Then it replaces the live file in one step and syncs the folder. A crash leaves the old file or the new one. A write that spans records goes to `journal/` first, with the digest each file must hold beforehand. `resume`, `init` and `import` finish every pending operation before they read anything. Finishing one twice changes nothing.

An operation stays pending when a file holds neither its expected bytes nor its new ones. `resume` names it as a fault. Compare the file with the journal entry, keep what is right, delete the journal file, then resume again.

## A store makes the role survive losing the workspace

Without a store, recovery is local-only: losing the workspace loses the role. `next` and `resume` say so under `storage`. In that state, hold any effect whose intent you could not recover afterwards.

Configure `ORCHESTRATE_STORE` on the receiving host and in the hook environment, outside the workspace. A one-time `--store` cannot tell a replacement host where to look. Without that setting or an independently supplied locator, automatic recovery after total loss is unavailable. If local history conflicts with the checkpoint, restore into an empty root before reconciling. Never merge the two by file age.

To use a store, pass `--store <folder>` to `init` or set `ORCHESTRATE_STORE`. The folder must be one the owner approved, on a disk that outlives the workspace. Every recorder write then checkpoints the lead's records to `<store>/checkpoints/<lead>/<generation>.json`: the lead, its goals, each run's plan, state, link, briefs and handoffs, and the decision ledger. Once the checkpoint reads back intact, `run.py` advances `<store>/locators/<lead>.json`, which names the generation, the checkpoint and its digest. The store keeps the three newest checkpoints.

`storage` reports `class`, the last verified `generation`, `verifiedAt`, `expiry` (`unknown`: no store here states one) and `current`. `current` is false when the live records differ from the checkpoint. Run `run.py checkpoint --root <root> --handle <you>` to try again.

## Coming back

Run `run.py resume --root <root> --handle <you>` first, whether a hook pointed you here or you only suspect you lead something. It finishes pending operations, starts a new reconciliation epoch, checkpoints, and prints a card of at most 4,096 bytes. The card holds your role, open goals, the ownership revision, each run's launch budget and policy revision, storage health, faults, and `next`, the one step you may take now.

- **Obligations** are counted and paged. If `obligations.count` exceeds the inline item count, read `--page N` from 1 through `obligations.pages`, even for a single page. Read each page's top-level `items` before acting. Restart if `listDigest` differs from the card's `obligations.listDigest`.
- **A long outcome** is never shortened. The card gives the goal record's path instead. Read the full record before acting on it.
- **An idle lead** gets a card too. Its `next` says to wait for the owner's next request and classify it before attaching it to a goal.
- **`unattached`** lists your runs from before lead records. Link them with `run.py import --root <root> --handle <you>`. It writes a lead, an imported goal with no evidence, and each run's `parent.json`. It moves nothing and changes no run file, and repeating it changes nothing. It refuses while a run's files sit in a reserved folder.

## Faults

A missing or damaged record never starts a lead, a goal or a run over. `init` refuses when your lead record cannot be read. It also refuses when your latest checkpoint holds a run at that path whose `state.json` is gone.

- **A damaged or missing file.** Run `run.py restore --handle <you>`, with `--store` unless `ORCHESTRATE_STORE` is set, and `--root` when the workspace moved. It checks the checkpoint against its locator's digest. Then it writes back each file that is missing or damaged and keeps the damaged copy as `<name>.damaged`. A valid file that differs from the checkpoint is newer, so restore keeps it and lists it under `keptNewer`. Running restore again changes nothing.
- **The whole workspace is gone.** `leads` and `resume` find the locator through the store and report the fault. Restore, then resume.
- **A checkpoint that fails its digest.** Restore refuses and writes nothing. An older generation may still be in the store; check it before you use it.

## Hooks

The hooks in `assets/hooks/` run `run.py leads --hook <harness>`. For each active lead with a record, idle or not, it prints one pointer to `resume`. For a lead whose record is damaged, or gone while a store names it, it prints a recovery fault. A run without a lead record still gets its own pointer to `next`. When a hook cannot run `run.py`, it reports that as a fault instead of staying silent.

The pointer's command carries `--hook <harness>`, so running it records that harness's hook as `exercised` on the card. A harness the card does not list has no hook known to work. Offer the owner explicit resume there: run `resume` at the start of each session.

Check a hook after you install or upgrade it. Run it by hand with the event payload its harness sends, as `evals/test_run.py` does under `Hooks`. Expect the pointer for your handle and nothing for another handle. A skill alone cannot intercept every edit or compaction. Where the harness has neither a hook nor a store, tell the owner that automatic role recovery cannot be guaranteed.
