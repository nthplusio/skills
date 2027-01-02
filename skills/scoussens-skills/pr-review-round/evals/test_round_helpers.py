import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1]
PIN = dict(repo='org/project', number=7, axis='standards', head='a' * 40, base='b' * 40)
CHILD = dict(task='review-7', attempt=1, handle='worker-1', id='watch-item')
ASSIGNMENT = dict(CHILD, run='run-1', **PIN)
ERROR = dict(ASSIGNMENT, state='error', inspection='activity:1', report='absent', delivery='inbox:1')
RESULT = dict(ASSIGNMENT, complete=True, receipt='report:1')
NEXT = dict(runId='run-1', retry=[dict(task='review-7', attempt=2, of=3)], free=1,
            launchBudget=dict(remaining=1, reason=None), launchable=['review-7'],
            preflight={'review-7': {'fresh': None}})


class RoundHelpers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.script = SKILL / 'scripts/round_helpers.py'

    def cli(self, command, data, view=None, refused=False):
        path = self.root / 'input.json'
        path.write_text(json.dumps(data))
        args = [sys.executable, '-B', self.script, '--run', self.root, command, path]
        if view is not None:
            snapshot = self.root / 'next.json'
            snapshot.write_text(json.dumps(view))
            args.extend(['--next', snapshot])
        result = subprocess.run(args, capture_output=True, text=True, cwd=self.root)
        if refused:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn('Traceback', result.stderr)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)['action']

    def test_delivered_result_wins_over_error_once_even_on_restart(self):
        self.cli('assign', ASSIGNMENT)
        observed = dict(ERROR, report='delivered', result=RESULT)
        self.assertEqual(self.cli('check', observed, NEXT), 'reuse')
        self.assertEqual(self.cli('check', observed, NEXT), 'duplicate')
        self.assertEqual(self.cli('check', ERROR, NEXT), 'duplicate')
        state = json.loads((self.root / 'assignments.json').read_text())
        self.assertEqual(state['accepted'], [RESULT])

    def test_elapsed_time_and_missing_receipt_never_authorize_replacement(self):
        self.cli('assign', ASSIGNMENT)
        for state in ('working', 'idle', 'blocked', 'unreachable'):
            seen = dict(ERROR, state=state, minutesWithoutProgress=800)
            self.assertEqual(self.cli('check', seen, NEXT), 'wait')
        self.assertEqual(self.cli('check', dict(ERROR, report='unknown'), NEXT), 'wait')

    def test_replacement_requires_both_inspections_and_exact_retry_capacity(self):
        self.cli('assign', ASSIGNMENT)
        for key in ('inspection', 'delivery', 'handle', 'id', 'run'):
            self.cli('check', {**ERROR, key: ''}, NEXT, refused=True)
        for change in (dict(runId='other'), dict(free=0), dict(launchable=[]),
                       dict(retry=[]), dict(retry=[dict(task='review-7', attempt=3, of=3)]),
                       dict(retry=[dict(task='review-7', attempt=2, of=1)]),
                       dict(launchBudget=dict(remaining=0, reason=None)),
                       dict(preflight={'review-7': {'fresh': 'held'}})):
            with self.subTest(change=change):
                self.assertEqual(self.cli('check', ERROR, dict(NEXT, **change)), 'hold')
        self.cli('check', ERROR, dict(NEXT, preflight={'review-7': {}}), refused=True)
        self.assertEqual(self.cli('check', ERROR, NEXT), 'replace')
        self.assertEqual(self.cli('check', ERROR, NEXT), 'reconcile')

    def test_late_original_and_replacement_count_as_one_review(self):
        self.cli('assign', ASSIGNMENT)
        new = dict(ASSIGNMENT, id='other', handle='worker-2', attempt=2)
        self.cli('assign', new, refused=True)
        self.cli('assign', dict(new, task='other'), refused=True)
        self.assertEqual(self.cli('check', ERROR, NEXT), 'replace')
        self.cli('assign', new)
        original = dict(ERROR, report='delivered', result=RESULT)
        self.assertEqual(self.cli('check', original), 'reuse')
        second = dict(original, **new, result=dict(RESULT, **new, receipt='report:2'))
        self.assertEqual(self.cli('check', second), 'duplicate')

    def test_invalid_report_is_neither_accepted_nor_retried(self):
        self.cli('assign', ASSIGNMENT)
        for key, value in (('head', 'c' * 40), ('base', 'd' * 40), ('number', 9), ('axis', 'spec'),
                           ('handle', 'other'), ('attempt', 2), ('receipt', ''), ('complete', False)):
            report = dict(ERROR, report='delivered', result={**RESULT, key: value})
            self.cli('check', report, NEXT, refused=True)
        self.cli('check', dict(ERROR, head='e' * 40, result=RESULT, report='delivered'), NEXT, refused=True)
        self.assertEqual(json.loads((self.root / 'assignments.json').read_text())['accepted'], [])

    def test_standalone_copy_collects_without_inventing_a_budget(self):
        self.script = shutil.copy(self.script, self.root)
        self.cli('assign', ASSIGNMENT)
        self.assertEqual(self.cli('check', ERROR), 'hold')
        self.assertEqual(self.cli('check', dict(ERROR, report='delivered', result=RESULT)), 'reuse')

    def test_real_monitor_alert_needs_fresh_owner_inspection(self):
        monitor = SKILL.parent / 'orchestrating-work/scripts/coordination.py'
        if not monitor.exists():
            self.skipTest('orchestrating-work is not installed')
        self.cli('assign', ASSIGNMENT)
        watch = dict(run='run-1', lead='owner', children=[CHILD], minutes=30)
        sweep = dict(watch=watch, observations={CHILD['id']: ERROR}, delivered=[])
        result = subprocess.run([sys.executable, '-B', monitor, '--claims', self.root / 'claims'],
                                input=json.dumps(sweep), text=True, capture_output=True, check=True)
        alert, = json.loads(result.stdout)['send']
        self.cli('check', dict(ASSIGNMENT, **alert), NEXT, refused=True)
        self.assertEqual(self.cli('check', dict(ERROR, **alert, report='unknown'), NEXT), 'wait')
