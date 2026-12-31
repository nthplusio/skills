"""Decisions written on a form: what submit refuses, what each ledger version keeps, and what an answer records."""

import copy
import json
import unittest

import test_decisions as base
from test_record_files import DECISIONS, RecordsTest

CHOICE = {
    "template": "choice",
    "question": "Backfill the existing orders before the release, or ship with new orders only?",
    "why": "Finance asked for a tax region on every order.",
    "now": "Only new orders fill the column.",
    "options": [
        {"text": "Backfill first", "then": "The release moves to Monday."},
        {"text": "Ship now and backfill next week.", "then": "Reports are incomplete for a week.",
         "recommended": {"because": "The release stays on date.", "gives_up": "One week of complete reports."}},
        {"text": "Never backfill.", "then": "Older orders cannot be filed."}]}
FILLED = {
    "choice": CHOICE,
    "approval": {"template": "approval", "question": "Delete the staging copy?", "why": "It costs money every day.",
                 "now": "Nobody has read it since May.", "no_recommendation": "Only you know whether an audit needs it.",
                 "options": [{"text": "Delete it."}, {"text": "Hold."}]},
    "action": {"template": "action", "question": "Will you sign in to staging?", "why": "The migration test needs it.",
               "now": "The test is ready.", "steps": ["Open staging and sign in."], "if_wait": "The test waits.",
               "recommended": {"because": "Sign in today, so the test runs tonight."}},
    "direction": {"template": "direction", "words": "Close the books at 20:00 from now on.\n", "where": "message 9",
                  "holds": "Reports close at 20:00."},
    "decided": {"template": "decided", "decided": "Keep the cache for a day.", "by": "the build agent",
                "why": "The reports rarely change.", "undo": "set the cache time to zero"},
}
# For each template, a part it requires and the words that name it when it is missing.
REQUIRED = {"choice": ("now", "now is missing"), "approval": ("options", "exactly two options"),
            "action": ("if_wait", "if_wait is missing"), "direction": ("holds", "holds is missing"),
            "decided": ("undo", "undo is missing")}


class FormsTest(RecordsTest):
    def submit(self, form, *args):
        return self.run_cli("submit", "-", *args, stdin=json.dumps(form).encode())

    def saved(self, form, *args):
        done = self.submit(form, *args)
        self.assertEqual(done.code, 0, done.err)
        return done.out.strip()

    def choice(self, **changes):
        return {**copy.deepcopy(CHOICE), **changes}

    def start(self, version):
        """A ledger that holds one decision in force, D1, at this version."""
        self.fresh(f"version-{version}")
        self.saved(FILLED["direction"])
        if version == 8:
            self.ok("migrate")

    def record(self, ident):
        return json.loads((self.ledger.with_suffix("") / f"{ident}.json").read_text(encoding="utf-8"))

    def card(self, ident):
        return self.ok("card", ident).out

    def answer(self, ident, words, *args):
        self.ok("shown", ident, "--where", "reply 1")
        return self.ok("answer", ident, "--ruling", words, *args).out


