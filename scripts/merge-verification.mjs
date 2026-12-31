#!/usr/bin/env node
// Joins the reports of `verify.mjs --part` into the one report a full run
// writes, and fails unless the parts add up to a full, passing run.
//
// Usage: node scripts/merge-verification.mjs DIR

import { execFileSync } from 'node:child_process'
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const git = (...args) => execFileSync('git', args, { encoding: 'utf8' }).trim()
const dir = process.argv[2]
const parts = readdirSync(dir, { recursive: true }).filter(name => name.endsWith('.json'))
  .map(name => JSON.parse(readFileSync(join(dir, name), 'utf8')))
const commit = git('rev-parse', 'HEAD')
const problems = []

const rest = parts.find(({ part }) => part === 'rest')
const shards = parts.filter(({ part }) => part !== 'rest')
const count = Number(shards[0]?.part.split('/')[1] ?? 1)
const expected = ['rest', ...Array.from({ length: count }, (_, i) => `${i + 1}/${count}`)]
const found = parts.map(({ part }) => part).sort()
if (found.join() !== [...expected].sort().join()) problems.push(`expected parts ${expected.join(', ')}; found ${found.join(', ') || 'none'}`)
for (const report of parts) {
  if (!report.passed) problems.push(`part ${report.part} did not pass`)
  if (report.commit !== commit) problems.push(`part ${report.part} tested ${report.commit}, not ${commit}`)
}

// Each shard lists the whole suite, so a test that no shard ran still appears here.
const runs = new Map()
for (const { tests } of shards) {
  for (const { id, outcome } of tests) {
    if (!runs.has(id)) runs.set(id, [])
    if (outcome !== 'otherShard') runs.get(id).push(outcome)
  }
}
for (const [id, outcomes] of runs) {
  if (outcomes.length !== 1) problems.push(`${id} ran in ${outcomes.length} shards`)
  if (outcomes.includes('skip')) problems.push(`${id} was skipped; the recorder's suite needs full Git history and Bun`)
}

const tests = parts.flatMap(report => report.tests).filter(({ outcome }) => outcome !== 'otherShard')
  .sort((a, b) => a.id.localeCompare(b.id))
const totals = { tests: tests.length }
for (const { outcome } of tests) totals[outcome] = (totals[outcome] ?? 0) + 1
const report = {
  commit, clean: parts.length > 0 && parts.every(({ clean }) => clean),
  startedAt: parts.map(({ startedAt }) => startedAt).sort()[0],
  environment: rest?.environment, serial: false, parts: found, passed: !problems.length,
  stages: { ...rest?.stages, skills: parts.length > 0 && parts.every(({ stages }) => stages.skills === true) },
  tests, totals, durationMs: Math.max(0, ...parts.map(({ durationMs }) => durationMs)), problems,
}
const output = git('rev-parse', '--git-path', 'verification')
mkdirSync(output, { recursive: true })
const path = join(output, `${commit}-${Date.now()}-${process.pid}.json`)
writeFileSync(path, JSON.stringify(report, null, 2) + '\n', { flag: 'wx' })
for (const problem of problems) console.error(`✗ ${problem}`)
console.log(`Verification ${report.passed ? 'passed' : 'failed'} in ${found.length} parts:`, totals, path)
if (problems.length) process.exitCode = 1
