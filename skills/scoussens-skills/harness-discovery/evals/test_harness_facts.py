"""One saved file, given to every skill that reads harness facts."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parent.parent
SKILLS = SKILL.parent
CURRENT = json.loads((SKILL / "assets" / "discovery.template.json").read_text())["schema_version"]
# Each prints the harness it found. "Grok Build" is an alias in the shipped Cursor entry.
RECORDER = "import run, sys; print(run.read_agents(sys.argv[1], sys.argv[2])[0]['source'])"
PSTACK = "import sync, sys; print(sync.answered_needs(sys.argv[1], sys.argv[2], [])[0])"
HOOKS = "import json, persistence, sys; print(json.dumps(persistence.hook_coverage(sys.argv[1], {})))"
DELIVERY = "import decisions, pathlib, sys; print(decisions.file_delivery_available(pathlib.Path(sys.argv[1])))"


class SavedFacts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / ".nthplusio-skills").mkdir()
        entry = json.loads((SKILL / "registry" / "cursor.json").read_text())["entry"]
        entry["artifacts"] = [{"id": "local-file", "label": "File", "present": "Write it", "update": "Rewrite it",
                               "audience": "The owner"}]
        self.saved = {"schema_version": CURRENT, "harnesses": {"Cursor": entry},
                      "repository": {"guidance": [], "ticket_sources": [], "ticket_template": None, "notes": []}}

    def save(self, text):
        (self.root / ".nthplusio-skills" / "discovery.json").write_text(text)

    def read(self, skill, code, *args):
        return subprocess.run([sys.executable, "-B", "-c", code, str(self.root), *args], capture_output=True, text=True,
                              cwd=SKILLS / skill / "scripts")

    def by_name(self, name):
        """Every reader that looks a harness up by name."""
        return {"state.py": subprocess.run([sys.executable, "-B", str(SKILL / "scripts/state.py"), "resolve", "--harness",
                                            name, "--root", str(self.root)], capture_output=True, text=True),
                "recorder": self.read("orchestrating-work", RECORDER, name),
                "pstack-sync": self.read("pstack-sync", PSTACK, name)}

    def hooks(self):
        done = self.read("orchestrating-work", HOOKS)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_every_reader_finds_a_harness_by_key_slug_and_alias(self):
        self.save(json.dumps(self.saved))
        for name in ("Cursor", "cursor", "Grok Build", "grok-build"):
            found = self.by_name(name)
            for reader, done in found.items():
                with self.subTest(reader=reader, name=name):
                    self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(json.loads(found["state.py"].stdout)["harness"]["name"], "Cursor")
            self.assertEqual((found["recorder"].stdout, found["pstack-sync"].stdout), ("discovery\n", "Cursor\n"))
        self.assertEqual(self.hooks(), [{"Cursor": "untested: postToolUse"}, None])
        self.assertEqual(self.read("decision-needed", DELIVERY).stdout, "True\n")

    def test_a_file_no_reader_understands_is_refused_with_what_to_run(self):
        cases = {"older": (json.dumps({**self.saved, "schema_version": CURRENT - 1}), "state.py migrate"),
                 "newer": (json.dumps({**self.saved, "schema_version": CURRENT + 1}), "update these skills"),
                 "unversioned": (json.dumps({k: v for k, v in self.saved.items() if k != "schema_version"}), None),
                 "broken": ("{", "harness-discovery")}
        for case, (text, advice) in cases.items():
            self.save(text)
            for reader, done in self.by_name("Cursor").items():
                with self.subTest(reader=reader, case=case):
                    self.assertNotEqual(done.returncode, 0, done.stdout)
                    self.assertEqual(done.stdout, "")
                    self.assertIn(advice or "schema", done.stderr)
            with self.subTest(reader="hooks", case=case):  # the card a lead resumes from still appears
                coverage, gap = self.hooks()
                self.assertEqual(coverage, {})
                self.assertIn(advice or "schema", gap)

    def test_without_a_saved_file_there_is_nothing_to_explain(self):
        self.assertEqual(self.hooks(), [{}, None])
        found = self.by_name("Cursor")
        self.assertEqual((found["recorder"].stdout, found["pstack-sync"].stdout), ("default\n", "None\n"))

    def test_every_copy_matches_this_skill(self):
        owned = (SKILL / "scripts" / "harness_facts.py").read_bytes()
        for skill in ("orchestrating-work", "pstack-sync"):
            with self.subTest(skill=skill):
                self.assertEqual((SKILLS / skill / "scripts" / "harness_facts.py").read_bytes(), owned,
                                 f"copy harness-discovery/scripts/harness_facts.py to {skill}/scripts/")


if __name__ == "__main__":
    unittest.main()