class Checks(FormsTest):
    def test_every_fault_is_named_at_once_and_nothing_is_saved(self):
        flag = {"because": "It is safest."}
        two, no_then = self.choice(), self.choice()
        two["options"][0]["recommended"] = flag
        del no_then["options"][2]["then"]
        one = self.choice(options=self.choice()["options"][1:2])
        several = copy.deepcopy(two)
        del several["options"][2]["then"]
        several.update(why="Finance prefers (b).", now="", question="Backfill the orders.", colour="red")
        alone = self.choice(options=[{"text": "Backfill first."}])
        both, none, over = "options[0] and options[1] are both recommended", 'options[2] has no "then"', "two or more options"
        for version in (7, 8):
            self.start(version)
            before = self.files()
            for form, needles in ((two, [both]), (no_then, [none]), (one, [over]),
                                  (several, ["6 faults", both, none, "why names an option by its letter, (b)",
                                             "now is missing", "question mark", "no field colour"]),
                                  (alone, ["3 faults", over, 'options[0] has no "then"', "nothing is recommended"]),
                                  (self.choice(why="It matters. " * 25), ["why is 50 words", "gives it 40"]),
                                  (self.choice(after=["D7"], options="first"), ["after D7 names no entry", "options must be a list"])):
                with self.subTest(version=version, needles=needles):
                    self.refused(self.submit(form), "nothing was saved", *needles)
                    self.assertEqual(self.files(), before)

    def test_each_template_has_a_form_that_saves_once_filled_and_names_a_missing_part(self):
        for version in (7, 8):
            self.start(version)
            for template, filled in FILLED.items():
                with self.subTest(version=version, template=template):
                    form = json.loads(self.ok("new", "--template", template).out)
                    self.assertLessEqual(filled.keys(), form.keys())
                    before = self.files()
                    self.assertEqual(self.submit(form).code, 1)  # a hint is not an answer
                    field, needle = REQUIRED[template]
                    form.update(filled)  # the hints of the optional fields stay in
                    self.refused(self.submit({**form, field: form[field][:1] if field == "options" else ""}), needle)
                    self.assertEqual(self.files(), before)
                    ident = self.saved(form)
                    self.assertNotIn("<", self.card(ident))
            self.ok("check")

    def test_letters_are_refused_only_where_they_can_mean_an_option(self):
        self.start(8)
        for text, named in (("Take option b.", True), ("D4b settled it.", True), ("Then (C) follows.", True),
                            ("Option a customer picks.", False), ("Each file(s) moves.", False), ("Plan (x) is old.", False)):
            with self.subTest(text=text):
                done = self.submit(self.choice(why=text))
                self.assertEqual((done.code, "by its letter" in done.err), (int(named), named), done.err)


class Version8(FormsTest):
    def setUp(self):
        super().setUp()
        self.start(8)

    def test_the_card_prints_the_flagged_option_and_follows_its_text(self):
        form = self.choice(tags=["release"], example="Order 88231")
        form["options"][0]["in_example"] = "Counts under Ohio on day one."
        self.assertEqual(self.saved(form), "D2")
        self.assertIn("**Recommendation:** (b) Ship now and backfill next week. The release stays on date.\n", self.card("D2"))
        self.assertIn("(b) Ship now and backfill next week. Reports are incomplete for a week.\n", self.card("D2"))
        self.assertIn("**Example:** Order 88231. (a) Counts under Ohio on day one.\n", self.card("D2"))
        self.assertNotIn("(b)", json.dumps(self.record("D2")))
        self.assertEqual(self.changed("edit", "D2", "--block", "demo/ship"), ["D2.json"])
        written = json.loads(self.ok("new", "--from", "D2").out)
        self.assertEqual((written["options"], written["blocks"], written["tags"]), (form["options"], ["demo/ship"], ["release"]))
        written["options"][1]["text"] = "Ship on Friday."
        self.refused(self.run_cli("edit", "D2", "--why", "It moved."), "new --from D2", "--edit D2")
        self.saved(written, "--edit", "D2")
        self.assertIn("**Recommendation:** (b) Ship on Friday. The release stays on date.\n", self.card("D2"))
        self.ok("shown", "D2", "--where", "reply 1")
        self.refused(self.submit(written, "--edit", "D2"), "--replace D2")
        written["options"][1]["text"] = "Ship on Monday."
        self.assertEqual(self.saved(written, "--replace", "D2"), "D3")
        self.assertIn("Replaces D2.", self.card("D3"))

    def test_an_answer_stores_the_option_and_what_holds(self):
        for words, flags, choice in (("D{n}b", (), 1), ("Option (c), please", (), 2), ("D{n}: a, but not today", (), 0),
                                     ("Never backfill.", (), 2), ("All recommended", ("--choice", "b"), 1),
                                     ("Do this quarter first.", (), None), ("not D{n}b", (), None), ("{n}c, 99a", (), 2),
                                     ("In {n} b", (), None), ("D{n} a better day?", (), None)):
            with self.subTest(words=words):
                ident = self.saved(self.choice())
                said = self.answer(ident, words.format(n=ident[1:]), *flags)
                record = self.record(ident)
                self.assertEqual(record["ruling"]["words"], words.format(n=ident[1:]))
                self.assertEqual((record["ruling"].get("choice"), record.get("holds")),
                                 (choice, None if choice is None else CHOICE["options"][choice]["text"]))
                self.assertEqual("name no option" in said, choice is None)
                found = DECISIONS.details(DECISIONS.load(self.ledger), ident)
                self.assertEqual((found["choice"], found["holds"], found["options"][2]),
                                 (choice, record.get("holds"), CHOICE["options"][2]))
        ident = self.saved(self.choice())
        self.ok("shown", ident, "--where", "reply 1")
        before = self.files()
        for given in ("b", "z"):
            self.refused(self.run_cli("answer", ident, "--source", "owner", "--where", "message 2", "--ruling",
                                      f"{ident}a", "--choice", given), "nothing was saved", f"--choice {given}")
        self.assertEqual(self.files(), before)

    def test_an_answer_supersedes_part_of_a_decision_that_stays_in_force(self):
        self.saved(self.choice())
        self.ok("shown", "D2", "--where", "reply 1")
        before = self.files()
        answer = ("answer", "D2", "--source", "owner", "--where", "message 2", "--ruling", "D2b", "--supersedes-part")
        for link, needle in ((("D1",), "--supersedes-part"), (("D1", " "), "names the part"), (("D2", "it"), "itself"),
                             (("D9", "it"), "no entry D9")):
            self.refused(self.run_cli(*answer, *link), needle)
            self.assertEqual(self.files(), before)
        self.assertEqual(self.changed(*answer[:2], *answer[6:], "D1", "the closing time"), ["D2.json"])
        self.assertEqual(self.record("D2")["ask"]["supersedes_part"], [{"id": "D1", "part": "the closing time"}])
        self.assertEqual(DECISIONS.in_force(DECISIONS.load(self.ledger)["entries"][0]), "ruling")

    def test_what_a_form_says_it_supersedes_takes_effect_with_the_ruling(self):
        self.saved(FILLED["decided"])
        self.refused(self.submit(self.choice(supersedes=["D1", "D9"], supersedes_part=[{"id": "D1", "part": "the hour"}])),
                     "no entry D9", "both whole and in part")
        self.saved(self.choice(supersedes=["D2"], supersedes_part=[{"id": "D1", "part": "the hour"}]))
        self.assertEqual(self.record("D2")["status"], "standing")
        self.answer("D3", "D3b")
        self.assertEqual((self.record("D2")["supersededBy"]["by"], self.record("D1").get("supersededBy")), ("D3", None))
        self.assertEqual(self.record("D3")["ask"]["supersedes"], ["D2"])
        self.saved({**FILLED["direction"], "supersedes": ["D1"]})
        self.assertEqual(self.record("D1")["supersededBy"]["by"], "D4")
        self.assertEqual(self.record("D4")["ruling"]["words"], FILLED["direction"]["words"])


