"""check --docs, and what answer and supersede say still rests on a decision they replace."""

import json
import unittest

from test_lookups import AT, LookupTest, answered


class Documents(LookupTest):
    """D1 superseded by D2 and D2 by D3; D4 superseded in part by D5; D6 reworded as D7."""

    def setUp(self):
        super().setUp()
        entries = [answered(n, f"Which hour does report {n} close?") for n in range(1, 8)]
        for old, new in ((1, 2), (2, 3)):
            entries[old - 1]["supersededBy"] = {"by": f"D{new}", "at": AT, "reason": ""}
        entries[5].update(status="superseded", ruling=None, supersededBy={"by": "D7", "at": AT, "reason": "Revised ask"})
        entries[6]["replaces"] = "D6"
        self.ledger_of(entries, parts={"D5": [("D4", "the closing hour")]})
        self.docs = self.work / "docs"
        self.docs.mkdir()

    def check(self, *lines, name="plan.md", docs="docs"):
        (self.docs / name).write_text("".join(line + "\n" for line in lines))
        done = self.run_cli("check", "--docs", docs)
        self.assertEqual(done.err, "")
        return done.code, done.out.splitlines()

    def test_a_decision_superseded_whole_fails_with_its_file_line_and_replacement(self):
        self.assertEqual(self.check("# Plan", "Close as D2 says.", "As picked in D2b."),
                         (1, ["docs/plan.md:2  cites D2, which D3 superseded",
                              "docs/plan.md:3  cites D2, which D3 superseded"]))
        self.assertEqual(self.check("Close as D1 says."),
                         (1, ["docs/plan.md:1  cites D1, which D2 superseded; D3 now stands in its place"]))
        self.assertEqual(self.check("Ask D6."), (1, ["docs/plan.md:1  cites D6, which D7 replaced"]))

    def test_decisions_in_force_follow_ups_and_other_words_pass(self):
        code, out = self.check("D3, D5 and D7 hold.", "D2.1 is a follow-up of D3.", "ID2 and D2nd are not D99.",
                               "D2_old is a file.")
        self.assertEqual((code, out), (0, ["ok: no document under docs cites a superseded decision"]))

    def test_a_line_that_names_the_replacement_is_history(self):
        self.assertEqual(self.check("D3 replaced D2.", "D2 replaced D1.", "D3 ended D1.", "D7 rewords D6."),
                         (1, ["docs/plan.md:2  cites D2, which D3 superseded"]))

    def test_a_decision_superseded_in_part_is_listed_and_fails_nothing(self):
        self.assertEqual(self.check("Close as D4 says.", "D4, but D5 for the hour."),
                         (0, ["docs/plan.md:1  cites D4, which D5 superseded in part: the closing hour"]))

    def test_rendered_pages_and_notes_files_are_left_out(self):
        self.ok("render")
        self.ok("notes", "D1")
        self.run_cli("render", "--notes")
        self.ok("render", "--out", str(self.docs / "copy.md"))
        folder = str(self.ledger.parent)
        self.assertEqual(self.run_cli("check", "--docs", folder).out,
                         f"ok: no document under {folder} cites a superseded decision\n")
        self.assertEqual(self.check("Fine."), (0, ["ok: no document under docs cites a superseded decision"]))

    def test_one_file_can_be_checked_and_a_missing_path_is_refused(self):
        self.assertEqual(self.check("D2", name="one.txt", docs="docs/one.txt")[0], 1)
        self.refused(self.run_cli("check", "--docs", "gone"), "gone")

    def test_records_that_contradict_each_other_are_refused_before_documents_are_read(self):
        record = self.ledger.with_suffix("") / "D5.json"
        saved = json.loads(record.read_text())
        saved["ask"]["supersedes_part"] = [{"id": "D99", "part": "the hour"}]
        record.write_text(json.dumps(saved))
        (self.docs / "plan.md").write_text("Close as D1 says.\n")
        self.refused(self.run_cli("check", "--docs", "docs"), "D99, which has no record")

    def test_a_version_7_ledger_is_checked_too(self):
        entries = [answered(1, "Which hour?"), answered(2, "Which hour now?")]
        entries[0]["supersededBy"] = {"by": "D2", "at": AT, "reason": ""}
        self.fresh("seven")
        self.write_ledger({"schemaVersion": 7, "published": None, "notesPublished": None, "links": [], "nextId": 3,
                           "entries": entries})
        self.assertEqual(self.check("Close as D1 says."), (1, ["docs/plan.md:1  cites D1, which D2 superseded"]))


class StillResting(LookupTest):
    def setUp(self):
        super().setUp()
        self.ledger = self.work / ".nthplusio-skills" / "decisions.json"
        for question in ("Which hour?", "Which format?"):
            self.settle(self.add(question))
        (self.work / "docs").mkdir()
        (self.work / "docs" / "plan.md").write_text("Close as D1 says.\nD3, then D4, replaced D1.\n")
        self.ok("consequence", "D2", "--kind", "work", "--what", "Change the export that D1 describes")

    def settle(self, ident, *args):
        self.ok("shown", ident, "--where", "reply")
        return self.ok("answer", ident, "--ruling", "a", *args).out

    def test_answer_lists_what_still_rests_on_the_decision_it_supersedes(self):
        out = self.settle(self.add("Which hour now?"), "--supersedes", "D1")
        self.assertEqual(out.splitlines()[1:], [
            "Still resting on D1:", "  docs/plan.md:1 cites D1",
            '  D2.1 "Change the export that D1 describes" is open'])

    def test_supersede_lists_it_too_and_says_nothing_when_nothing_rests(self):
        self.settle(self.add("Which hour now?"))
        self.assertIn("  docs/plan.md:1 cites D1", self.ok("supersede", "D1", "--by", "D3").out.splitlines())
        self.settle(self.add("Which hour at last?"))
        self.assertEqual(self.ok("supersede", "D3", "--by", "D4").out, "D3 superseded by D4\n")


if __name__ == "__main__":
    unittest.main()
