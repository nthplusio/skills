"""Drive a single plugin process across entries, tool calls and real disposable recorder writes."""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import unittest
from unittest.mock import patch

import test_findings
from test_acceptance import GoalRuns
from test_intake import RequestFixture
from test_quality import Quality
from test_run import SCRIPT, SKILL
import decisions  # test_run puts scripts/ on the path


DRIVER = r"""
const [plugin, root] = process.argv.slice(2)
const handlers = {}, notices = []
const {default: load} = await import(plugin)
load({on: (name, fn) => handlers[name] = fn, logger: {log() {}}, helpers: {
  filePathFromURI: uri => uri.replace('file://', ''),
  shellCommandFromToolCall: e => e.input.command ? {command: e.input.command, dir: root} : null,
  filesModifiedByToolCall: e => e.input.paths?.map(p => 'file://' + p) ?? null,
}})
const ctx = {system: {workspaceRoot: 'file://' + root}, ui: {notify: async m => notices.push(m)},
  $: async (strings, ...values) => {
    const argv = []
    strings.forEach((s, i) => {
      argv.push(...s.trim().split(/\s+/).filter(Boolean))
      if (i < values.length) argv.push(String(values[i]))
    })
    const p = Bun.spawnSync(argv, {cwd:root})
    return {exitCode:p.exitCode, stdout:p.stdout.toString(), stderr:p.stderr.toString()}
  },
}
let rejection
for (const step of await Bun.stdin.json()) {
  const {thread='lead', start, command, paths, execute, tool='shell_command'} = step
  if (start) {
    await handlers['agent.start']({thread:{id:thread}, id:start, message:'same prompt for every author'}, ctx)
    continue
  }
  const input = {command: command === 'ASSIGN' ? 'task=dates; ' + rejection.split('\n')[1] : command, paths}
  const t = performance.now()
  const result = await handlers['tool.call']({thread:{id:thread}, tool, input}, ctx)
  const ms = performance.now() - t
  if (result.action === 'reject-and-continue') rejection = result.message
  let output
  if (execute && result.action === 'allow') {
    if (paths) await Bun.write(paths[0], 'written')
    else {
      const p = Bun.spawnSync(['bash','-c',input.command], {cwd:root})
      if (p.exitCode) throw Error(p.stderr.toString())
      output = p.stdout.toString()
    }
  }
  console.log(JSON.stringify({...result,ms,output,notices:notices.splice(0)}))
}
"""


def cmd(command, **kwargs):
    return {"command": command, **kwargs}


def write(*paths, **kwargs):
    return {"tool": "apply_patch", "paths": list(map(str, paths)), **kwargs}


