import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_merge_hold import REPO, pr
import ledger
import merge_hold
import round_events

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/round_events.py'


class RoundEvents(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, XDG_STATE_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.rid = ledger.round_start('main', REPO)
        self.root = Path(ledger.state_dir(REPO))
        self.observed = self.root / 'observed.json'
        self.observed.write_text('{"17":{"checks":"pending","head":"a"}}')

    def cli(self, *args, rid=None, refused=False):
        result = subprocess.run([sys.executable, '-B', SCRIPT, '--repo', REPO, '--round', rid or self.rid, *args],
                                capture_output=True, text=True)
        if refused:
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_receipts_require_the_round_in_this_repository(self):
        other = ledger.round_start('main', 'other/project')
        self.cli('receipt', 'schedule', 'timer', rid=other, refused=True)
        self.assertFalse((self.root / 'round-events.json').exists())
        self.assertEqual(self.cli('receipt', 'schedule', 'timer')['round'], self.rid)

    def test_redelivery_self_and_late_events_follow_current_state(self):
        self.cli('baseline', self.observed)
        self.assertFalse(self.cli('wake', 'push:2', self.observed)['notify'])
        self.observed.write_text('{"17":{"head":"a","checks":"pending"}}')
        for identity in ('self:3', 'push:1', 'push:2'):
            wake = self.cli('wake', identity, self.observed)
            self.assertFalse(wake['notify'])
            self.assertEqual(wake['duplicate'], identity == 'push:2')
        self.observed.write_text('{"17":{"head":"a","checks":"failed"}}')
        self.assertTrue(self.cli('wake', 'push:2', self.observed)['notify'])
        self.assertFalse(self.cli('wake', 'self:3', self.observed)['notify'])
        other = ledger.round_start('main', REPO)
        self.assertFalse(self.cli('wake', 'push:2', self.observed, rid=other)['duplicate'])
        self.assertIn('round', self.cli('wake', 'push:2', self.observed, rid='unknown', refused=True))

    def test_duplicate_sweeps_unrelated_hold_before_silencing(self):
        rows = {5: pr(5), 9: pr(9)}
        rows[9]['mergeQueueEntry'] = {'id': 'Q1'}

        def wake():
            with patch('sys.stdout', new_callable=io.StringIO) as out:
                round_events.main(['--repo', REPO, '--round', self.rid, 'wake', 'push:17', str(self.observed)])
                return json.loads(out.getvalue())

        with patch.object(merge_hold, '_one', side_effect=lambda repo, n: merge_hold._snapshot(rows[n], n)) as read, \
                patch.object(merge_hold, '_graphql', side_effect=AssertionError('unexpected remote operation')):
            with patch('sys.stdout', io.StringIO()):
                merge_hold.main(['hold', '--repo', REPO, '--pr', '5', '--pr', '9', '--dequeue', 'ongoing',
                                 '--source', 'owner', '--instruction', 'hold both'])
            wake()
            read.reset_mock()
            self.assertFalse(wake()['notify'])
            self.assertEqual([call.args[1] for call in read.call_args_list], [5, 9])
            rows[9]['mergeQueueEntry'] = {'id': 'Q2'}
            notice = wake()
            self.assertTrue(notice['duplicate'] and notice['notify'])
            self.assertIn('Requeued: #9', ' '.join(notice['hold_notices']))
            self.assertFalse(wake()['notify'])
            read.side_effect = OSError('offline')
            for _ in range(2):
                notice = wake()
                self.assertTrue(notice['notify'])
                self.assertFalse(notice['hold_complete'])

    def test_restart_and_cleanup_only_plan_matching_receipts(self):
        other = ledger.round_start('main', REPO)
        for identifier in ('ours', 'gone', 'hold', 'changed', 'ours'):
            self.cli('receipt', 'subscription', identifier)
        self.cli('receipt', 'schedule', 'timer')
        self.cli('receipt', 'subscription', 'theirs', rid=other)
        self.cli('receipt', 'subscription', 'theirs', refused=True)
        inventory = self.root / 'inventory.json'
        rows = [dict(kind='subscription', id=i, purpose='round') for i in ('ours', 'theirs', 'unrelated')]
        rows += [dict(kind='subscription', id='hold', purpose='hold'),
                 dict(kind='subscription', id='changed', purpose='round', round=other),
                 dict(kind='schedule', id='ours', purpose='hold'),
                 dict(kind='schedule', id='timer', purpose='round')]
        inventory.write_text(json.dumps(dict(complete=False, watchers=rows)))
        self.cli('cleanup', inventory, refused=True)
        inventory.write_text(json.dumps(dict(complete=True, watchers=rows)))
        restart = self.cli('reconcile', inventory)
        self.assertEqual(restart['remove'], [])
        self.assertEqual(restart['missing'], [dict(kind='subscription', id='gone')])
        self.assertEqual([w['id'] for w in restart['conflicts']], ['changed', 'hold'])
        self.assertEqual(len(restart['preserve']), 5)
        plan = self.cli('cleanup', inventory)
        self.assertEqual(plan['remove'], [dict(kind='schedule', id='timer'), dict(kind='subscription', id='ours')])
        self.assertEqual(plan, self.cli('cleanup', inventory))
        inventory.write_text(json.dumps(dict(complete=True, watchers=[])))
        self.assertFalse(self.cli('cleanup', inventory)['remove'])
