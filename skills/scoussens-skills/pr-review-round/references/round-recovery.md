# Recover the same round

Resolve `evidence.retain_before_close`, `evidence.transfer` and `compaction.restore` with `harness-discovery`. Inspect missing capabilities on the live host. Use a private, owner-approved store that survives workspace loss. Keep its path outside discovery. A transfer link or the round's local ledger alone does not establish persistence. Without a store, disclose that workspace loss can lose outstanding requests, decisions and receipts. Continue assessments, but hold writes whose prior outcome you cannot recover.

## Save and test recovery

After intake, keep `scope.json`, `scope.related.json`, `authority.json` and the current `assessments.json` in `$RUN`. Include `assignments.json` when using helpers and `report-ref.json` with the report's stable address and revision after delivery. Retain raw evidence and source separately. Check all records for credentials, private links and unrelated material before approving the destination: the snapshot includes this repository's round history and configured decision ledger, its record of each decision, notes and dispute records. The script rejects symlinks and common credential patterns, not every possible secret.

```sh
snapshot() { python3 "$S/round_snapshot.py" "$@" --repo "$REPO" --round "$RID" --run "$RUN" --store "$STORE"; }
snapshot save
snapshot verify
```

Under `orchestrating-work`, first check the bound runtime and current verified checkpoint. Add `--locator <current lead locator.json> --orchestration-run <run directory name>` to every command. Use the same owner and store across entries. The round checks the checkpoint digest, lead, generation and run membership. Only the orchestration recorder restores its own files. Refresh the round snapshot after each checkpoint change and before yielding. If generations disagree, stop and reconcile from the matching verified generation. Never force a match by editing records.

Keep one snapshot writer per repository state directory. Use the same `XDG_STATE_HOME` across worktrees. A bound round saves pending intents before the helpers mutate the forge. Run `save` again after readbacks, assessments, hold changes, decision changes, assignments, deliveries and subscription changes. Do not run it during another local record change. A missing or damaged bound store holds writes. Keep the repository, round ID, storage location and runtime revision in the authorized handoff. Closing the round retires its snapshot. Verify `restore` in an isolated clean workspace with its own state directory and no external writes before promising recovery.

## Resume

1. Restore committed source from a verified backup or remote, then the same skill revision, settings and any linked orchestration generation. Report missing uncommitted work explicitly. Use a clean run directory and ledger location. Recreate the shell function with the original round ID. Run `snapshot verify` and `snapshot restore`. A mismatch or damaged record stops recovery. Do not create a new round to bypass it.
2. Reconstruct authority in a **separate** file from the owner's current instructions and grants. Run `snapshot refresh --authority <fresh-file>` from the target checkout. Changed authority stays held for reconciliation. Refresh reads each PR and sweeps the held inventory. Run `queue.py --next` with the original base, scope and authority. Reconcile changes to requests, evidence, decisions and watcher receipts. Recheck every pending write before sending anything. An old intent is never permission to retry.
3. Recreate each missing worktree with `git worktree add --detach <new-path> <full-commit>` only after verifying the object and its source. For a pending push recover the original remote and orchestration workspace, then use `branch_write.py --resume` with the original arguments. Review a competing head again. Resolve prior helper deliveries and outstanding publication receipts before replacing work. Save the reconciled snapshot.
