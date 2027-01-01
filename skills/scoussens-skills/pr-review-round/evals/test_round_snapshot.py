import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import test_branch_outcomes
import branch_write
import ledger
from decision_fixtures import assessment, authority

REPO = 'owner/repo'


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.git_case = test_branch_outcomes.BranchOutcomes()
        self.addCleanup(self.git_case.doCleanups)
        self.git_case.setUp()
        self.root = Path.cwd().parent
        self.store = self.root / 'durable'
        self.rid = ledger.round_start('main', REPO)
        ledger.record_assessment(self.rid, assessment(head=self.git_case.old), REPO)
        Path('scope.json').write_text('[17]')
        Path('scope.related.json').write_text('[]')
        Path('assignments.json').write_text('{}')
        Path('report-ref.json').write_text('{"url":"https://example.test/report"}')
        Path('untracked.txt').write_text('do not save')
        self.args = ['--repo', REPO, '--round', self.rid, '--run', '.', '--store', str(self.store)]

    def invoke(self, command, *extra, ok=True):
        import round_snapshot
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            code = round_snapshot.main([command, *self.args, *extra])
        self.assertEqual(code == 0, ok, out.getvalue())
        return out.getvalue()

    def clean(self):
        self.git_case.git('clone', '-q', '-b', 'fix', str(self.git_case.remote), str(self.root / 'clean'))
        os.chdir(self.root / 'clean')
        os.environ['XDG_STATE_HOME'] = str(self.root / 'new-state')

    def test_clean_restore_after_interrupted_push(self):
        case = self.git_case
        decision = ledger.decisions.default_path()
        data = ledger.decisions.load(decision)
        data['published'] = 'https://example.test/decisions'
        ledger.decisions.save(decision, data)
        ledger.record_write(REPO, 17, 'comment', case.old)
        self.invoke('save')
        def interrupt(*args):
            result = case.execute(*args)
            if args[0] == 'push':
                raise KeyboardInterrupt
            return result
        with patch.object(branch_write, 'git', side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            case.invoke()
        self.clean()
        self.assertIn('uncommitted', self.invoke('restore'))
        self.assertEqual(ledger.open_round('main', REPO)['round'], self.rid)
        self.assertEqual(ledger.assessments(REPO)[17]['head'], case.old)
        self.assertFalse(Path('untracked.txt').exists())
        self.assertEqual(ledger.decisions.load(ledger.decisions.default_path())['published'], data['published'])
        self.assertTrue(Path('assignments.json').exists())
        self.assertTrue(Path('report-ref.json').exists())
        with self.assertRaisesRegex(ValueError, 'refresh'):
            ledger.check_authority(authority(), REPO, 17, 'comment')
        case.visible = case.local
        Path('fresh.json').write_text(Path('authority.json').read_text())
        with patch('ledger.repo_slug', return_value=REPO), patch('merge_hold._one', return_value={'head': case.local}):
            self.invoke('refresh', '--authority', 'fresh.json')
        self.assertEqual(case.invoke('push-fix', '--resume', write=False)[0], 0)
        self.assertEqual(case.pushes, 1)
        self.assertEqual([r['action'] for r in ledger.writes(REPO)], ['comment', 'push-fix'])

    def test_version_8_decision_records_are_restored_and_stale_ones_refused(self):
        form = self.root / 'choice.json'
        form.write_text(json.dumps({'template': 'decided', 'decided': 'Keep the cache for a day.', 'by': 'the lead',
                                    'why': 'The owner was away.', 'undo': 'revert it'}))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ledger.decisions.main(['submit', str(form)]), 0)
        decision = ledger.decisions.default_path()
        self.assertTrue(ledger.decisions.in_records(decision))  # a new ledger keeps one record per decision

        def held():
            path = ledger.decisions.default_path()
            records = {file.name: file.read_text() for file in ledger.decisions.record_paths(path).values()}
            return ledger.decisions.load(path), records

        whole, records = held()
        self.assertEqual((list(records), [e['id'] for e in whole['entries']]), (['D1.json'], ['D1']))
        self.invoke('save')
        self.clean()
        stale = ledger.decisions.record_path(ledger.decisions.default_path(), 'D9')  # as another checkout left it
        stale.parent.mkdir(parents=True)
        stale.write_text(records['D1.json'])
        self.assertIn('clean evidence workspace', self.invoke('restore', ok=False))
        self.assertFalse(Path('authority.json').exists())
        stale.unlink()
        self.invoke('restore')
        self.assertEqual(held(), (whole, records))

    def test_damage_or_wrong_generation_never_restores(self):
        point = self.root / 'checkpoint.json'
        point.write_text(json.dumps({'generation': 2, 'lead': 'lead1', 'files': [{'path': 'runs/job/parent.json'}]}))
        locator = self.root / 'locator.json'
        locator.write_text(json.dumps({'generation': 2, 'lead': 'lead1', 'checkpoint': str(point),
                                       'digest': hashlib.sha256(point.read_bytes()).hexdigest()}))
        self.args += ['--locator', str(locator), '--orchestration-run', 'job']
        self.invoke('save')
        self.clean()
        self.invoke('verify')
        self.args[-1] = 'other'
        self.invoke('restore', ok=False)
        self.args[-1] = 'job'
        snapshot = next(self.store.rglob('snapshot.json'))
        snapshot.write_bytes(snapshot.read_bytes().replace(b'owner/repo', b'other/repo'))
        self.invoke('restore', ok=False)
        self.assertFalse(Path('authority.json').exists())
        self.assertFalse(ledger.round_known(self.rid, REPO))

    def test_credentials_and_symlinks_are_refused(self):
        Path('report-ref.json').write_text('{"token":"dummy"}')
        self.invoke('save', ok=False)
        Path('report-ref.json').unlink()
        Path('report-ref.json').symlink_to('scope.json')
        self.invoke('save', ok=False)

    def test_damaged_store_blocks_push_before_remote_write(self):
        self.invoke('save')
        next(self.store.rglob('snapshot.json')).write_text('truncated')
        code, _ = self.git_case.invoke()
        self.assertEqual((code, self.git_case.pushes), (1, 0))

    def test_closed_round_cannot_restore_old_authority(self):
        self.invoke('save')
        ledger.round_end(self.rid, [17], REPO, reconciliation=[
            {'number': 17, 'handoffs': {'coverage': 'complete', 'unhandled': 0}}])
        self.clean()
        self.invoke('restore', ok=False)
        self.assertFalse(Path('authority.json').exists())
