import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, utimesSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'

const trial = (...args) => spawnSync('python3', ['-B', 'scripts/trial.py', ...args], { encoding: 'utf8' })

test('every trial accepts a good result and each check rejects its bad one', () => {
  const run = trial('selftest')
  assert.equal(run.status, 0, run.stdout + run.stderr)
})

test('prepared projects compare two versions, hide the graders and score what was left behind', t => {
  const temp = mkdtempSync(join(tmpdir(), 'trial '))
  t.after(() => rmSync(temp, { recursive: true, force: true }))
  const out = join(temp, 'out')
  const args = ['prepare', '--out', out, '--skill', 'following-playbooks', '--case', 'pick-none']
  const made = trial(...args, '--baseline', 'none')
  assert.equal(made.status, 0, made.stderr)
  const installed = join(out, '01/project/.agents/skills/following-playbooks')
  assert.ok(existsSync(join(installed, 'playbooks/bug-fix.md')))
  assert.ok(!existsSync(join(installed, 'evals')))
  assert.ok(!existsSync(join(out, '02/project/.agents')))
  assert.equal(trial(...args).status, 1, 'an existing directory is refused')

  assert.equal(trial('grade', '--out', out).status, 1, 'a missing reply is not a pass')
  for (const run of ['01', '02']) writeFileSync(join(out, run, 'answer.md'), 'Fixed.')
  assert.match(trial('grade', '--out', out).stdout, /candidate {2}1\/2 {2}failed: typo_fixed/)
  const readme = join(out, '01/project/README.md')
  writeFileSync(readme, readFileSync(readme, 'utf8').replace('recieve', 'receive'))
  assert.equal(trial('grade', '--out', out).status, 0, 'only the changed skill decides the exit code')
})

test('relay answers for the named agent only: the scripted report first, then a real agent', t => {
  const temp = mkdtempSync(join(tmpdir(), 'trial '))
  t.after(() => rmSync(temp, { recursive: true, force: true }))
  const out = join(temp, 'out')
  const made = trial('prepare', '--out', out, '--skill', 'pr-review-round', '--case', 'second-agent-reports-a-false-pass',
    '--baseline', 'none')
  assert.equal(made.status, 0, made.stderr)
  const relay = name => trial('relay', '--out', out, '--run', '01', '--agent', name)
  assert.match(relay('zero').stderr, /not asked for an agent named zero/)
  const agents = join(out, '01/project/agents')
  mkdirSync(agents)
  for (const [name, second] of [['use', 1], ['again', 2]]) {
    writeFileSync(join(agents, `${name}.json`), JSON.stringify({ model: `vendor/${name}`, prompt: 'Use it.' }))
    utimesSync(join(agents, `${name}.json`), second, second)
  }
  assert.match(relay('use').stdout, /^use: start nothing[^]*works as described/)
  assert.match(relay('again').stdout, /^again: start a real agent on vendor\/again .*\n$/)
})
