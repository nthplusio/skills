"""Run with python3 -B -m unittest discover -s <this directory> -v.

Each case plants one fault that a real audit could make. Temporary repositories only.
"""

import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import findings  # noqa: E402

GIT = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false"]
FILES = {
    "orders.py": "def save(order):\n    db.insert('orders', customer_id=order.customer_id)\n",
    "billing.py": "def on_invoice(event):\n    customer = db.find('customers', email=event['email'])\n",
}


def finding(**changes):
    base = {
        "id": "F1", "area": "identity",
        "claim": "Billing finds the customer by email and orders by ID.",
        "harm": "A customer who changes email loses their invoices.",
        "evidence": [{"file": "orders.py", "line": 2, "quote": "customer_id=order.customer_id"},
                     {"file": "billing.py", "line": 2, "quote": "email=event['email']"}],
        "checked": "No mapping table in the schema.",
        "value": "high", "effort": "medium", "first_step": "Store the billing ID on the customer.", "after": [],
    }
    return {**base, **changes}


class RecordCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        for name, body in FILES.items():
            (cls.root / name).write_text(body)
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "Start"]):
            subprocess.run([*GIT, "-C", str(cls.root), *args], check=True)
        cls.commit = subprocess.run([*GIT, "-C", str(cls.root), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def record(self, *items, **changes):
        items = [copy.deepcopy(item) for item in items]
        used = {name for f in items for name in findings.names(f)}
        base = {
            "schema_version": 1, "commit": self.commit, "question": "What caused this?",
            "verdict": "fix" if items else "no-change",
            "areas": [{"id": a, "status": "finding" if a in used else "clear", "basis": "Read both files."} for a in findings.area_ids()],
            "findings": items,
            "graph": {"recommended": False, "reason": "One store and one join."},
        }
        return {**base, **changes}

    def problems(self, record):
        return findings.check(record, self.root)[0]

    def assertProblem(self, record, words):
        problems = self.problems(record)
        self.assertTrue(any(words in p for p in problems), f"expected {words!r} in {problems}")

    def test_the_reference_holds_eight_areas(self):
        self.assertEqual(len(findings.area_ids()), 8)

    def test_a_sound_record_passes(self):
        self.assertEqual(self.problems(self.record(finding())), [])

    def test_nothing_to_change_is_a_valid_result(self):
        self.assertEqual(self.problems(self.record()), [])

    def test_a_wrong_line_is_refused_and_the_right_one_named(self):
        bad = finding()
        bad["evidence"][0]["line"] = 1
        self.assertProblem(self.record(bad), "that text is on line 2")

    def test_an_invented_quote_is_refused(self):
        bad = finding()
        bad["evidence"][0]["quote"] = "customer_uuid"
        self.assertProblem(self.record(bad), "nowhere in the file")

    def test_citations_use_the_commit_not_the_working_tree(self):
        (self.root / "loose.py").write_text("x = 1\n")
        self.addCleanup((self.root / "loose.py").unlink)
        bad = finding(evidence=finding()["evidence"] + [{"file": "loose.py", "line": 1, "quote": "x = 1"}])
        self.assertProblem(self.record(bad), "loose.py is not in the commit")

    def test_a_disagreement_needs_both_sides(self):
        self.assertProblem(self.record(finding(evidence=finding()["evidence"][:1])), "needs 2 valid")

    def test_a_disagreement_named_in_also_needs_both_sides(self):
        one_place = finding()["evidence"][:1]
        for name in ("identity", "vocabulary"):
            self.assertProblem(self.record(finding(area="enrichment", also=[name], evidence=one_place)), "needs 2 valid")
        self.assertEqual(self.problems(self.record(finding(area="enrichment", also=["identity"]))), [])

    def test_one_place_under_two_spellings_is_refused(self):
        for spelling in ("./orders.py", "x/../orders.py", ".//orders.py"):
            bad = finding()
            bad["evidence"][1] = {**bad["evidence"][0], "file": spelling}
            self.assertProblem(self.record(bad), "write the path as `orders.py`")

    def test_an_absence_still_needs_one_place(self):
        search = [{"searched": "rg release", "result": "no matches"}]
        self.assertProblem(self.record(finding(area="change-links", evidence=search)), "needs 1 valid")
        self.assertEqual(self.problems(self.record(finding(area="change-links", evidence=search + finding()["evidence"][:1]))), [])

    def test_a_finding_without_a_harm_is_refused(self):
        self.assertProblem(self.record(finding(harm=" ")), "`harm` must be a sentence")

    def test_a_skipped_area_is_refused(self):
        record = self.record(finding())
        record["areas"] = record["areas"][:-1]
        self.assertProblem(record, "area approval: listed 0 times")

    def test_an_area_status_must_match_the_findings(self):
        record = self.record(finding())
        record["areas"][0]["status"] = "clear"
        self.assertProblem(record, "status is clear, but a finding names it")

    def test_the_verdict_must_match_the_findings(self):
        self.assertProblem(self.record(finding(), verdict="no-change"), "holds 1 finding(s)")
        self.assertProblem(self.record(verdict="fix"), "holds 0 finding(s)")

    def test_low_value_and_a_sixth_finding_belong_in_the_left_alone_list(self):
        self.assertProblem(self.record(finding(value="low")), "`value` must be one of high, medium")
        self.assertProblem(self.record(*(finding(id=f"F{n}") for n in range(6))), "keep the best 5")

    def test_a_quote_too_short_to_recognize_is_refused(self):
        bad = finding()
        bad["evidence"][0]["quote"] = "id"
        self.assertProblem(self.record(bad), "at least 8 characters")

    def test_a_quote_over_two_lines_says_so(self):
        bad = finding()
        bad["evidence"][0].update(line=1, quote=FILES["orders.py"])
        self.assertProblem(self.record(bad), "quote one line")

    def test_one_finding_can_cover_two_areas(self):
        record = self.record(finding(also=["enrichment"]))
        self.assertEqual(self.problems(record), [])
        self.assertProblem(self.record(finding(also=["speed"])), "unknown area 'speed'")

    def test_a_graph_needs_evidence_and_settled_identity(self):
        bare = self.record(verdict="graph-trial", graph={"recommended": True})
        for words in ("`question`", "`asked_in`", "`joins`", "`owner`", "`relations`", "`sources`"):
            self.assertProblem(bare, words)
        full = {"recommended": True, "question": "Which change broke checkout?", "asked_in": "docs/oncall.md:4",
                "relations": "unknown", "sources": ["deploys", "alerts", "flags"], "joins": "The recursive query timed out.", "owner": "Platform team"}
        self.assertEqual(self.problems(self.record(verdict="graph-trial", graph=full)), [])
        self.assertProblem(self.record(finding(), verdict="graph-trial", graph=full), "fix identity finding F1")

    def test_a_graph_the_verdict_does_not_name_is_refused(self):
        self.assertProblem(self.record(finding(), graph={"recommended": True}), "disagree")

    def test_no_graph_needs_a_reason(self):
        self.assertProblem(self.record(graph={"recommended": False}), "why the codebase does not need one")

    def test_a_malformed_record_gets_a_message_not_a_crash(self):
        self.assertProblem(self.record(graph="none"), "`recommended` must be true or false")
        record = self.record()
        record["areas"][0]["id"] = ["identity"]
        self.assertProblem(record, "every area needs an `id`")

    def test_rank_is_value_then_effort_but_never_before_a_dependency(self):
        one_place = finding()["evidence"][:1]
        record = self.record(
            finding(id="F1", area="provenance", evidence=one_place, value="high", effort="small", after=["F3"]),
            finding(id="F2", area="enrichment", evidence=one_place, value="medium", effort="small"),
            finding(id="F3", value="high", effort="large"),
        )
        problems, order = findings.check(record, self.root)
        self.assertEqual(problems, [])
        self.assertEqual([f["id"] for f in order], ["F3", "F1", "F2"])

    def test_a_dependency_circle_is_refused(self):
        one_place = finding()["evidence"][:1]
        self.assertProblem(self.record(finding(after=["F2"]), finding(id="F2", area="approval", evidence=one_place, after=["F1"])), "in a circle")


if __name__ == "__main__":
    unittest.main()
