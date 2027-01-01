"""Run one skill's unittest discovery and account for every discovered test."""

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import os
from pathlib import Path
import py_compile
import subprocess
import sys
import tempfile
import time
import unittest
import fork_cli


class TimedResult(unittest.TextTestResult):
    def startTest(self, test):
        super().startTest(test)
        self.start = time.perf_counter()
        self.success = False
        self.before = [len(items) for _, items in self.outcomes()]

    def addSuccess(self, test):
        super().addSuccess(test)
        self.success = True

    def outcomes(self):
        return [('error', self.errors), ('fail', self.failures), ('unexpectedSuccess', self.unexpectedSuccesses),
                ('expectedFailure', self.expectedFailures), ('skip', self.skipped)]

    def stopTest(self, test):
        changed = (name for (name, items), count in zip(self.outcomes(), self.before) if len(items) > count)
        outcome = next(changed, 'pass' if self.success else 'missing')
        self.rows.append({'id': test.id(), 'outcome': outcome, 'durationMs': (time.perf_counter() - self.start) * 1000})
        if len(self.rows) % 50 == 0:
            print(f'{len(self.rows)} tests finished', flush=True)
        super().stopTest(test)


def run(suite):
    result = TimedResult(unittest.TextTestRunner().stream, descriptions=True, verbosity=0)
    result.rows = []
    suite(result)
    result.printErrors()
    return result.rows, result.wasSuccessful()


def cases(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from cases(test)
        else:
            yield test


# Python reads cached imports with -B, but normally recompiles the entry file.
# Use its source loader for __main__ too. The command still starts a new Python
# interpreter, with the original script path, arguments, cwd and environment.
MAIN = '''
import os
import sys
__file__ = sys.argv[1]
sys.argv.pop(0)
if not getattr(sys.flags, 'safe_path', False):
    sys.path[0] = os.path.dirname(__file__)
from importlib.machinery import SourceFileLoader
__loader__ = SourceFileLoader('__main__', __file__)
__cached__ = None
del os, sys, SourceFileLoader
exec(__loader__.get_code('__main__'))
'''


def cache_commands(scripts, cache, commands):
    launch = subprocess.run
    entries = {str(scripts / name) for name in ('run.py', 'quality.py', 'decisions.py', 'recover.py', 'intake.py')}
    os.environ['PYTHONPYCACHEPREFIX'] = cache

    def cached(args, *pos, **kw):
        if (isinstance(args, list) and len(args) >= 3 and args[:2] == [sys.executable, '-B']
                and str(args[2]) in entries and not kw.get('shell') and not kw.get('executable')):
            args = [*args[:2], '-X', f'pycache_prefix={cache}', '-c', MAIN, *args[2:]]
        return launch(args, *pos, **kw)

    subprocess.run = cached
    fork_cli.install(scripts, commands)


def grouped(tests):
    """Tests that must share a process, in the order to start them. Every CI shard computes the same order."""
    groups = defaultdict(list)
    for test in tests:
        module = sys.modules[type(test).__module__]
        # Never split shared setup, teardown or cleanups across processes.
        shared = hasattr(module, 'setUpModule') or hasattr(module, 'tearDownModule')
        groups[module if shared else type(test)].append(test)

    def priority(group):
        return getattr(type(group[0]), 'long_running', False), len(group)

    return sorted(groups.values(), key=priority, reverse=True)


def parallel(groups, scripts, workers, commands):
    with tempfile.TemporaryDirectory() as cache:
        # The prefix also redirects the standard library's bytecode lookup.
        subprocess.run([sys.executable, '-X', f'pycache_prefix={cache}', '-c',
                        'import argparse, base64, copy, datetime, graphlib, hashlib, json, pathlib, shlex, subprocess, tempfile'],
                       check=True)
        sys.pycache_prefix = cache
        for path in scripts.glob('*.py'):
            py_compile.compile(str(path), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
        with ProcessPoolExecutor(workers, initializer=cache_commands, initargs=(scripts, cache, commands)) as pool:
            pending = [pool.submit(run, unittest.TestSuite(group)) for group in groups]
            for future in as_completed(pending):
                yield future.result()


def main(directory, output, workers, shard=None):
    # Match python3 -m unittest's import root before discovery adds evals/.
    if not getattr(sys.flags, 'safe_path', False):
        sys.path[0] = str(Path.cwd())
    loader = unittest.TestLoader()
    suite = loader.discover(directory)
    tests = list(cases(suite))
    expected = Counter(test.id() for test in tests)
    if not expected:
        sys.exit(f'Empty discovery in {directory}')
    print(f'{directory}: discovered {len(tests)} tests', flush=True)
    scripts = Path(directory).parent / 'scripts'
    commands = {name for test in tests for name in getattr(sys.modules[type(test).__module__], 'FORK_COMMANDS', ())}
    elsewhere = []
    if workers and not loader.errors:
        groups = grouped(tests)
        if shard:
            number, count = map(int, shard.split('/'))
            mine = groups[number - 1::count]
            expected = Counter(test.id() for group in mine for test in group)
            # Name the tests left to other shards, so the merge can prove that each one ran.
            elsewhere = [{'id': test.id(), 'outcome': 'otherShard', 'durationMs': None}
                         for index, group in enumerate(groups) if index % count != number - 1 for test in group]
            groups = mine
        batches = parallel(groups, scripts, workers, commands)
    else:
        if workers is not None:
            fork_cli.install(scripts, commands)
        batches = [run(suite)]
    rows = []
    ok = True
    try:
        for batch, passed in batches:
            rows.extend(batch)
            ok &= passed
    finally:
        actual = Counter(row['id'] for row in rows)
        rows.extend({'id': name, 'outcome': 'missing', 'durationMs': None} for name in (expected - actual).elements())
        Path(output).write_text(json.dumps(rows + elsewhere))
    actual = Counter(row['id'] for row in rows if row['outcome'] != 'missing')
    if actual != expected:
        sys.exit(f'Missing tests: {expected - actual}; extra tests: {actual - expected}')
    print(f'{directory}: {dict(Counter(row["outcome"] for row in rows))}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], sys.argv[2], None if sys.argv[3] == '--serial' else int(sys.argv[3]), *sys.argv[4:]))
