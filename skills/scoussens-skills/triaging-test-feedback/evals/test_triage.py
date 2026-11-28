"""Run with python3 -B -m unittest discover -s <this directory> -v.

Each case names the mistake from a real filing run that it prevents. Temporary files only.
"""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

os.environ["NTHPLUSIO_SKILLS_CONFIG"] = os.devnull  # read no personal config
SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import triage  # noqa: E402

TRACKER = {"values": {"kind": "linear", "create": {"status": "Triage"}}}


def finding(id, verdict, **extra):
    return {"id": id, "quote": "the arrows go left and right", "speaker": "Tester", "at": "1:02:03",
            "area": "grid", "kind": "bug", "confidence": "high", "verdict": verdict, **extra}


LEDGER = {
    "recording": {"id": "rec-1", "source": "thenact"},
    "build": {"environment": "staging", "commits": {"web": "95e0e70"}},
    "findings": [
        finding("N1", {"type": "new", "team": "UI", "parent": "UI-757", "priority": "medium",
                       "title": "Arrows move the wrong way", "body": "## What happens\nThe arrows move left."}),
        finding("N2", {"type": "fold_into", "ticket": "UI-985", "comment": "Recording evidence for the role table."}),
        finding("N3", {"type": "fixed_not_deployed", "pr": "#3717", "commit": "abc123"}),
        finding("N4", {"type": "tracker_lags", "ticket": "UI-939", "pr": "#3627", "comment": "Shipped in #3627."}),
        finding("N5", {"type": "needs_decision", "owner": "James", "question": "Group Source tiles?"}),
        finding("N6", {"type": "already_filed", "ticket": "UI-1000"}),
    ],
}


