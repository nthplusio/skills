"""The lookups: find, show, trace, for-task and link-candidates answer from the ledger without printing all of it."""

import json
import re
import unittest

import test_record_files as records

base, DECISIONS = records.base, records.DECISIONS
LOOKUPS = (("find", "export"), ("find", "--tag", "export"), ("show", "D1"), ("trace", "D1"),
           ("for-task", "release/cut"))
AT = "2026-12-14T16:00:00+00:00"


def answered(number, question, blocks=()):
    """An answered ask as a version 7 ledger holds it."""
    return {"id": f"D{number}", "kind": "ask", "question": question, "recommendation": "(a) Keep it.",
            "why": "The owner asked.", "now": "Nothing has started.", "example": "", "options": ["Keep it.", "Drop it."],
            "steps": [], "ifWait": "", "tradeoff": "", "blocks": list(blocks), "after": [], "determination": None,
            "consequences": [], "supersededBy": None, "legacy": False, "status": "answered",
            "ruling": {"text": "a", "at": AT, "where": "message"}, "withdrawn": None,
            "shown": {"at": AT, "where": "reply"}, "added": AT}


class LookupTest(records.RecordsTest):
    def ledger_of(self, entries, tags=None, parts=None):
        """A version 8 ledger of these entries, with each id's tags and the parts it replaces."""
        self.write_ledger({"schemaVersion": 7, "published": None, "notesPublished": None, "links": [],
                           "nextId": len(entries) + 1, "entries": entries})
        self.lay_out()
        ledger = DECISIONS.load(self.ledger)
        for ident, detail in ledger.details.items():
            detail["tags"] = (tags or {}).get(ident, [])
            detail["supersedes_part"] = [{"id": old, "part": part} for old, part in (parts or {}).get(ident, [])]
        DECISIONS.save(self.ledger, ledger)

    def plan(self, run, **fields):
        folder = self.ledger.parent.parent / ".orchestrate" / run
        folder.mkdir(parents=True)
        (folder / "plan.json").write_text(json.dumps({"rootSlug": "release", "tasks": [{"name": "cut"}], **fields}))

    def ids(self, output):
        return re.findall(r"^(D\d+)\b", output, re.M)


class AtNineHundred(LookupTest):
    """900 decisions: every one about the export and tagged so, all blocking one task, and D1 replaced in part by
    each of the rest."""

    def setUp(self):
        super().setUp()
        entries = [answered(n, f"Should the export keep column {n}?", ["release/cut"]) for n in range(1, 901)]
        self.ledger_of(entries, tags={f"D{n}": ["export"] for n in range(1, 901)},
                       parts={f"D{n}": [("D1", f"column {n}")] for n in range(2, 901)})

    def test_every_lookup_stays_within_its_cap_and_counts_what_it_left_out(self):
        for command in LOOKUPS:
            with self.subTest(command=command):
                short, whole = self.ok(*command).out, self.ok(*command, "--full").out
                self.assertLessEqual(len(short), 4000)
                self.assertIn("not shown", short.splitlines()[-1].lower())
                self.assertNotIn("not shown", whole.lower())

    def test_the_count_and_what_is_printed_add_up_to_every_match(self):
        for command in (("find", "export"), ("find", "--tag", "export"), ("for-task", "release/cut")):
            with self.subTest(command=command):
                out = self.ok(*command).out
                left = int(re.search(r"(\d+) more", out.splitlines()[-1])[1])
                self.assertEqual(len(self.ids(out)) + left, 900)
                self.assertEqual(sorted(self.ids(self.ok(*command, "--full").out), key=DECISIONS.number),
                                 [f"D{n}" for n in range(1, 901)])
        out = self.ok("trace", "D1").out
        printed = len(re.findall(r"^  D\d+ \(", out, re.M))
        self.assertEqual(printed + int(re.search(r"(\d+) more links", out)[1]), 899)

    def test_max_raises_the_cap(self):
        out = self.ok("find", "export", "--max", "9000").out
        self.assertGreater(len(out), 4000)
        self.assertLessEqual(len(out), 9000)


