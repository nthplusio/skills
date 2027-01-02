#!/usr/bin/env python3
"""Compare fresh round observations and plan watcher reconciliation without remote writes."""
import argparse
import hashlib
import json
from pathlib import Path

import ledger
import merge_hold


KINDS = ('subscription', 'schedule')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def check_hold(repo):
    # Keep the inventory and its notices from the same locked sweep. Display text
    # omits queue IDs and adds transient prefixes, so it cannot identify a change.
    lines = []
    try:
        path = merge_hold._path(repo)
        with merge_hold._locked(path):
            hold = merge_hold._load(path, repo)
            if hold is None:
                return None, True, lines
            complete = merge_hold._run(path, hold, lines, write=False)
            return digest(hold), complete, lines
    except merge_hold.ERRORS as error:
        lines.append(f'Merge hold unknown: {error}. Keep landing blocked; check the hold before retrying.')
        return None, False, lines


def observe(args, state):
    hold, complete, lines = check_hold(args.repo)
    observed = json.loads(args.observed.read_text())
    if not isinstance(observed, dict) or not observed:
        raise ValueError('supply a fresh nonempty round observation object')
    current = digest(observed)
    first = 'observed' not in state
    baseline = args.command == 'baseline'
    changed = current != state.get('observed') and not (baseline and first)
    duplicate = False
    if not baseline:
        if not args.identity.strip():
            raise ValueError('supply a stable event identity')
        duplicate = args.identity in state['events']
        state['events'][args.identity] = current
    state['observed'] = current
    hold_changed = not complete or hold != state.get('hold')
    if complete:
        state['hold'] = hold
    return dict(duplicate=duplicate, changed=changed, notify=changed or hold_changed,
                hold_complete=complete, hold_notices=lines if hold_changed else [])


def key(row):
    kind, identifier = row['kind'], row['id']
    if kind not in KINDS or not isinstance(identifier, str) or not identifier.strip():
        raise ValueError('supply a watcher kind and nonempty string ID')
    return kind, identifier


def reconcile(args, rounds):
    receipts = rounds[args.round]['receipts']
    owned = {key(row): row for row in receipts}
    others = {key(row) for rid, state in rounds.items() if rid != args.round for row in state['receipts']}
    if args.command == 'receipt':
        row = dict(kind=args.kind, id=args.id)
        if key(row) in others:
            raise ValueError('watcher belongs to another round')
        if key(row) not in owned:
            receipts.append(row)
        return dict(receipts=receipts)

    inventory = json.loads(args.inventory.read_text())
    if inventory.get('complete') is not True or not isinstance(inventory.get('watchers'), list):
        raise ValueError('list every page of subscriptions and schedules before reconciling')
    live = {}
    for row in inventory['watchers']:
        if key(row) in live:
            raise ValueError('duplicate watcher in inventory; verify its ownership')
        live[key(row)] = row
    matched = {k for k, row in live.items() if k in owned and k not in others
               and row.get('purpose') == 'round' and row.get('round', args.round) == args.round}
    active = [owned[k] for k in sorted(matched)]
    return dict(active=active, missing=[owned[k] for k in sorted(owned.keys() - live.keys())],
                conflicts=[owned[k] for k in sorted(owned.keys() & live.keys() - matched)],
                preserve=[dict(kind=k, id=i) for k, i in sorted(live.keys() - matched)],
                remove=active if args.command == 'cleanup' else [])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True)
    parser.add_argument('--round', required=True, help='existing ledger round ID')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('baseline', 'wake'):
        sub = commands.add_parser(name, help='compare a fresh round snapshot and sweep the full hold')
        if name == 'wake':
            sub.add_argument('identity', help='source-qualified delivery ID')
        sub.add_argument('observed', type=Path, help='fresh round state JSON file, not the delivery payload')
    receipt = commands.add_parser('receipt', help='record a watcher created for this round only')
    receipt.add_argument('kind', choices=KINDS)
    receipt.add_argument('id')
    for name in ('reconcile', 'cleanup'):
        commands.add_parser(name, help='plan only; no remote changes').add_argument('inventory', type=Path)
    args = parser.parse_args(argv)
    try:
        path = merge_hold._path(args.repo).with_name('round-events.json')
        if not ledger.round_known(args.round, args.repo):
            raise ValueError('use the saved ledger round ID for this repository')
        with merge_hold._locked(path):
            data = json.loads(path.read_text()) if path.exists() else {'repo': args.repo, 'rounds': {}}
            if data['repo'] != args.repo:
                raise ValueError('event state belongs to another repository')
            rounds = data['rounds']
            state = rounds.setdefault(args.round, {'events': {}, 'receipts': []})
            if args.command in ('baseline', 'wake'):
                result = observe(args, state)
            else:
                result = reconcile(args, rounds)
            if args.command not in ('reconcile', 'cleanup'):
                merge_hold._save(path, data)
        print(json.dumps({'repo': args.repo, 'round': args.round, **result}))
    except merge_hold.ERRORS as error:
        parser.error(f'{error}; verify the input and saved round state before retrying')


if __name__ == '__main__':
    main()
