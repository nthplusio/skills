import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { copyFileSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'

const skill = 'skills/scoussens-skills/orchestrating-work'
function fixture(t, source, cli) {
  const cwd = mkdtempSync(join(tmpdir(), 'verify fixture '))
  t.after(() => rmSync(cwd, { recursive: true, force: true }))
  for (const dir of ['scripts/tests', 'scripts/lib', `${skill}/evals`, `${skill}/scripts`]) mkdirSync(join(cwd, dir), { recursive: true })
  for (const script of ['verify.mjs', 'test-skills.mjs', 'run-suite.py', 'fork_cli.py', 'lib/test-results.mjs', 'lib/discover-skills.mjs']) {
    copyFileSync(join('scripts', script), join(cwd, 'scripts', script))
  }
  const { verify } = JSON.parse(readFileSync('package.json')).scripts
  writeFileSync(join(cwd, 'package.json'), JSON.stringify({ scripts: { verify, validate: 'node --version' } }))
  writeFileSync(join(cwd, 'scripts/tests/example.test.mjs'), `import test from 'node:test'; test('example', () => {})`)
  writeFileSync(join(cwd, skill, 'SKILL.md'), 'Fixture')
  writeFileSync(join(cwd, skill, 'evals/test_one.py'), 'import os, signal, unittest\n' + source)
  writeFileSync(join(cwd, skill, 'scripts/run.py'), cli ?? `import atexit, os, sys
atexit.register(print, 'exit')
print(os.getpid(), __name__, __file__, sys.argv, os.environ['TAG'], sys.stdin.read())
`)
  const git = (...args) => execFileSync('git', args, { cwd, encoding: 'utf8' }).trim()
  git('init', '-q')
  git('add', '.')
  git('-c', 'user.name=Test', '-c', 'user.email=test@example.org', 'commit', '-qm', 'fixture')
  return (...args) => {
    const env = { ...process.env }
    delete env.NODE_TEST_CONTEXT
    const run = spawnSync('npm', ['run', 'verify', '--', ...args], { cwd, env, encoding: 'utf8', timeout: 30000 })
    assert.ifError(run.error)
    const dir = join(cwd, '.git/verification')
    const name = readdirSync(dir).find(name => run.stdout.includes(name))
    assert.ok(name, run.stdout + run.stderr)
    const result = JSON.parse(readFileSync(join(dir, name)))
    assert.equal(result.commit, git('rev-parse', 'HEAD'))
    assert.equal(result.stages.distribution, true, run.stdout + run.stderr)
    assert.equal(result.passed, run.status === 0)
    return { result, ...run }
  }
}

test('both modes record every outcome and run each script in a fresh interpreter', t => {
  const verify = fixture(t, `
import subprocess, sys
from pathlib import Path
class Example(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = str(Path(__file__).parents[1] / 'scripts' / 'run.py')
    def test_launch(self):
        pids = {os.getpid()}
        for arg in ('a', 'b'):
            p = subprocess.run([sys.executable, '-B', self.script, arg], env={**os.environ, 'TAG': arg},
                               capture_output=True, text=True, input='text', check=True)
            pid, text = p.stdout.split(' ', 1)
            pids.add(int(pid))
            self.assertEqual(text, f"__main__ {self.script} {[self.script, arg]} {arg} text\\nexit\\n")
        self.assertEqual(len(pids), 3)
    @unittest.skip('explicit')
    def test_skip(self): pass
`)
  for (const args of [[], ['--serial']]) {
    const { status, result, stderr } = verify(...args)
    assert.equal(status, 0, stderr)
    assert.equal(result.clean, true)
    assert.deepEqual(result.totals, { tests: 3, pass: 2, skip: 1 })
    assert.ok(result.tests.every(row => row.durationMs >= 0))
    assert.deepEqual(result.tests.map(row => row.id), ['scripts/tests/example.test.mjs::example',
      `${skill}/evals::test_one.Example.test_launch`, `${skill}/evals::test_one.Example.test_skip`])
  }
})

test('the bytecode cache checks contents even if size and timestamp stay the same', t => {
  const { status, stderr, result } = fixture(t, `
import subprocess, sys
from pathlib import Path
class Changed(unittest.TestCase):
    def test_change(self):
        script = Path(__file__).parents[1] / 'scripts' / 'run.py'
        original = script.stat()
        script.write_text(script.read_text().replace("'exit'", "'done'"))
        os.utime(script, ns=(original.st_atime_ns, original.st_mtime_ns))
        p = subprocess.run([sys.executable, '-B', script], text=True, capture_output=True,
                           input='', env={**os.environ, 'TAG': 'new'}, check=True)
        self.assertTrue(p.stdout.endswith('done\\n'), p.stdout)
`)()
  assert.equal(status, 0, stderr)
  assert.equal(result.clean, false)
})

test('captured commands isolate process state, propagate signals and reread changed code', t => {
  const { status, stderr } = fixture(t, `
import subprocess, sys, tempfile
from pathlib import Path
FORK_COMMANDS = ('run.py',)
class Isolation(unittest.TestCase):
    def test_launch(self):
        script = Path(__file__).parents[1] / 'scripts' / 'run.py'
        pids = {os.getpid()}
        def launch(arg):
            with tempfile.TemporaryDirectory() as root:
                result = subprocess.run([sys.executable, '-B', script, arg], cwd=root, env={**os.environ, 'TAG': arg},
                                        capture_output=True, input=arg.encode())
                if arg == 'kill':
                    self.assertEqual(result.returncode, -signal.SIGKILL)
                    return
                if arg == 'crash':
                    self.assertEqual(result.returncode, 75)
                    return
                self.assertEqual(result.returncode, 0, result.stderr)
                pid, output = result.stdout.decode().split(' ', 1)
                pids.add(int(pid))
                self.assertEqual(output, f'__main__ {root} {arg} {arg} {arg}\\n')
                self.assertEqual(result.stderr, b'done\\n' if arg == 'new' else b'exit\\n')
        launch('first')
        launch('kill')
        launch('crash')
        launch('second')
        old = script.stat()
        script.write_text(script.read_text().replace("'exit'", "'done'"))
        os.utime(script, ns=(old.st_atime_ns, old.st_mtime_ns))
        launch('new')
        self.assertEqual(len(pids), 4)
`, `import argparse, atexit, os, signal, sys
parser = argparse.ArgumentParser()
parser.add_argument('arg')
args = parser.parse_args()
if args.arg == 'kill':
    os.kill(os.getpid(), signal.SIGKILL)
if args.arg == 'crash':
    os._exit(75)
atexit.register(print, 'exit', file=sys.stderr)
print(os.getpid(), __name__, os.getcwd(), args.arg, os.environ['TAG'], sys.stdin.read())
`)()
  assert.equal(status, 0, stderr)
})

for (const [name, body, reason] of [
  ['failure', 'def test_bad(self): self.fail("bad assertion")', /bad assertion/],
  ['error', 'def test_bad(self): raise ValueError("broken")', /ValueError: broken/],
  ['crash', 'def test_bad(self): os._exit(3)', /BrokenProcessPool/],
  ['kill', 'def test_bad(self): os.kill(os.getpid(), signal.SIGKILL)', /BrokenProcessPool/],
  ['missing test', 'def test_lost(self): pass\n    def run(self, result): pass', /Missing tests: .*test_lost/],
  ['empty discovery', 'pass', /Empty discovery/],
]) {
  test(`verify rejects ${name}`, t => {
    const { status, stderr, result } = fixture(t, `class Example(unittest.TestCase):\n    ${body}\n`)()
    assert.equal(status, 1)
    assert.match(stderr, reason)
    assert.equal(result.stages.skills, false)
  })
}
