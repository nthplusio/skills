# Recover a review helper

Record one task per pinned review axis immediately after dispatch. When `orchestrating-work` manages the task, use its standing monitor and delivery protocol. Copy `run` and the matching child’s `task`, `attempt`, `handle` and `id` from `next.collection.watch`. Keep the monitor’s acknowledgement and alert claims there. For an unmonitored helper use the round ID, a stable task name, the actual handle and a unique assignment ID. Use a new task when either revision changes.

```json
{"run":"run-1","task":"review-7","attempt":1,"handle":"worker-1","id":"watch-item","repo":"org/project","number":7,"axis":"standards","head":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","base":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}
```

```sh
python3 "$S/round_helpers.py" --run "$RUN" assign "$RUN/assignment.json"
```

On an alert, delay or restart, inspect the original helper through the discovered adapter and read delivery at the destination. An alert is neither a failure receipt nor a result. Match the sender and `run/task@attempt`, check actual progress and reread both PR revisions. Build `inspection.json` from the assignment fields with the **current** pins and add:

- `inspection` and `delivery`: evidence references for those two reads.
- `state`: `working`, `idle`, `blocked`, `unreachable` or `error`. Use `error` only for confirmed terminal failure.
- `report`: `unknown` for pending or uncertain delivery, `absent` only after confirming no report and no pending send, or `delivered`. For `delivered`, set `result` to the identity from the actual report and sender (all assignment fields), plus a unique destination `receipt` and `complete: true` only after verifying the brief’s required coverage. Recover an unread report from the original helper rather than rerunning the review.

```sh
python3 "$S/round_helpers.py" --run "$RUN" check "$RUN/inspection.json"
```

After confirmed failure and non-delivery, reconcile the attempt in `orchestrating-work`. Repeat `check` with fresh evidence and `--next "$RUN/next.json"` from its current `run.py next <workspace>` output. Never synthesize a budget. Without that run, collect existing results and use an authorized serial pass or report the gap.

Read the JSON `action`:

- `recorded`: the assignment is saved. `reuse`: incorporate the verified report once. `duplicate`: use the saved receipt to reconcile any interrupted assessment; do not count the review twice.
- `wait`: keep the original assignment and continue independent work. `hold` or a command error: resolve missing evidence, stale pins or eligibility first.
- `replace`: one replacement is eligible under `retry`, `launchBudget`, `free`, `launchable` and `preflight[task].fresh`. Recheck delivery before reserving through the existing orchestration workflow. Only that workflow can authorize and dispatch. Record the next attempt with `assign` and refresh the monitor. `reconcile` means a replacement was already requested: inspect its reservation, dispatch and receipts instead of launching again.

Snapshot `$RUN/assignments.json` (`assignments` includes prior attempts and replacement claims; `accepted` holds result identities and receipts). Restore it before checking helpers. Exclude `.lock` and `.tmp`. Preserve the actual reports separately.
