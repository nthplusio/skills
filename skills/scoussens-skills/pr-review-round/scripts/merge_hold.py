#!/usr/bin/env python3
"""Record a local merge hold, inspect all held PRs, or verify an explicit release."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import re
import subprocess
import uuid

import ledger


FIELDS = """number id headRefOid baseRefName state isDraft reviewDecision
  mergeQueueEntry { id } autoMergeRequest { enabledAt }
  latestOpinionatedReviews(first:100) { nodes { state author { login } } pageInfo { hasNextPage } }"""
LIST = """query($owner:String!, $name:String!, $cursor:String) {
  repository(owner:$owner,name:$name) {
    pullRequests(first:50,states:[OPEN],after:$cursor) {
      nodes { %s } pageInfo { hasNextPage endCursor }
    }
  }
}""" % FIELDS
ONE = """query($owner:String!, $name:String!, $number:Int!) {
  repository(owner:$owner,name:$name) { pullRequest(number:$number) { %s } }
}""" % FIELDS
MUTATIONS = {
    'dequeue': 'mutation($id:ID!) { dequeuePullRequest(input:{id:$id}) { clientMutationId } }',
    'disable-auto-merge': 'mutation($id:ID!) { disablePullRequestAutoMerge(input:{pullRequestId:$id}) { clientMutationId } }',
}
ERRORS = (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError, RecursionError)


def _path(repo):
    if not re.fullmatch(r'[\w.-]+/[\w.-]+', repo):
        raise ValueError('use owner/repository')
    return Path(ledger.state_dir(repo)) / 'merge-hold.json'


@contextmanager
def _locked(path):
    # Lock a stable sibling: replacing the JSON changes its inode.
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _save(path, record):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(record, indent=2) + '\n')
    temp.replace(path)


def _load(path, repo):
    try:
        h = json.loads(path.read_text())
    except FileNotFoundError:
        if path.is_symlink():
            raise ValueError('broken hold link')
        return None
    scope = h['scope']
    if (h['repository'] != repo or not re.fullmatch('[0-9a-f]{32}', h['id'])
            or h['duration'] != 'until explicit release' or 'release' in h
            or not all(h[k].strip() for k in ('source', 'instruction', 'created'))
            or not isinstance(h['known'], list) or any(type(n) is not int or n <= 0 for n in h['known'])
            or (scope != 'all-open' and (not scope or scope != h['known']
                                         or any(type(n) is not int for n in scope)))
            or set(h['permissions']) != set(MUTATIONS)
            or any(v not in ('none', 'once', 'ongoing') for v in h['permissions'].values())
            or not isinstance(h['pending'], dict) or not isinstance(h['inventory'], dict)):
        raise ValueError('invalid merge hold')
    for key, intent in h['pending'].items():
        if (int(key) not in h['known'] or str(int(key)) != key or intent['action'] not in MUTATIONS
                or not re.fullmatch('[0-9a-f]{40}', intent['head'])
                or not all(intent[k].strip() for k in ('id', 'base', 'target'))):
            raise ValueError('invalid pending intent')
    return h


def active(repo, number) -> bool:
    """No forge access. Unreadable state blocks landing, never unrelated reviews."""
    try:
        h = _load(_path(repo), repo)
        return h is not None and (h['scope'] == 'all-open' or number in h['scope'])
    except ERRORS:
        return True


def _graphql(query, **params):
    args = ['gh', 'api', 'graphql', '-f', 'query=' + query]
    for key, value in params.items():
        args.extend(['-F' if isinstance(value, int) else '-f', f'{key}={value}'])
    result = subprocess.run(args, capture_output=True, text=True, timeout=45)
    if result.returncode:
        raise ValueError('forge request failed; check access')
    body = json.loads(result.stdout)
    if body.get('errors'):
        raise ValueError('forge returned partial data')
    return body['data']


def _snapshot(p, n):
    reviews = p['latestOpinionatedReviews']
    if (type(n) is not int or n <= 0 or p['number'] != n or not p['id'].strip() or not p['baseRefName'].strip()
            or not re.fullmatch('[0-9a-f]{40}', p['headRefOid']) or type(p['isDraft']) is not bool
            or p['state'] not in ('OPEN', 'CLOSED', 'MERGED') or reviews['pageInfo']['hasNextPage'] is not False
            or not isinstance(reviews['nodes'], list)):
        raise ValueError('incomplete PR or approval inventory')
    queue, auto = p['mergeQueueEntry'], p['autoMergeRequest']
    if (queue is not None and not queue['id'].strip()) or (auto is not None and not auto['enabledAt'].strip()):
        raise ValueError('unidentified queue or auto-merge target')
    return {'id': p['id'], 'head': p['headRefOid'], 'base': p['baseRefName'], 'state': p['state'],
            'draft': p['isDraft'], 'decision': p['reviewDecision'],
            'approvals': sorted((r['author'] or {}).get('login', '?') for r in reviews['nodes'] if r['state'] == 'APPROVED'),
            'dequeue': None if queue is None else queue['id'],
            'disable-auto-merge': None if auto is None else auto['enabledAt']}


def _one(repo, n):
    owner, name = repo.split('/')
    return _snapshot(_graphql(ONE, owner=owner, name=name, number=n)['repository']['pullRequest'], n)


def _inventory(h, lines):
    repo = h['repository']
    rows, known = {}, set(h['known'])
    complete = True
    if h['scope'] == 'all-open':
        owner, name = repo.split('/')
        params = dict(owner=owner, name=name)
        try:
            while True:
                page = _graphql(LIST, **params)['repository']['pullRequests']
                for p in page['nodes']:
                    n = p['number']
                    if type(n) is not int or n <= 0:
                        raise ValueError('invalid PR number')
                    known.add(n)
                    try:
                        rows[n] = _snapshot(p, n)
                    except ERRORS:
                        rows.pop(n, None)  # Retry incomplete rows individually below.
                info = page['pageInfo']
                if info['hasNextPage'] is False:
                    break
                if not info['endCursor'] or info['endCursor'] == params.get('cursor'):
                    raise ValueError('missing page cursor')
                params['cursor'] = info['endCursor']
        except ERRORS as error:
            lines.append(f'Open PR coverage unknown: {error}. No forge writes.')
            complete = False
    h['known'] = sorted(known)
    for n in sorted(known - rows.keys()):
        try:
            rows[n] = _one(repo, n)
        except ERRORS as error:
            lines.append(f'#{n} state unknown: {error}. No forge writes.')
            complete = False
    return rows, complete


def _describe(n, p):
    state = 'BREACH: MERGED' if p['state'] == 'MERGED' else p['state']
    draft = ' draft' if p['draft'] else ''
    queue = 'queued' if p['dequeue'] else 'not queued'
    auto = 'on' if p['disable-auto-merge'] else 'off'
    return (f"#{n} {state}{draft} {p['head'][:10]} -> {p['base']}: {queue}, auto-merge {auto}, "
            f"review {p['decision'] or 'unset'}, approvals: {', '.join(p['approvals']) or 'none'}")


def _same_pr(p, pinned):
    return p['state'] == 'OPEN' and all(p[k] == pinned[k] for k in ('id', 'head', 'base'))


def _correct(path, h, n, pinned, action, lines):
    key = str(n)
    try:
        live = _one(h['repository'], n)
    except ERRORS as error:
        lines.append(f'#{n} preflight unknown: {error}; skipped.')
        return False
    if not _same_pr(live, pinned) or live[action] != pinned[action]:
        lines.append(f'{action} skipped: target changed. ' + _describe(n, live))
        return False
    h['pending'][key] = dict(action=action, id=live['id'], base=live['base'], head=live['head'], target=live[action])
    _save(path, h)
    from round_snapshot import before_effect
    before_effect(h['repository'])
    try:
        _graphql(MUTATIONS[action], id=live['id'])
    except ERRORS:
        lines.append(f'#{n} {action} response unknown; checking live state.')
    try:
        after = _one(h['repository'], n)
    except ERRORS as error:
        lines.append(f'#{n} {action} pending: readback unknown ({error}); do not retry.')
        return False
    lines.append('Readback: ' + _describe(n, after))
    h['inventory'][key] = after
    if not _same_pr(after, pinned) or after[action] is not None:
        lines.append(f'#{n} {action} pending: outcome unknown; do not retry.')
        return False
    del h['pending'][key]
    _save(path, h)
    lines.append(f'#{n} {action}: target verified absent.')
    return True


def _run(path, h, lines, write=False, initial=False):
    mode = 'monitored on sweeps' if 'ongoing' in h['permissions'].values() else 'advisory'
    lines.append(f"Merge hold {h['id']} ({mode}, {h['scope']}, {h['duration']}); no server-side prevention.")
    lines.append('Correction permissions (once applies only at creation): ' + ', '.join(
        f'{action}={permission}' for action, permission in h['permissions'].items()))
    rows, complete = _inventory(h, lines)
    for n, p in sorted(rows.items()):
        key = str(n)
        previous = h['inventory'].get(key)
        change = 'Added: ' if not initial and previous is None else ''
        if previous and p['dequeue'] and previous['dequeue'] != p['dequeue']:
            change = 'Requeued: '
        lines.append(change + _describe(n, p))
        h['inventory'][key] = p
    for key, intent in list(h['pending'].items()):
        p = rows.get(int(key))
        if p and all(p[k] == intent[k] for k in ('id', 'base', 'head')) and p[intent['action']] is None:
            del h['pending'][key]
            lines.append(f"#{key} {intent['action']}: target now absent.")
        else:
            lines.append(f"#{key} {intent['action']} pending: verify manually; no retries.")
    _save(path, h)
    if complete and write:
        for n, p in sorted(rows.items()):
            if p['state'] != 'OPEN' or str(n) in h['pending']:
                continue
            for action, permission in h['permissions'].items():
                if p[action] and (permission == 'ongoing' or (initial and permission == 'once')):
                    if not _correct(path, h, n, p, action, lines):
                        break
    return complete and not h['pending']


def sweep(repo, write=False) -> list[str]:
    lines = []
    try:
        path = _path(repo)
        if _load(path, repo) is not None:
            with _locked(path):
                h = _load(path, repo)
                if h is not None:
                    _run(path, h, lines, write)
    except ERRORS as error:
        lines.append(f'Merge hold unknown: {error}. Keep landing blocked; check the hold before retrying.')
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    start, scan, release = [commands.add_parser(c) for c in ('hold', 'sweep', 'release')]
    for command in (start, scan, release):
        command.add_argument('--repo', required=True)
    for command in (start, release):
        command.add_argument('--source', required=True, type=str.strip)
        command.add_argument('--instruction', required=True, type=str.strip)
    for command in (start, scan):
        command.add_argument('--write', action='store_true', help='apply only explicitly authorized corrections')
    scope = start.add_mutually_exclusive_group(required=True)
    scope.add_argument('--all-open', action='store_true', help='every base, including drafts and future additions')
    scope.add_argument('--pr', action='append', type=int)
    for action in MUTATIONS:
        start.add_argument('--' + action, choices=['once', 'ongoing'], default='none')
    release.add_argument('--hold-id', required=True)
    release.add_argument('--verified', action='store_true', required=True, help='verified explicit owner release')
    args = parser.parse_args(argv)
    if args.command == 'sweep':
        for line in sweep(args.repo, args.write):
            print(line)
        return
    if not args.source or not args.instruction:
        parser.error('record the source and exact owner instruction')
    lines = []
    try:
        path = _path(args.repo)
        with _locked(path):
            h = _load(path, args.repo)
            now = datetime.now(timezone.utc).isoformat()
            if args.command == 'hold':
                if h is not None:
                    parser.error('hold already active; sweep it instead')
                numbers = sorted(set(args.pr or []))
                if any(n <= 0 for n in numbers):
                    parser.error('use positive PR numbers')
                permissions = {'dequeue': args.dequeue, 'disable-auto-merge': args.disable_auto_merge}
                h = dict(repository=args.repo, id=uuid.uuid4().hex, created=now, source=args.source,
                         instruction=args.instruction, duration='until explicit release', permissions=permissions,
                         scope='all-open' if args.all_open else numbers, known=numbers, pending={}, inventory={})
                _save(path, h)
                _run(path, h, lines, args.write, initial=True)
            else:
                if h is None or args.hold_id != h['id']:
                    parser.error('verify the current hold ID with sweep')
                if not _run(path, h, lines):
                    parser.error('\n'.join(lines + ['Release refused: verify unknown state first.']))
                h['release'] = dict(source=args.source, instruction=args.instruction, at=now)
                _save(path.with_name(f"merge-hold-{h['id']}.released.json"), h)
                path.unlink()
                if _load(path, args.repo) is not None:
                    parser.error('could not verify release')
                lines.append('Released locally. No queue entry or auto-merge setting restored.')
    except ERRORS as error:
        parser.error(f'{error}; check hold state with sweep before retrying')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
