import argparse
import contextlib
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
import branch_write
import ledger
from decision_fixtures import authority


class BranchOutcomes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=tmp.name, GIT_ALLOW_PROTOCOL='file'))
        self.remote = Path(tmp.name) / 'owner/repo.git'
        self.git = branch_write.git
        self.git('init', '-q', '--bare', str(self.remote))
        self.git('init', '-q', '-b', 'fix', 'work')
        os.chdir('work')
        self.git('config', 'user.name', 'Reviewer')
        self.git('config', 'user.email', 'review@example.test')
        self.git('remote', 'add', 'origin', str(self.remote))
        self.old = self.commit('old')
        self.git('push', 'origin', 'fix')
        self.local = self.commit('fix')
        self.visible = self.old
        self.pending = Path(ledger.state_dir('owner/repo')) / 'pending-branch-17.json'
        self.puts = self.pushes = 0
        Path('authority.json').write_text(json.dumps(authority(grants=(), level='moderate')))
        self.enterContext(patch.object(branch_write, 'api', side_effect=self.api))
        self.enterContext(patch.object(branch_write, 'git', side_effect=self.execute))

    def commit(self, name):
        self.git('commit', '--allow-empty', '-qm', name)
        return self.git('rev-parse', 'HEAD')

    def execute(self, *args):
        if args[0] == 'push':
            self.assertEqual(json.loads(self.pending.read_text())['commit'], self.local)
            self.pushes += 1
        return self.git(*args)

    def api(self, path, method='GET', payload=None):
        if method == 'PUT':
            self.assertEqual(json.loads(self.pending.read_text())['head'], self.old)
            self.puts += 1
            raise RuntimeError('timeout')
        if '/commits/' in path:
            parents = self.git('show', '-s', '--format=%P', self.visible).split()
            return {'sha': self.visible, 'parents': [{'sha': p} for p in parents]}
        return {'state': 'open', 'head': {'sha': self.visible, 'ref': 'fix', 'repo': {'full_name': 'owner/repo'}},
                'base': {'sha': self.local}}

    def invoke(self, action='push-fix', *flags, write=True):
        argv = ['branch_write.py', action, '17', '--repo', 'owner/repo', '--head', self.old,
                '--authority', 'authority.json', *flags]
        if write:
            argv.append('--write')
        with patch.object(sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()) as output:
            code = branch_write.main()
        return code, output.getvalue()

    def test_stale_api_does_not_repeat_push(self):
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.pushes, 1)
        self.visible = self.local
        self.commit('new local work')
        self.assertEqual(self.invoke()[0], 0)
        self.assertEqual([w['head'] for w in ledger.writes('owner/repo')], [self.local])

    def test_the_remote_must_name_the_repository_exactly(self):
        args = argparse.Namespace(remote='origin', repo='owner/repo')
        for url in ('https://github.com/owner/repo.git', 'https://github.com/Owner/Repo',
                    'git@github.com:owner/repo.git', 'ssh://git@github.com/owner/repo/'):
            self.git('remote', 'set-url', 'origin', url)
            self.assertTrue(branch_write.destination(args))  # Git may rewrite the address it prints
        for url in ('https://github.com/owner/repo-backup.git', 'https://github.com/another-owner/repo.git',
                    'git@github.com:owner/repo/fork.git', 'https://example.com/owner/repo/other/thing'):
            self.git('remote', 'set-url', 'origin', url)
            with self.assertRaisesRegex(ValueError, 'does not point at owner/repo'):
                branch_write.destination(args)

    def test_dry_run(self):
        self.assertEqual(self.invoke(write=False)[0], 0)
        self.assertEqual(self.invoke('update-branch', write=False)[0], 0)
        self.assertFalse(self.pending.exists())
        self.assertEqual((self.pushes, self.puts, ledger.writes('owner/repo')), (0, 0, []))

    def test_crash_after_remote_acceptance_resumes_pinned_sha(self):
        def interrupt(*args):
            if args[0] == 'push':
                self.commit('later work')
                self.execute(*args)
                raise KeyboardInterrupt
            return self.execute(*args)

        with patch.object(branch_write, 'git', side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            self.invoke()
        self.visible = self.git('ls-remote', 'origin', 'refs/heads/fix').split()[0]
        self.assertEqual(self.visible, self.local)
        self.assertEqual(self.invoke('push-fix', '--resume', write=False)[0], 0)
        self.assertEqual(self.invoke('push-fix', '--resume', write=False)[0], 1)
        self.assertEqual((self.pushes, len(ledger.writes('owner/repo'))), (1, 1))

    def test_unknown_push_does_not_retry_or_accept_api_alone(self):
        def lost(*args):
            if args[0] == 'push':
                raise subprocess.TimeoutExpired('git push', 1)
            return self.execute(*args)

        with patch.object(branch_write, 'git', side_effect=lost):
            self.assertIn('unknown', self.invoke()[1])
        self.assertIn('unknown', self.invoke()[1])
        self.visible = self.local
        self.assertIn('unknown', self.invoke()[1])
        self.assertEqual(self.invoke('update-branch')[0], 1)
        self.assertEqual((self.pushes, self.puts, ledger.writes('owner/repo')), (0, 0, []))
        self.git('push', 'origin', 'fix')
        self.assertEqual(self.invoke()[0], 0)

    def test_rejection_and_competing_tip_are_not_success(self):
        hook = self.remote / 'hooks/pre-receive'
        hook.write_text('#!/bin/sh\nexit 1\n')
        hook.chmod(0o700)
        self.git('-C', str(self.remote), 'config', 'core.hooksPath', str(hook.parent))  # whatever the user's own is
        self.assertIn('rejected', self.invoke()[1])
        self.assertFalse(self.pending.exists())
        hook.unlink()
        self.commit('competing tip')
        self.git('push', 'origin', 'fix')
        self.git('switch', '--detach', self.local)
        self.assertIn('race', self.invoke()[1])
        self.assertEqual(ledger.writes('owner/repo'), [])

    def test_lost_update_response_needs_both_parents(self):
        self.assertIn('unknown', self.invoke('update-branch')[1])
        self.assertIn('unknown', self.invoke('update-branch')[1])
        self.visible = self.git('commit-tree', 'HEAD^{tree}', '-p', self.old, '-p', self.local, '-m', 'merge')
        self.git('push', 'origin', self.visible + ':refs/heads/fix')
        self.assertEqual(self.invoke('update-branch', '--resume', write=False)[0], 0)
        self.assertEqual(self.puts, 1)
        self.assertEqual([w['head'] for w in ledger.writes('owner/repo')], [self.old])

    def test_unrelated_commit_is_not_a_merge_receipt(self):
        self.invoke('update-branch')
        self.visible = self.commit('someone else')
        self.git('push', 'origin', 'fix')
        self.assertIn('race', self.invoke('update-branch')[1])
        self.assertEqual((self.puts, ledger.writes('owner/repo')), (1, []))

    def test_accepted_update_survives_crash_before_ledger_append(self):
        def accepted(path, method='GET', payload=None):
            if method == 'PUT':
                self.puts += 1
                return {'message': 'Updating pull request branch.'}
            return self.api(path)

        with patch.object(branch_write, 'api', side_effect=accepted), \
                patch.object(branch_write, 'record_write', side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.invoke('update-branch')
        self.assertIn('accepted', self.invoke('update-branch')[1])
        self.assertIn('accepted', self.invoke('update-branch')[1])
        self.assertEqual((self.puts, len(ledger.writes('owner/repo'))), (1, 1))

    def test_duplicate_run_intent_is_not_authorization(self):
        operation = {'target': 'origin/fix', 'commit': self.local, 'id': 'op1'}
        with patch.object(branch_write, 'effect', return_value={'duplicate': True, 'operation': operation}) as effect:
            code, output = self.invoke('push-fix', '--run-py', 'run.py', '--workspace', 'workspace', '--writer', 'lead')
            self.assertEqual(code, 1, output)
            self.assertEqual((effect.call_count, self.pushes), (1, 0))
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.pushes, 0)

    def test_orchestration_uses_fresh_tokens_and_one_effect(self):
        run = subprocess.run
        effects = []

        def recorder(argv, **options):
            if argv[0] == 'git':
                return run(argv, **options)
            self.assertEqual(argv[:3], [sys.executable, '-B', 'run.py'])
            self.assertEqual(argv[4], str(Path('workspace').resolve()))
            token = str(len(effects))
            if argv[3] == 'next':
                result = {'token': token}
            else:
                self.assertEqual(argv[5:9], ['--writer', 'lead', '--seen', token])
                effects.append(argv[9:])
                result = {'ok': True, 'duplicate': False, 'authorized': True,
                          'operation': {'target': 'origin/fix', 'id': 'op1', 'commit': self.local}}
            return subprocess.CompletedProcess(argv, 0, json.dumps(result))

        flags = ('--run-py', 'run.py', '--workspace', 'workspace', '--writer', 'lead')
        with patch.object(subprocess, 'run', side_effect=recorder):
            self.assertEqual(self.invoke('push-fix', *flags)[0], 1)
            self.visible = self.local
            self.assertEqual(self.invoke('push-fix', *flags, '--resume', write=False)[0], 0)
        self.assertEqual(effects[:2], [['--intend', 'push', '--target', 'origin/fix', '--commit', self.local],
                                       ['--check', 'op1']])
        self.assertEqual(effects[2][:-1], ['--settle', 'op1', '--outcome', 'done', '--evidence'])
        self.assertIn(self.local, effects[2][-1])
        self.assertEqual((len(effects), self.pushes), (3, 1))
