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

TRACKER = {"values": {"kind": "linear", "create": {"status": "Triage"}, "writes": "ask",
                      "capabilities": {"attachment": "native"}}}
SETTINGS = {"values": {"evidence": {"frames": "attach"}}}


def finding(id, verdict, **extra):
    return {"id": id, "quote": "the arrows go left and right", "speaker": "Tester", "at": "1:02:03",
            "area": "grid", "kind": "bug", "confidence": "high", "verdict": verdict, **extra}


LEDGER = {
    "recording": {"id": "rec-1", "source": "thenact", "url": "https://thenact.com/recordings/rec-1"},
    "build": {"environment": "staging", "commits": {"web": "95e0e70"}},
    "findings": [
        finding("N1", {"type": "new", "team": "UI", "parent": "UI-757", "priority": "medium",
                       "title": "Arrows move the wrong way", "body": "## What happens\nThe arrows move left."},
                frames=[{"id": "f-1", "file": "frames/N1.png", "url": "https://thenact.com/frames/f-1"}]),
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

    def plan(self, ledger=LEDGER, tracker=TRACKER, settings=SETTINGS):
        return triage.plan(copy.deepcopy(ledger), tracker, settings)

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

    def test_a_ticket_with_no_parent_files_at_the_top_level(self):
        # Prevents: requiring an umbrella ticket on trackers or teams that file flat, or a stray parent landing unseen.
        verdict = {k: v for k, v in LEDGER["findings"][0]["verdict"].items() if k != "parent"}
        write = self.plan({**LEDGER, "findings": [finding("N1", verdict)]})["writes"][0]
        self.assertNotIn("parent", write["fields"])
        self.assertIn("parent", write["defaulted"])
        ticket = {"title": write["fields"]["title"], "team": "UI", "priority": "medium", "status": "Triage",
                  "body": write["fields"]["body"]}
        self.assertEqual(triage.compare({"writes": [write]}, "W1", ticket), [])
        self.assertEqual(triage.compare({"writes": [write]}, "W1", {**ticket, "parent": "UI-757"}),
                         ["parent: planned none, read back 'UI-757'"])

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
        self.assertTrue(frozen["writes"][0]["fields"]["body"].endswith("[triage-key: rec-1/N1]"))
        # An open field takes the configured default, and the plan names it so approval covers it.
        self.assertEqual((frozen["writes"][0]["fields"]["status"], frozen["writes"][0]["defaulted"]),
                         ("Triage", ["assignee", "status"]))

    def test_a_team_default_wins_over_the_tracker_default(self):
        # Prevents: filing every team's ticket with one status, as when Linear refused Triage for a team without it.
        tracker = {"values": {**TRACKER["values"], "create": {"status": "Triage", "teams": {"UI": {"status": "Backlog"}}}}}
        api = finding("N7", {**LEDGER["findings"][0]["verdict"], "team": "API"})
        writes = self.plan({**LEDGER, "findings": [LEDGER["findings"][0], api]}, tracker)["writes"]
        self.assertEqual([(w["fields"]["team"], w["fields"]["status"]) for w in writes], [("UI", "Backlog"), ("API", "Triage")])

    def test_a_create_uses_the_trackers_own_names(self):
        # Prevents: creates with no project or kind label, and a priority Linear reads back as P2, not medium.
        tracker = {"values": {**TRACKER["values"], "project": "Web", "teams": ["UI", "API"],
                              "priority_scale": {"medium": "P2"}, "labels": {"bug": "Type › bug", "needs-info": "Needs info"}}}
        verdict = {**LEDGER["findings"][0]["verdict"], "labels": ["needs-info", "grid"]}
        frozen = self.plan({**LEDGER, "findings": [finding("N1", verdict, frames=LEDGER["findings"][0]["frames"])]}, tracker)
        fields = frozen["writes"][0]["fields"]
        self.assertEqual((fields["project"], fields["priority"], fields["labels"]), ("Web", "P2", ["Needs info", "grid", "Type › bug"]))
        ticket = {"title": fields["title"], "team": "UI", "parent": "UI-757", "priority": "P2", "status": "Triage",
                  "project": "Web", "labels": ["Needs info", "grid", "Type › bug"], "body": fields["body"], "attachments": ["N1.png"]}
        self.assertEqual(triage.compare(frozen, "W1", ticket), [])
        # An observation takes no kind label, and a tracker with no label names adds none.
        observed = finding("N1", {**LEDGER["findings"][0]["verdict"]}, kind="observation")
        self.assertNotIn("labels", self.plan({**LEDGER, "findings": [observed]}, tracker)["writes"][0]["fields"])
        self.assertNotIn("labels", self.plan({**LEDGER, "findings": [LEDGER["findings"][0]]})["writes"][0]["fields"])
        with self.assertRaisesRegex(ValueError, "team DEVOPS is not one of tracker.teams"):
            self.plan({**LEDGER, "findings": [finding("N1", {**verdict, "team": "DEVOPS"})]}, tracker)

    def test_a_meeting_item_files_without_a_recording_offset(self):
        # Prevents: refusing a finding from a chat thread or meeting note, which has a link but no offset.
        item = {k: v for k, v in finding("N1", LEDGER["findings"][0]["verdict"], kind="task").items() if k != "at"}
        write = self.plan({**LEDGER, "findings": [{**item, "link": "https://chat.example/m/42"}]})["writes"][0]
        self.assertEqual(write["evidence"], [{"link": "https://chat.example/m/42"}])
        self.assertIn("Evidence: https://chat.example/m/42", write["fields"]["body"])
        with self.assertRaisesRegex(ValueError, "expected at, a recording offset, or link"):
            triage.check({**LEDGER, "findings": [item]})

    def test_an_owner_becomes_the_assignee_only_through_attendees(self):
        # Prevents: guessing a tracker user from a spoken name, or hiding that the owner could not be matched.
        verdict = {**LEDGER["findings"][0]["verdict"], "owner": "Ana Ruiz"}
        ledger = {**LEDGER, "findings": [finding("N1", verdict)]}
        matched = self.plan({**ledger, "attendees": {"Ana Ruiz": "ana@example.com"}})["writes"][0]
        self.assertEqual((matched["fields"]["assignee"], matched["defaulted"]), ("ana@example.com", ["status"]))
        self.assertNotIn("unmatched_owner", matched)
        unmatched = self.plan({**ledger, "attendees": {"Lee Park": "lee@example.com"}})["writes"][0]
        self.assertEqual((unmatched["fields"]["assignee"], unmatched["defaulted"], unmatched["unmatched_owner"]),
                         (None, ["assignee", "status"], "Ana Ruiz"))

    def test_a_decision_is_reported_and_writes_nothing(self):
        # Prevents: filing a ruling from a meeting as a ticket.
        decision = finding("N9", {"type": "decided", "decision": "The owner rewrites the encoding notice first."}, kind="decision")
        frozen = self.plan({**LEDGER, "findings": [*LEDGER["findings"], decision]})
        self.assertNotIn("N9", [w["finding"] for w in frozen["writes"]])
        self.assertIn("N9", [r["finding"] for r in frozen["reported"]])

    def test_every_copy_of_the_shared_core_matches(self):
        # Prevents: a skill filing through an older triage.py than the one this skill's tests cover.
        for path in ("scripts/triage.py", "references/filing.md", "references/findings-ledger.md", "references/trackers.md"):
            for copy_ in sorted(SKILL.parent.glob(f"*/{path}")):
                if copy_.parent.parent != SKILL:
                    with self.subTest(copy=str(copy_.relative_to(SKILL.parent))):
                        self.assertEqual(copy_.read_bytes(), (SKILL / path).read_bytes(),
                                         f"copy triaging-test-feedback/{path} to {copy_.relative_to(SKILL.parent)}")

    def test_approval_covers_one_frozen_plan(self):
        # Prevents: filing something the approved plan did not list, such as an unplanned retitle.
        frozen = self.plan()
        self.assertEqual(len(triage.pending(frozen, frozen["hash"], self.log, TRACKER)), 3)
        edited = self.plan({**LEDGER, "findings": [*LEDGER["findings"][:1], finding("N9", {
            "type": "fold_into", "ticket": "UI-985", "comment": "Also retitle it."})]})
        with self.assertRaisesRegex(ValueError, "approval covers plan"):
            triage.pending(edited, frozen["hash"], self.log, TRACKER)
        tampered = copy.deepcopy(frozen)
        tampered["writes"][0]["fields"]["title"] = "Something else"
        with self.assertRaisesRegex(ValueError, "no longer match"):
            triage.pending(tampered, frozen["hash"], self.log, TRACKER)

    def test_a_rerun_resumes_from_the_log(self):
        # Prevents: a run that stops after one write with no record of what remains.
        frozen = self.plan()
        triage.record(self.log, frozen, "W1", "done", ticket="UI-1001")
        triage.record(self.log, frozen, "W2", "failed", note="429")
        triage.record(self.log, frozen, "W3", "existing", ticket="UI-939")
        self.assertEqual([w["id"] for w in triage.pending(frozen, frozen["hash"], self.log, TRACKER)], ["W2"])
        triage.record(self.log, frozen, "W2", "done", ticket="UI-985")
        self.assertEqual(triage.pending(frozen, frozen["hash"], self.log, TRACKER), [])

    def test_a_revised_plan_resumes_by_finding_not_by_write_number(self):
        # Prevents: a new finding renumbering the writes, so filing skips one finding and repeats another.
        first = self.plan()
        triage.record(self.log, first, "W1", "done", ticket="UI-1001")
        revised = self.plan({**LEDGER, "findings": [finding("N0", {
            "type": "fold_into", "ticket": "UI-900", "comment": "Seen again."}), *LEDGER["findings"]]})
        self.assertEqual([w["finding"] for w in triage.pending(revised, revised["hash"], self.log, TRACKER)],
                         ["N0", "N2", "N4"])

    def test_one_marker_never_contains_another(self):
        # Prevents: a check for N2's marker matching the ticket filed for N20, and skipping N2.
        ledger = {**LEDGER, "findings": [finding(id, {"type": "fold_into", "ticket": "UI-1", "comment": "c"})
                                         for id in ("N2", "N20", "N22")]}
        keys = [w["key"] for w in self.plan(ledger)["writes"]]
        self.assertEqual([a for a in keys for b in keys if a != b and a in b], [])

    def test_filing_refuses_unless_writes_is_ask(self):
        # Prevents: `writes: never` stopping nothing, as in the first dry run, where pending listed every write.
        frozen = self.plan()
        for writes in ("never",):
            with self.subTest(writes=writes), self.assertRaisesRegex(ValueError, "writes"):
                triage.pending(frozen, frozen["hash"], self.log, {"values": {**TRACKER["values"], "writes": writes}})

    def test_evidence_is_part_of_the_approved_plan(self):
        # Prevents: approving a plan whose screenshots and recording links are left to the filer's memory.
        frozen = self.plan()
        create, comment = frozen["writes"][0], frozen["writes"][1]
        self.assertEqual(create["evidence"], [{"link": "https://thenact.com/recordings/rec-1", "at": "1:02:03"},
                                              {"attach": "frames/N1.png", "frame": "f-1"}])
        self.assertIn("Evidence: https://thenact.com/recordings/rec-1 at 1:02:03", comment["body"])
        unframed = {**LEDGER, "findings": [{**LEDGER["findings"][0], "frames": []}, *LEDGER["findings"][1:]]}
        self.assertNotEqual(self.plan(unframed)["hash"], frozen["hash"])
        # A tracker that cannot take an attachment gets the frame's link instead, and the plan says so.
        linked = self.plan(tracker={"values": {**TRACKER["values"], "capabilities": {"attachment": "none"}}})
        self.assertEqual(linked["writes"][0]["evidence"][1], {"link": "https://thenact.com/frames/f-1", "frame": "f-1"})
        self.assertIn("Evidence: https://thenact.com/frames/f-1", linked["writes"][0]["fields"]["body"])
        self.assertEqual(self.plan(settings={"values": {"evidence": {"frames": "none"}}})["writes"][0]["evidence"],
                         [{"link": "https://thenact.com/recordings/rec-1", "at": "1:02:03"}])

    def test_a_marker_the_tracker_escaped_is_still_found(self):
        # Prevents: a rerun missing a filed comment because Linear stored the marker as \\[triage-key: …\\].
        frozen = self.plan()
        comment = frozen["writes"][1]
        stored = comment["body"].replace("[triage-key", "\\[triage-key").replace("N2]", "N2\\]")
        other = {"identifier": "UI-2", "comments": [stored.replace("N2\\]", "N20\\]")]}
        self.assertEqual(triage.marked(frozen, "W2", [{"identifier": "UI-985", "comments": [{"body": stored}]}, other]),
                         ["UI-985"])

    def test_compare_accepts_the_trackers_rewrites_of_a_correct_write(self):
        # Prevents: a readback that fails every Linear write, because Linear rewrites links, references and bullets.
        frozen = self.plan({**LEDGER, "findings": [finding("N2", {
            "type": "fold_into", "ticket": "UI-985",
            "comment": "Open PR #3745 still leaves:\n- DataOperations\n\nSeen at https://thenact.com/recordings/rec-1, 0:02:44."})]})
        planned = frozen["writes"][0]["body"]
        url = "https://thenact.com/recordings/rec-1"
        stored = (planned.replace("PR #3745", 'PR <pull-request id="9" label="org/platform#3745" href="https://x" />')
                  .replace(f"at {url},", f"at [{url}](<{url}>),").replace(f"Evidence: {url}", f"Evidence: [{url}](<{url}>)")
                  .replace("- DataOperations", "* DataOperations").replace("[triage-key", "\\[triage-key").replace("N2]", "N2\\]"))
        self.assertEqual(triage.compare(frozen, "W1", {"comments": ["older", stored]}), [])
        self.assertIn("comment: the planned comment is not on the ticket",
                      triage.compare(frozen, "W1", {"comments": [stored.replace("DataOperations", "DocumentExchange")]}))

    def test_compare_reads_a_grouped_label_by_its_own_name(self):
        # Prevents: failing a correct ticket because Linear shows the label `feature` as `Type › feature`.
        verdict = {**LEDGER["findings"][0]["verdict"], "labels": ["feature"]}
        frozen = self.plan({**LEDGER, "findings": [finding("N1", verdict, frames=LEDGER["findings"][0]["frames"])]})
        fields = frozen["writes"][0]["fields"]
        ticket = {"title": fields["title"], "team": "UI", "parent": "UI-757", "priority": "Medium", "status": "Triage",
                  "body": fields["body"], "attachments": ["N1.png"], "labels": ["Type › feature"]}
        self.assertEqual(triage.compare(frozen, "W1", ticket), [])
        self.assertEqual(triage.compare(frozen, "W1", {**ticket, "labels": ["Type › bug"]}),
                         ["labels: planned ['feature'], read back ['Type › bug']"])

    def test_compare_checks_the_evidence(self):
        # Prevents: a readback that passes a ticket whose screenshot was never attached.
        frozen = self.plan()
        fields = frozen["writes"][0]["fields"]
        ticket = {"title": fields["title"], "team": "UI", "parent": "UI-757", "priority": "Medium",
                  "status": "Triage", "body": fields["body"]}
        self.assertEqual(triage.compare(frozen, "W1", ticket), ["evidence: N1.png is not attached"])
        self.assertEqual(triage.compare(frozen, "W1", {**ticket, "attachments": ["N1.png"]}), [])

    def test_compare_reads_back_the_whole_ticket(self):
        # Prevents: a partial readback that misses a stale heading or a dropped marker.
        frozen = self.plan()
        fields = frozen["writes"][0]["fields"]
        good = {"title": fields["title"], "team": "ui", "parent": "UI-757", "priority": "Medium",
                "status": "Triage", "body": fields["body"], "attachments": ["N1.png"]}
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
