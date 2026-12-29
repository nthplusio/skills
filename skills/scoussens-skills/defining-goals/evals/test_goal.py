"""The goal file, from what the owner reads to the approval that covers exactly that."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parent.parent
SCRIPT = SKILL / "scripts" / "goal.py"
READY = {
    "schemaVersion": 1, "kind": "delivery", "title": "Photo search",
    "request": {"text": "let people search their photos", "where": "message 4"},
    "story": "Ana types “beach” and opens last summer's photo.",
    "criteria": [{"text": "Typing a word lists matching photos", "proof": "Search 20 labelled photos", "evidence": "used", "basis": "said",
                  "source": "search their photos"},
                 {"text": "Results appear within a second", "proof": "Time 20 searches", "evidence": "tested", "basis": "assumed"}],
    "finish": "Live for every customer", "excludes": ["Video"],
    "inputs": [{"what": "Twenty labelled photos", "have": False, "without": "nothing shows that search finds the right photo"}],
    "stopRules": ["Two ways of matching both miss half the photos"],
    "open": [{"topic": "Icon", "harmless": "no check depends on it"}],
}


class Goal(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "goal.json"
        self.write()

    def write(self, **changes):
        self.path.write_text(json.dumps({**READY, **changes}))

    def run_goal(self, command, *args, code=0):
        done = subprocess.run([sys.executable, "-B", SCRIPT, command, self.path, *args], capture_output=True, text=True)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout if code == 0 else done.stderr

    def line(self, page):
        return next(row.strip("`") for row in page.splitlines() if row.startswith("`Approve goal "))

    def approve(self, words, code=0):
        return self.run_goal("approve", "--words", words, "--where", "message 9", code=code)

    def test_the_page_puts_guesses_and_missing_evidence_in_front_of_the_owner(self):
        page = self.run_goal("page")
        self.assertIn("**Read check 2 first.**", page)
        self.assertIn("**I assumed this**. Checked by a test that runs it: Time 20 searches", page)
        self.assertIn("Checked by using the real result: Search 20 labelled photos", page)
        self.assertIn("Twenty labelled photos. Without it: nothing shows that search finds the right photo", page)
        for text in ("“let people search their photos”", "Live for every customer", "- Video", "miss half the photos", "- Icon."):
            self.assertIn(text, page)

    def test_an_approval_covers_only_the_wording_that_was_shown(self):
        self.approve("Approve goal 00000000", code=1)
        line = self.line(self.run_goal("page"))
        for words in (line + " but skip video", "yes", "approve", "Approve goal 00000000"):
            self.assertIn("on its own", self.approve(words, code=1))
        self.assertEqual(json.loads(self.approve(line + "."))["acceptanceCriteria"], [c["text"] for c in READY["criteria"]])
        self.assertTrue(json.loads(self.run_goal("check"))["approved"])
        saved = json.loads(self.path.read_text())
        saved["criteria"][1]["text"] = "Results appear within ten seconds"
        self.path.write_text(json.dumps(saved))
        self.assertIn("changed after", json.loads(self.run_goal("check"))["next"])
        self.assertIn("changed after", self.approve(line, code=1))
        self.assertNotEqual(self.line(self.run_goal("page")), line)

    def test_an_unfinished_goal_is_never_shown(self):
        said = {**READY["criteria"][0], "source": ""}
        for change, why in (({"criteria": []}, "criteria is empty"), ({"criteria": [said]}, "must quote the owner's words"),
                            ({"criteria": [{**said, "basis": "assumed", "proof": ""}]}, "criteria[1] needs proof"),
                            ({"criteria": [{k: v for k, v in READY["criteria"][0].items() if k != "evidence"}]}, "criteria[1] evidence must be"),
                            ({"criteria": [{**READY["criteria"][0], "evidence": "looked at"}]}, "criteria[1] evidence must be"),
                            ({"stopRules": []}, "stopRules is empty"), ({"finish": ""}, "finish is empty"),
                            ({"inputs": [{"what": "A real photo", "have": False}]}, "cannot be proven"),
                            ({"open": [{"topic": "Where photos come from"}]}, "open[1] needs harmless"),
                            ({"excludes": None}, "excludes must be a list"), ({"kind": "big"}, "kind must be"),
                            ({"notes": "x"}, "notes is not a field")):
            with self.subTest(why=why):
                self.write(**change)
                self.assertIn(why, self.run_goal("page", code=1))
                self.assertNotIn("shown", json.loads(self.path.read_text()))
        self.path.write_text(subprocess.run([sys.executable, "-B", SCRIPT, "template"], capture_output=True, text=True, check=True).stdout)
        self.run_goal("page", code=1)

    def test_orchestrating_work_carries_the_same_file(self):
        copy = SKILL.parent / "orchestrating-work" / "scripts" / "goal.py"
        self.assertEqual(copy.read_bytes(), SCRIPT.read_bytes(), "copy defining-goals/scripts/goal.py over it")


if __name__ == "__main__":
    unittest.main()
