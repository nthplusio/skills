"""One claimed card, read by every skill that asks whether the owner saw it."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILLS = Path(__file__).resolve().parents[2]
CLAIM = "Claimed for delivery; no receipt yet"  # written out, because saved ledgers hold these words
ROWS = "- D1: standing {}· Keep three retries.\n- D2: answered local · Accept ADR 183.\n"
RESULT = ("<!-- orchestration-result: p -->\n# P\n## Result\nDone.\n## Criteria and evidence\nTests passed.\n"
          "## Delivery\nLocal.\n## Follow-ups\nNone.\n## Decisions\n" + ROWS.format("ADR [Retries](../adr/retries.md) "))
RECORDER = """
import json, sys, repo_plan
entries = json.load(open(".nthplusio-skills/decisions.json"))["entries"]
repo_plan.result_links(open("docs/plans/p.md").read(), "<!-- orchestration-result: p -->", "Result", entries,
                       ".nthplusio-skills/decisions.json")
"""
REVIEW = 'import ledger; ledger.owner_answer("D2", "adr:183", "accept", None)'


class ClaimedCards(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.ledger = self.root / ".nthplusio-skills/decisions.json"
        for folder in (".nthplusio-skills", "docs/plans", "docs/adr"):
            (self.root / folder).mkdir(parents=True)
        self.ledger.with_name("config.json").write_text(json.dumps(
            {"schema_version": 1, "sections": {"decisions": {"publication": "file"}}}))
        self.run_ok("git", "init", "-q")
        # An existing version 7 ledger: these tests edit its one file, and only migrate would move it.
        self.ledger.write_text(json.dumps({"schemaVersion": 7, "published": None, "notesPublished": None, "links": [],
                                           "nextId": 1, "entries": []}))
        self.submit({"template": "decided", "decided": "Keep three retries.", "by": "the lead",
                     "why": "The calls are flaky.", "undo": "change the retry count"})
        self.submit({"template": "approval", "question": "Accept ADR 183?", "why": "It is due.", "now": "Review waits.",
                     "options": [{"text": "accept: unblock", "recommended": {"because": "It is ready."}},
                                 {"text": "reject: keep blocked"}],
                     "blocks": ["review:adr:183"]})
        self.decide("shown", "D1", "D2", "--where", "reply 1")
        self.decide("answer", "D2", "--source", "owner", "--where", "message 2", "--ruling", "D2a")
        body = "# P\n\n## Decisions\n" + ROWS.format("")
        plan = self.root / "docs/plans/p.md"
        plan.write_text(f"<!-- orchestration-plan: p {sha256(body.encode()).hexdigest()} -->\n{body}")
        self.run_ok("git", "add", "docs")
        self.run_ok("git", "-c", "user.name=T", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false",
                    "commit", "-qm", "plan")
        plan.write_text(RESULT)
        (self.root / "docs/adr/retries.md").write_text(
            "# Retries\nStatus: Accepted\n## Context\nLoad.\n## Decision\nThree.\n## Consequences\nSlower failures.\n")

    def run_in(self, *command):
        return subprocess.run(command, cwd=self.root, capture_output=True, text=True)

    def run_ok(self, *command):
        done = self.run_in(*command)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def script(self, skill, name, *args):
        return (sys.executable, "-B", str(SKILLS / skill / "scripts" / name), *args)

    def inline(self, skill, code):
        return (sys.executable, "-B", "-c", f"import sys; sys.path.insert(0, {str(SKILLS / skill / 'scripts')!r})\n{code}")

    def decide(self, *args):
        return self.run_ok(*self.script("decision-needed", "decisions.py", *args))

    def submit(self, form):
        filled = self.root / "form.json"
        filled.write_text(json.dumps(form))
        self.decide("submit", str(filled))

    def readers(self):
        return {"recorder": self.run_in(*self.inline("orchestrating-work", RECORDER)),
                "PR review": self.run_in(*self.inline("pr-review-round", REVIEW)),
                "consolidation": self.run_in(*self.script("consolidating-orchestration", "check.py", "docs/plans/p.md"))}

    def test_every_reader_needs_the_card_to_have_arrived(self):
        self.assertIn("0 not yet shown", self.decide("summary"))
        for reader, done in self.readers().items():
            self.assertEqual(done.returncode, 0, (reader, done.stderr))
        saved = json.loads(self.ledger.read_text())
        for entry in saved["entries"]:
            entry["shown"]["where"] = CLAIM
        self.ledger.write_text(json.dumps(saved))
        self.decide("render")
        for reader, done in self.readers().items():
            with self.subTest(reader=reader):
                self.assertNotEqual(done.returncode, 0)
                self.assertRegex(done.stderr, "ADR|unconfirmed")
        self.assertIn("1 not yet shown (1 claimed, delivery unconfirmed)", self.decide("summary"))
        self.decide("shown", "D1", "D2", "--where", "reply 1")
        for reader, done in self.readers().items():
            self.assertEqual(done.returncode, 0, (reader, done.stderr))


if __name__ == "__main__":
    unittest.main()
