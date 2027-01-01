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
REQUIRED = {"choice": ("now", "now is missing"), "approval": ("options", "two or more options"),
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
        base.shutil.rmtree(self.ledger.parent, ignore_errors=True)  # a second start keeps no earlier record
        self.write_ledger(DECISIONS.empty())  # an existing ledger, which only migrate moves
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

    def replied(self, ident, words, *args):
        return self.run_cli("answer", ident, "--source", "owner", "--where", "message 2", "--ruling", words, *args)

    def force(self, ident="D2"):
        return DECISIONS.in_force(DECISIONS.find(DECISIONS.load(self.ledger), ident, self.ledger))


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

    def test_the_reason_has_its_own_cap_beside_a_recommended_option_at_its_cap(self):
        long = self.choice()
        long["options"][1].update(text=base.sentence(20), then=base.sentence(10),
                                  recommended={"because": base.sentence(25)})
        over = copy.deepcopy(long)
        over["options"][1]["recommended"]["because"] = base.sentence(26)
        # A card saved earlier with a short option and a longer reason, within the recommendation's 35 words.
        earlier = self.choice(options=[{"text": "Ship.", "then": "Done.", "recommended": {"because": "Seeded."}},
                                       {"text": "Hold.", "then": "Done."}])
        for version in (7, 8):
            with self.subTest(version=version):
                self.start(version)
                self.refused(self.submit(over), "because is 26 words and a card gives it 25")
                self.assertEqual(self.saved(long), "D2")
                self.saved(earlier)
                path = self.ledger if version == 7 else self.ledger.with_suffix("") / "D3.json"
                reason = base.sentence(30)
                path.write_text(path.read_text().replace("Seeded.", reason))
                self.ok("render")
                # A version 8 record holds the reason alone, which the card prints as a sentence.
                self.assertIn(f" {reason if version == 7 else reason.capitalize()}\n", self.card("D3"))
                self.assertNotIn("would refuse", self.ok("check").out)

    def test_an_option_carries_only_a_grant_its_own_text_names(self):
        self.start(8)

        def form(text="Push release/2 to the shared remote.", **grant):
            return {**FILLED["approval"], "options": [
                {"text": text, "grant": {"action": "push", "target": "release/2", **grant}}, {"text": "Hold."}]}

        for changed, why in ((form(action="deploy"), "options[0].grant.action must be one of"),
                             (form(action="*"), "options[0].grant.action must be one of"),
                             (form(action="transfer"), "options[0].grant.action must be one of"),
                             (form(recipient="lead-2"), "options[0].grant.recipient is not a known field"),
                             (form(target=""), "options[0].grant.target is required"),
                             (form(target="release/2 main"), "options[0].grant.target must be one name"),
                             (form(target="main"), "options[0].grant.target is main"),
                             (form(target="*", text="Push * now."), "options[0].grant.target must be one name"),
                             (form(target="release/*", text="Push release/* now."), "options[0].grant.target must be one name"),
                             (form(target="release/?", text="Push release/? now."), "options[0].grant.target must be one name"),
                             (form(target="release"), "options[0].grant.target is release"),
                             (form(target="release/2", text="Push release/2.1 now."), "options[0].grant.target is release/2"),
                             (form(until="tomorrow"), "options[0].grant.until must be a time"),
                             (form(until="2026-01-01T00:00:00Z"), "options[0].grant.until has passed")):
            with self.subTest(changed["options"][0]):
                before = self.ledger.with_suffix("").stat().st_mtime_ns
                self.refused(self.submit(changed), why)
                self.assertEqual(self.ledger.with_suffix("").stat().st_mtime_ns, before)
        plain = self.saved(form())
        self.assertIn("(a) Push release/2 to the shared remote. Allows push on `release/2` until you revoke it.\n", self.card(plain))
        dated = self.saved(form(text='Push "release/2".', until="2999-01-01T00:00:00Z"))
        self.assertIn("Allows push on `release/2` until 2999-01-01T00:00:00Z.\n", self.card(dated))
        self.assertEqual(json.loads(self.ok("new", "--from", dated).out)["options"][0]["grant"],
                         {"action": "push", "target": "release/2", "until": "2999-01-01T00:00:00Z"})

    def test_a_version_7_ledger_takes_no_grant(self):
        self.start(7)
        form = {**FILLED["approval"], "options": [{"text": "Delete old.", "grant": {"action": "delete", "target": "old"}},
                                                  {"text": "Hold."}]}
        self.refused(self.submit(form), "no place for grant; run migrate first")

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
        self.refused(self.run_cli("edit", "D2", "--why", "It moved."), "--why")
        self.sent(written, "edit", "D2")
        self.assertIn("**Recommendation:** (b) Ship on Friday. The release stays on date.\n", self.card("D2"))
        self.ok("shown", "D2", "--where", "reply 1")
        self.refused(self.send(written, "edit", "D2"), "replace D2")
        written["options"][1]["text"] = "Ship on Monday."
        self.assertEqual(self.sent(written, "replace", "D2"), "D3")
        self.assertIn("Replaces D2.", self.card("D3"))

    def test_an_answer_stores_the_option_and_what_holds(self):
        for words, flags, choice in (("D{n}b", (), 1), ("b", (), 1), ("(b)", (), 1),
                                     ("option b", (), 1), ("Yes, D{n}: b please.", (), 1),
                                     ("Option (c), please", (), 2), ("Never backfill.", (), 2),
                                     ("D{n}a. Backfill first.", (), 0), ("All recommended", (), 1),
                                     ("All recommended", ("--choice", "b"), 1), ("{n}c, 99a", (), 2),
                                     ("1 and {n} both c", (), 2), ("Confirm {n}a", (), 0)):
            with self.subTest(words=words):
                ident = self.saved(self.choice())
                said = words.format(n=ident[1:])
                self.answer(ident, said, *flags)
                record = self.record(ident)
                self.assertEqual((record["ruling"]["words"], record["ruling"]["choice"], record["holds"], self.force(ident)),
                                 (said, choice, CHOICE["options"][choice]["text"], "ruling"))
                found = DECISIONS.details(DECISIONS.load(self.ledger), ident)
                self.assertEqual((found["choice"], found["holds"], found["options"][2]),
                                 (choice, record["holds"], CHOICE["options"][2]))
        ident = self.saved(self.choice())
        self.ok("shown", ident, "--where", "reply 1")
        before = self.files()
        for given in ("b", "z"):
            self.refused(self.replied(ident, f"{ident}a", "--choice", given), "nothing was saved", f"--choice {given}")
        self.assertEqual(self.files(), before)

    def test_words_that_do_not_only_pick_one_option_wait_for_the_leads_reading(self):
        for words in ("b: no. c: yes.", "(a) or (b), you choose", "A; actually no, wait for the vendor.",
                      "option b or c", "a, no - b", "a. b. c. All three, in that order.", "D{n}: a, but not today",
                      "b, then tell the team", "b?", "Do this quarter first.", "not D{n}b", "In {n} b",
                      "D{n} a better day?", "D{n}a, D{n}b"):
            with self.subTest(words=words):
                ident = self.saved(self.choice())
                said = words.format(n=ident[1:])
                self.ok("shown", ident, "--where", "reply 1")
                before = self.files()
                for flags in ((), ("--holds", "Never backfill.")):
                    self.refused(self.replied(ident, said, *flags), "nothing was saved", "--choice LETTER",
                                 "--choice other", "--holds")
                self.assertEqual(self.files(), before)
                done = self.replied(ident, said, "--choice", "c", "--holds", "Never backfill.")
                self.assertEqual(done.code, 0, done.err)
                self.assertIn("To confirm.", done.out)
                record = self.record(ident)
                self.assertEqual((record["ruling"]["words"], record["ruling"]["choice"], record["holds"],
                                  self.force(ident)), (said, 2, "Never backfill.", None))

    def test_a_vetoed_reading_drops_the_option_it_chose(self):
        ident = self.saved(self.choice())
        self.answer(ident, "a or c, you pick", "--choice", "c")
        self.assertEqual(self.run_cli("answer", ident, "--holds", "Never backfill.").code, 0)
        self.assertEqual(self.record(ident)["ruling"]["choice"], 2)
        self.ok("veto", ident, "--words", "No.")
        self.assertNotIn("choice", self.record(ident)["ruling"])

    def test_an_answer_supersedes_part_of_a_decision_that_stays_in_force(self):
        self.saved(self.choice())
        self.ok("shown", "D2", "--where", "reply 1")
        before = self.files()
        answer = ("answer", "D2", "--source", "owner", "--where", "message 2", "--ruling", "D2b", "--supersedes-part")
        for link, needle in ((("D1",), "--supersedes-part"), (("D1", " "), "names the part"), (("D2", "it"), "itself"),
                             (("D9", "it"), "no entry D9"), (("D1", "--at=2026-12-14T09:00:00+00:00"), "--supersedes-part"),
                             (("D1", "--words=Ship it now"), "--supersedes-part"), (("D1", "-h"), "--supersedes-part"),
                             (("--at=2026-12-14T09:00:00+00:00", "the hour"), "--supersedes-part")):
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


class NewLedger(FormsTest):
    def test_the_first_submit_starts_at_version_8_and_migrate_still_moves_an_older_one(self):
        self.fresh("new")
        form = self.choice(tags=["release"])
        self.assertIn("tags", json.loads(self.ok("new", "--template", "choice").out))
        self.assertEqual(self.saved(form), "D1")
        self.assertEqual((self.data()["schemaVersion"], self.record("D1")["tags"]), (8, ["release"]))
        self.assertIn("Ship now", self.card("D1"))
        self.ok("check")
        self.assertIn("already version 8", self.ok("migrate").out)
        self.start(7)
        self.assertEqual((self.data()["schemaVersion"], self.records()), (7, {}))
        self.refused(self.submit(form), "tags", "run migrate first")

    def test_no_command_creates_a_version_7_ledger(self):
        self.fresh("flags")
        for closed in (("--ruling", "Yes."), ("--withdrawn", "Dropped.")):
            self.refused(self.run_cli("import", "--question", "Keep it?", "--at", "2026-11-02T09:00:00-06:00", *closed),
                         "nothing was saved", "new --template", "import FILE")
        self.refused(self.run_cli("migrate"), "no ledger", "to migrate")
        self.assertFalse(self.ledger.exists())
        for name, command in (("linked", ("link", "Archive", "https://example.test/archive")),
                              ("published", ("publish", "https://example.test/decisions")),
                              ("notes", ("publish-notes", "https://example.test/notes"))):
            with self.subTest(first=name):
                self.fresh(name)
                self.ok(*command)
                self.assertEqual(self.data()["schemaVersion"], 8)
                self.assertNotIn("entries", self.data())
                self.assertEqual(self.saved(self.choice(tags=["release"])), "D1")
                self.ok("check")


class Imported(FormsTest):
    """A decision closed before the ledger held it, on a version 8 ledger: a checked form, its ruling and date."""

    AT = "2026-11-02T09:00:00-06:00"

    def setUp(self):
        super().setUp()
        self.start(8)

    def imported(self, form, *args, at=AT):
        return self.run_cli("import", "-", "--at", at, *args, stdin=json.dumps(form).encode())

    def test_flags_alone_and_an_unfilled_form_save_nothing(self):
        before = self.files()
        for kind in ((), ("--kind", "decided")):
            self.refused(self.run_cli("import", "--question", "Keep it?", "--ruling", "Yes.", "--at", self.AT, *kind),
                         "nothing was saved", "new --template", "import FILE")
        self.refused(self.imported(self.choice(now=""), "--ruling", "b"), "nothing was saved", "now is missing")
        self.refused(self.imported(self.choice()), "--ruling", "--withdrawn")
        self.refused(self.imported(self.choice(), "--ruling", "b", "--question", "Another?"), "--question")
        self.refused(self.imported(self.choice(), "--ruling", "Ship, but later."), "--choice LETTER")
        self.refused(self.imported(FILLED["decided"], "--withdrawn", "Dropped."), "veto")
        self.refused(self.imported(FILLED["direction"], "--ruling", "Yes."), "direction")
        self.refused(self.run_cli("import", "-", stdin=json.dumps(FILLED["direction"]).encode()), "--at")
        self.assertEqual(self.files(), before)

    def test_flags_alone_save_nothing_on_either_version(self):
        for version in (7, 8):
            with self.subTest(version=version):
                self.start(version)
                before = self.files()
                for closed in (("--ruling", "Yes."), ("--withdrawn", "Dropped."), ("--kind", "decided", "--ruling", "No.")):
                    self.refused(self.run_cli("import", "--question", "Keep it?", "--at", self.AT, *closed),
                                 "nothing was saved", "new --template", "import FILE")
                self.assertEqual(self.files(), before)

    def test_a_version_7_ledger_takes_a_closed_decision_on_a_form_and_stays_version_7(self):
        self.start(7)
        for template, args, status, words in (("choice", ("--ruling", "Ship, but later."), "answered", "Ship, but later."),
                                              ("decided", ("--ruling", "No, drop it."), "vetoed", "No, drop it."),
                                              ("choice", ("--withdrawn", "The release moved."), "withdrawn", None)):
            with self.subTest(template=template, status=status):
                done = self.imported(FILLED[template], *args)
                self.assertEqual(done.code, 0, done.err)
                entry = self.entry(done.out.strip())
                self.assertEqual((entry["status"], (entry["ruling"] or {}).get("text"), entry["added"], entry["shown"]),
                                 (status, words, self.AT, None))
        before = self.files()
        self.refused(self.imported(self.choice(why="", now=""), "--ruling", "b"), "nothing was saved",
                     "why is missing", "now is missing")
        for flag, value in (("--choice", "b"), ("--holds", "Ship.")):
            self.refused(self.imported(self.choice(), "--ruling", "b", flag, value), flag, "run migrate first")
        self.assertEqual(self.files(), before)
        self.assertEqual((self.data()["schemaVersion"], self.records()), (7, {}))
        self.ok("check")

    def test_each_kind_of_closed_decision_is_saved_with_its_ruling_in_one_save(self):
        for template, args, status, choice in (("choice", ("--ruling", "b"), "answered", 1),
                                               ("approval", ("--ruling", "a"), "answered", 0),
                                               ("action", ("--ruling", "Done."), "answered", None),
                                               ("decided", ("--ruling", "No, drop it."), "vetoed", None),
                                               ("choice", ("--withdrawn", "The release moved."), "withdrawn", None),
                                               ("direction", (), "answered", None)):
            with self.subTest(template=template, status=status):
                before = self.files()
                done = self.imported(FILLED[template], *args)
                self.assertEqual(done.code, 0, done.err)
                ident = done.out.strip()
                self.assertEqual(sorted(set(self.files()) - set(before)), [f"{ident}.json"])
                record = self.record(ident)
                self.assertEqual((record["template"], record["status"], record["added"], (record["ruling"] or {}).get("choice")),
                                 (template, status, self.AT, choice))
                if template != "direction":
                    self.assertEqual(record["shown"], None)
        self.ok("check")

    def test_the_owners_number_and_what_the_ruling_replaces_are_kept(self):
        done = self.imported(self.choice(supersedes=["D1"]), "--ruling", "Neither, start over.", "--choice", "other",
                             "--holds", "Start over.", "--id", "D19", "--where", "message 4", at="2027-01-05T09:00:00+00:00")
        self.assertEqual(done.code, 0, done.err)
        record = self.record("D19")
        self.assertEqual((record["ruling"]["words"], record["ruling"]["where"], record["holds"], self.force("D19")),
                         ("Neither, start over.", "message 4", "Start over.", None))
        self.assertEqual(self.record("D1")["supersededBy"]["by"], "D19")
        self.refused(self.imported(self.choice(), "--ruling", "b", "--id", "D19"), "D19 is already in the ledger")

    def test_a_version_7_ledger_takes_no_form(self):
        self.start(7)
        before = self.files()
        self.refused(self.imported(self.choice(tags=["release"]), "--ruling", "b"), "tags", "run migrate first")
        self.assertEqual(self.files(), before)


class OwnWords(FormsTest):
    """An answer the owner gave in their own words is in force once they have seen what it holds."""

    WORDS = 'Neither. "This quarter" first,\nthe rest can wait. '
    HOLDS = "Backfill this quarter's orders before the release, e.g. October, and the rest next week."

    def asked(self, version=8, **changes):
        self.start(version)
        self.saved(self.choice(**changes))
        self.ok("shown", "D2", "--where", "reply 1")

    def own(self, *args, holds=HOLDS):
        return self.run_cli("answer", "D2", "--choice", "other", "--words", self.WORDS, "--where", "message 2",
                            *(("--holds", holds) if holds else ()), *args)

    def test_the_words_are_kept_and_the_showing_puts_the_sentence_in_force(self):
        self.asked()
        done = self.own()
        self.assertEqual(done.code, 0, done.err)
        self.assertIn(f'"D2: I read your answer as: {self.HOLDS} Reply \'no\' to correct it."', done.out)
        record = self.record("D2")
        self.assertEqual((record["ruling"]["words"], record["holds"], record["ruling"].get("choice")),
                         (self.WORDS, self.HOLDS, None))
        self.assertIsNone(self.force())
        self.assertIn("to confirm", self.ok("list").out)
        self.assertIn("0 not yet shown, 1 to confirm", self.ok("summary").out)
        self.ok("shown", "D2", "--where", "reply 3")
        self.assertNotIn("to confirm", self.ok("summary").out)
        record = self.record("D2")
        self.assertEqual((record["shown"]["where"], record["reading"]["shown"]["where"], self.force()),
                         ("reply 1", "reply 3", "ruling"))
        self.refused(self.run_cli("answer", "D2", "--holds", "Something else."), "answered once")

    def test_a_veto_keeps_the_words_and_waits_for_a_new_sentence(self):
        self.asked()
        self.own()
        self.ok("shown", "D2", "--where", "reply 3")
        self.ok("veto", "D2", "--words", "No, only Ohio.", "--where", "message 4")
        record = self.record("D2")
        self.assertEqual((record["ruling"]["words"], record.get("holds"), record["reading"]["shown"], self.force()),
                         (self.WORDS, None, None, None))
        self.assertEqual([(v["holds"], v["words"]) for v in record["reading"]["vetoed"]],
                         [(self.HOLDS, "No, only Ohio.")])
        before = self.files()
        self.refused(self.run_cli("shown", "D2", "--where", "reply 5"), "no sentence", "--holds")
        self.refused(self.run_cli("answer", "D2", "--holds", "Ohio only.", "--words", "Other words."), "--holds alone")
        self.assertEqual(self.files(), before)
        self.assertEqual(self.run_cli("answer", "D2", "--holds", "Backfill Ohio's orders.").code, 0)
        self.assertIsNone(self.force())
        self.ok("shown", "D2", "--where", "reply 5")
        self.assertEqual((self.record("D2")["holds"], self.force()), ("Backfill Ohio's orders.", "ruling"))

    def test_the_sentence_is_one_of_at_most_40_words_and_a_version_7_ledger_takes_none(self):
        self.asked()
        before = self.files()
        for holds in ("Backfill now. Ship later.", "Backfill now? ship later", "Backfill now.\nShip later.",
                      "word " * 41, " "):
            with self.subTest(holds=holds):
                self.refused(self.own(holds=holds), "nothing was saved", "one sentence of at most 40 words")
                self.assertEqual(self.files(), before)
        self.assertEqual(self.own(holds="word " * 39 + "3.5.").code, 0)
        self.asked(version=7)
        before = self.files()
        for args, needle in (((), "--choice other"), (("--choice", "a", "--holds", "Ship."), "--holds")):
            done = self.run_cli("answer", "D2", "--source", "owner", "--where", "message 2", "--words", "x",
                                *(args or ("--choice", "other")))
            self.refused(done, needle, "run migrate first")
        self.assertEqual(self.files(), before)
        self.ok("answer", "D2", "--source", "owner", "--where", "message 2", "--words", "Do what you think.")
        self.assertEqual(self.force(), "ruling")

    def test_an_answer_that_names_no_option_waits_and_all_recommended_does_not(self):
        self.asked()
        done = self.ok("answer", "D2", "--source", "owner", "--where", "message 2", "--words", "Do this quarter first.",
                       "--choice", "other")
        self.assertIn("answer D2 --holds", done.out)
        self.assertIsNone(self.force())
        self.saved(self.choice())
        self.ok("shown", "D3", "--where", "reply 1")
        self.ok("answer", "D3", "--source", "owner", "--where", "message 3", "--words", "All recommended.")
        self.assertEqual((self.record("D3")["ruling"]["choice"], self.force("D3")), (1, "ruling"))

    def test_a_direction_waits_too_and_a_later_decision_can_still_replace_one_that_waits(self):
        self.asked()
        self.own()
        self.saved({**FILLED["direction"], "supersedes": ["D2"]})
        self.assertEqual((self.record("D2")["supersededBy"]["by"], self.force("D3")), ("D3", None))
        self.ok("veto", "D3", "--words", "Not that.")
        self.assertEqual(DECISIONS.load(self.ledger)["entries"][-1]["question"], FILLED["direction"]["words"].strip())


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
        written_before_forms = json.loads(base.FIXTURE.read_text(encoding="utf-8"))["entries"][1]
        self.assertEqual(entry.keys(), written_before_forms.keys())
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

class Reason(FormsTest):
    """The reason on the recommended option prints as its own sentence after the option's."""

    def line(self, version, reason):
        then = " Reports are incomplete for a week." if version == 7 else ""  # one string holds the option there
        return f"**Recommendation:** (b) Ship now and backfill next week.{then} {reason}\n"

    def reasoned(self, because):
        form = self.choice()
        form["options"][1]["recommended"] = {"because": because}
        return self.saved(form)

    def test_a_clause_is_printed_as_a_sentence_and_a_name_keeps_its_spelling(self):
        for version in (7, 8):
            self.start(version)
            for given, printed in (("their results are kept", "Their results are kept."),
                                   ("it's cheaper;", "It's cheaper."),
                                   ("iPhone users keep it", "iPhone users keep it."),
                                   ("decisions.py stays as it is", "decisions.py stays as it is."),
                                   ('the owner said "no."', 'The owner said "no."'),
                                   ("Can anything be lost?", "Can anything be lost?")):
                with self.subTest(version=version, given=given):
                    ident = self.reasoned(given)
                    self.assertIn(self.line(version, printed), self.card(ident))
                    self.answer(ident, f"{ident}b")  # a later save keeps what the form gave
                    if version == 8:
                        self.assertEqual(self.record(ident)["ask"]["options"][1]["recommended"], {"because": given})
                        written = json.loads(self.ok("new", "--from", ident).out)
                        self.assertEqual(written["options"][1]["recommended"], {"because": given})

    def test_a_shown_card_reads_the_same_after_later_saves(self):
        self.start(8)
        ident = self.reasoned("their results are kept")
        self.ok("shown", ident, "--where", "reply 1")
        card = self.card(ident)
        self.ok("answer", ident, "--ruling", f"{ident}b")  # the save rebuilds the record from the printed card
        self.assertEqual(self.card(ident), card)

    def test_migrate_prints_each_card_as_it_read_before(self):
        self.start(7)
        self.reasoned("their results are kept")
        self.reasoned("Seeded.")
        self.ledger.write_text(self.ledger.read_text().replace("Seeded.", "as an earlier script wrote it"))
        self.ok("render")
        self.ok("shown", "D2", "D3", "--where", "reply 1")
        cards = [self.card("D2"), self.card("D3")]
        self.assertIn(self.line(7, "as an earlier script wrote it"), cards[1])
        self.ok("migrate")
        self.assertEqual([self.card("D2"), self.card("D3")], cards)


class AddIsGone(FormsTest):
    def test_add_names_the_form_commands_and_saves_nothing(self):
        old = ("--question", "Ship?", "--recommend", "a", "--because", "It is ready.", "--why", "It is due.", "--now",
               "Review waits.", "--option", "yes", "--option", "no")
        for args in ((), old, ("--kind", "decided", "--question", "Kept.", "--why", "Cheap."), ("--help",)):
            for ledger in (True, False):
                with self.subTest(args=args, ledger=ledger):
                    result = self.run_cli("add", *args, ledger=ledger)
                    self.refused(result, "new --template", "submit")
                    self.assertFalse(self.ledger.parent.exists())
                    self.assertEqual(list(self.work.iterdir()), [])


class ChangingACard(FormsTest):
    """A card changes on a filled form, given to edit or replace."""

    def give(self, verb, ident, form):
        return self.run_cli(verb, ident, "-", stdin=json.dumps(form).encode())

    def test_edit_puts_a_form_over_an_unseen_card_and_replace_gives_a_shown_ask_the_next_id(self):
        for version in (7, 8):
            with self.subTest(version=version):
                self.start(version)
                self.saved(self.choice())
                form = json.loads(self.ok("new", "--from", "D2").out)
                done = self.give("edit", "D2", dict(form, question="Backfill before the release?"))
                self.assertEqual((done.code, done.out), (0, "D2 edited; its card is not yet shown\n"), done.err)
                self.assertIn("**D2. Backfill before the release?**", self.card("D2"))
                self.ok("shown", "D2", "--where", "reply 1")
                done = self.give("replace", "D2", dict(form, question="Backfill after the release?"))
                self.assertEqual((done.code, done.out), (0, "D3\n"), done.err)
                old, new = self.entry_of("D2"), self.entry_of("D3")
                self.assertEqual((old["status"], old["question"], old["supersededBy"]["by"]),
                                 ("superseded", "Backfill before the release?", "D3"))
                self.assertEqual((new["replaces"], new["question"], new["shown"]),
                                 ("D2", "Backfill after the release?", None))

    def entry_of(self, ident):
        return next(e for e in DECISIONS.load(self.ledger)["entries"] if e["id"] == ident)

    def test_edit_and_replace_take_no_card_field_flag(self):
        for version in (7, 8):
            self.start(version)
            self.saved(self.choice())
            before = self.files()
            for args in (("edit", "D2", "--question", "Ship on Friday?"), ("replace", "D2", "--why", "It moved.")):
                with self.subTest(version=version, args=args):
                    self.refused(self.run_cli(*args), args[2])
                    self.assertEqual(self.files(), before)

    def test_a_card_written_before_forms_prints_the_same_after_its_form_is_saved_back(self):
        # The fixture's D2, unseen, with each option one string and the recommendation as `add --recommend` built it.
        for options, said in (
                (["Name the owner.", "Leave the line out."], "(a) Name the owner. A reader knows whom to ask."),
                (["Name the owner. A reader can ask them.", "Leave the line out. The report stays short."],
                 "(a) Name the owner. A reader can ask them. It helps the reader.")):
            with self.subTest(options=options):
                self.fresh(f"old-{len(options[0])}")
                ledger = json.loads(base.FIXTURE.read_text(encoding="utf-8"))
                ledger["entries"][1].update(options=options, recommendation=said)
                self.write_ledger(ledger)
                self.ok("render")
                card, entry = self.card("D2"), self.entry("D2")
                self.assertIn(f"**Recommendation:** {said}\n", card)
                done = self.give("edit", "D2", json.loads(self.ok("new", "--from", "D2").out))
                self.assertEqual((done.code, done.out), (0, "D2 edited; its card is not yet shown\n"), done.err)
                self.assertEqual(self.card("D2"), card)
                self.assertEqual(self.entry("D2"), entry)

    def test_a_form_saves_back_what_its_own_card_holds(self):
        # One option of two sentences and one of one, as a card that quotes the current words offers them.
        options = [{"text": "Keep: Ship daily. Never on Friday."}, {"text": "Retire it."}]
        for version in (7, 8):
            with self.subTest(version=version):
                self.start(version)
                self.saved(FILLED["approval"])
                self.saved(dict(FILLED["approval"], options=options, after=["D2"]))
                self.answer("D2", "Hold.")  # D3 still names D2, which now orders nothing
                card = self.card("D3")
                done = self.give("edit", "D3", json.loads(self.ok("new", "--from", "D3").out))
                self.assertEqual(done.code, 0, done.err)
                self.assertEqual(self.card("D3"), card)

    def test_three_exact_options_go_on_the_approval_form_and_save_back(self):
        options = [{"text": "Keep: Ship daily."}, {"text": "Change to: Ship weekly."}, {"text": "Retire it."}]
        form = dict(FILLED["approval"], options=options)
        for version in (7, 8):
            with self.subTest(version=version):
                self.start(version)
                self.saved(form)
                card = self.card("D2")
                self.assertIn("  - (c) Retire it.\n", card)
                written = json.loads(self.ok("new", "--from", "D2").out)
                self.assertEqual((written["template"], [option["text"] for option in written["options"]]),
                                 ("approval", [option["text"] for option in options]))
                done = self.give("edit", "D2", written)
                self.assertEqual(done.code, 0, done.err)
                self.assertEqual(self.card("D2"), card)

    def test_a_blank_block_is_refused_rather_than_clearing_what_waits(self):
        self.start(7)
        self.saved(self.choice(blocks=["lint"]))
        self.ok("shown", "D2", "--where", "reply 1")
        before = self.files()
        self.refused(self.give("replace", "D2", self.choice(why="It moved.", blocks=[" "])), "blank name")
        self.assertEqual(self.files(), before)

    def test_a_recommendation_that_names_no_option_is_never_saved_as_its_opposite(self):
        # The fixture's D2 recommends in free text, as `add --recommendation` used to record it.
        self.fresh("free-text")
        self.write_ledger(json.loads(base.FIXTURE.read_text(encoding="utf-8")))
        self.ok("render")
        card = self.card("D2")
        done = self.run_cli("new", "--from", "D2")
        self.assertIn("Name the owner, so a reader knows whom to ask.", done.err)
        self.refused(self.give("edit", "D2", json.loads(done.out)), "nothing is recommended")
        self.assertEqual(self.card("D2"), card)

    def test_a_choice_made_without_asking_survives_its_form_on_both_versions(self):
        for version in (7, 8):
            with self.subTest(version=version):
                self.start(version)
                self.saved(FILLED["decided"])
                card = self.card("D2")
                done = self.give("edit", "D2", json.loads(self.ok("new", "--from", "D2").out))
                self.assertEqual(done.code, 0, done.err)
                self.assertEqual(self.card("D2"), card)

    def test_a_lettered_option_and_a_stray_determination_flag_are_refused(self):
        self.start(7)
        lettered = dict(FILLED["approval"], options=[{"text": "(c) Delete it."}, {"text": "(d) Hold."}])
        self.refused(self.submit(lettered), "without its letter")
        self.saved(self.choice())
        before = self.files()
        self.refused(self.run_cli("edit", "D2", "--block", "lint", "--level", "high"), "determination flags")
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()
