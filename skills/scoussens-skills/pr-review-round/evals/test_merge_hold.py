import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import merge_hold as hold

REPO = 'owner/project'


def pr(n):
    return dict(number=n, id=f'P{n}', headRefOid='a' * 40, baseRefName='main', state='OPEN',
                isDraft=False, mergeQueueEntry=None, autoMergeRequest=None, reviewDecision=None,
                latestOpinionatedReviews={'nodes': [], 'pageInfo': {'hasNextPage': False}})


class MergeHoldTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in (patch.dict(os.environ, XDG_STATE_HOME=tmp.name), patch.object(subprocess, 'run', self.forge)):
            p.start()
            self.addCleanup(p.stop)
        self.path = Path(hold.ledger.state_dir(REPO)) / 'merge-hold.json'
        self.rows = {1: pr(1), 2: pr(2)}
        self.rows[1]['mergeQueueEntry'] = {'id': 'Q1'}
        self.writes, self.lookups = [], []
        self.failure = None
        self.drift = {}

    def forge(self, args, **kwargs):
        self.assertEqual(args[:3], ['gh', 'api', 'graphql'])
        params = dict(arg.split('=', 1) for arg in args if '=' in arg)
        query = params['query']
        if query.startswith('mutation'):
            self.assertTrue(json.loads(self.path.read_text())['pending'])
            self.writes.append(query.split('{')[1].strip().split('(')[0])
            if self.failure == 'timeout':
                raise subprocess.TimeoutExpired(args, 10)
            row = next(p for p in self.rows.values() if p['id'] == params['id'])
            row['mergeQueueEntry' if 'dequeuePullRequest' in query else 'autoMergeRequest'] = None
            data = {}
        elif 'pullRequests(' in query:
            if self.failure == 'list':
                return subprocess.CompletedProcess(args, 1, '', 'offline')
            nodes = [p for p in self.rows.values() if p['state'] == 'OPEN']
            more = 'cursor' not in params and len(nodes) > 1
            page = nodes[:1] if more else nodes[1:] if 'cursor' in params else nodes
            data = {'repository': {'pullRequests': {'nodes': page, 'pageInfo': {'hasNextPage': more, 'endCursor': 'c'}}}}
        else:
            n = int(params['number'])
            self.lookups.append(n)
            row = self.rows.get(n)
            if self.failure == 'readback' and self.writes:
                row = None
            data = {'repository': {'pullRequest': dict(row, **self.drift) if row else None}}
        return subprocess.CompletedProcess(args, 0, json.dumps({'data': data}), '')

    def cli(self, command, *args):
        with patch('sys.stdout', new_callable=io.StringIO) as out:
            hold.main([command, '--repo', REPO, '--instruction', command + ' according to owner',
                       '--source', 'owner message', *args])
            return out.getvalue()

    def test_no_hold_and_corrupt_hold(self):
        self.assertFalse(hold.active(REPO, 1))
        self.assertEqual(hold.sweep(REPO), [])
        for bad in ('{', '{}', 'null', '{"scope":[]}'):
            self.path.write_text(bad)
            self.assertTrue(hold.active(REPO, 2))
            self.assertIn('unknown', ' '.join(hold.sweep(REPO, True)).lower())
        self.assertFalse(self.writes)

    def test_exact_scope_release_requires_current_id_and_never_restores(self):
        self.cli('hold', '--pr', '1', '--dequeue', 'once', '--write')
        self.assertTrue(hold.active(REPO, 1))
        self.assertFalse(hold.active(REPO, 2))
        with patch('sys.stderr', io.StringIO()), self.assertRaises(SystemExit):
            self.cli('release', '--hold-id', 'stale', '--verified')
        self.assertTrue(hold.active(REPO, 1))
        self.cli('release', '--hold-id', json.loads(self.path.read_text())['id'], '--verified')
        self.assertFalse(hold.active(REPO, 1))
        self.assertEqual(hold.sweep(REPO), [])
        self.assertEqual(self.writes, ['dequeuePullRequest'])

    def test_unrelated_wake_includes_drafts_approvals_and_new_prs_without_permission(self):
        self.rows[2]['isDraft'] = True
        self.cli('hold', '--all-open', '--write')
        self.rows[2]['latestOpinionatedReviews']['nodes'].append({'state': 'APPROVED', 'author': {'login': 'reviewer'}})
        self.rows[3] = pr(3)
        self.rows[3]['autoMergeRequest'] = {'enabledAt': '2026-01-01T00:00:00Z'}
        lines = hold.sweep(REPO, True)
        self.assertTrue(any('#2' in s and 'reviewer' in s and 'draft' in s.lower() for s in lines), lines)
        self.assertTrue(any('#3' in s and 'auto-merge' in s for s in lines), lines)
        self.assertFalse(self.writes)

    def test_requeued_then_vanished_merge_is_a_breach(self):
        self.cli('hold', '--all-open', '--dequeue', 'once', '--disable-auto-merge', 'ongoing', '--write')
        self.rows[1].update(mergeQueueEntry={'id': 'Q2'}, autoMergeRequest={'enabledAt': 'later'})
        self.assertIn('Requeued: #1', ' '.join(hold.sweep(REPO)))
        self.assertEqual(self.writes, ['dequeuePullRequest'])
        hold.sweep(REPO, True)
        self.assertEqual(self.writes, ['dequeuePullRequest', 'disablePullRequestAutoMerge'])
        self.rows[1].update(state='MERGED', mergeQueueEntry=None)
        self.lookups.clear()
        lines = hold.sweep(REPO, True)
        self.assertEqual(self.lookups, [1])
        self.assertTrue(any('#1' in s and 'breach' in s.lower() for s in lines), lines)

    def test_ongoing_requires_write_and_fresh_target(self):
        self.cli('hold', '--all-open', '--dequeue', 'ongoing')
        for self.drift in ({'headRefOid': 'b' * 40}, {'baseRefName': 'other'}, {'mergeQueueEntry': {'id': 'new'}}):
            hold.sweep(REPO, True)
        self.assertFalse(self.writes)
        self.drift = {}
        hold.sweep(REPO, True)
        self.rows[1]['mergeQueueEntry'] = {'id': 'Q2'}
        hold.sweep(REPO, True)
        self.assertEqual(self.writes, ['dequeuePullRequest'] * 2)

    def test_incomplete_inventory_prevents_all_writes_but_reports_other_prs(self):
        self.cli('hold', '--all-open', '--dequeue', 'ongoing')
        del self.rows[2]
        self.assertIn('unknown', ' '.join(hold.sweep(REPO, True)).lower())
        self.failure = 'list'
        self.rows[1]['state'] = 'MERGED'
        self.assertIn('breach', ' '.join(hold.sweep(REPO, True)).lower())
        self.assertTrue(hold.active(REPO, 42))
        self.assertFalse(self.writes)

    def test_unknown_target_is_not_verified_absence(self):
        self.rows[2]['autoMergeRequest'] = {'enabledAt': ''}
        lines = self.cli('hold', '--all-open', '--dequeue', 'ongoing', '--write')
        self.assertIn('unknown', lines.lower())
        self.assertFalse(self.writes)
        with patch('sys.stderr', io.StringIO()), self.assertRaises(SystemExit):
            self.cli('release', '--hold-id', json.loads(self.path.read_text())['id'], '--verified')
        self.assertTrue(hold.active(REPO, 1))

    def test_failed_collection_does_not_block_independent_review(self):
        self.failure = 'list'
        self.cli('hold', '--all-open')
        policies = {kind: 'ask' for kind in hold.ledger.KINDS}
        authority = dict(version=2, level='review', approvals=True, policies=policies,
                         repository=REPO, prs=[1], instruction='review and approve', possible_landing=True,
                         actions=hold.ledger.standing_actions('review', True, policies))
        for action in ('comment', 'request-changes'):
            hold.ledger.check_authority(authority, REPO, 1, action)
        with self.assertRaisesRegex(ValueError, 'hold'):
            hold.ledger.check_authority(authority, REPO, 1, 'approve')

    def test_timeout_never_retries(self):
        self.failure = 'timeout'
        self.cli('hold', '--pr', '1', '--dequeue', 'ongoing', '--write')
        self.assertGreaterEqual(self.lookups.count(1), 2)
        self.failure = None
        self.assertIn('pending', ' '.join(hold.sweep(REPO, True)).lower())
        self.assertEqual(self.writes, ['dequeuePullRequest'])

    def test_failed_readback_and_requeue_do_not_repeat_unknown_write(self):
        self.failure = 'readback'
        self.cli('hold', '--pr', '1', '--dequeue', 'ongoing', '--write')
        self.failure = None
        self.rows[1]['mergeQueueEntry'] = {'id': 'Q2'}
        hold.sweep(REPO, True)
        self.assertEqual(self.writes, ['dequeuePullRequest'])
