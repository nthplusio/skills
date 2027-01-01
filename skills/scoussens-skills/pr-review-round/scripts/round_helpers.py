#!/usr/bin/env python3
"""Record a pinned review assignment or reconcile one helper. Never launch a helper."""
import argparse
import fcntl
import json
from pathlib import Path
import re


PIN = ('repo', 'number', 'axis', 'head', 'base')
IDENTITY = ('run', 'task', 'attempt', 'handle', 'id', *PIN)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def positive(value):
    return type(value) is int and value > 0


def identity(row):
    if not (positive(row['number']) and positive(row['attempt'])
            and all(text(row[k]) for k in ('repo', 'axis', 'run', 'task', 'handle', 'id'))
            and all(re.fullmatch('[0-9a-f]{40}', row[k]) for k in ('head', 'base'))):
        raise ValueError('supply the full assignment identity and both full commit SHAs')
    return {k: row[k] for k in IDENTITY}


def eligible(view, item):
    # Consume run.py next, not a locally estimated retry counter or worker count.
    task, attempt = item['task'], item['attempt'] + 1
    if not view or view['runId'] != item['run'] or not positive(view['free']):
        return False
    budget = view['launchBudget']
    if budget is not None:
        remaining = budget['remaining']
        unlimited = remaining is None and budget['ceiling'] is None
        if budget['reason'] is not None or not (unlimited or positive(remaining)):
            return False
    return (isinstance(view['launchable'], list) and task in view['launchable']
            and view['preflight'][task]['fresh'] is None
            and any(r['task'] == task and r['attempt'] == attempt and positive(r['of'])
                    and attempt <= r['of'] for r in view['retry']))


def reconcile(state, command, row, next_path):
    item = identity(row)
    history = [a for a in state['assignments'] if a['task'] == item['task']]
    prior = next((a for a in history if identity(a) == item), None)
    accepted = state['accepted']
    if command == 'assign':
        if prior:
            return 'recorded'
        if any(a['id'] == item['id'] for a in state['assignments']):
            raise ValueError('assignment ID already in use')
        if history:
            last = history[-1]
            if not (last.get('replacement') and item['attempt'] == last['attempt'] + 1
                    and all(last[k] == item[k] for k in ('run', *PIN))):
                raise ValueError('reconcile the original attempt first; use a new task for changed pins')
        elif any(all(a[k] == item[k] for k in PIN) for a in state['assignments']):
            raise ValueError('reconcile the existing task for this pinned review')
        if any(a['task'] == item['task'] for a in accepted):
            raise ValueError('review already accepted')
        state['assignments'].append(item)
        return 'recorded'

    if not prior:
        raise ValueError('check the original handle, attempt and current PR pins against assignments.json')
    if any(a['task'] == item['task'] for a in accepted):
        return 'duplicate'
    if not text(row.get('inspection')) or not text(row.get('delivery')):
        raise ValueError('inspect the original helper and report destination; supply both evidence references')
    if row['report'] == 'delivered':
        result = row['result']
        if (identity(result) != item or result.get('complete') is not True or not text(result.get('receipt'))
                or any(a['receipt'] == result['receipt'] for a in accepted)):
            raise ValueError('verify the complete pinned report and its unique destination receipt')
        accepted.append(dict(item, complete=True, receipt=result['receipt']))
        return 'reuse'
    if row['report'] != 'absent' or 'result' in row or row['state'] != 'error':
        return 'wait'
    if prior is not history[-1] or prior.get('replacement'):
        return 'reconcile'
    if not next_path or not eligible(json.loads(next_path.read_text()), item):
        return 'hold'
    prior['replacement'] = dict(inspection=row['inspection'], delivery=row['delivery'])
    return 'replace'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True, help='existing round directory')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('assign').add_argument('input', type=Path, help='pinned assignment JSON')
    check = commands.add_parser('check')
    check.add_argument('input', type=Path, help='fresh inspection and delivery JSON')
    check.add_argument('--next', type=Path, help='fresh orchestrating-work next JSON for retry eligibility')
    args = parser.parse_args()
    path = args.run / 'assignments.json'
    try:
        with path.with_suffix('.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = json.loads(path.read_text()) if path.exists() else dict(assignments=[], accepted=[])
            action = reconcile(state, args.command, json.loads(args.input.read_text()), getattr(args, 'next', None))
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(state, indent=2) + '\n')
            temp.replace(path)
        print(json.dumps(dict(action=action)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(f'hold this assignment and verify the records: {error}')


if __name__ == '__main__':
    main()