class Triage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.log = self.dir / "filed.jsonl"

    def plan(self, ledger=LEDGER):
        return triage.plan(copy.deepcopy(ledger), TRACKER)

    def test_counts_come_from_the_ledger(self):
        # Prevents: hand-counted totals in the report that disagree with the findings.
        self.assertEqual(triage.check(LEDGER), {"findings": 6, "verdicts": {
            "new": 1, "fold_into": 1, "fixed_not_deployed": 1, "tracker_lags": 1, "needs_decision": 1,
            "already_filed": 1}})

    def test_a_verdict_takes_exactly_its_fields(self):
        for verdict, text in (({"type": "new", "team": "UI", "parent": "UI-1", "priority": "high", "title": "t"}, "takes"),
                              ({"type": "fold_into", "ticket": "UI-1", "comment": "c", "team": "UI"}, "takes"),
                              ({"type": "new", "team": "UI", "parent": "UI-1", "priority": "p0", "title": "t", "body": "b"}, "priority"),
                              ({"type": "maybe"}, "verdict.type")):
            with self.subTest(verdict=verdict):
                with self.assertRaisesRegex(ValueError, text):
                    triage.check({**LEDGER, "findings": [finding("N1", verdict)]})

    def test_fixed_not_deployed_needs_the_pinned_build(self):
        # Prevents: "already fixed" verdicts against a guessed release, as when the tester's build was assumed.
        with self.assertRaisesRegex(ValueError, "build.commits"):
            triage.check({**LEDGER, "build": None})

    def test_the_plan_writes_only_filing_verdicts_and_marks_each_write(self):
        frozen = self.plan()
        self.assertEqual([(w["id"], w["finding"], w["action"]) for w in frozen["writes"]],
                         [("W1", "N1", "create"), ("W2", "N2", "comment"), ("W3", "N4", "close")])
        # Prevents: a redundant comment on a ticket already filed from this recording.
        self.assertEqual([r["finding"] for r in frozen["reported"]], ["N3", "N5", "N6"])
        self.assertTrue(frozen["writes"][0]["fields"]["body"].endswith("triage-key: rec-1/N1"))
        # An open field takes the configured default, and the plan names it so approval covers it.
        self.assertEqual((frozen["writes"][0]["fields"]["status"], frozen["writes"][0]["defaulted"]),
                         ("Triage", ["assignee", "status"]))

    def test_approval_covers_one_frozen_plan(self):
        # Prevents: filing something the approved plan did not list, such as an unplanned retitle.
        frozen = self.plan()
        self.assertEqual(len(triage.pending(frozen, frozen["hash"], self.log)), 3)
        edited = self.plan({**LEDGER, "findings": [*LEDGER["findings"][:1], finding("N9", {
            "type": "fold_into", "ticket": "UI-985", "comment": "Also retitle it."})]})
        with self.assertRaisesRegex(ValueError, "approval covers plan"):
            triage.pending(edited, frozen["hash"], self.log)
        tampered = copy.deepcopy(frozen)
        tampered["writes"][0]["fields"]["title"] = "Something else"
        with self.assertRaisesRegex(ValueError, "no longer match"):
            triage.pending(tampered, frozen["hash"], self.log)

    def test_a_rerun_resumes_from_the_log(self):
        # Prevents: a run that stops after one write with no record of what remains.
        frozen = self.plan()
        triage.record(self.log, "W1", "done", ticket="UI-1001")
        triage.record(self.log, "W2", "failed", note="429")
        triage.record(self.log, "W3", "existing", ticket="UI-939")
        self.assertEqual([w["id"] for w in triage.pending(frozen, frozen["hash"], self.log)], ["W2"])
        triage.record(self.log, "W2", "done", ticket="UI-985")
        self.assertEqual(triage.pending(frozen, frozen["hash"], self.log), [])

    def test_compare_reads_back_the_whole_ticket(self):
        # Prevents: a partial readback that misses a stale heading or a dropped marker.
        frozen = self.plan()
        fields = frozen["writes"][0]["fields"]
        good = {"title": fields["title"], "team": "ui", "parent": "UI-757", "priority": "Medium",
                "status": "Triage", "body": fields["body"]}
        self.assertEqual(triage.compare(frozen, "W1", good), [])
        stale = {**good, "body": fields["body"].replace("## What happens", "## Old heading")}
        self.assertEqual(triage.compare(frozen, "W1", stale), ["body: read back differs from the planned body"])
        unmarked = {**good, "body": "## What happens\nThe arrows move left."}
        self.assertTrue(any(p.startswith("marker") for p in triage.compare(frozen, "W1", unmarked)))
        closed = {"state": "Done", "comments": [frozen["writes"][2]["body"]]}
        self.assertEqual(triage.compare(frozen, "W3", closed), [])
        self.assertIn("state", triage.compare(frozen, "W3", {**closed, "state": "In Review"})[0])

    def test_cited_finds_tickets_already_filed_from_the_recording(self):
        candidates = {"tickets": [
            {"identifier": "UI-1000", "title": "Widen the profile menu", "description": "Seen at https://thenact.com/recordings/rec-1 0:12"},
            {"identifier": "UI-990", "title": "Right panel", "description": "From an earlier session rec-0", "comments": ["See rec-1 at 0:41"]},
            {"identifier": "UI-802", "title": "Presets", "description": "No recording"}]}
        self.assertEqual([t["ticket"] for t in triage.cited(candidates, "rec-1")], ["UI-1000", "UI-990"])

    def test_cli_errors_are_one_line(self):
        ledger = self.dir / "ledger.json"
        ledger.write_text(json.dumps({**LEDGER, "build": None}))
        done = subprocess.run([sys.executable, "-B", str(SKILL / "scripts/triage.py"), "check", str(ledger)],
                              text=True, capture_output=True)
        self.assertEqual(done.returncode, 2)
        self.assertIn("Triage error:", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_the_settings_declaration_resolves_with_defaults(self):
        done = subprocess.run([sys.executable, "-B", str(SKILL / "scripts/skills_config.py"), "check",
                               "--declaration", str(SKILL / "config/triage.section.json"),
                               "--declaration", str(SKILL / "config/tracker.section.json"),
                               "--root", self.tmp.name, "--personal", os.devnull], text=True, capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(set(json.loads(done.stdout)["checked"]), {"triage", "tracker"})


if __name__ == "__main__":
    unittest.main()
