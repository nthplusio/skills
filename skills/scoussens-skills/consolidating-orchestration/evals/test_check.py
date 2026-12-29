from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CHECK = Path(__file__).resolve().parents[1] / 'scripts/check.py'
PLAN = 'docs/plans/export.md'
ACTIVE = '''- D1: answered · Keep offset?
- D2: vetoed · Drop originals.

[Decision ledger](../../.nthplusio-skills/decisions.json)'''
RESULT = '''<!-- orchestration-result: export -->
# Export
## Result
Preserved offsets.
## Criteria and evidence
Offset roundtrip passed in test_dates.
## Delivery
Local only.
## Follow-ups
None.
## Decisions
'''
LEGACY = RESULT.replace('orchestration-result', 'orchestration-outcome').replace('## Result', '## Outcome')
ROWS = '''- D1: answered ADR [Dates](../adr/dates.md) · Keep the offset.
- D2: vetoed local · Kept originals.
'''
ADR = '''# Dates
Status: Accepted
## Context
Auditors require source time.
## Decision
Store the original offset.
## Consequences
Older rows lack offset data.
'''


class OutcomeCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = self.root / PLAN
        self.adr = self.root / 'docs/adr/dates.md'
        self.ledger = self.root / '.nthplusio-skills/decisions.json'
        for path in (self.plan, self.adr, self.ledger):
            path.parent.mkdir(parents=True)
        self.git('init', '-q')
        self.active(ACTIVE)
        self.entries = [dict(id='D1', status='answered', ruling={'text': 'Yes'}),
                        dict(id='D2', status='vetoed'), dict(id='D9', status='open')]
        self.ledger.write_text(json.dumps({'entries': self.entries}))
        self.adr.write_text(ADR)
        self.plan.write_text(RESULT + ROWS)

    def git(self, *args):
        subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.org',
                        '-c', 'commit.gpgsign=false', *args], cwd=self.root, check=True)

    def commit_plan(self):
        self.git('add', PLAN)
        self.git('commit', '-qm', 'plan')

    def active(self, rows):
        body = f'# Export\n\n## Work\n- D9: example outside scope\n\n## Decisions\n\n{rows}\n'
        digest = sha256(body.encode()).hexdigest()
        self.plan.write_text(f'<!-- orchestration-plan: export {digest} -->\n{body}')
        self.commit_plan()

    def check(self, error=None, *args):
        result = subprocess.run([sys.executable, '-B', CHECK, PLAN, *args], cwd=self.root,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        if error:
            self.assertIn(error, result.stderr)

    def test_read_only_repeat_before_and_after_commit(self):
        files = (self.plan, self.ledger, self.adr)
        before = [p.read_bytes() for p in files]
        self.check()
        self.commit_plan()
        self.check()
        self.assertEqual(before, [p.read_bytes() for p in files])

    def test_empty_scope_needs_no_ledger(self):
        self.active('- None recorded.')
        self.ledger.unlink()
        self.plan.write_text(RESULT + '- None recorded.')
        self.check()

    def test_configured_ledger_and_conflicting_default(self):
        name = 'decisions-export.json'
        self.ledger.with_name('config.json').write_text(json.dumps({
            'schema_version': 1, 'sections': {'decisions': {'ledger': name}}}))
        self.ledger.rename(self.ledger.with_name(name))
        self.active(ACTIVE.replace('decisions.json', name))
        self.plan.write_text(RESULT + ROWS)
        self.check()
        self.ledger.write_text('{}')
        self.check('multiple ledger names')

    def test_superseded_answers_and_agent_choices_are_local_only(self):
        for status in ('answered', 'superseded'):
            with self.subTest(status=status):
                self.entries[0].update(status=status, supersededBy={'by': 'D2'})
                self.ledger.write_text(json.dumps({'entries': self.entries}))
                rows = ROWS.replace('answered', status)
                self.plan.write_text(RESULT + rows)
                self.check('not eligible')
                self.plan.write_text(RESULT + rows.replace('ADR [Dates](../adr/dates.md)', 'local'))
                self.check()

    def test_exact_scope_even_when_staged(self):
        self.plan.write_text(RESULT + ROWS.replace('D2', 'D9'))
        self.git('add', PLAN)
        self.check("missing ['D2'], unrelated ['D9']")
        self.plan.write_text(RESULT + ROWS + ROWS)
        self.check('duplicate decision')

    def test_marker_and_evidence(self):
        self.plan.write_text(RESULT.replace('export -->', 'other -->') + ROWS)
        self.check('orchestration-result: export')
        self.plan.write_text(RESULT.replace('Offset roundtrip passed in test_dates.', '') + ROWS)
        self.check('Criteria and evidence')

    def test_plan_consolidated_before_the_rename(self):
        self.plan.write_text(LEGACY + ROWS)
        self.check()
        self.commit_plan()
        self.check()
        self.plan.write_text(RESULT + ROWS)
        self.check()
        self.plan.write_text(RESULT.replace('## Result', '## Outcome') + ROWS)
        self.check('fill in ## Result')
        self.plan.write_text(LEGACY.replace('## Outcome', '## Result') + ROWS)
        self.check('fill in ## Outcome')

    def test_ineligible_and_stale_rulings(self):
        for status in ('open', 'vetoed', 'withdrawn', 'standing', 'answered'):
            with self.subTest(status=status):
                self.entries[0] = dict(id='D1', status=status)
                self.ledger.write_text(json.dumps({'entries': self.entries}))
                self.plan.write_text(RESULT.replace('Preserved', 'Cancelled: preserved') +
                                     ROWS.replace('answered', status))
                self.check('not eligible')

    def test_a_standing_choice_supports_an_adr_only_once_its_card_arrived(self):
        self.plan.write_text(RESULT + ROWS.replace('answered', 'standing'))
        for where, error in (('Claimed for delivery; no receipt yet', 'not eligible'), ('reply 1', None)):
            with self.subTest(where=where):
                self.entries[0] = dict(id='D1', status='standing', shown={'at': '2026-12-01T10:00:00+00:00', 'where': where})
                self.ledger.write_text(json.dumps({'entries': self.entries}))
                self.check(error)

    def test_open_question_only_local_on_cancellation(self):
        self.entries[1]['status'] = 'open'
        self.ledger.write_text(json.dumps({'entries': self.entries}))
        self.check('D2: check ledger status')
        rows = ROWS.replace('vetoed', 'open')
        self.plan.write_text(RESULT + rows)
        self.check('still open')
        self.plan.write_text(RESULT.replace('Preserved', 'Cancelled: preserved') + rows)
        self.check()

    def test_adr_content_and_location(self):
        for missing in ('Accepted', 'Auditors require source time.', 'Store the original offset.',
                        'Older rows lack offset data.'):
            with self.subTest(missing=missing):
                self.adr.write_text(ADR.replace(missing, ''))
                self.check('dates.md')
        self.adr.parent.rename(self.root / 'docs/decisions')
        self.check('dates.md')
        self.plan.write_text(RESULT + ROWS.replace('../adr/', '../decisions/'))
        self.check('relative Markdown link')
        (self.root / 'docs/decisions/dates.md').write_text(ADR)
        self.check(None, '--adr-dir', 'docs/decisions')