class Version7(FormsTest):
    def test_a_choice_is_stored_in_todays_shape(self):
        self.start(7)
        self.saved(self.choice())
        entry = self.entry("D2")
        self.assertEqual(entry["options"], ["Backfill first. The release moves to Monday.",
                                            "Ship now and backfill next week. Reports are incomplete for a week.",
                                            "Never backfill. Older orders cannot be filed."])
        self.assertEqual(entry["recommendation"], "(b) Ship now and backfill next week. Reports are incomplete for a "
                                                  "week. The release stays on date.")
        self.assertEqual((self.data()["schemaVersion"], self.records()), (7, {}))
        added = self.entry(self.add())
        self.assertEqual(entry.keys(), added.keys())
        example = self.choice(example="Order 88231.")
        example["options"][0]["in_example"] = "Counted on day one."
        before = self.files()
        for form, field in ((self.choice(tags=["release"]), "tags"), (example, "in_example"),
                            (self.choice(supersedes_part=[{"id": "D1", "part": "the hour"}]), "supersedes_part"),
                            (self.choice(supersedes=["D1"]), "--supersedes")):
            with self.subTest(field=field):
                self.refused(self.submit(form), field, "migrate")
        self.ok("shown", "D2", "--where", "reply 1")
        before = self.files()
        for flags in (("--choice", "b"), ("--supersedes-part", "D1", "the hour")):
            self.refused(self.run_cli("answer", "D2", "--source", "owner", "--where", "message 2", "--ruling", "D2b", *flags),
                         flags[0], "migrate")
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()
