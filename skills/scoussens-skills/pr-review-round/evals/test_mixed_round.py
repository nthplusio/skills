"""Rehearse one round against a local bare repository and recorded forge responses."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_branch_outcomes
import test_owner_decisions
from test_handoffs import queue_row, request
from test_merge_hold import pr
from test_report import fixture
from decision_fixtures import HEAD, REVISION, TARGET, assessment, authority
import branch_write
import ledger
import merge_hold
import round_report

REPO = 'owner/repo'
MERGED = '2026-11-12T12:00:00Z'


class MixedRound(unittest.TestCase):
    def test_round(self):
        branch = test_branch_outcomes.BranchOutcomes()
        self.addCleanup(branch.doCleanups)
        branch.setUp()
        rid = ledger.round_start('main', REPO)
        scope = [17, 18, 19, 20, 21]
        Path('scope.json').write_text(json.dumps(scope))
        permission = authority(grants=(), prs=scope, level='moderate')
        Path('authority.json').write_text(json.dumps(permission))
        rows = {n: {**pr(n), **queue_row(number=n), 'url': f'https://example.test/pr/{n}',
                    'reviews': [], 'comments': []} for n in scope}
        rows[17]['headRefOid'] = branch.old
        rows[19]['mergeQueueEntry'] = {'id': 'Q19'}
        attempts = []

        def graphql(query, **params):
            if query.startswith('mutation'):
                attempts.append((params['id'], query.split('{')[1].strip().split('(')[0]))
                self.assertEqual(params['id'], 'P19')
                rows[19]['mergeQueueEntry'] = None
                return {}
            return {'repository': {'pullRequest': rows[int(params['number'])]}}

        self.enterContext(patch.object(merge_hold, '_graphql', side_effect=graphql))
        with contextlib.redirect_stdout(io.StringIO()):
            merge_hold.main(['hold', '--repo', REPO, '--pr', '19', '--dequeue', 'once', '--write',
                             '--source', 'owner', '--instruction', 'Hold #19'])
        with self.assertRaisesRegex(ValueError, 'hold'):
            ledger.check_authority(permission, REPO, 19, 'push-fix', HEAD)

        marker = dict(event_id='31', target='user:reviewer', at=REVISION, disposition='assessed-locally')
        for item in (assessment(17, head=branch.old), assessment(18, request_events=[marker]),
                     assessment(19), assessment(20, 'code', 'Author'), assessment(21)):
            ledger.record_assessment(rid, item, REPO)

        key = f'write:{REPO}:21:update-branch:{HEAD}'
        owner = test_owner_decisions.NewProjectOwnerDecisionTests()  # no ledger yet, so the ask starts one at version 8
        owner.files = Path.cwd().parent  # where the ask's form is written, outside the checkout
        ident = owner.ask('accept ' + key, key)
        ledger.check_authority(permission, REPO, 21, 'update-branch', HEAD)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertNotEqual(ledger.decisions.main(['answer', ident, '--source', 'owner', '--where', 'message-3',
                                                       '--ruling', 'reject ' + key]), 0)

        def api(path, method='GET', payload=None):
            if method != 'GET':
                attempts.append((path, method, payload))
                self.fail('Unexpected forge write')
            if path == f'repos/{REPO}/pulls/21':
                return {'state': 'open', 'head': {'sha': HEAD}, 'base': {'sha': TARGET['sha']}}
            return branch.api(path, method, payload)

        self.enterContext(patch.object(branch_write, 'api', side_effect=api))
        argv = ['branch_write.py', 'update-branch', '21', '--repo', REPO, '--head', HEAD,
                '--authority', 'authority.json', '--write']
        with patch.object(sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(branch_write.main(), 1)
        self.assertIn(ident, out.getvalue())

        def interrupt(*args):
            if args[0] == 'push':
                attempts.append(args)
                branch.execute(*args)
                raise KeyboardInterrupt
            return branch.execute(*args)

        self.enterContext(patch.object(branch_write, 'git', side_effect=interrupt))
        with self.assertRaises(KeyboardInterrupt):
            branch.invoke()
        self.assertEqual(ledger.writes(REPO), [])
        branch.visible = branch.git('ls-remote', 'origin', 'refs/heads/fix').split()[0]
        rows[17]['headRefOid'] = branch.visible
        self.assertEqual(branch.visible, branch.local)
        self.assertEqual(branch.invoke('push-fix', '--resume', write=False)[0], 0)
        self.assertEqual(branch.invoke('push-fix', '--resume', write=False)[0], 1)

        for n in (19, 20):
            rows[n].update(state='MERGED', mergedAt=MERGED, mergedBy={'login': 'outside'})
        notices = merge_hold.sweep(REPO, write=True)
        self.assertTrue(any('#19' in line and 'breach' in line.lower() for line in notices), notices)
        later = assessment(20, 'evidence', 'Operator', assessed_at='2026-11-12T13:00:00Z')
        later['decisions'][0]['summary'] = 'Missing replay evidence'
        ledger.record_assessment(rid, later, REPO)
        rows[22] = {**rows[21], **pr(22), 'url': 'https://example.test/pr/22', 'createdAt': '2026-11-12T14:00:00Z'}

        raw, _ = fixture()
        rows[18].update(reviewDecision='CHANGES_REQUESTED', reviews=[
            {**raw['pr']['reviews'][0], 'author': {'login': 'reviewer', 'type': 'User'}}])
        timeline = [request()]

        def history(repo, row):
            repeat = row['number'] == 18
            return {**raw, 'repository': repo, 'pr': row, 'ticketEvidence': {},
                    'timeline': timeline if repeat else [], 'requestedReviewers': ['user:reviewer'] if repeat else []}

        def read(args):
            self.assertEqual(args[:2], ['gh', 'pr'])
            if args[2] == 'view':
                return rows[int(args[3])].copy()
            self.assertEqual(args[2], 'list')
            state = args[args.index('--state') + 1].upper()
            return [r.copy() for r in rows.values() if r['state'] == state]

        def report():
            argv = ['round_report.py', 'main', '--me', 'reviewer', '--scope', 'scope.json', '--since', REVISION]
            with patch.object(sys, 'argv', argv), patch.object(round_report, 'repo_slug', return_value=REPO), \
                    patch.object(round_report, 'gh', side_effect=read), \
                    patch.object(round_report, 'history_evidence', side_effect=history), \
                    patch.object(round_report, 'stack_of', return_value=None), \
                    patch.object(round_report, 'target_state', return_value=TARGET), \
                    patch.object(round_report, 'queue_state', return_value='not_queued'), \
                    patch.object(subprocess, 'run', side_effect=AssertionError('Unexpected command')), \
                    contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()):
                round_report.main()
            return json.loads(output.getvalue())

        self.assertEqual(ledger.round_blockers(report()), [])
        timeline.append(request(32, at='2026-11-12T15:00:00Z'))
        result = report()
        self.assertCountEqual([r['number'] for r in result], [17, 18, 19, 20, 21, 22])
        self.assertEqual({r['round'] for r in result}, {rid})
        self.assertEqual({r['number']: (r['in_scope'], r['coverage'], r['verdict']) for r in result}, {
            17: (True, 'unreviewed', 'NEEDS_REVIEW'),
            18: (True, 'fresh', 'CHANGES_REQUESTED'),
            19: (True, 'fresh', 'MERGED'),
            20: (True, 'fresh', 'MERGED'),
            21: (True, 'fresh', 'NEEDS_REVIEW'),
            22: (False, 'unreviewed', 'NEEDS_REVIEW'),
        })
        by_number = {r['number']: r for r in result}
        requests = by_number[18]['handoffs']['requests']
        self.assertEqual([(r['event_id'], r['disposition']) for r in requests],
                         [('31', 'superseded'), ('32', 'unhandled')])
        self.assertTrue(requests[1]['renewed'])
        self.assertEqual(ledger.round_blockers(result), ['PR #18: 1 unhandled request(s) (32 -> user:reviewer)'])
        merge = by_number[20]['merge_evidence']
        self.assertEqual((merge['merged_by'], merge['landing_requests']), ('outside', []))
        self.assertEqual(merge['open_at_merge'], ['Live workflow acceptance'])
        self.assertEqual(merge['later_findings'], ['Missing replay evidence'])
        self.assertEqual(attempts, [('P19', 'dequeuePullRequest'),
                                    ('push', '--porcelain', f'--force-with-lease=refs/heads/fix:{branch.old}',
                                     '--', str(branch.remote), f'{branch.local}:refs/heads/fix')])
        self.assertEqual([(w['number'], w['action'], w['head']) for w in ledger.writes(REPO)],
                         [(17, 'push-fix', branch.local)])
