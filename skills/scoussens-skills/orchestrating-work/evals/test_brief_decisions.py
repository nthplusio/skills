"""A worker's brief quotes the decisions its task rests on, and a worker's handoff proposes new ones."""

import hashlib
import json
import re
import subprocess
import sys

from test_quality import Quality
from test_run import SCRIPT, choices, filed, keep_version_7, task

HEADING = "## Decisions this task rests on"
PROPOSED = {"id": "retention", "question": "How long do exports stay on disk?", "holds": "Seven days.",
            "why": "The disk fills after nine."}


def handoff(*lines, status="success"):
    return "\n".join([f"## Status\n{status}\n\n## Branch\n(no branch)\n\n## Verification\nunit-test-verified\n\n## Notes",
                      "Findings: []", *lines, ""])


class Snapshots(Quality):
    def begin(self, version=8):
        self.start(task("a"), task("b"))
        self.q_ok("freeze")
        if version == 8:
            self.settle("Which calendar do the reports use?", tags=[])
        else:
            keep_version_7(self.root / ".nthplusio-skills/decisions.json")

    def newest(self):
        folder = self.root / ".nthplusio-skills/decisions"
        whole = self.root / ".nthplusio-skills/decisions.json"
        ids = [int(p.stem[1:]) for p in folder.glob("D*.json")] or [int(json.loads(whole.read_text())["nextId"]) - 1]
        return f"D{max(ids)}"

    def settle(self, question, *link, blocks=(), tags=("reports",), options=("Close at six.", "Close at eight.")):
        """An ask the owner answered with its first option."""
        form = {"template": "approval", "question": question, "why": "The lead raised it.", "now": "Nothing is built.",
                "options": choices(options, "It is simplest."), "blocks": list(blocks)}
        self.decide("submit", filed({**form, **({"tags": list(tags)} if tags else {})}))
        ident = self.newest()
        self.decide("shown", ident, "--where", "this thread")
        self.decide("answer", ident, "--ruling", f"{ident}a", "--source", "owner", "--where", f"reply-{ident}", *link)
        if blocks:
            self.link_answer(ident, purpose="design")
        return ident

    def section(self, text):
        self.assertIn(f"\n{HEADING}\n", text)
        return HEADING + text.split(HEADING, 1)[1].split("\n\n", 1)[0]

    def test_a_brief_quotes_what_blocks_the_task_outside_the_criteria_block(self):
        self.begin()
        blocker = self.settle("When do the reports close?", blocks=["demo/a"])
        related = self.settle("When do late orders close?")
        other = self.settle("Which paint goes on the shed?", tags=["shed"])
        text = self.q_ok("brief", "--task", "a")
        section = self.section(text)
        self.assertGreater(text.index(HEADING), text.index("Criteria digest:"))
        self.assertIn(f"- {blocker} (blocks it)  When do the reports close?  Holds: Close at six.", section)
        self.assertIn(f"- {related} (tag reports)  When do late orders close?  Holds: Close at six.", section)
        self.assertLess(section.index(blocker), section.index(related))
        self.assertNotIn(f"- {other} ", section)
        self.assertNotIn(HEADING, self.q_ok("brief", "--task", "b"))

    def test_a_long_snapshot_keeps_the_blocker_and_counts_what_it_leaves_out(self):
        self.begin()
        long = "When does " + "the-consolidated-quarterly-report " * 12 + "close?"
        blocker = self.settle(long, blocks=["demo/a"])
        for number in range(12):
            self.settle(f"{number}: {long}")
        section = self.section(self.q_ok("brief", "--task", "a"))
        self.assertLessEqual(len(section), 4000)
        quoted = re.findall(r"^- (D\d+) ", section, re.M)
        left = int(re.search(r"^(\d+) more not shown", section.splitlines()[-1])[1])
        self.assertEqual((quoted[0], len(quoted) + left), (blocker, 13))
        self.assertGreater(left, 0)

    def test_an_unsettled_or_replaced_decision_is_not_quoted(self):
        self.begin()
        old = self.settle("When do the reports close?", blocks=["demo/a"])
        new = self.settle("Do the reports close with the shop?", "--supersedes", old, tags=[])
        self.decide("submit", filed({"template": "approval", "question": "Which reports close early?", "why": "One is late.",
                                     "now": "None does.", "options": choices(("Monthly.", "None."), "It is late."),
                                     "tags": ["reports"]}))
        section = self.section(self.q_ok("brief", "--task", "a"))
        self.assertEqual(re.findall(r"^- (D\d+) ", section, re.M), [new])
        self.assertIn(f"(replaces {old})", section)

    def goes_stale(self, link, state):
        """Sent briefs outlast a new ruling under their tag, and not one that replaces what they quote."""
        self.begin()
        self.settle("When do the reports close?", blocks=["demo/a", "demo/b"])
        quoted = self.settle("Who reads the late reports?")
        sent = {name: self.brief_file(name) for name in ("a", "b")}
        self.settle("Which reports close early?")
        self.dispatch("a", "--brief", sent["a"])
        self.assertNotIn("staleBrief", self.row("a")["history"][-1]["reservation"])
        self.assertNotIn("brief that quotes", json.dumps(self.next()["notices"]))
        later = self.settle("Who reads them on a weekend?", *link(quoted), tags=[])
        state = state.format(later)
        self.assertIn(f"quotes {quoted}, now {state}", self.refused(
            "dispatch", "--task", "b", "--handle-id", "T-b", "--brief", sent["b"]))
        self.assertIn(f"a is running on a brief that quotes {quoted}, now {state}", json.dumps(self.next()["notices"]))
        again = self.brief_file("b")
        self.dispatch("b", "--brief", again)
        return quoted, later, self.section(again.read_text())

    def test_replacing_a_quoted_decision_makes_a_sent_brief_stale(self):
        quoted, _, section = self.goes_stale(lambda ident: ("--supersedes", ident), "superseded by {}")
        self.assertNotIn(f"- {quoted} ", section)

    def test_replacing_part_of_a_quoted_decision_makes_a_sent_brief_stale(self):
        quoted, later, section = self.goes_stale(lambda ident: ("--supersedes-part", ident, "the weekend reader"),
                                                 "in force, partly superseded by {}")
        self.assertIn(f"- {later} (replaces part of {quoted}: the weekend reader)", section)

    def test_an_edited_brief_is_held_to_what_it_quotes_whatever_a_newer_draft_quotes(self):
        self.begin()
        self.settle("When do the reports close?", blocks=["demo/a"])
        related = self.settle("When do late orders close?")  # quoted by its tag, outside the criteria block
        old = self.q_ok("brief", "--task", "a")
        self.settle("When do late orders close now?", "--supersedes", related)
        new = self.q_ok("brief", "--task", "a")  # a newer draft, which quotes what holds now
        path = self.root / "edited.brief.md"
        path.write_text(old + "\nStart with the index.\n")
        said = self.refused("dispatch", "--task", "a", "--handle-id", "T-a", "--brief", path)
        self.assertIn(f"quotes {related}", said)
        path.write_text(new + "\nStart with the index.\n")
        self.dispatch("a", "--brief", path)

    def outlasts(self, version):
        """A brief issued before briefs quoted decisions is current whatever a newer draft quotes."""
        self.begin(version)
        if version == 7:
            self.settle("Which calendar do the reports use?", tags=())
        self.plan(task("a"), task("b"), decisionIds=["D1"])
        self.ok("sync")
        path = self.brief_file("a")
        text = path.read_text()
        path.write_text(text.replace(self.section(text) + "\n\n", ""))
        file = self.workspace / "quality.json"
        record = json.loads(file.read_text())
        digest = hashlib.sha256(path.read_bytes().rstrip()).hexdigest()
        brief = record["briefs"]["a"]
        del brief["snapshot"]
        brief["digest"] = digest
        record["issuedBriefs"]["a"] = {digest: [brief]}
        file.write_text(json.dumps(record))
        self.assertIn("- D1 ", self.section(self.q_ok("brief", "--task", "a")))
        self.settle("Which calendar do they use now?", "--supersedes", "D1", tags=())
        self.dispatch("a", "--brief", path)
        self.assertNotIn("staleBrief", self.row("a")["history"][-1]["reservation"])

    def test_a_brief_issued_without_a_snapshot_stays_current(self):
        self.outlasts(8)

    def test_a_brief_issued_without_a_snapshot_stays_current_in_a_version_7_ledger(self):
        self.outlasts(7)

    def test_migrating_the_ledger_leaves_a_sent_brief_current(self):
        self.begin(7)
        self.settle("When do the reports close?", tags=())
        self.decided()
        self.plan(task("a"), task("b"), decisionIds=["D1", "D2"])
        self.ok("sync")
        path = self.brief_file("a")
        self.assertEqual(re.findall(r"^- (D\d+) ", self.section(path.read_text()), re.M), ["D1", "D2"])
        self.decide("migrate")
        self.dispatch("a", "--brief", path)


