# Every run write ends the same way

## Problem

The docs promise that each recorder write refreshes `report.md`, `status.json` and `decision-weights.json`. Six save paths each did their own part of that, and most left something out. The files were compared with a fresh computation after about 6,700 writes in the recorder's tests:

- `observe`, `classify`, `except`, `effect`, `budget`, `backup`, `transfer`, `reconcile --entry`, `record-close` and `quality brief` did not refresh the views. After those commands the views were out of date 80% of the time, and in a third of the writes a task showed the wrong state.
- Rejecting a finding left the weights as they were, so `next` could put the owner's questions in the wrong order.
- `Run.save` wrote the views before the checkpoint. With a finished worker open, the report told the owner to repair a store that was fine.
- `init`, and `sync --watchdog` when it lifted a pause, left the checkpoint out of date.
- Once an owner request was routed, each refresh exported the whole Amp thread.

## Design

A save marks its run as changed with `persistence.changed`. Releasing the run lock calls `finish_writes` once, which writes the weights, then the checkpoint, then the views. The checkpoint holds the weights and the owner's cursor. The views say whether the checkpoint is current.

The refresh reads recorded facts, as `next` does. `report` and `status` still check the host, because someone asked for them.

A command that is refused after its first write is finished too. A crash before the lock is released leaves the generated files and the checkpoint one write behind, and the next write brings them up to date. The records themselves are already saved.

## Acceptance criteria

- [x] After `observe`, `quality brief` and `classify`, the saved views match what `next` says and carry its token.
- [x] With a finished worker open, the views do not claim the checkpoint is missing.
- [x] Rejecting a finding changes the order of the owner's questions at once.
- [x] `init` and lifting a pause leave a current checkpoint.
- [x] A write does not export the thread to refresh the views.

## How to verify

`npm run verify`. The tests are `SavedFiles` in `test_acceptance.py` and one each in `test_findings.py`, `test_intake.py` and `test_persistence.py`. Each fails on the old code.

## Decisions

The owner agreed to all of these on 27 December 2026.

| Decision | Alternative rejected |
| --- | --- |
| Finish when the run lock is released | A shared call in each save path, which the next command can leave out |
| Checkpoint before the views | Views first, which reports the store's state from before the write |
| Refresh from recorded facts | Recheck the host, which can take over 30 seconds for each write |
| Keep the separate save functions | One combined write. `effect` saves its receipt first on purpose, so a crash loses nothing |

## Out of scope

A write in one run does not refresh the views of the goal's other runs, apart from `transfer`, which changes them all. The hook that records the lead's first message range checkpoints without refreshing the views, because it does not take the run lock.
