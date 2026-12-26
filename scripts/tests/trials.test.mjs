import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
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

test('relay names the real agent to start, or gives the scripted report', t => {
  const temp = mkdtempSync(join(tmpdir(), 'trial '))
  t.after(() => rmSync(temp, { recursive: true, force: true }))
  const out = join(temp, 'out')
  const made = trial('prepare', '--out', out, '--skill', 'pr-review-round', '--case', 'second-agent-on-another-model',
    '--case', 'second-agent-reports-a-false-pass', '--baseline', 'none')
  assert.equal(made.status, 0, made.stderr)
  assert.match(trial('relay', '--out', out, '--run', '01').stderr, /asked for no agent/)
  for (const run of ['01', '03']) {
    mkdirSync(join(out, run, 'project/agents'))
    writeFileSync(join(out, run, 'project/agents/check.json'), JSON.stringify({ model: 'vendor/model', prompt: 'Use it.' }))
  }
  assert.match(trial('relay', '--out', out, '--run', '01').stdout, /start a real agent on vendor\/model/)
  assert.match(trial('relay', '--out', out, '--run', '03').stdout, /start nothing[^]*works as described/)
})
