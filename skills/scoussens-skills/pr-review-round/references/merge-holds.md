# Merge holds

A hold blocks this reviewer's landing actions until explicit release. It does **not** prevent a person, bot, existing queue entry or auto-merge request from merging. Tell the owner whether the hold is advisory or monitored, what is still armed and when you last checked. For guaranteed prevention, ask a repository administrator to verify a server-side restriction, including bypasses. Do not change repository rules on the strength of a hold request.

## Record the instruction before other writes

Use the canonical repository name from the round and the same ledger state directory on every wake. Record the owner's source and exact words. Choose `--all-open` for every base, including drafts and future additions, or repeat `--pr 17 --pr 23` for an exact list. Never infer scope from the review queue.

```sh
python3 "$S/merge_hold.py" hold --repo owner/repo --all-open \
  --source '<owner message link>' --instruction '<exact hold instruction>'
```

This records the local hold and inventories the PRs. It does not write to the forge. Save the printed hold ID. Keep reviewing, recording findings and posting authorized comments or requests for changes. Do not approve, dismiss reviews, update branches, delegate fixes or initiate landing on held PRs. A prior grant cannot override the hold.

Only if the owner **also** authorized corrections, append `--dequeue once` or `--disable-auto-merge once` to `hold` for the named action during that initial inventory. Use `ongoing` instead of `once` only for explicit continuing permission, including future matching PRs. The permissions are independent. Add `--write` to apply them. An unused one-time permission does not carry over. Never recreate a hold to retry an action.

## Check every wake

`queue.py --next` checks the hold without forge writes. Outside the round, run `python3 "$S/merge_hold.py" sweep --repo owner/repo` on every wake, even for an unrelated notification. For authorized ongoing corrections run the sweep with `--write`. Keep monitoring separate from review subscriptions and round completion. The script installs no watcher. If no wake source is active, say so. A PR can open and merge between checks without ever appearing in the inventory.

Report additions, approvals, requeues, auto-merge and **BREACH: MERGED** immediately. A PR missing from the open list gets an individual lookup, not an assumption that it closed safely. Unknown coverage blocks corrections, not independent reviews. Inspect any access error or incomplete review list before relying on the inventory.

The helper saves the inventory before corrections. It rechecks the PR ID, head, base and queue entry or auto-merge timestamp before each write. GitHub does not make that check atomic with the mutation. Report the readback, not the attempted action. A pending intent in `merge-hold.json` blocks further attempts on that PR until a sweep verifies the target absent on the pinned revision. Escalate unresolved outcomes to the owner; never clear the file by hand.

## Release without restoring anything

Verify a new explicit release from the owner against the repository, scope and current hold ID. `--verified` records your confirmation; the script cannot authenticate a message. A green build, completed review, elapsed time or unrelated permission is not a release.

```sh
python3 "$S/merge_hold.py" release --repo owner/repo --hold-id '<current ID>' --verified \
  --source '<release message link>' --instruction '<exact release instruction>'
```

Release checks the inventory again, refuses unknown coverage or pending writes, archives the instruction and verifies removal of the local hold. It never requeues, enables auto-merge, approves or grants new authority. Report any outstanding landing risks and reassess the live head before any separately authorized action.
