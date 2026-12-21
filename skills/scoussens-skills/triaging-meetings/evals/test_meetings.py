"""Run with python3 -B -m unittest discover -s <this directory> -v.

The filing core is a copy of triaging-test-feedback's, tested there. These cases check a meeting-shaped ledger
through this skill's own copy and settings. Temporary files only.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

os.environ["NTHPLUSIO_SKILLS_CONFIG"] = os.devnull  # read no personal config
SKILL = Path(__file__).resolve().parents[1]
TRACKER = {"values": {"kind": "linear", "teams": ["WEB"], "labels": {"task": "Task"}, "create": {"status": "Backlog"},
                      "writes": "ask"}}


def item(id, kind, verdict, **extra):
    return {"id": id, "quote": "I'll take that one", "speaker": "Ana Ruiz", "at": "0:08:20", "area": "import",
            "kind": kind, "confidence": "high", "verdict": verdict, **extra}


LEDGER = {
    "recording": {"id": "mtg-1", "source": "notes", "url": "https://notes.example/mtg-1"},
    "build": None,
    "attendees": {"Ana Ruiz": "ana@example.com"},
    "findings": [
        item("N1", "task", {"type": "new", "team": "WEB", "parent": "WEB-10", "priority": "medium", "owner": "Ana Ruiz",
                            "title": "Replace the encoding chooser with a notice", "body": "Due Friday."}),
        item("N2", "task", {"type": "new", "team": "WEB", "parent": "WEB-10", "priority": "low", "owner": "Lee Park",
                            "title": "Write the import guide", "body": "No date given."}),
        item("N3", "decision", {"type": "decided", "decision": "Ana rewrites the notice before other grids adopt it."}),
        {**{k: v for k, v in item("N4", "bug", {"type": "fold_into", "ticket": "WEB-7",
                                                "comment": "Raised again in chat."}).items() if k != "at"},
         "link": "https://chat.example/m/42"},
    ],
}


class Meetings(unittest.TestCase):
    def run_cli(self, *args):
        done = subprocess.run([sys.executable, "-B", str(SKILL / "scripts/triage.py"), *map(str, args)],
                              text=True, capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_meeting_plan_files_work_and_reports_decisions(self):
        # Prevents: a ruling filed as a ticket, a guessed assignee, or a chat item refused for having no offset.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for name, data in (("ledger", LEDGER), ("tracker", TRACKER), ("settings", {"values": {}})):
                (tmp / f"{name}.json").write_text(json.dumps(data))
            self.assertEqual(self.run_cli("check", tmp / "ledger.json")["verdicts"],
                             {"new": 2, "fold_into": 1, "decided": 1})
            frozen = self.run_cli("plan", tmp / "ledger.json", "--tracker", tmp / "tracker.json",
                                  "--settings", tmp / "settings.json")
        writes = {w["finding"]: w for w in frozen["writes"]}
        self.assertEqual(sorted(writes), ["N1", "N2", "N4"])
        self.assertEqual([r["finding"] for r in frozen["reported"]], ["N3"])
        self.assertEqual((writes["N1"]["fields"]["assignee"], writes["N1"]["fields"]["labels"]), ("ana@example.com", ["Task"]))
        self.assertEqual((writes["N2"]["fields"]["assignee"], writes["N2"]["unmatched_owner"]), (None, "Lee Park"))
        self.assertIn("Evidence: https://chat.example/m/42", writes["N4"]["body"])

    def test_the_settings_declaration_resolves_with_defaults(self):
        done = subprocess.run([sys.executable, "-B", str(SKILL / "scripts/skills_config.py"), "check",
                               "--declaration", str(SKILL / "config/meetings.section.json"),
                               "--declaration", str(SKILL / "config/tracker.section.json"),
                               "--root", tempfile.gettempdir(), "--personal", os.devnull], text=True, capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(set(json.loads(done.stdout)["checked"]), {"meetings", "tracker"})


if __name__ == "__main__":
    unittest.main()
