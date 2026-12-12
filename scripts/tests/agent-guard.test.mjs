import test from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { ROOT } from '../lib/distribution.mjs'

const GUARD = join(ROOT, 'scripts/agent-guard.py')
const guard = (payload, ...args) =>
  spawnSync('python3', ['-I', GUARD, ...args], { input: JSON.stringify(payload), encoding: 'utf8', cwd: ROOT })

test('the repository guard is the skill asset, byte for byte', () => {
  // Catches: editing one copy of the policy and not the other.
  const asset = join(ROOT, 'skills/scoussens-skills/making-repos-agent-ready/assets/agent-guard.py')
  assert.equal(readFileSync(GUARD, 'utf8'), readFileSync(asset, 'utf8'))
})

test('every agent adapter calls the guard at its checked-in path', () => {
  // Catches: moving the guard while an adapter still points at the old path, which blocks every call or none.
  for (const adapter of ['.claude/settings.json', '.cursor/hooks.json', '.amp/plugins/agent-guard.ts']) {
    assert.match(readFileSync(join(ROOT, adapter), 'utf8'), /scripts\/agent-guard\.py/, adapter)
  }
})

test('the adapters block when the guard cannot run', () => {
  // Catches: an adapter that lets every call through when python3 or the guard is missing.
  const claude = JSON.parse(readFileSync(join(ROOT, '.claude/settings.json'), 'utf8')).hooks.PreToolUse[0]
  assert.match(claude.hooks[0].command, /\|\| exit 2$/)
  for (const tool of ['Bash', 'Read', 'Grep', 'Edit', 'MultiEdit', 'Write', 'NotebookEdit']) {
    assert.ok(claude.matcher.split('|').includes(tool), `Claude Code matcher lacks ${tool}`)
  }
  // The Amp plugin allows only on exit 0, never as the fallback branch of an exit-2 check.
  assert.doesNotMatch(readFileSync(join(ROOT, '.amp/plugins/agent-guard.ts'), 'utf8'), /:\s*\{ action: 'allow' \}/)
})

test('the guard blocks a destructive command and allows the verify command', () => {
  const blocked = guard({ tool_input: { command: 'git reset --hard' } })
  assert.equal(blocked.status, 2)
  assert.match(blocked.stderr, /agent-guard: blocked/)
  assert.equal(guard({ tool_input: { command: 'npm run verify' } }).status, 0)
  assert.equal(JSON.parse(guard({ command: 'cat .env' }, '--cursor').stdout).permission, 'deny')
})
