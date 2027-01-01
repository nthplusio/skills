#!/usr/bin/env node
import { execFileSync, spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { availableParallelism, tmpdir } from 'node:os'
import { join } from 'node:path'
import { runSkills } from './test-skills.mjs'

const git = (...args) => execFileSync('git', args, { encoding: 'utf8' }).trim()
const clean = () => git('status', '--porcelain') === ''
const start = performance.now()
// CI splits the work across jobs with --part; merge-verification.mjs joins the reports.
const part = process.argv.find(arg => arg.startsWith('--part='))?.slice(7)
const [, shard, shards] = part?.match(/^([1-9]\d*)\/([1-9]\d*)$/) ?? []
if (part !== undefined && part !== 'rest' && !(Number(shard) <= Number(shards))) throw new Error(`Unknown part: ${part}`)
if (part && process.argv.includes('--serial')) throw new Error('--part cannot run with --serial')
const report = {
  commit: git('rev-parse', 'HEAD'), clean: clean(), startedAt: new Date().toISOString(),
  environment: { node: process.version, python: execFileSync('python3', ['-V'], { encoding: 'utf8' }).trim(),
    platform: process.platform, cores: availableParallelism() },
  serial: process.argv.includes('--serial'), part, passed: false, stages: {}, tests: [],
}
const output = git('rev-parse', '--git-path', 'verification')
const temp = mkdtempSync(join(tmpdir(), 'verify-'))

function distribution() {
  const path = join(temp, 'distribution.jsonl')
  const files = readdirSync('scripts/tests').filter(f => f.endsWith('.test.mjs')).map(f => join('scripts/tests', f))
  if (!files.length) throw new Error('No distribution tests found')
  const run = spawnSync(process.execPath, ['--test', '--test-reporter=spec', '--test-reporter-destination=stdout',
    '--test-reporter=./scripts/lib/test-results.mjs', `--test-reporter-destination=${path}`, ...files], { stdio: 'inherit' })
  const rows = readFileSync(path, 'utf8').trim().split('\n').map(line => JSON.parse(line))
  report.tests.push(...rows)
  return run.status === 0 && files.every(file => rows.some(row => row.id.startsWith(`${file}::`) && row.id !== `${file}::${file}`))
}

try {
  const stages = report.stages
  const deleted = git('ls-files', '--deleted', '--', '*/evals/test*.py', 'scripts/tests/*.test.mjs')
  if (deleted) throw new Error(`Missing tracked tests: ${deleted}`)
  if (!shard) {
    stages.validate = spawnSync('npm', ['run', 'validate'], { stdio: 'inherit' }).status === 0
    if (stages.validate) stages.distribution = distribution()
  }
  if (shard || stages.distribution) stages.skills = await runSkills(report.tests, report.serial, part)
  report.passed = stages.skills === true
} finally {
  rmSync(temp, { recursive: true, force: true })
  const sameCommit = git('rev-parse', 'HEAD') === report.commit
  report.clean &&= sameCommit && clean()
  report.passed &&= sameCommit
  report.tests.sort((a, b) => a.id.localeCompare(b.id))
  report.totals = { tests: report.tests.length }
  for (const { outcome } of report.tests) report.totals[outcome] = (report.totals[outcome] ?? 0) + 1
  report.durationMs = performance.now() - start
  mkdirSync(output, { recursive: true })
  const path = join(output, `${report.commit}-${Date.now()}-${process.pid}.json`)
  writeFileSync(path, JSON.stringify(report, null, 2) + '\n', { flag: 'wx' })
  console.log(`Verification ${report.passed ? 'passed' : 'failed'} in ${(report.durationMs / 1000).toFixed(2)}s:`, report.totals, path)
  if (!report.passed) process.exitCode = 1
}