class GateDriver:
    def setUp(self):
        super().setUp()
        self.driver = Path(self.briefs.name) / "driver.mjs"
        self.driver.write_text(DRIVER)
        self.plugin = Path(self.briefs.name) / "plugin.ts"
        source = (SKILL / "assets/hooks/amp/orchestrate-resume.ts").read_text()
        self.plugin.write_text(source.replace("'skills/scoussens-skills/orchestrating-work/scripts/run.py'", repr(str(SCRIPT))))

    def tools(self, *steps, event="M-original"):
        result = subprocess.run(["bun", self.driver, self.plugin, self.root], env=self.env, text=True,
                                input=json.dumps([{"start": event}, *steps]), capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [json.loads(line) for line in result.stdout.splitlines()]


@unittest.skipUnless(shutil.which("bun"), "bun is not installed to load the Amp plugin")
class ScopedGate(GateDriver, GoalRuns, Quality):
    git = test_findings.StopRules.git
    failed_review = test_findings.StopRules.failed_review
    review_after_repair = test_findings.StopRules.review_after_repair

    def test_scoped_stop_tracks_next_without_another_goal_write(self):
        rule = self.review_after_repair()
        decision = self.ask('Stop and document the uncertain date')
        self.link_answer(decision, purpose='limitation', **rule)
        self.ok('accept-limits', '--decision', decision, *self.writer())
        ledger = self.root / '.nthplusio-skills/decisions.json'
        files = decisions.ledger_files(ledger)
        self.git('add', *files)
        self.git('commit', '-qm', 'closing ruling', '--', *files)
        self.archived.update(self.handles())
        obs = self.observe()['observation']['id']
        self.ok('record-close', '--evidence', obs, *self.writer())
        self.assertTrue(self.ok('next')['repositoryPlan']['readyToConsolidate'])
        host = self.original('work', 'request', 'Investigate another source')
        ids = [m['id'] for m in host['messages']]
        host['ranges'] = [{'conversation': 'lead', 'after': None, 'messages': ids, 'through': 'work', 'complete': True}]
        self.host_file.write_text(json.dumps(host))
        self.enter()
        requests = {i['source']: i['id'] for i in self.ok('next')['intake']}
        self.ok('route', '--role', 'lead', '--request', requests[f'reply-{decision}'], '--disposition', 'status',
                '--reason', 'Ruling already recorded', *self.writer())

        def check(expected, *, local=False):
            if local:  # next also requires a synced plan and a workspace for every member.
                with patch.dict(os.environ, self.env, clear=True):
                    self.assertEqual(test_findings.run.Run(self.workspace).goal['status'], expected)
            else:
                out = self.ok('next')
                self.assertEqual(out['delivery'], expected)
                self.assertIn('work', [i['source'] for i in out['intake']])
            result, = self.tools(cmd('time python3 -c pass'), event='work')
            self.assertFalse(result['notices'])
            self.assertLess(result['ms'], 1500)
            self.assertEqual(result['action'], 'reject-and-continue' if expected == 'open' else 'allow')
            if expected == 'open':
                self.assertIn(requests['work'], result['message'])

        check('accepted-with-limits')
        review = next(r for r in self.state()['tasks'] if r['name'] == 'review')
        quality = self.workspace / 'quality.json'
        changed = json.loads(quality.read_bytes())
        changed['criteria'][0]['text'] = 'Different requirement'
        result = self.root / 'result.txt'
        plan = self.workspace / 'plan.json'
        goal, = (self.workspace.parent / 'goals').glob('*.json')
        for path, replacement in [
            (self.host_file, json.dumps(host).replace('Stop and document', 'Continue and document')),
            (goal, json.dumps({**json.loads(goal.read_bytes()), 'members': ['first', 'sibling']})),
            (plan, json.dumps({**json.loads(plan.read_bytes()), 'goal': 'Changed'})),
            (quality, json.dumps(changed)),
            *((file, file.read_text() + '\n') for file in decisions.ledger_files(ledger)),
            *((self.workspace / a['handoffPath'], 'Changed review') for a in review['history']),
            (result, 'Changed result'),
        ]:
            with self.subTest(path=path.name):
                before = path.read_bytes()
                try:
                    path.write_text(replacement)
                    check('open', local=path in (plan, goal))
                finally:
                    path.write_bytes(before)
        check('accepted-with-limits')
        before = result.read_bytes()
        result.write_text('New candidate')
        self.git('commit', '-qm', 'changed result', '--', result)
        with self.subTest(change='revision'):
            check('open')
        result.write_bytes(before)
        self.git('commit', '-qm', 'restored result', '--', result)
        with self.subTest(change='intervening history'):
            check('open')


@unittest.skipUnless(shutil.which("bun"), "bun is not installed to load the Amp plugin")
class AmpGate(GateDriver, RequestFixture):
    def setUp(self):
        super().setUp()
        self.request = self.owner(self.speed, meta={"sentAt": 1})
        self.publish(self.request)
        self.scratch = self.root / "scratch.py"

    def calls(self):
        return len(Path(str(self.export) + ".calls").read_text().splitlines())

    def test_probe_only_executes_after_the_suggested_assignment_in_the_same_turn(self):
        self.enter()
        self.observe()
        key, = self.query("pending", "--recorded", "--message-id", "M-original")["unverified"]
        self.plan({**self.research, "request": key}, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        sync = f'''set -eu
R={shlex.quote(str(SCRIPT))}; w=.orchestrate/one
t=$(python3 -B "$R" next "$w" | jq -r .token)
env PYTHONDONTWRITEBYTECODE=1 python3 "$R" sync "$w" --root . --seen "$t" --writer lead'''
        timing = cmd('tm(){ local s=$(date +%s%N); "$@"; echo $(($(date +%s%N)-s)); }; tm python3 -c pass', execute=True)
        scratch = write(self.scratch, execute=True)
        before = self.calls()
        results = self.tools(timing, scratch, cmd('test ! -e scratch.py', execute=True), cmd(sync, execute=True),
                             cmd('ASSIGN', execute=True), timing, scratch)
        self.assertEqual([r['action'] for r in results], ['reject-and-continue'] * 2 + ['allow'] * 5)
        self.assertTrue(all(not r['notices'] for r in results))
        self.assertIn(f"--request {key} --disposition attach", results[0]['message'])
        self.assertNotIn(self.speed, results[0]['message'])
        self.assertTrue(json.loads(results[4]['output'])['ok'])
        self.assertGreater(int(results[5]['output']), 0)
        self.assertEqual(self.scratch.read_text(), 'written')
        self.assertEqual(self.calls() - before, 1)  # route checks the source, not one export per tool
        self.query('clear', '--recorded', '--message-id', 'M-original')

    def test_reading_routing_and_rechecks_pass_but_mixed_calls_do_not(self):
        self.enter()
        plan = self.workspace / 'plan.json'
        safe = [cmd('git -C . status --short && git diff --stat | head'), cmd('rg -n speed docs; cat README.md'),
                cmd('git merge --no-ff accepted && npm run verify'), cmd('python3 -B -m unittest discover -s evals'),
                cmd('python3 "$skill/scripts/run.py" resume --root . --handle lead | jq .'),
                cmd('python3 -B "${RUNNER}" next "$ws"'), cmd('bash -lc \'python3 "${runner}" next .\''),
                cmd('for p in 1 2; do python3 -B "$RUNNER" resume --root . --handle lead --page "$p" | jq .; done'),
                cmd('t(){ python3 -B "$RUNNER" next "$R" | jq -r .token; }\n'
                    'python3 -B "$RUNNER" route "$R" --seen "$(t)" --disposition status --reason "Answered"'),
                cmd("python3 run.py record w --text 'Compare `npm run verify` with $(other) and report.'"),
                cmd('python3 -B "$RUNNER" next "$R" > "$OUT"; jq .token "$OUT"'),
                cmd('bash -lc \'python3 -B "$run" route "$ws" --disposition hold --reason "No seat; wait"\''),
                cmd('python3 -B scripts/quality.py freeze "$ws"; python3 scripts/decisions.py list'),
                cmd('cd .orchestrate/one && cat approved.json > plan.json'), write(plan), write('docs/plans/one.md'),
                write(self.root / '.nthplusio-skills/decisions.json'), {"tool": "Read"}, {"tool": "set_thread_status"}]
        blocked = [cmd('cat README.md; python3 -c pass'), cmd('git status > /tmp/probe.json'), cmd('time npm run verify'),
                   cmd('python3 -B -X importtime run.py --help'), cmd('echo "$(python3 -c pass)"'),
                   cmd('git merge accepted && python3 bench.py'), cmd('python3 run.py next w | tee scratch.py'),
                   cmd('sed -i s/a/b/ README.md'), write(plan, self.scratch), write('docs/plans/../../scratch.md')]
        before = self.calls()
        results = self.tools(*safe, *blocked)
        for step, result in zip(safe + blocked, results):
            self.assertEqual(result['action'], 'allow' if step in safe else 'reject-and-continue', step)
            self.assertFalse(result['notices'])
        self.assertEqual(self.calls(), before)

    def test_plan_commit_leaves_other_staged_files_alone(self):
        self.enter()

        def git(*args):
            return subprocess.check_output(['git', *args], cwd=self.root, env=self.env, text=True)

        git('init', '-q', '-b', 'main')
        git('config', 'user.name', 'Fixture')
        git('config', 'user.email', 'fixture@example.com')
        git('commit', '--allow-empty', '-qm', 'base')
        git('switch', '-qc', 'work')
        folder = self.root / '.amp/in'
        folder.mkdir(parents=True)
        (folder / 'outside').symlink_to(self.root)
        (folder / 'link.bundle').symlink_to(self.scratch)
        plan = 'docs/plans/one.md'
        (self.root / plan).parent.mkdir(parents=True)
        (self.root / plan).write_text('Plan')
        (self.root / 'docs/plans/directory.md').mkdir()
        self.scratch.write_text('Unrelated')
        git('add', 'scratch.py')
        safe = [cmd(f'git add {plan}', execute=True), cmd(f"git commit -qom 'record $5 plan' -- {plan}", execute=True),
                cmd(f'git commit -qm plan -- {plan}'), cmd(f"git commit -m 'cost $5' -- {plan}"),
                cmd(f"git commit --only -m 'record plan' -- {plan}"), cmd(f"git commit -qm 'cost $5?' -- {plan}"),
                cmd('git bundle create .amp/in/one.bundle HEAD ^main', execute=True),
                cmd(f'git add -- {plan} .nthplusio-skills/decisions.json'),
                cmd('git -C docs/plans commit -m update -- one.md'), cmd('git commit --message=update .orchestrate/one/plan.json')]
        blocked = ['git add .', 'git add -A', 'git commit -m all', 'git commit --only -m all --',
                   f'git commit -m all -- {plan} scratch.py', f'git add {plan} scratch.py', 'git add docs/plans/*.md',
                   'git add docs/plans/directory.md', 'git add docs/plans/$(echo name).md', f'git commit -- {plan}',
                   f'GIT_WORK_TREE=other git add {plan}', f'git commit -m $message -- {plan}',
                   'git add docs/plans/$name.md', 'git add docs/plans/../other.md', 'git commit -m x -- :/docs/plans/one.md',
                   f'git -C elsewhere add {plan}', f'git -c core.hooksPath=other commit -m x -- {plan}',
                   f'git commit -qm "$message" -- {plan}', f'git commit -qm $5 -- {plan}',
                   f'git commit -qm * -- {plan}', f'git commit -qm {{plan,other}} -- {plan}',
                   f'''git commit -qm "'$message'" -- {plan}''', f'git commit -qam x -- {plan}',
                   f"bash -c 'git commit -qm $message -- {plan}'", f'''bash -c "git commit -qm '$message' -- {plan}"''',
                   *(f'git bundle create {target} HEAD' for target in ('-', 'one.bundle', '.amp/in/../../one.bundle',
                       '.amp/in/$name.bundle', '.amp/in/link.bundle', '.amp/in/outside/file.bundle', '.amp/in')),
                   *(f'git bundle create .amp/in/test.bundle {arg}' for arg in ('--all', '--output=x HEAD',
                       '--upload-pack=other HEAD', 'HEAD $branch', 'HEAD -- scratch.py', '$(git rev-parse HEAD)')),
                   *(f'git commit {opt} -m x -- {plan}' for opt in ('-a', '-am', '--all', '--include', '-i', '--amend',
                       '-S', '--gpg-sign', '--edit', '--interactive', '--pathspec-from-file=other', '--no-verify'))]
        results = self.tools(*safe, *map(cmd, blocked))
        self.assertFalse(any(r['notices'] for r in results))
        self.assertEqual([r['action'] for r in results[:len(safe)]], ['allow'] * len(safe))
        for step, result in zip(blocked, results[len(safe):]):
            self.assertEqual(result['action'], 'reject-and-continue', step)
        self.assertEqual(git('ls-tree', '-r', '--name-only', 'HEAD').splitlines(), [plan])
        self.assertEqual(git('diff', '--cached', '--name-only').splitlines(), ['scratch.py'])
        self.assertEqual(git('log', '-1', '--format=%s').strip(), 'record $5 plan')
        self.assertEqual(git('bundle', 'list-heads', '.amp/in/one.bundle').split(), [git('rev-parse', 'HEAD').strip(), 'HEAD'])

    def test_relay_and_wake_before_first_resume_preserve_the_preview(self):
        history = self.owner('Earlier question', protocolMessageID='old')
        events = [history, self.request]
        probe = cmd('python3 -c pass')
        for ref, meta in [('M-original', None), ('relay', {'fromExecutorThreadID': 'worker'}),
                          ('wake', {'fromAutomation': True})]:
            if meta:
                events.append(self.owner('Report', protocolMessageID=ref, meta=meta))
            self.publish(*events)
            result, = self.tools(probe, event=ref)
            self.assertEqual(result['action'], 'reject-and-continue', ref)
            self.assertFalse(result['notices'])
        self.publish(*events, self.owner('How far along?', protocolMessageID='status'))
        self.enter()
        status, = [i['id'] for i in self.ok('next')['intake'] if i['source'] == 'status']
        self.ok('route', '--role', 'lead', '--request', status, '--disposition', 'status', '--reason', 'Answered',
                *self.writer())
        blocked = self.tools(probe, cmd('time python3 -c pass'), write(self.scratch), event='status')
        self.assertEqual([r['action'] for r in blocked], ['reject-and-continue'] * 3)
        view = self.ok('next')
        self.assertEqual(view['intakeRanges']['lead']['untracked'], 1)
        item, = view['intake']
        self.assertEqual(item['source'], 'M-original')
        self.assertIn(item['id'], result['message'])
        self.assertEqual(self.query('pending', '--recorded', '--message-id', 'status')['requests'], [item['id']])

    def test_thread_and_wake_events_neither_add_nor_discharge_requests(self):
        self.enter()
        key, = self.query('pending')['requests']
        events = [self.request]
        for ref, meta in [('worker', {'fromExecutorThreadID':'T-worker','fromUserID':'owner'}),
                          ('wake', {'fromAutomation':True, 'automationType':'schedule', 'scheduleID':'s'})]:
            events.append(self.owner(self.speed, protocolMessageID=ref, meta=meta))
            self.publish(*events)
            before = self.calls()
            results = self.tools({'start': 'x', 'thread':'worker'}, {'start':'y', 'thread':'ordinary'},
                                 cmd('python3 probe.py', thread='worker'), write(self.scratch, thread='ordinary'),
                                 cmd('python3 probe.py'), write(self.scratch),
                                 cmd(f'python3 -B {shlex.quote(str(SCRIPT))} resume --root . --handle lead', execute=True),
                                 cmd('python3 probe.py'), event=ref)
            self.assertEqual([r['action'] for r in results], ['allow'] * 2 + ['reject-and-continue'] * 2
                             + ['allow', 'reject-and-continue'])
            self.assertEqual(self.calls() - before, 2)  # one shared preview before resume, then resume
            self.assertEqual(self.query('pending','--recorded','--message-id',ref)['requests'], [key])

    def test_fault_allows_and_reports_and_closed_goals_only_track(self):
        self.enter()
        fault = self.root / '.orchestrate/.history-conflict'
        fault.write_text('private fault')
        result, = self.tools(write(self.scratch, execute=True))
        self.assertEqual(result['action'], 'allow')
        self.assertIn('unavailable', result['notices'][0])
        self.assertNotIn('private fault', str(result))
        fault.unlink()
        words = f"Cancel goal {self.goal}"
        self.publish(self.request, self.owner(words, protocolMessageID="cancel"))
        self.enter()
        self.ok("record", "--kind", "cancel", "--principal", "owner", "--source-ref", "cancel",
                "--text", words, *self.writer())
        result, = self.tools(cmd('python3 probe.py'), event="cancel")
        self.assertEqual(result['action'], 'allow')
        self.assertFalse(result['notices'])
        self.query('pending', '--recorded', '--message-id', 'cancel')

    def test_one_preview_before_entry_and_no_block_for_a_relay_alone(self):
        self.publish()
        self.enter()
        relay = self.owner(self.speed, protocolMessageID="report", meta={"fromExecutorThreadID": "T-worker"})
        self.publish(relay)
        result, = self.tools(cmd("python3 probe.py"), event="report")
        self.assertEqual(result["action"], "allow")
        self.assertFalse(result["notices"])
        self.publish(relay, self.request)
        before = self.calls()
        results = self.tools(cmd("python3 probe.py"), write(self.scratch))
        self.assertEqual([r["action"] for r in results], ["reject-and-continue"] * 2)
        self.assertEqual(self.calls() - before, 1)
        self.export.unlink()
        result, = self.tools(cmd("python3 probe.py"))
        self.assertEqual(result["action"], "allow")
        self.assertIn("unavailable", result["notices"][0])