class Remainders(LookupTest):
    """D2 replaced the hour that D1 gave, and later rulings changed D1 further."""

    def trace(self, parts, superseded=None):
        entries = [answered(n, f"Which hour does report {n} close?") for n in range(1, 4)]
        if superseded:
            entries[0]["supersededBy"] = {"by": superseded, "at": AT, "reason": ""}
        self.fresh(f"{len(parts)}-{superseded}")
        self.ledger_of(entries, parts=parts)
        return self.ok("trace", "D2").out

    def test_the_rest_stands_only_while_nothing_later_replaced_it(self):
        hour, day = [("D1", "the hour")], [("D1", "the day")]
        self.assertIn("The rest stands; D1 reads: Keep it.", self.trace({"D2": hour}))
        whole = self.trace({"D2": hour}, superseded="D3")
        self.assertNotIn("stands", whole)
        self.assertIn("D3 has since superseded all of D1", whole)
        part = self.trace({"D2": hour, "D3": day})
        self.assertIn("The rest stands except what D3 replaced; D1 reads: ", part)

class Lookups(LookupTest):
    def setUp(self):
        super().setUp()
        entries = [answered(1, "Which hour do the reports close?"), answered(2, "Which format do the reports use?"),
                   answered(3, "Which hour do late orders close?"), answered(4, "Is the format CSV?")]
        entries[3].update(status="open", ruling=None, blocks=["release/cut"])
        entries[1]["supersededBy"] = {"by": "D3", "at": AT, "reason": ""}
        self.ledger_of(entries, tags={"D1": ["reports"], "D2": ["reports"], "D3": ["orders"], "D4": ["format"]},
                       parts={"D3": [("D1", "the closing hour")]})

    def test_find_lists_what_is_in_force_and_counts_the_rest(self):
        out = self.ok("find", "format", "close").out
        self.assertEqual(self.ids(out), ["D3", "D1"])
        self.assertIn("[partly superseded by D3]", out)
        self.assertIn("Holds: Keep it.", out)
        self.assertEqual(out.splitlines()[-1], "Not shown: 1 open, 1 closed or superseded (--all).")
        every = self.ok("find", "format", "close", "--all").out
        self.assertEqual(sorted(self.ids(every)), ["D1", "D2", "D3", "D4"])
        self.assertIn("D2 [superseded by D3]", every)
        self.assertIn("D4 [open]", every)

    def test_find_by_tag_leaves_the_superseded_out_unless_all_are_asked_for(self):
        out = self.ok("find", "--tag", "reports").out
        self.assertEqual((self.ids(out), out.splitlines()[-1]),
                         (["D1"], "Not shown: 1 closed or superseded (--all)."))
        self.assertEqual(sorted(self.ids(self.ok("find", "--tag", "reports", "--all").out)), ["D1", "D2"])

    def test_find_needs_words_or_a_tag(self):
        self.refused(self.run_cli("find"), "--tag")

    def test_trace_names_the_replaced_part_and_the_whole_replacement(self):
        part = self.ok("trace", "D1").out
        self.assertIn("D1  in force, partly superseded by D3\n", part)
        self.assertIn("D3 (2026-12-14) supersedes: the closing hour. Holds: Keep it.", part)
        whole = self.ok("trace", "D2").out
        self.assertIn("D2  superseded by D3\n", whole)
        self.assertIn("D3 (2026-12-14) supersedes it. Holds: Keep it.", whole)
        later = self.ok("trace", "D3").out
        self.assertIn("superseded part of D1: the closing hour.", later)
        self.assertIn("superseded all of D2.", later)

    def test_a_long_heading_is_cut_to_the_cap_and_the_count_is_kept(self):
        long = "Which hour do the " + "consolidated-quarterly-report-" * 9 + "exports close?"
        entries = [answered(1, long, ["release/cut"]), answered(2, long)]
        entries[0]["supersededBy"] = {"by": "D2", "at": AT, "reason": ""}
        self.fresh("long")
        self.ledger_of(entries, tags={"D1": ["exports"], "D2": ["exports"]})
        for command, left in ((("trace", "D1"), "1 more links not shown"), (("trace", "D2"), "1 more links not shown"),
                              (("find", "exports"), "Not shown: 1 more"), (("for-task", "release/cut"), "2 more")):
            with self.subTest(command=command):
                out = self.ok(*command, "--max", "200").out
                self.assertLessEqual(len(out), 200)
                self.assertIn(left, out.splitlines()[-1])

    def test_show_prints_no_more_than_the_cap_asked_for(self):
        for cap in (1, 50, 60, 120, 200, 260):
            with self.subTest(cap=cap):
                done = self.run_cli("show", "D1", "--max", str(cap))
                if done.code:
                    self.refused(done, "--max")
                else:
                    self.assertLessEqual(len(done.out), cap)

    def test_show_gives_the_ruling_the_links_and_the_card_and_full_adds_the_notes(self):
        notes = self.ledger.with_suffix("") / "D1.md"
        notes.write_text("Evidence kept here.\n")
        out = self.ok("show", "D1").out
        self.assertIn('Ruled 2026-12-14 (message): "a"', out)
        self.assertIn("D3 supersedes part of it: the closing hour", out)
        self.ok("render")
        self.assertIn(self.ok("card", "D1").out.rstrip(), out)
        self.assertNotIn("Evidence kept here.", out)
        self.assertIn("Evidence kept here.", self.ok("show", "D1", "--full").out)
        cut = self.ok("show", "D1", "--max", "200").out
        self.assertLessEqual(len(cut), 200)
        self.assertRegex(cut.splitlines()[-1], r"\d+ more characters not shown")

    def test_for_task_gives_blockers_the_plan_and_what_shares_their_tags(self):
        self.plan("release-run", decisionIds=["D2"], decisionRoutes=[{"topic": "x", "after": ["D99"]}])
        out = self.ok("for-task", "release-run/cut").out
        self.assertEqual(self.ids(out), ["D4", "D2", "D3", "D1"])
        for line in ("D4 [open] (blocks it)", "D2 [superseded by D3] (in the plan)", "D3 (replaces D2)", "D1 [partly superseded by D3] (tag reports)",
                     "The plan lists 1 id the ledger does not hold: D99"):
            self.assertIn(line, out)
        self.plan("other", decisionIds=["D3"], rootSlug="other")
        self.assertEqual(self.ids(self.ok("for-task", "other/cut").out), ["D3"])
        self.assertIn("No plan.json", self.ok("for-task", "gone/cut").out)
        self.plan("part", decisionIds=["D1"], rootSlug="part")  # D3 shares no tag with the decision it replaces in part
        out = self.ok("for-task", "part/cut").out
        self.assertEqual(self.ids(out), ["D1", "D3"])
        self.assertIn("D3 (replaces part of D1: the closing hour)", out)

    def test_link_candidates_are_what_is_cited_and_the_three_closest_by_words(self):
        entries = [answered(1, "Which paint goes on the shed?"), answered(2, "Which delimiter splits the export columns?"),
                   answered(3, "Which header names the export columns?"), answered(4, "Which order sorts the export columns?"),
                   answered(5, "Who buys lunch on Friday?"),
                   answered(6, "Which encoding do the export columns take, given D1?")]
        self.fresh("links")
        self.ledger_of(entries)
        out = self.ok("link-candidates", "D6").out
        self.assertEqual(sorted(self.ids(out)), ["D1", "D2", "D3", "D4"])
        self.assertIn("D1 (cited)", out)

    def test_a_version_7_ledger_answers_too(self):
        self.fresh("seven")
        self.write_ledger({"schemaVersion": 7, "published": None, "notesPublished": None, "links": [], "nextId": 2,
                           "entries": [answered(1, "Which hour do the reports close?", ["release/cut"])]})
        for command in (("find", "reports"), ("show", "D1"), ("trace", "D1"), ("for-task", "release/cut")):
            with self.subTest(command=command):
                self.assertIn("Holds: Keep it.", self.ok(*command).out)
        self.assertIn("holds no tags", self.ok("find", "--tag", "reports").out)


if __name__ == "__main__":
    unittest.main()