class Proposals(Quality):
    def files(self):
        folder = self.root / ".nthplusio-skills"
        return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

    def test_a_proposed_decision_waits_for_the_lead_who_records_or_rejects_it(self):
        self.start(task("a"))
        self.q_ok("freeze")
        self.decided()
        self.plan(task("a"), decisionIds=["D1"])
        self.ok("sync")
        self.dispatch("a", "--brief", self.brief_file("a"))
        before = self.files()
        second = {**PROPOSED, "id": "format", "question": "Which format?"}
        self.finish("a", handoff("Decisions: " + json.dumps([PROPOSED, second])))
        self.assertEqual(self.files(), before)
        queue = self.next()["decisionQueue"]
        self.assertTrue(queue["reviewRequired"])
        self.assertEqual(queue["proposals"], {f"a@1:{item['id']}": {**item, "handoff": "handoffs/a.1.md"}
                                              for item in (PROPOSED, second)})

        def review(action, reason):
            queue = self.next()["decisionQueue"]
            args = [part for item in queue["changes"] for part in ("--change", item["id"], item["digest"], *(
                (action, reason) if item["id"] == "proposal:a@1:retention" else
                ("retire", "The format is already fixed") if item["id"] == "proposal:a@1:format" else
                ("retain", "It still holds here")))]
            args += [part for key in queue["reconsider"] for part in ("--reconsider", key, "retain", "It still holds here")]
            args += [part for key in queue["gaps"] for part in ("--area", key, "settled", "The task covers this")]
            return "review-decisions", "--impact", "Took up the proposals", *args

        self.assertIn("name it in the reason", self.refused(*review("retain", "Seven days is right")))
        self.assertIn("name it in the reason", self.refused(*review("retain", "Recorded as D99 today")))
        self.ok(*review("retain", "Recorded today as D1"))
        receipt = self.state()["run"]["decisionReview"]["dispositions"]
        self.assertEqual(receipt["proposal:a@1:retention"], {"action": "retain", "reason": "Recorded today as D1"})
        self.assertEqual(receipt["proposal:a@1:format"]["action"], "retire")
        self.assertEqual(self.next()["decisionQueue"]["proposals"], {})

    def test_a_malformed_proposal_is_named_and_prose_is_left_alone(self):
        path = self.root / "handoff.md"
        for line, problem in ((f"Decisions: {json.dumps([{**PROPOSED, 'holds': ''}])}", "holds"),
                              (f"Decisions: {json.dumps([PROPOSED, PROPOSED])}", "distinct id"),
                              (f"Decisions: {json.dumps(PROPOSED)}", "expected a JSON array"),
                              ("Decisions:\n[{", "on one line"),
                              ("Decisions: []\nDecisions: []", "at most one"),
                              ("Decisions: I kept the old format.", None), ("Decisions:\n- I kept the old format.", None),
                              (f"- Decisions: {json.dumps([PROPOSED])}", None), ("", None)):
            with self.subTest(line=line):
                path.write_text(handoff(line) + "\n## What I did\n- it\n\n## Suggested follow-ups\n- None.\n")
                done = self.run_file("handoff", "check", path)
                self.assertEqual(done.returncode, 1 if problem else 0, done.stdout + done.stderr)
                if problem:
                    self.assertIn(problem, done.stdout + done.stderr)

    def run_file(self, *args):
        return subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)], capture_output=True, text=True, env=self.env)
