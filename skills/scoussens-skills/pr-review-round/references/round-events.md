# Round wakes and watcher receipts

Use the canonical `$REPO` and the `$RID` from `ledger.py start`. The helper reads the forge for active holds but never changes remote services. It prints one JSON object. An error means coverage is unknown, not that nothing changed.

## Compare fresh observations

After the first pass, save a nonempty JSON object of stable, actionable facts in `$RUN/observed.json`. On every wake, including delayed deliveries and your own events, collect the same facts again from current authoritative reads. Serialize collection and comparison so an older read cannot overwrite a newer one. Include head and base revisions, checks, reviews, outstanding requests, queue state, scope changes and work or blockers. Sort unordered lists. Exclude delivery metadata, collection times and transient display text such as `unchanged`. Never substitute the event payload for a fresh read. If collection fails, report the gap and check the hold independently.

```sh
events() { python3 "$S/round_events.py" --repo "$REPO" --round "$RID" "$@"; }
events baseline "$RUN/observed.json"                 # first pass only
events wake "$SOURCE:$DELIVERY_ID" "$RUN/observed.json"  # after each fresh read
```

Use a source-qualified stable delivery identity, or the scheduled occurrence ID for a sweep. `duplicate` identifies redelivery; `changed` compares the observation with the last one across **all** deliveries. A repeated ID can reveal new work. Both commands recheck the entire active hold without corrections, even outside round scope. Surface `hold_notices` immediately. If `hold_complete` is false, keep landing blocked. With `notify: false`, send no event notice. This filters notices only: still run the round's work and stop checks, and report any independent safety or coverage failure.

## Reconcile on restart and before cleanup

Record each successful creation immediately from its returned ID. Never adopt a watcher from a listing, including one with the same target. Hold monitoring has a separate lifetime and gets no round receipt.

```sh
events receipt subscription "$SUBSCRIPTION_ID"
events receipt schedule "$SCHEDULE_ID"
```

On restart, before creating replacements, use the discovered monitoring adapter to list every page of live subscriptions and schedules. Refresh that inventory again at stop. Normalize it to `$RUN/watchers.json`:

```json
{"complete":true,"watchers":[{"kind":"subscription","id":"s1","purpose":"round"},{"kind":"schedule","id":"s2","purpose":"hold"}]}
```

Include `round` on a watcher when the adapter reports a round ID. Omit `purpose` when unverified. Use `complete: false` for partial reads; the helper refuses a plan.

- Run `events reconcile "$RUN/watchers.json"` on restart. Reuse `active`. Check `missing` receipts against current coverage before replacing anything. Investigate `conflicts` without changing those watchers. Leave `preserve` alone.
- Run `events cleanup "$RUN/watchers.json"` at stop. Only `remove` lists eligible kind/ID pairs. It is a plan, not a deletion receipt. After authorized removal through the adapter, list again and rerun cleanup. Report any remaining matches or unresolved conflicts.

Snapshot `round-events.json` under `ledger.state_dir(repo)` alongside `rounds.jsonl` and any active `merge-hold.json`. Its `rounds[RID]` holds `events` (identity to last observation digest), `observed` and `hold` digests when available, and `receipts` (kind/ID pairs). Exclude `.lock` and `.tmp` files. Restore before reconciling; live lists alone do not establish ownership.
