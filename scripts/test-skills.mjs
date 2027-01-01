#!/usr/bin/env node
// Runs every skill's Python unit tests: each `evals/` directory that holds a
// `test_*.py`. Discovery comes from the same walk the validator uses, so a new
// skill's tests run in CI without anyone adding them to a list.
//
// Usage: node scripts/test-skills.mjs

import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { availableParallelism, tmpdir } from 'node:os'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { discoverPluginSkillDirs, discoverSkillDirs } from './lib/discover-skills.mjs'

const ROOT = process.cwd()
const recorder = join(ROOT, 'skills/scoussens-skills/orchestrating-work/evals')

// `part` is one CI job's share: "rest" for every suite but the recorder's, or
// "2/3" for the second of three shards of the recorder's suite.
export async function runSkills(tests, serial, part) {
  const suites = [...discoverSkillDirs(ROOT), ...discoverPluginSkillDirs(ROOT)]
    .map((dir) => join(dir, 'evals'))
    .filter((dir) => existsSync(dir) && readdirSync(dir).some((f) => /^test_.*\.py$/.test(f)))
    .filter((dir) => !part || (dir === recorder) === (part !== 'rest'))
  if (!suites.length) throw new Error('No skill test suites found')

  const failed = []
  async function lane(dirs, workers = 0) {
    const temp = mkdtempSync(join(tmpdir(), 'skill-tests-'))
    try {
      while (dirs.length) {
        const dir = dirs.shift()
        const rel = relative(ROOT, dir)
        console.log(`\n▶ ${rel}`)
        const output = join(temp, `${suites.indexOf(dir)}.json`)
        const child = spawn('python3', ['-B', 'scripts/run-suite.py', dir, output, serial ? '--serial' : workers,
          ...(part && part !== 'rest' ? [part] : [])], { stdio: 'inherit' })
        const [code, signal] = await once(child, 'close')
        if (code !== 0 || !existsSync(output)) {
          console.error(`✗ ${rel}: ${signal ?? `exit ${code}`}`)
          failed.push(rel)
        }
        if (existsSync(output)) {
          for (const row of JSON.parse(readFileSync(output, 'utf8'))) tests.push({ ...row, id: `${rel}::${row.id}` })
        }
      }
    } finally {
      rmSync(temp, { recursive: true, force: true })
    }
  }

  if (serial) await lane([...suites])
  else {
    const others = suites.filter(dir => dir !== recorder)
    await Promise.all([
      lane(suites.filter(dir => dir === recorder), Math.min(availableParallelism(), 8)),
      ...Array.from({ length: Math.min(availableParallelism(), 3) }, () => lane(others)),
    ])
  }
  if (failed.length) console.error(`\n✗ ${failed.length} of ${suites.length} suite(s) failed: ${failed.join(', ')}`)
  else console.log(`\n✓ ${suites.length} suite(s) passed`)
  return !failed.length
}

if (process.argv[1] === fileURLToPath(import.meta.url) && !await runSkills([], false)) process.exitCode = 1
