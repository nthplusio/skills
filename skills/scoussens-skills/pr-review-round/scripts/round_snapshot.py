#!/usr/bin/env python3
"""Checkpoint round evidence separately from source; restore only into a clean workspace."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

import decisions
import ledger
import merge_hold


RUN = {'scope.json', 'scope.related.json', 'authority.json', 'assessments.json', 'assignments.json', 'report-ref.json'}
STATE = re.compile(r'(?:rounds|assessments|findings|writes|reconciled)\.jsonl|(?:round-events|merge-hold|'
                   r'pending-branch-\d+|pending-(?:land|review)-\d+-[a-f0-9]{40})\.json')
SECRET = re.compile(r'(?i)"(?:token|authorization|password|secret|api[_-]?key|credentials|access_token)"\s*:|'
                    r'://[^/\s"]+@|(?:bearer |gh[pousr]_|github_pat_)[\w.-]{10,}|-----BEGIN .*PRIVATE KEY|'
                    r'[?&](?:x-amz-signature|token|access_token|sig)=')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False).encode()


def runtime():
    root = Path(__file__).resolve().parents[1]
    files = [root / 'SKILL.md', *sorted((root / 'scripts').glob('*.py'))]
    return digest(encode({p.name: digest(p.read_bytes()) for p in files}))


def generation(config):
    if not config['locator']:
        return None
    locator = json.loads(Path(config['locator']).read_text())
    raw = Path(locator['checkpoint']).read_bytes()
    point = json.loads(raw)
    run = config['orchestration_run']
    if (digest(raw) != locator['digest'] or any(point[k] != locator[k] for k in ('lead', 'generation'))
            or not any(Path(f['path']).parts[-2:] == (run, 'parent.json') for f in point['files'])):
        raise ValueError('verify the orchestration checkpoint and run before continuing')
    return dict(lead=point['lead'], generation=point['generation'], digest=locator['digest'], run=run)


def location(config):
    key = digest(encode([config['repo'], config['round']]))
    return Path(config['store']) / key / 'snapshot.json'


def write(path, data):
    if path.resolve() != path:
        raise ValueError(f'not a regular destination: {path}')
    decisions.write_atomically(path, data, keep_previous=False)
    if path.read_bytes() != data:
        raise ValueError(f'failed readback: {path}')


def roots(config):
    decision = decisions.workspace_path(config['root'])
    return {'state': Path(ledger.state_dir(config['repo'])).absolute(), 'run': Path(config['run']),
            'decision': decision.parent, 'notes': decision.with_suffix('')}


def allowed(group, name, decision):
    return ((group == 'state' and STATE.fullmatch(name)) or (group == 'run' and name in RUN)
            or (group == 'decision' and name == decision.name)
            # beside the notes: each decision's record, which holds it in a version 8 ledger, and a disputed answer
            or (group == 'notes' and re.fullmatch(r'D\d+\.(?:md|json|conflict\.json)', name)))


def contents(config):
    files = {}
    decision = decisions.workspace_path(config['root'])
    for group, root in roots(config).items():
        for path in root.glob('*'):
            if not allowed(group, path.name, decision):
                continue
            if path.resolve() != path or not path.is_file():
                raise ValueError(f'unsafe evidence path: {path.name}')
            text = path.read_text()
            if SECRET.search(text):
                raise ValueError(f'possible credential in {path.name}; retain only sanitized evidence')
            if path.suffix == '.jsonl':
                for line in text.splitlines():
                    json.loads(line)
            elif path.suffix == '.json':
                json.loads(text)
            files[f'{group}/{path.name}'] = text
    return files


def validate(config, files):
    scope = json.loads(files['run/scope.json'])
    authority = json.loads(files['run/authority.json'])
    rounds = [json.loads(line) for line in files['state/rounds.jsonl'].splitlines()]
    if (not any(r['round'] == config['round'] and not r['ended_at'] for r in rounds)
            or not isinstance(scope, list) or any(type(n) is not int or n <= 0 for n in scope)
            or len(set(scope)) != len(scope) or set(authority['prs']) != set(scope)
            or authority['repository'] != config['repo'] or not authority['instruction']):
        raise ValueError('round, repository, authority and scope must agree')
    return scope


def save(config):
    target = location(config)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with merge_hold._locked(target):
        if target.exists():
            read(config, advancing=True)
        files = contents(config)
        validate(config, files)
        payload = dict(version=1, repo=config['repo'], round=config['round'], runtime=runtime(),
                       orchestration=generation(config), files=files)
        write(target, encode(dict(payload=payload, digest=digest(encode(payload)))))


def before_effect(repo):
    state = Path(ledger.state_dir(repo))
    if (state / 'refresh-required').exists():
        raise ValueError('refresh the restored round before writing')
    binding = state / 'snapshot-binding.json'
    if binding.exists():
        config = json.loads(binding.read_text())
        if config['repo'] != repo or config['runtime'] != runtime() or not location(config).is_file():
            raise ValueError('round storage or runtime changed; reconcile before writing')
        save(config)


def read(config, advancing=False):
    envelope = json.loads(location(config).read_text())
    payload = envelope['payload']
    previous, current = payload['orchestration'], generation(config)
    compatible = previous == current or (advancing and previous and current
                  and previous['lead'] == current['lead'] and previous['run'] == current['run']
                  and previous['generation'] < current['generation'])
    if (digest(encode(payload)) != envelope['digest'] or payload['version'] != 1
            or any(payload[k] != config[k] for k in ('repo', 'round', 'runtime'))
            or not compatible or payload.get('closed')):
        raise ValueError('snapshot integrity, runtime, round or orchestration generation mismatch')
    validate(config, payload['files'])
    return payload['files']


def close(repo, rid):
    binding = Path(ledger.state_dir(repo)) / 'snapshot-binding.json'
    if binding.exists():
        config = json.loads(binding.read_text())
        if config['round'] == rid:
            target = location(config)
            with merge_hold._locked(target):
                read(config, advancing=True)
                payload = json.loads(target.read_text())['payload']
                payload['closed'] = ledger._now()
                write(target, encode(dict(payload=payload, digest=digest(encode(payload)))))
            binding.unlink()


def restore(config, files):
    destinations = roots(config)
    decision = decisions.workspace_path(config['root'])
    plan = {}
    for key, text in files.items():
        group, name = key.split('/', 1)
        if not allowed(group, name, decision):
            raise ValueError('unexpected file or decision settings changed')
        path = destinations[group] / name
        if path.resolve() != path or (path.exists() and path.read_text() != text):
            raise ValueError(f'cannot overwrite existing evidence: {key}')
        plan[path] = text.encode()
    if contents(config).keys() - files.keys():
        raise ValueError('restore requires a clean evidence workspace')
    write(destinations['state'] / 'refresh-required', encode(config))
    for path, data in plan.items():
        write(path, data)
    if contents(config) != files:
        raise ValueError('restored evidence mismatch')
    print('Evidence restored. Source and uncommitted changes were not backed up. Refresh before writing.')


def refresh(config, files, authority):
    state = roots(config)['state']
    gate = state / 'refresh-required'
    if json.loads(gate.read_text()) != config or ledger.repo_slug() != config['repo']:
        raise ValueError('restored workspace or repository differs')
    if (not authority or authority.resolve() == Path(config['run']) / 'authority.json'
            or json.loads(authority.read_text()) != json.loads(files['run/authority.json'])):
        raise ValueError('reconstruct matching authority from current instructions in a separate file')
    if contents(config) != files:
        raise ValueError('restored records changed; reconcile before resuming')
    live = {n: merge_hold._one(config['repo'], n) for n in validate(config, files)}
    print(json.dumps(live, sort_keys=True))
    write(state / 'snapshot-binding.json', encode(config))
    gate.unlink()
    for line in merge_hold.sweep(config['repo']):
        print(line)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('save', 'verify', 'restore', 'refresh'))
    for key in ('repo', 'round', 'run', 'store'):
        parser.add_argument('--' + key, required=True)
    parser.add_argument('--locator', type=Path)
    parser.add_argument('--orchestration-run')
    parser.add_argument('--authority', type=Path)
    args = parser.parse_args(argv)
    if bool(args.locator) != bool(args.orchestration_run) or not re.fullmatch(r'[\w.-]+/[\w.-]+', args.repo):
        parser.error('use owner/repo; supply both --locator and --orchestration-run or neither')
    try:
        root = decisions.repository()
        if not root:
            raise ValueError('run from the target repository')
        config = dict(repo=args.repo, round=args.round, root=str(root), run=str(Path(args.run).resolve()),
                      store=str(Path(args.store).resolve()), runtime=runtime(), orchestration_run=args.orchestration_run,
                      locator=str(args.locator.resolve()) if args.locator else None)
        state = roots(config)['state']
        if args.command == 'save':
            if (state / 'refresh-required').exists():
                raise ValueError('finish refresh before replacing the snapshot')
            binding = state / 'snapshot-binding.json'
            if binding.exists() and json.loads(binding.read_text()) != config:
                raise ValueError('another round or runtime owns this state directory')
            if not binding.exists() and location(config).exists():
                raise ValueError('restore the existing snapshot before replacing it')
            save(config)
            write(state / 'snapshot-binding.json', encode(config))
        files = read(config)
        if args.command == 'restore':
            restore(config, files)
        elif args.command == 'refresh':
            refresh(config, files, args.authority)
        print(f'{args.command}: {args.round}, {len(files)} evidence files checked')
        return 0
    except (OSError, KeyError, TypeError, ValueError, decisions.Refusal, RuntimeError) as error:
        print(f'HELD: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
