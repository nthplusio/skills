"""Run with python3 -B -m unittest discover -s <this directory> -v.

Every test runs scripts/decisions.py as a command, the way an agent does, in a clean environment: an empty PATH
directory, a fixed locale, a Git ceiling at the scratch directory and a working directory that holds nothing. The
expected values come from the rules in the skill's design, not from the script's own output.
"""

import ast
import copy
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parent.parent
SCRIPT = SKILL / "scripts" / "decisions.py"
FORK_COMMANDS = ("decisions.py",)
SCHEMA = SKILL / "assets" / "decisions.schema.json"
FIXTURE = SKILL / "evals" / "fixtures" / "ledger-all-statuses.json"
VERSION_1 = SKILL / "evals" / "fixtures" / "ledger-version-1.json"  # the shape that held a free-form card
VERSION_4 = SKILL / "evals" / "fixtures" / "ledger-version-4.json"  # before follow-ups and supersession
MOMENT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(\+|-)\d{2}:\d{2}$")


class Result:
    def __init__(self, done):
        self.code = done.returncode
        self.out = done.stdout.decode("utf-8")
        self.err = done.stderr.decode("utf-8")


class CliTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.work = self.root / "work"
        self.bin = self.root / "bin"
        self.work.mkdir()
        self.bin.mkdir()
        self.ledger = self.root / "led" / "decisions.json"

    def env(self):
        # An empty PATH, so the result cannot depend on a program that happens to be installed, and a ceiling
        # so the search for a repository never leaves the scratch directory.
        return {"PATH": str(self.bin), "HOME": str(self.root), "LC_ALL": "C", "PYTHONDONTWRITEBYTECODE": "1",
                "GIT_CEILING_DIRECTORIES": str(self.root)}

    def run_cli(self, *args, ledger=True, cwd=None, stdin=None):
        command = [sys.executable, "-B", str(SCRIPT), *args]
        if ledger:
            command += ["--ledger", str(self.ledger)]
        done = subprocess.run(command, cwd=str(cwd or self.work), env=self.env(), input=stdin,
                              stdin=None if stdin is not None else subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return Result(done)

    def on_form(self, args):
        """args as import takes them: --question and --kind, which say what was decided, become a filled form."""
        if args[0] != "import" or "--question" not in args:
            return args
        rest, said = list(args[1:]), {"--kind": "ask"}
        for flag in ("--question", "--kind"):
            if flag in rest:
                at = rest.index(flag)
                said[flag] = rest[at + 1]
                del rest[at:at + 2]
        file = self.root / "imported.json"
        file.write_text(json.dumps(self.form(said["--question"], said["--kind"])), encoding="utf-8")
        return ("import", str(file), *rest)

    def ok(self, *args, **kwargs):
        args = self.on_form(args) if args else args
        if args and args[0] == "answer":
            args = (*args, "--source", "owner")
            if "--where" not in args:
                args = (*args, "--where", "owner message")
        result = self.run_cli(*args, **kwargs)
        self.assertEqual((result.code, result.err), (0, ""), f"{args}")
        return result

    def refused(self, result, *needles):
        """One `error: ` line on stderr, nothing on stdout, exit 1, no traceback, and each needle named."""
        self.assertEqual(result.code, 1, result.err)
        self.assertEqual(result.out, "")
        self.assertTrue(result.err.startswith("error: "), result.err)
        self.assertEqual(result.err.count("\n"), 1, result.err)
        self.assertNotIn("Traceback", result.err)
        for needle in needles:
            self.assertIn(needle, result.err)

    def form(self, question="Question?", kind="ask", blocks=(), options=("first", "second"),
             recommendation="Take the first.", why="The owner asked.", now="Nothing has started.",
             because="It comes first.", tradeoff=None, **more):
        """A filled form with the least a card needs; more holds further form fields. A decided entry takes the
        decided form. With steps it is the action form, whose recommendation is free text. Otherwise it is the
        approval form, which keeps each of its two options' strings as given and recommends the first."""
        held = {"blocks": list(blocks)} if blocks else {}
        if kind == "decided":
            return {"template": "decided", "decided": question, "by": "the lead", "why": why, "undo": "revert it",
                    **held, **more}
        flag = {"gives_up": tradeoff} if tradeoff else {}
        form = {"question": question, "why": why, "now": now, **held, **more}
        if "steps" in form:
            return {"template": "action", "if_wait": "The work waits.", **form,
                    "recommended": {"because": recommendation, **flag}}
        form.update(template="approval", options=[{"text": text} for text in options])
        form["options"][0]["recommended"] = {"because": because, **flag}
        return form

    def card_form(self, ident, **changes):
        """The form `new --from` prints for a decision, with these fields in place of its own."""
        return {**json.loads(self.ok("new", "--from", ident).out), **changes}

    def send(self, form, *command, **run):
        """Gives a form on standard input to submit, or to the edit or replace and id that command starts with."""
        verb, *rest = command or ("submit",)
        place = 0 if verb == "submit" else 1
        return self.run_cli(verb, *rest[:place], "-", *rest[place:], stdin=json.dumps(form).encode("utf-8"), **run)

    def sent(self, form, *command, **run):
        """As send, for a form that must save. A submit with no ledger yet starts from an empty version 7 file, the
        format most of these tests are about; a new ledger's own version is test_forms.py's."""
        if (not command or command[0] == "submit") and run.get("ledger", True) and not self.ledger.exists():
            self.version_7()
        result = self.send(form, *command, **run)
        self.assertEqual((result.code, result.err), (0, ""), f"{command} {form}")
        return result.out.strip()

    def add(self, question="Question?", kind="ask", **fields):
        """Submits the form for these fields and returns the new id. `at` and the determination go on the command."""
        flags = []
        for name in ("at", "level", "row", "policy_version", "criterion", "evidence"):
            value = fields.pop(name, [])
            for item in ([value] if isinstance(value, str) else value):
                flags += ["--" + name.replace("_", "-"), item]
        return self.sent(self.form(question, kind, **fields), "submit", *flags)

    def version_7(self):
        """An existing version 7 ledger that holds nothing: a new ledger is version 8, whatever first saves it."""
        self.write_ledger({"schemaVersion": 7, "published": None, "notesPublished": None, "links": [], "nextId": 1,
                           "entries": []})

    def data(self):
        return json.loads(self.ledger.read_text(encoding="utf-8"))

    def entry(self, ident):
        return next(e for e in self.data()["entries"] if e["id"] == ident)

    def use_fixture(self):
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(FIXTURE, self.ledger)

    def write_ledger(self, data):
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.ledger.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def summary(self):
        result = self.ok("summary")
        self.assertEqual(result.out.count("\n"), 1)
        return result.out.rstrip("\n")

    def fresh(self, name):
        self.ledger = self.root / name / "decisions.json"


class SummaryLine(CliTest):
    def test_counts_open_blocking_decided_and_unshown_and_names_the_path(self):
        self.add("A?", blocks=["final-check"])  # D1
        self.add("B?")  # D2
        self.add("C?", blocks=["lint", "docs"])  # D3
        self.add("E", kind="decided")  # D4
        self.add("F", kind="decided")  # D5
        self.ok("shown", "D1", "D4", "--where", "reply 1")
        # 3 open; D1 and D3 block; 2 standing choices; D2, D3 and D5 were never shown. D3 holds up more, so it
        # is named first.
        self.assertEqual(self.summary(), "Decisions: 3 open, 2 blocking (D3 blocks lint, D3 blocks docs, "
                                         f"D1 blocks final-check); 2 decided without you, 3 not yet shown. Details: {self.ledger.with_suffix('.md')}")

    def test_a_published_url_replaces_the_path_until_it_is_cleared(self):
        self.add("A?", blocks=["x"])
        self.ok("publish", "https://example.test/decisions", "--revision", json.loads(self.ok("publication").out)["revision"])
        line = self.summary()
        self.assertTrue(line.endswith("Details: https://example.test/decisions"), line)
        self.assertNotIn(str(self.ledger), line)
        self.ok("publish", "--clear")
        self.assertTrue(self.summary().endswith(f"Details: {self.ledger.with_suffix('.md')}"))

    def test_only_open_asks_and_standing_choices_count(self):
        self.add("A?", blocks=["a"])  # D1, answered
        self.add("B?")  # D2, stays open
        self.add("C?", blocks=["c"])  # D3, withdrawn
        self.add("D", kind="decided")  # D4, vetoed
        self.add("E", kind="decided")  # D5, stays standing
        self.ok("shown", "D1", "--where", "reply 1")
        self.ok("answer", "D1", "--ruling", "yes")
        self.ok("consequence", "D1", "--kind", "none", "--what", "The answer needs no follow-up.")
        self.ok("withdraw", "D3", "--reason", "not needed")
        self.ok("veto", "D4", "--ruling", "no")
        # An answered, withdrawn or vetoed entry is neither open, nor blocking, nor standing, nor waiting to be shown.
        self.assertEqual(self.summary(), "Decisions: 1 open, 0 blocking; 1 decided without you, 2 not yet shown. "
                                         f"Details: {self.ledger.with_suffix('.md')}")

    def test_names_three_blocked_things_then_counts_the_rest(self):
        self.add("A?", blocks=["a", "b", "c", "d", "e"])
        self.assertEqual(self.summary(), "Decisions: 1 open, 1 blocking (D1 blocks a, D1 blocks b, D1 blocks c, and 2 more); "
                                         f"0 decided without you, 1 not yet shown. Details: {self.ledger.with_suffix('.md')}")

    def test_exactly_three_names_are_not_followed_by_a_count(self):
        self.add("A?", blocks=["a", "b"])
        self.add("B?", blocks=["c"])
        self.assertIn("(D1 blocks a, D1 blocks b, D2 blocks c);", self.summary())

    def test_says_none_open_alone_only_with_nothing_open_standing_or_unshown(self):
        self.assertEqual(self.summary(), "Decisions: none open.")
        self.assertFalse(self.ledger.exists())
        self.add("A?")
        self.add("B", kind="decided")
        self.ok("shown", "--all", "--where", "reply 1")
        self.assertIn("1 open", self.summary())
        self.ok("answer", "D1", "--ruling", "yes")
        # The owner's ruling: the standing count stays in the line, even with nothing open and everything shown.
        self.assertEqual(self.summary(), "Decisions: none open; 1 decided without you, 0 not yet shown. "
                                         f"Details: {self.ledger.with_suffix('.md')}")
        self.ok("publish", "https://example.test/d", "--revision", json.loads(self.ok("publication").out)["revision"])
        self.assertTrue(self.summary().endswith("Details: https://example.test/d"))
        self.ok("veto", "D2", "--ruling", "no")
        self.refused(self.run_cli("summary"), "Publish")
        self.ok("publish", "https://example.test/d", "--revision", json.loads(self.ok("publication").out)["revision"])
        self.assertEqual(self.summary(), "Decisions: none open.")

    def test_nothing_open_but_a_choice_not_yet_shown_still_reports_it(self):
        self.add("B", kind="decided")
        self.assertEqual(self.summary(), "Decisions: none open; 1 decided without you, 1 not yet shown. "
                                         f"Details: {self.ledger.with_suffix('.md')}")

    def test_stays_one_short_line_whatever_the_blocked_names_hold(self):
        long_name = "x" * 100
        messy = "first line\nsecond line\r\n\tthird"
        self.add("A?", blocks=[long_name, messy, "c", "d"])
        result = self.ok("summary")
        self.assertEqual(result.out.count("\n"), 1)
        self.assertNotIn("\r", result.out)
        self.assertNotIn(long_name, result.out)
        self.assertLess(len(result.out), 400)
        self.assertEqual(self.entry("D1")["blocks"], [long_name, messy, "c", "d"])  # stored exactly as given

    def test_fixture_with_every_status(self):
        self.use_fixture()
        # D1 and D2 are open and D1 blocks two things; D5 stands; D2 and D5 were never shown.
        self.assertEqual(self.summary(), "Decisions: 2 open, 1 blocking (D1 blocks final-check, D1 blocks open-pr); "
                                         f"1 decided without you, 2 not yet shown. Details: {self.ledger.with_suffix('.md')}")


class Lifecycle(CliTest):
    def test_only_conflicting_owner_answers_block_use_until_superseded(self):
        self.add()
        self.ok("shown", "D1", "--where", "reply 1")
        self.ok("answer", "D1", "--ruling", "Yes.")
        before = self.ledger.read_bytes()
        duplicate = ("answer", "D1", "--source", "owner", "--where", "message 2", "--ruling")
        self.refused(self.run_cli(*duplicate, "Yes."), "answered once")
        self.assertFalse(json.loads(self.ok("list", "--json").out)[0].get("conflict"))
        self.refused(self.run_cli(*duplicate, "No."), "conflict", "supersede")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertTrue(json.loads(self.ok("list", "--json").out)[0]["conflict"])
        self.add("Which answer stands?")
        self.ok("shown", "D2", "--where", "reply 3")
        self.ok("answer", "D2", "--ruling", "No.")
        self.ok("supersede", "D1", "--by", "D2")
        self.assertFalse(any(e.get("conflict") for e in json.loads(self.ok("list", "--json").out)))
        self.assertEqual(self.entry("D1")["ruling"]["text"], "Yes.")

    def test_an_ask_is_answered_once(self):
        self.add("A?", blocks=["x"])
        self.ok("shown", "D1", "--where", "reply 1")
        self.ok("answer", "D1", "--ruling", "Yes, keep both.", "--at", "2026-12-14T09:30:00-06:00", "--where", "message 12")
        self.assertEqual(self.entry("D1")["status"], "answered")
        self.assertEqual(self.entry("D1")["ruling"], {"text": "Yes, keep both.", "at": "2026-12-14T09:30:00-06:00",
                                                      "where": "message 12"})
        before = self.ledger.read_bytes()
        self.refused(self.run_cli("answer", "D1", "--ruling", "No, drop one."), "D1", "answered")
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_a_withdrawn_ask_cannot_be_answered(self):
        self.add("A?")
        self.ok("withdraw", "D1", "--reason", "no longer needed")
        before = self.ledger.read_bytes()
        self.refused(self.run_cli("answer", "D1", "--ruling", "yes"), "D1", "withdrawn")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertEqual(self.entry("D1")["withdrawn"]["reason"], "no longer needed")

    def test_a_veto_on_an_ask_is_refused_and_an_answer_on_a_choice_is_refused(self):
        self.add("A?")
        self.add("B", kind="decided")
        before = self.ledger.read_bytes()
        self.refused(self.run_cli("veto", "D1", "--ruling", "no"), "D1", "answer")
        self.refused(self.run_cli("answer", "D2", "--ruling", "yes"), "D2", "veto")
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_a_choice_is_vetoed_once(self):
        self.add("B", kind="decided")
        self.ok("veto", "D1", "--ruling", "Run them.")
        self.assertEqual((self.entry("D1")["status"], self.entry("D1")["ruling"]["text"]), ("vetoed", "Run them."))
        self.refused(self.run_cli("veto", "D1", "--ruling", "again"), "D1", "vetoed")

    def test_only_an_open_ask_is_withdrawn(self):
        self.add("A?")
        self.add("B?")
        self.add("C", kind="decided")
        self.ok("shown", "D2", "--where", "reply 1")
        self.ok("answer", "D2", "--ruling", "yes")
        self.ok("withdraw", "D1", "--reason", "moot")
        self.refused(self.run_cli("withdraw", "D1", "--reason", "again"), "D1", "withdrawn")
        self.refused(self.run_cli("withdraw", "D2", "--reason", "late"), "D2", "answered")
        self.refused(self.run_cli("withdraw", "D3", "--reason", "x"), "D3")
        self.refused(self.run_cli("withdraw", "D1"), "--reason")

    def test_the_ruling_is_stored_exactly_as_given_from_a_flag_a_file_and_standard_input(self):
        words = "  Keep them.\n\nBut \"rename\" `qty`;  $HOME \\n é 日本 \t \n\n"
        crlf = "line one\r\nline two  \r\n\r\n"
        self.add("A?")
        self.add("B?")
        self.add("C?")
        self.ok("shown", "--all", "--where", "reply 1")
        self.ok("answer", "D1", "--ruling", words)
        path = self.root / "ruling.txt"
        path.write_bytes(crlf.encode("utf-8"))
        self.ok("answer", "D2", "--ruling-file", str(path))
        self.ok("answer", "D3", "--ruling-file", "-", stdin=words.encode("utf-8"))
        self.assertEqual(self.entry("D1")["ruling"]["text"], words)
        self.assertEqual(self.entry("D2")["ruling"]["text"], crlf)
        self.assertEqual(self.entry("D3")["ruling"]["text"], words)

    def test_a_ruling_needs_the_owners_words_and_one_source(self):
        self.add("A?")
        self.ok("shown", "D1", "--where", "reply 1")
        before = self.ledger.read_bytes()
        self.refused(self.run_cli("answer", "D1"), "D1", "--ruling")
        self.refused(self.run_cli("answer", "D1", "--ruling", " \n "), "--ruling")
        path = self.root / "r.txt"
        path.write_text("x", encoding="utf-8")
        self.refused(self.run_cli("answer", "D1", "--ruling", "x", "--ruling-file", str(path)), "not both")
        self.refused(self.run_cli("answer", "D1", "--ruling-file", str(self.root / "missing.txt")), "missing.txt")
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_a_time_with_an_offset_is_normalised_and_one_without_is_refused(self):
        self.add("A?")
        self.add("B?")
        self.ok("shown", "--all", "--where", "reply 1")
        self.ok("answer", "D1", "--ruling", "x", "--at", "2026-12-14T15:30:00Z")
        self.assertEqual(self.entry("D1")["ruling"]["at"], "2026-12-14T15:30:00+00:00")
        for bad in ("2026-12-14T15:30:00", "2026-12-14", "yesterday", "2026-13-14T15:30:00Z"):
            with self.subTest(at=bad):
                self.refused(self.run_cli("answer", "D2", "--ruling", "x", "--at", bad), "--at")
        self.assertEqual(self.entry("D2")["status"], "open")

    def test_submit_and_withdraw_record_when_it_happened_with_at(self):
        self.add("A?", at="2026-11-05T10:00:00-06:00")
        self.add("B", kind="decided", at="2026-10-01T09:00:00Z")
        self.ok("withdraw", "D1", "--reason", "stopped", "--at", "2026-10-20T08:00:00+01:00")
        self.assertEqual(self.entry("D1")["added"], "2026-11-05T10:00:00-06:00")
        self.assertEqual(self.entry("D2")["added"], "2026-10-01T09:00:00+00:00")
        self.assertEqual(self.entry("D1")["withdrawn"]["at"], "2026-10-20T08:00:00+01:00")
        self.add("C?")
        before = self.ledger.read_bytes()
        for bad in ("2026-11-05T10:00:00", "2026-11-05", "yesterday", "2026-13-05T10:00:00Z"):
            with self.subTest(at=bad):
                self.refused(self.send(self.form("D?"), "submit", "--at", bad), "--at")
                self.refused(self.run_cli("withdraw", "D3", "--reason", "x", "--at", bad), "--at")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertRegex(self.entry("D3")["added"], MOMENT)  # the default is now, with its offset

    def test_recorded_times_carry_an_offset(self):
        self.add("A?")
        self.ok("shown", "D1", "--where", "reply 3")
        self.ok("answer", "D1", "--ruling", "yes")
        self.assertRegex(self.entry("D1")["added"], MOMENT)
        self.assertRegex(self.entry("D1")["shown"]["at"], MOMENT)
        self.assertRegex(self.entry("D1")["ruling"]["at"], MOMENT)
        self.assertEqual(self.entry("D1")["shown"]["where"], "reply 3")

    def test_ids_are_given_in_order_and_never_reused_after_a_withdrawal(self):
        self.assertEqual([self.add("A?"), self.add("B?"), self.add("C?")], ["D1", "D2", "D3"])
        self.ok("withdraw", "D3", "--reason", "moot")  # the latest id, the one a length-based scheme would reuse
        self.assertEqual(self.add("E?"), "D4")
        self.ok("withdraw", "D1", "--reason", "moot")
        self.assertEqual(self.add("F?"), "D5")
        self.assertEqual(self.data()["nextId"], 6)

    def test_an_id_is_found_in_any_case_and_an_unknown_one_lists_the_ids(self):
        self.add("A?")
        self.add("B?")
        self.ok("shown", "D2", "--where", "reply 1")
        self.ok("answer", "d2", "--ruling", "yes")
        self.refused(self.run_cli("answer", "D9", "--ruling", "yes"), "D9", "D1, D2")
        self.refused(self.run_cli("answer", "D\n9", "--ruling", "yes"), "D 9")  # still one line

    def test_decided_entries_hold_nothing_up(self):
        self.refused(self.send(self.form("A", kind="decided", blocks=["x"])), "the decided form has no field blocks")
        self.assertFalse(self.ledger.exists())

    def test_a_form_needs_a_question(self):
        self.refused(self.send(self.form("")), "question is missing")
        self.refused(self.send(self.form("   ", kind="decided")), "decided is missing")
        self.assertFalse(self.ledger.exists())

    def test_blocks_are_stored_in_order_and_edit_stores_them_exactly_as_given(self):
        names = ["Final Check", "lint", " padded ", "日本-task", "a/b:c", "lint"]
        self.add("A?", blocks=names)
        self.assertEqual(self.entry("D1")["blocks"], [name.strip() for name in names])  # a form trims each text
        self.ok("edit", "D1", *[flag for name in names for flag in ("--block", name)])
        self.assertEqual(self.entry("D1")["blocks"], names)

    def test_options_and_recommendation_are_stored(self):
        self.add("A?", options=["one", "two words"])
        self.assertEqual((self.entry("D1")["options"], self.entry("D1")["recommendation"]),
                         (["one", "two words"], "(a) one. It comes first."))
        self.add("B", kind="decided")
        self.assertEqual((self.entry("D2")["options"], self.entry("D2")["recommendation"], self.entry("D2")["blocks"]), ([], "", []))

    def test_shown_marks_the_cards_it_names(self):
        self.add("A?")
        self.add("B?")
        self.assertIsNone(self.entry("D1")["shown"])
        self.ok("shown", "D2", "--where", "reply 7")
        self.assertIsNone(self.entry("D1")["shown"])
        self.assertEqual(self.entry("D2")["shown"]["where"], "reply 7")
        self.refused(self.run_cli("shown", "D9", "--where", "reply 1"), "D9")
        self.refused(self.run_cli("shown"), "--all")
        self.refused(self.run_cli("shown", "D1", "--all"), "--all")

    def test_shown_all_marks_only_what_still_waits(self):
        self.add("A?")  # open, unshown
        self.add("B?")  # answered, after being shown
        self.add("C", kind="decided")  # standing, unshown
        self.add("D", kind="decided")  # vetoed, unshown
        self.ok("shown", "D2", "--where", "reply 1")
        self.ok("answer", "D2", "--ruling", "yes")
        self.ok("veto", "D4", "--ruling", "no")
        self.assertEqual(self.ok("shown", "--all", "--where", "reply 1").out, "marked shown: D1, D3\n")
        self.assertEqual(self.entry("D2")["shown"]["where"], "reply 1")
        self.assertIsNone(self.entry("D4")["shown"])
        self.assertEqual(self.ok("shown", "--all", "--where", "reply 1").out, "marked shown: nothing was waiting\n")


class Edit(CliTest):
    def setUp(self):
        super().setUp()
        self.add("Q?", options=["a", "b"], blocks=["x"])
        self.ok("shown", "D1", "--where", "reply 1")

    def test_a_shown_card_refuses_changes_to_each_field(self):
        self.add("Sign in?", steps=["Sign in."])
        self.ok("shown", "D2", "--where", "reply 2")
        changes = {
            "question": lambda form: form.update(question="Another?"),
            "recommendation": lambda form: form["options"][0]["recommended"].update(because="It is newer."),
            "options": lambda form: [option.update(text=text) for option, text in zip(form["options"], ("c", "d"))],
            "why": lambda form: form.update(why="another reason"),
            "now": lambda form: form.update(now="moved on"),
            "example": lambda form: form.update(example="one input"),
            "tradeoff": lambda form: form["options"][0]["recommended"].update(gives_up="a cost"),
            "steps": lambda form: form.update(steps=["Sign out."]),
            "ifWait": lambda form: form.update(if_wait="The build waits.")}
        for name, change in changes.items():
            with self.subTest(change=name):
                ident = "D2" if name in ("steps", "ifWait") else "D1"
                form = self.card_form(ident, blocks=["y"])
                change(form)
                before = self.ledger.read_bytes()
                result = self.send(form, "edit", ident)
                self.refused(result, "shown", f"replace {ident}")
                self.assertNotIn("faults", result.err)  # the form itself fits; only the showing stands in the way
                self.assertEqual(self.ledger.read_bytes(), before)

    def test_a_shown_standing_choice_needs_a_later_ruling(self):
        self.add("Use one copy", kind="decided")
        self.sent(self.form("Use one copy", kind="decided", why="Less drift."), "edit", "D2")
        self.ok("shown", "D2", "--where", "page")
        before = self.ledger.read_bytes()
        for question, why in (("New wording", "Less drift."), ("Use one copy", "New wording")):
            self.refused(self.send(self.form(question, kind="decided", why=why), "edit", "D2"), "D2 was shown",
                         "submit a new decision")
        self.refused(self.send(self.form("New choice", kind="decided"), "replace", "D2"), "open ask")
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_replace_preserves_history_and_only_the_new_ask_waits(self):
        self.ok("refer", "D1", "--party", "support", "--where", "ticket 3")
        before = self.ledger.read_bytes()
        original = self.entry("D1")
        at = "2026-12-21T12:00:00+00:00"
        form = self.card_form("D1", options=[{"text": "x"}, {"text": "y", "recommended": {"because": "It is newer."}}])
        done = self.send(form, "replace", "D1", "--at", at)
        self.assertEqual((done.code, done.err, done.out), (0, "", "D2\n"))
        self.assertEqual(self.ledger.with_suffix(".json.bak").read_bytes(), before)
        old, new = self.data()["entries"]
        self.assertEqual(old["supersededBy"]["by"], "D2")
        self.assertEqual(old, dict(original, status="superseded", supersededBy=old["supersededBy"]))
        self.assertEqual(new, dict(original, id="D2", replaces="D1", options=["x", "y"],
                                   recommendation="(b) y. It is newer.", shown=None, added=at))
        self.assertEqual(json.loads(self.ok("list", "--unshown", "--json").out), [new])
        self.assertIn("D1 ask superseded; replaced by D2; Q?", self.ok("list").out)
        self.assertIn("D1 replaced by D2", self.ok("check").out)
        self.assertIn("D1 replaced by D2", self.summary())
        self.assertIn("1 open, 1 blocking (D2 blocks x)", self.summary())
        page = Path(self.ok("render").out.strip()).read_text()
        self.assertNotIn("### D1.", page)
        self.assertIn("Replaces D1.", page)
        self.assertIn("Replaced by D2 without a ruling", page)
        counts = json.loads(self.ok("obligations", "--json").out)["counts"]
        self.assertEqual([counts[k] for k in ("open", "answered", "superseded", "unshown", "missingLinks", "followUps")],
                         [1, 0, 1, 1, 0, 0])

    def test_old_numbers_refuse_every_action_and_name_the_latest_ask(self):
        self.sent(self.card_form("D1", question="Revised?"), "replace", "D1")
        self.ok("shown", "D2", "--where", "reply 2")
        self.sent(self.card_form("D2", why="New evidence."), "replace", "D2")
        form = self.root / "form.json"
        form.write_text(json.dumps(self.card_form("D3", why="Change")), encoding="utf-8")
        before = self.ledger.read_bytes()
        for old in ("D1", "D2"):
            for args in [("answer", old, "--ruling", "Yes", "--source", "owner", "--where", "reply 3"),
                         ("shown", "D3", old, "--where", "page"), ("card", old), ("edit", old, "--no-blocks"),
                         ("edit", old, str(form)), ("replace", old, str(form)), ("new", "--from", old),
                         ("supersede", "D3", "--by", old),
                         ("consequence", old, "--kind", "none", "--what", "Nothing follows"),
                         ("import", "--id", old, "--question", "Reuse?", "--at", "2026-12-01T10:00:00Z", "--ruling", "Yes")]:
                with self.subTest(args=args):
                    self.refused(self.run_cli(*self.on_form(args)), old, "D3")
                    self.assertEqual(self.ledger.read_bytes(), before)
        self.ok("shown", "D3", "--where", "reply 3")
        self.ok("answer", "D3", "--ruling", "Yes")
        self.refused(self.run_cli("replace", "D3", str(form)), "answered")
        self.refused(self.run_cli("supersede", "D3", "--by", "D1"), "D3", "replaced")
        self.refused(self.run_cli("answer", "D1", "--ruling", "No"), "D3", "answered")
        self.assertIn("none open", self.summary())

    def test_replace_redirects_waiting_asks_only_after_all_fields_pass(self):
        self.add("Before?")
        self.ok("edit", "D1", "--after", "D2")
        self.add("Later?", after=["D1", "D2"])
        self.add("Also later?", after=["D1"])
        self.ok("shown", "D3", "--where", "reply 2")
        before = {p: p.read_bytes() for p in self.ledger.parent.iterdir()}
        one = [{"text": "only", "recommended": {"because": "It comes first."}}]
        for changes, flags, reason in (({"options": one}, (), "two or more options"), ({"after": ["D3"]}, (), "circle"),
                                       ({"blocks": [5]}, (), "blocks[0]"), ({}, ("--at", "bad"), "--at")):
            form = self.card_form("D1", question="Revised?", **changes)
            self.refused(self.send(form, "replace", "D1", *flags), reason)
            self.assertEqual({p: p.read_bytes() for p in self.ledger.parent.iterdir()}, before)
        self.refused(self.run_cli("edit", "D1", "--block", " "), "blocks")
        self.assertEqual({p: p.read_bytes() for p in self.ledger.parent.iterdir()}, before)
        self.sent(self.card_form("D1", question="Revised?"), "replace", "D1")
        self.assertEqual(self.entry("D5")["after"], ["D2"])
        self.assertEqual(self.entry("D3")["after"], ["D5", "D2"])
        self.assertEqual(self.entry("D4")["after"], ["D5"])
        self.assertEqual(self.entry("D3")["shown"]["where"], "reply 2")
        self.refused(self.run_cli("edit", "D4", "--after", "D1"), "D5")

    def test_replacement_links_must_match_in_both_directions(self):
        self.sent(self.card_form("D1", why="Changed"), "replace", "D1")
        ledger = self.data()
        for field, index in [("replaces", 1), ("supersededBy", 0)]:
            broken = copy.deepcopy(ledger)
            del broken["entries"][index][field]
            self.write_ledger(broken)
            self.refused(self.run_cli("check"), "supersededBy")

    def test_version_6_withdrawal_text_is_not_a_replacement_link(self):
        self.add("Dropped?")
        self.ok("withdraw", "D2", "--reason", "Replaced by D1.")
        ledger = self.data()
        self.write_ledger(dict(ledger, schemaVersion=6))
        before = self.ledger.read_bytes()
        self.ok("check")
        self.ok("render")
        self.assertEqual(self.ledger.read_bytes(), before)
        done = self.send(self.card_form("D1", question="Next?"), "replace", "D1")
        self.assertEqual((done.code, done.out), (0, "D3\n"))
        self.assertEqual(self.data()["schemaVersion"], 7)
        self.assertEqual(self.entry("D2"), ledger["entries"][1])
        self.assertEqual(self.ledger.with_suffix(".json.bak").read_bytes(), before)

    def test_a_change_to_blocks_keeps_shown_and_stores_them_exactly(self):
        shown = self.entry("D1")["shown"]
        self.ok("edit", "D1", "--block", "Final Check", "--block", "lint")
        self.assertEqual(self.entry("D1")["blocks"], ["Final Check", "lint"])
        self.assertEqual(self.entry("D1")["shown"], shown)
        self.ok("edit", "D1", "--no-blocks")
        self.assertEqual(self.entry("D1")["blocks"], [])
        self.assertEqual(self.entry("D1")["shown"], shown)

    def test_a_shown_card_is_neither_written_over_nor_replaced_by_itself(self):
        shown = self.entry("D1")["shown"]
        before = self.ledger.read_bytes()
        form = self.card_form("D1")
        self.refused(self.send(form, "edit", "D1"), "D1 was shown", "replace D1")
        self.refused(self.send(form, "replace", "D1"), "the form is D1's card as it is")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertEqual(self.entry("D1")["shown"], shown)
        self.add("Unseen?")
        entry = self.entry("D2")
        self.sent(self.card_form("D2"), "edit", "D2")
        self.assertEqual(self.entry("D2"), entry)

    def test_edit_replaces_options_wholesale(self):
        self.add("Unseen?")
        options = [{"text": "c"}, {"text": "d", "recommended": {"because": "It is newer."}}]
        self.sent(self.card_form("D2", options=options), "edit", "D2")
        self.assertEqual((self.entry("D2")["options"], self.entry("D2")["recommendation"]),
                         (["c", "d"], "(b) d. It is newer."))

    def test_edit_refuses_what_it_cannot_do(self):
        self.add("B", kind="decided")
        self.add("C?")
        self.ok("shown", "D3", "--where", "reply 1")
        self.ok("answer", "D3", "--ruling", "yes")
        before = self.ledger.read_bytes()
        self.refused(self.run_cli("edit", "D1"), "D1", "--block", "new --from D1")
        self.refused(self.send(self.form("Z?"), "edit", "D3"), "D3", "answered")
        self.refused(self.run_cli("edit", "D2", "--block", "x"), "D2")
        self.refused(self.run_cli("edit", "D1", "--block", "y", "--no-blocks"), "not both")
        self.refused(self.send(self.form("  "), "edit", "D1"), "nothing was saved", "question is missing")
        self.refused(self.send(self.form("Q?"), "edit", "D1", "--block", "y"), "a form holds blocks and after")
        self.assertEqual(self.ledger.read_bytes(), before)


class Faults(CliTest):
    """A ledger that does not fit the schema is refused, with the path of the fault, by every command."""

    def fixture_data(self):
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_the_fixture_with_every_status_fits(self):
        self.use_fixture()
        self.assertEqual(self.ok("check").out, f"ok: {self.ledger} holds 6 entries, 2 open\n")

    def test_each_fault_is_named_by_its_path(self):
        def edit(mutate):
            data = self.fixture_data()
            mutate(data)
            return data

        cases = {
            "entries[0].status": lambda d: d["entries"][0].update(status="bogus"),
            "entries[1].why": lambda d: d["entries"][1].pop("why"),
            "entries[0].now": lambda d: d["entries"][0].update(now=" "),
            "entries[4].why": lambda d: d["entries"][4].update(why=""),
            "entries[4].options": lambda d: d["entries"][4].update(options=["x"]),
            "entries[0].legacy": lambda d: d["entries"][0].update(legacy="no"),
            "entries[2].ruling": lambda d: d["entries"][2].update(ruling=None),
            "entries[4].blocks": lambda d: d["entries"][4].update(blocks=["x"]),
            "entries[0].id": lambda d: d["entries"][0].update(id="D01"),
            "entries[1].id repeats": lambda d: d["entries"][1].update(id="D1"),
            "nextId is 6": lambda d: d.update(nextId=6),
            "entries[0].extra": lambda d: d["entries"][0].update(extra=1),
            "entries[0].shown.at": lambda d: d["entries"][0]["shown"].update(at="yesterday"),
            "entries[0].options[0]": lambda d: d["entries"][0].update(options=[" "]),
            "entries[0].blocks[1]": lambda d: d["entries"][0].update(blocks=["a", ""]),
            "entries[3].withdrawn": lambda d: d["entries"][3].update(withdrawn=None),
            "entries[0].ruling": lambda d: d["entries"][0].update(ruling={"text": "x", "at": "2026-12-14T00:00:00Z", "where": None}),
            "entries[5].ruling.text": lambda d: d["entries"][5]["ruling"].update(text=""),
            "entries[0].kind": lambda d: d["entries"][0].update(kind="question"),
            "entries[1].status": lambda d: d["entries"][1].update(status="standing"),
            "entries[4].status": lambda d: d["entries"][4].update(status="open"),
            "published": lambda d: d.update(published=5),
            "entries": lambda d: d.update(entries={}),
            "nextId": lambda d: d.update(nextId=True),
            "schemaVersion": lambda d: d.pop("schemaVersion"),
        }
        filled = self.root / "form.json"
        filled.write_text(json.dumps(self.form("Q?")), encoding="utf-8")
        for fault, mutate in cases.items():
            with self.subTest(fault=fault):
                self.fresh("fault-" + re.sub(r"\W+", "-", fault))
                self.write_ledger(edit(mutate))
                before = self.ledger.read_bytes()
                for command in (["summary"], ["check"], ["list"], ["render"], ["shown", "--all"],
                                ["submit", str(filled)]):
                    result = self.run_cli(*command)
                    self.refused(result, str(self.ledger), fault.split(" ")[0])
                self.assertEqual(self.ledger.read_bytes(), before)
                self.assertEqual(sorted(p.name for p in self.ledger.parent.iterdir()), ["decisions.json"])

    def test_a_refusal_names_how_many_more_faults_there_are(self):
        data = self.fixture_data()
        data["entries"][0]["status"] = "bogus"
        data["entries"][1].pop("why")
        self.write_ledger(data)
        self.refused(self.run_cli("check"), "entries[0].status", "and 1 more")

    def test_an_unknown_schema_version_is_refused(self):
        for version in (8, 0, "1", "7", 1.5, None, True):
            with self.subTest(version=version):
                self.fresh(f"version-{type(version).__name__}-{version}")
                data = self.fixture_data()
                data["schemaVersion"] = version
                self.write_ledger(data)
                self.refused(self.run_cli("summary"), str(self.ledger), "schemaVersion")

    def test_text_that_is_not_a_ledger_is_refused_without_a_traceback(self):
        self.ledger.parent.mkdir()
        for name, content in {"not json": b"{not json", "empty": b"", "a list": b"[]", "null": b"null",
                              "not utf-8": b"\xff\xfe{}"}.items():
            with self.subTest(content=name):
                self.ledger.write_bytes(content)
                self.refused(self.run_cli("summary"), str(self.ledger))
                self.assertEqual(self.ledger.read_bytes(), content)

    def test_a_refusal_points_at_the_backup_when_there_is_one(self):
        self.add("A?")
        self.add("B?")  # the second save leaves decisions.json.bak
        self.ledger.write_text("{broken", encoding="utf-8")
        self.refused(self.run_cli("summary"), "decisions.json.bak")

    def test_a_directory_in_place_of_the_ledger_is_refused(self):
        self.ledger.mkdir(parents=True)
        self.refused(self.run_cli("summary"), str(self.ledger))
        self.refused(self.send(self.form("A?")), str(self.ledger))

    def test_a_schema_with_an_unknown_keyword_is_refused_not_ignored(self):
        self.use_fixture()
        scratch = self.root / "copy"
        (scratch / "scripts").mkdir(parents=True)
        (scratch / "assets").mkdir()
        shutil.copyfile(SCRIPT, scratch / "scripts" / "decisions.py")
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        schema["properties"]["nextId"]["multipleOf"] = 2
        (scratch / "assets" / "decisions.schema.json").write_text(json.dumps(schema), encoding="utf-8")
        done = subprocess.run([sys.executable, "-B", str(scratch / "scripts" / "decisions.py"), "summary", "--ledger", str(self.ledger)],
                              cwd=str(self.work), env=self.env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        self.refused(Result(done), "multipleOf")
        shutil.rmtree(scratch / "assets")
        done = subprocess.run([sys.executable, "-B", str(scratch / "scripts" / "decisions.py"), "summary", "--ledger", str(self.ledger)],
                              cwd=str(self.work), env=self.env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        self.refused(Result(done), "decisions.schema.json")


class Files(CliTest):
    def test_a_ledger_that_does_not_exist_holds_no_decisions(self):
        self.assertEqual(self.ok("list").out, "")
        self.assertEqual(self.ok("list", "--json").out.strip(), "[]")
        self.assertEqual(self.ok("check").out, f"ok: no ledger at {self.ledger}, so no decisions\n")
        self.assertFalse(self.ledger.parent.exists())

    def test_the_first_save_creates_the_directory_and_leaves_no_scratch_file(self):
        self.assertEqual(self.send(self.form("A?")).code, 0)
        self.assertEqual(sorted(p.name for p in self.ledger.parent.iterdir()),
                         ["decisions", "decisions.json", "decisions.md"])
        self.assertEqual(list(self.data()), ["schemaVersion", "published", "notesPublished", "links"])
        self.assertEqual([p.name for p in (self.ledger.parent / "decisions").iterdir()], ["D1.json"])
        self.assertTrue(self.ledger.read_bytes().endswith(b"\n"))

    def test_each_save_keeps_the_file_before_it_as_a_backup(self):
        self.add("A?")
        first = self.ledger.read_bytes()
        self.add("B?")
        second = self.ledger.read_bytes()
        self.assertEqual(Path(str(self.ledger) + ".bak").read_bytes(), first)
        self.ok("shown", "D1", "--where", "reply 1")
        self.assertEqual(Path(str(self.ledger) + ".bak").read_bytes(), second)
        self.assertEqual(sorted(p.name for p in self.ledger.parent.iterdir()), ["decisions.json", "decisions.json.bak", "decisions.md"])

    def test_reading_never_writes(self):
        self.use_fixture()
        before = self.ledger.read_bytes()
        for command in (["summary"], ["check"], ["list"], ["list", "--json"], ["render", "--out", str(self.root / "o.md")]):
            self.ok(*command)
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.ledger.parent.iterdir()), ["decisions.json"])

    def test_text_that_is_not_utf8_is_refused_and_nothing_is_saved(self):
        form = json.dumps(self.form("A?", tradeoff="bad BYTE")).encode().replace(b"BYTE", b"\xff byte")
        self.refused(self.run_cli("submit", "-", stdin=form), "nothing was saved", "utf-8")
        self.assertFalse(self.ledger.exists())
        self.version_7()
        before = self.ledger.read_bytes()
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), *self.on_form(("import", "--question", "A?")), "--ruling",
                               b"bad \xff byte", "--at", "2026-12-14T09:30:00Z", "--ledger", str(self.ledger)],
                              cwd=str(self.work), env=self.env(),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        self.refused(Result(done), "UTF-8")
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_an_unwritable_output_is_refused_and_leaves_no_scratch_file(self):
        self.use_fixture()
        target = self.root / "out"
        target.mkdir()
        self.refused(self.run_cli("render", "--out", str(target)), str(target))
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.name.startswith("out")), ["out"])

    def test_list_filters_and_prints_the_whole_entry_as_json(self):
        self.use_fixture()
        ids = lambda *flags: [line.split()[0] for line in self.ok("list", *flags).out.splitlines()]
        self.assertEqual(ids(), ["D1", "D2", "D3", "D4", "D5", "D6"])
        self.assertEqual(ids("--status", "open"), ["D1", "D2"])
        self.assertEqual(ids("--status", "answered", "--status", "vetoed"), ["D3", "D6"])
        self.assertEqual(ids("--unshown"), ["D2", "D5"])
        shown = json.loads(self.ok("list", "--json", "--unshown").out)
        self.assertEqual([e["id"] for e in shown], ["D2", "D5"])
        self.assertEqual(shown[1], self.data()["entries"][4])
        self.refused(self.run_cli("list", "--status", "closed"), "closed")

    def test_the_command_line_refuses_in_one_line_too(self):
        self.refused(self.run_cli("nonsense", ledger=False), "nonsense")
        self.refused(self.run_cli("summary", "--bogus"), "--bogus")
        self.refused(self.run_cli("publish"), "URL")
        self.refused(self.run_cli("publish", "https://x.test", "--clear"), "not both")
        self.assertEqual(self.run_cli("--help", ledger=False).code, 0)


class Where(CliTest):
    def test_unknown_delivery_and_cross_repository_ledgers_do_not_bypass_the_owner_page(self):
        repo, nested = self.make_repository()
        self.sent(self.form("Ship?"), ledger=False, cwd=repo)
        for command in (("publication", "--check"), ("publication", "--file"), ("card", "--unshown"),
                        ("shown", "D1", "--where", "thread")):
            self.refused(self.run_cli(*command, ledger=False, cwd=nested), "harness-discovery")
        self.refused(self.run_cli("summary", cwd=repo), "shared ledger")
        (self.work / ".git").write_text("gitdir: ../repo/.git/worktrees/work\n")
        target = repo / ".nthplusio-skills/decisions.json"
        self.refused(self.run_cli("summary", "--ledger", str(target), cwd=self.work, ledger=False), "harness-discovery")
        self.sent(self.form("Next?"), "submit", "--ledger", str(target), cwd=self.work, ledger=False)
        self.assertEqual(sorted(p.name for p in target.with_suffix("").iterdir()), ["D1.json", "D2.json"])
        self.assertFalse((self.work / ".nthplusio-skills").exists())

    def test_discovery_requires_a_destination_and_config_owns_the_only_path(self):
        repo, nested = self.make_repository()
        directory = repo / ".nthplusio-skills"
        directory.mkdir()
        (directory / "discovery.json").write_text(json.dumps(
            {"schema_version": 1, "harnesses": {"Example": {"artifacts": [{"id": "page"}]}}}))
        config = directory / "config.json"
        values = {"ledger": "decisions-release.json"}
        config.write_text(json.dumps({"schema_version": 1, "sections": {"decisions": values}}))
        self.sent(self.form("Ship?"), ledger=False, cwd=nested)
        self.assertTrue((directory / values["ledger"]).is_file())
        self.refused(self.send(self.form("Split?"), "submit", "--ledger", ".amp/private.json",
                               ledger=False, cwd=repo), "shared ledger")
        self.refused(self.run_cli("publication", "--check", ledger=False, cwd=repo), "harness-discovery")
        self.refused(self.run_cli("publication", "--file", ledger=False, cwd=repo), "harness-discovery")
        discovery = directory / "discovery.json"
        original = discovery.read_bytes()
        template = Path(__file__).resolve().parents[2] / "harness-discovery/assets/discovery.template.json"
        current = json.loads(template.read_text())["schema_version"]
        for version in (current + 1, *range(1, current + 1)):  # a later version fails here until someone reads its shape
            discovery.write_text(json.dumps({"schema_version": version, "harnesses": {
                "Example": {"artifacts": []}, "Desktop": {"artifacts": [{"id": "local-file"}]}}}))
            result = self.run_cli("publication", "--file", "--check", ledger=False, cwd=repo)
            self.assertEqual(result.code, int(version > current), version)
        discovery.write_bytes(original)
        self.refused(self.run_cli("card", "D1", ledger=False, cwd=repo), "harness-discovery")
        values["publication"] = "document"
        config.write_text(json.dumps({"schema_version": 1, "sections": {"decisions": values}}))
        personal = self.root / ".config/nthplusio-skills/config.json"
        personal.parent.mkdir(parents=True)
        overrides = {"decisions": {"ledger": "decisions-private.json", "publication": "file"}}
        personal.write_text(json.dumps({"schema_version": 1, "sections": overrides, "repositories": [
            {"match": {"path": str(repo)}, "sections": overrides}]}))
        self.refused(self.run_cli("publication", "--check", ledger=False, cwd=repo), "Publish")
        self.refused(self.run_cli("publication", "--file", ledger=False, cwd=repo), "already required")

    def make_repository(self, *, as_file=False):
        repository = self.root / "repo"
        nested = repository / "src" / "deep"
        nested.mkdir(parents=True)
        if as_file:  # a linked worktree has a .git file, not a directory
            (repository / ".git").write_text("gitdir: /elsewhere\n", encoding="utf-8")
        else:
            (repository / ".git").mkdir()
        return repository, nested

    def test_the_default_ledger_is_at_the_root_of_the_repository_whatever_the_working_directory(self):
        for as_file in (False, True):
            with self.subTest(git_file=as_file):
                shutil.rmtree(self.root / "repo", ignore_errors=True)
                repository, nested = self.make_repository(as_file=as_file)
                for cwd in (repository, nested):
                    self.sent(self.form(f"From {cwd.name}?"), ledger=False, cwd=cwd)
                expected = repository / ".nthplusio-skills" / "decisions.json"
                records = sorted(expected.with_suffix("").glob("D*.json"))
                self.assertEqual([json.loads(record.read_text())["ask"]["question"] for record in records],
                                 ["From repo?", "From deep?"])
                self.assertFalse((nested / ".nthplusio-skills").exists())
                (expected.parent / "config.json").write_text(json.dumps(
                    {"schema_version": 1, "sections": {"decisions": {"publication": "file"}}}))
                self.assertEqual(self.ok("summary", ledger=False, cwd=nested).out,
                                 self.ok("summary", ledger=False, cwd=repository).out)
                self.assertIn("From deep?", expected.with_suffix(".md").read_text())

    def test_outside_a_repository_the_default_is_refused_and_a_path_still_works(self):
        for command in (["summary"], ["check"]):
            self.refused(self.run_cli(*command, ledger=False), "Git repository", "--ledger")
        self.refused(self.send(self.form("A?"), ledger=False), "Git repository", "--ledger")
        self.assertEqual(self.ok("summary", cwd=self.work).out, "Decisions: none open.\n")

    def test_the_search_for_a_repository_stops_below_the_ceiling(self):
        (self.root / ".git").mkdir()  # a repository above the working directory, behind GIT_CEILING_DIRECTORIES
        self.refused(self.run_cli("summary", ledger=False), "Git repository")

    def test_a_relative_ledger_path_is_relative_to_the_working_directory(self):
        self.sent(self.form("A?"), "submit", "--ledger", "here/decisions.json", ledger=False)
        self.assertTrue((self.work / "here" / "decisions.json").exists())
        other = self.root / "other"
        other.mkdir()
        self.assertTrue(self.ok("summary", "--ledger", str(self.work / "here" / "decisions.json"), ledger=False, cwd=other)
                        .out.startswith("Decisions: 1 open"))

    def test_the_same_ledger_gives_the_same_line_from_any_directory(self):
        self.use_fixture()
        lines = {self.ok("summary", cwd=cwd).out for cwd in (self.work, self.root, self.ledger.parent)}
        self.assertEqual(len(lines), 1)


class Render(CliTest):
    def test_first_card_and_last_ruling_need_their_own_publication_receipts(self):
        self.version_7()
        url = "https://example.test/page"
        self.ok("publication", "--document")
        self.add("Ship?")
        page = self.ledger.with_suffix(".md")
        self.assertIn("### D1. Ship?", page.read_text())
        self.ok("publish", url)
        for selection in ("D1", "--unshown"):
            self.refused(self.run_cli("card", selection), "Publish")
        self.refused(self.run_cli("shown", "--all", "--where", url), "Publish")
        revision = json.loads(self.ok("publication").out)["revision"]
        self.refused(self.run_cli("publish", str(page), "--revision", revision), "published URL")
        self.ok("publish", url, "--revision", revision)
        self.ok("publication", "--check")
        self.ok("shown", "--all", "--where", url)
        self.assertEqual(json.loads(self.ok("publication", "--check").out)["revision"], revision)
        saved = self.run_cli("answer", "D1", "--ruling", "Yes, ship.", "--source", "owner", "--where", "reply 2")
        self.assertEqual(saved.code, 0)
        self.assertIn(url, saved.err)
        self.assertIn("Yes, ship.", page.read_text())
        self.refused(self.run_cli("publication", "--check"), url)
        self.refused(self.run_cli("publish", url, "--revision", revision), "current rendered revision")
        status = json.loads(self.ok("publication").out)
        self.assertEqual(status["publishedRevision"], revision)
        self.ok("publish", url, "--revision", status["revision"])
        self.ok("publication", "--check")
        page.unlink()
        self.refused(self.run_cli("publication", "--check"), "render")

    def test_advice_does_not_settle_an_owner_gate(self):
        self.add("Ship?", blocks=["release"])
        self.ok("shown", "D1", "--where", "reply 1")
        self.ok("refer", "D1", "--party", "reviewer", "--where", "message 2")
        self.assertIn("Consulting reviewer", self.ledger.with_suffix(".md").read_text())
        self.refused(self.run_cli("answer", "D1", "--source", "owner", "--where", "the security specialist",
                                  "--ruling", "Reviewer recommends shipping"), "separate owner message")
        for source in ([], ["--source", "helper"], ["--source", "owner", "--where", " "]):
            self.refused(self.run_cli("answer", "D1", "--ruling", "I recommend shipping", *source), "--source owner")
        self.assertIn("1 open, 1 blocking", self.summary())
        self.ok("answer", "D1", "--where", "owner reply 4", "--ruling", "Ship it.")
        self.assertEqual(self.entry("D1")["ruling"]["where"], "owner reply 4")

    def render(self):
        path = Path(self.ok("render").out.strip())
        self.assertEqual(path, self.ledger.with_name("decisions.md"))
        return path.read_text(encoding="utf-8")

    def rows(self, text):
        return [line for line in text.splitlines() if re.match(r"\| D\d+ \|", line)]

    def test_orders_open_blocking_then_open_then_standing_then_the_rulings(self):
        self.use_fixture()
        self.ok("edit", "D1", "--no-blocks")
        self.ok("edit", "D2", "--block", "report")  # the later ask now blocks, so it comes first
        text = self.render()
        order = [text.index(marker) for marker in (
            "## Waiting on you", "### D2.", "### D1.", "## Decided without you", "- **D5.**", "## Rulings")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(len(set(order)), 6)

    def test_the_rulings_run_newest_first(self):
        self.use_fixture()
        # D4 was withdrawn at 15:30Z, D6 vetoed at 17:00Z, and D3 answered at 16:00 in UTC-6, which is 22:00Z.
        self.assertEqual([row.split(" | ")[0] for row in self.rows(self.render())], ["| D3", "| D6", "| D4"])

    def test_an_open_ask_shows_its_card_and_a_closed_entry_is_one_row(self):
        self.use_fixture()
        text = self.render()
        self.assertIn("### D1. Which branch does the final pull request target?\n\n**Recommendation:** Target main.", text)
        for line in self.ok("card", "D1").out.splitlines()[1:]:  # the page's card is the reply's, under a heading
            self.assertIn(line, text)
        self.assertIn("- **Holding up:** `final-check`, `open-pr`", text)
        self.assertIn("- **D5.** Name the file decisions.json. Chosen by the lead, because the skill's other files "
                      "use plain names.", text)
        d3, d6, d4 = self.rows(text)
        self.assertEqual(d3, "| D3 | Keep the old column names? | Answered: \u201cKeep them. But rename `qty` to "
                             "`quantity`.\u201d Owner message: thread message 40. | 2026-12-14 |")
        self.assertEqual(d6, "| D6 | Skip the browser tests. | Vetoed: \u201cNo, run them.\u201d | 2026-12-14 |")
        self.assertEqual(d4, "| D4 | Use the staging database? | Withdrawn: The task no longer needs a database. | "
                             "2026-12-14 |")
        for closed in ("D3", "D4", "D6"):  # what a closed entry's card said is not printed again
            self.assertNotIn(self.entry(closed)["why"], text)
        self.assertIn("2 open (1 blocking), 1 decided without you.", text)

    def test_a_long_ruling_stays_one_short_row(self):
        self.add("A?")
        self.ok("shown", "D1", "--where", "reply 1")
        self.ok("answer", "D1", "--ruling", "first | second\n" + "word " * 200)
        row, = self.rows(self.render())
        self.assertLess(len(row), 260)
        self.assertIn("first \\| second word", row)
        self.assertIn("\u2026", row)

    def test_a_notes_file_is_linked_and_never_printed(self):
        self.add("A?")
        self.add("B?")
        notes = Path(self.ok("notes", "D1").out.strip())
        notes.write_text(notes.read_text(encoding="utf-8") + "\nEVIDENCE-ONLY-HERE\n", encoding="utf-8")
        text = self.render()
        # no address of published notes is recorded, so the page gives the path as text: a link would open nothing
        self.assertIn(f"- **Detail:** `{notes}`", text)
        self.assertNotIn("](", text)
        self.assertNotIn("D2", text.split("### D2.")[0].split("Detail")[1])
        self.assertNotIn("EVIDENCE-ONLY-HERE", text)
        self.assertNotIn("EVIDENCE-ONLY-HERE", self.ok("card", "D1").out)
        self.ok("shown", "D1", "--where", "reply 1")
        self.ok("answer", "D1", "--ruling", "the first")
        row, = self.rows(self.render())
        self.assertIn(f"A? (`{notes}`)", row)

    def test_notes_are_linked_once_the_ledger_says_where_they_are_published(self):
        self.add("A?")
        self.add("B?")
        self.add("Workers push branches.", kind="decided", why="Chosen by the lead.")
        for ident in ("D1", "D3"):
            self.ok("notes", ident)
        self.assertEqual(self.ok("publish-notes", "https://example.test/notes").out,
                         "notes published: https://example.test/notes\n")
        before = self.entry("D1")["shown"]
        text = self.render()
        self.assertIn("- **Detail:** [D1 notes](https://example.test/notes)", text)  # one page holds every file
        self.assertIn("Chosen by the lead. To undo: revert it. Detail: [D3 notes](https://example.test/notes)", text)
        self.assertNotIn("D2 notes", text)  # D2 has no notes file
        self.assertIn("- **Detail:** [D1 notes](https://example.test/notes)", self.ok("card", "D1").out)
        self.ok("publish-notes", "https://example.test/tree/decisions/{id}.md")  # one file per decision
        text = self.render()
        self.assertIn("[D1 notes](https://example.test/tree/decisions/D1.md)", text)
        self.assertIn("[D3 notes](https://example.test/tree/decisions/D3.md)", text)
        self.assertEqual(self.entry("D1")["shown"], before)  # where notes are published is no change to a card
        self.ok("publish-notes", "--clear")
        self.assertNotIn("](", self.render())
        self.refused(self.run_cli("publish-notes"), "{id}", "render --notes")
        self.refused(self.run_cli("publish-notes", "two words"), "no spaces")
        self.refused(self.run_cli("publish-notes", "https://x.test", "--clear"), "not both")

    def test_the_notes_page_holds_every_notes_file_under_its_decision(self):
        self.add("Which base branch?")
        self.add("B?")
        self.add("Workers push branches.", kind="decided", why="Chosen by the lead.")
        first = Path(self.ok("notes", "D1").out.strip())
        first.write_text(first.read_text(encoding="utf-8").replace(
            "## Evidence\n", "## Evidence\n\nThe dry run took 5 h 48 m.\n\n```sh\n# not a heading\n```\n"),
            encoding="utf-8")
        Path(self.ok("notes", "D3").out.strip()).write_text("Only this line.\n", encoding="utf-8")
        done = self.run_cli("render", "--notes")
        page = self.ledger.with_name("decisions-notes.md")
        self.assertEqual((done.code, done.out), (0, f"{page}\n"))
        self.assertIn("note: publish this file", done.err)
        self.assertIn("publish-notes", done.err)
        self.assertEqual(done.err.count("\n"), 1)
        text = page.read_text(encoding="utf-8")
        self.assertNotIn("5 h 48 m", self.ledger.with_name("decisions.md").read_text())
        order = [text.index(part) for part in (
            "# Decision notes\n", "## D1. Which base branch?\n", "### Evidence\n", "The dry run took 5 h 48 m.",
            "# not a heading\n", "### Ruled out\n", "## D3. Workers push branches.\n\nOnly this line.\n")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("D2", text)  # it has no notes file
        self.assertNotIn("# D1 notes", text)  # the file's own title gives way to the heading
        self.assertNotIn("does not show this file", text)
        self.assertNotIn("\n\n\n", text)
        self.assertTrue(text.endswith("An edit made on this page is lost._\n"))
        self.ok("publish-notes", "https://example.test/notes")
        again = self.run_cli("render", "--notes", "--out", str(self.root / "n.md"))
        self.assertEqual(again.out, f"{self.root / 'n.md'}\n")
        self.assertIn("note: replace the whole content of https://example.test/notes with this file", again.err)
        self.ok("publish-notes", "https://example.test/decisions/{id}.md")
        self.assertEqual(self.run_cli("render", "--notes").err, "")  # the files are published one each
        self.fresh("none")
        self.add("A?")
        self.run_cli("render", "--notes")
        self.assertIn("No decision has notes.", self.ledger.with_name("decisions-notes.md").read_text(encoding="utf-8"))

    def test_render_says_when_the_published_page_names_notes_the_owner_cannot_open(self):
        self.add("A?")
        self.ok("publish", "https://example.test/decisions")
        self.assertNotIn("notes", self.run_cli("render").err)  # no decision has a notes file
        self.ok("notes", "D1")
        err = self.run_cli("render").err
        self.assertEqual(err.count("\n"), 1)
        for part in ("note: replace the whole content of https://example.test/decisions",
                     "1 decision(s) have notes the page names by path only", "render --notes", "publish-notes"):
            self.assertIn(part, err)
        self.ok("publish-notes", "https://example.test/notes")
        self.assertNotIn("by path only", self.run_cli("render").err)

    def test_a_named_link_is_at_the_top_of_the_page(self):
        self.version_7()
        self.assertEqual(self.ok("link", "Decisions 1 to 59, archive", "https://example.test/archive").out,
                         "links: Decisions 1 to 59, archive\n")
        self.assertIn("No decisions recorded.\n\nSee also: [Decisions 1 to 59, archive](https://example.test/archive).",
                      self.render())  # an empty ledger's page carries it too
        self.add("A?")
        self.ok("shown", "D1", "--where", "reply 1")
        self.ok("publish", "https://example.test/decisions")
        self.ok("link", "The run (report)", "https://example.test/a_(b)")
        self.run_cli("render")  # it notes on stderr that the published page is now stale
        lines = self.ledger.with_name("decisions.md").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[4:5], ["See also: [Decisions 1 to 59, "
                                      "archive](https://example.test/archive), [The run (report)]"
                                      "(https://example.test/a_%28b%29)."])
        self.assertIsNotNone(self.entry("D1")["shown"])  # a link is no change to a card
        self.ok("link", "decisions 1 to 59, ARCHIVE", "https://example.test/moved")  # the same label replaces
        self.assertEqual(self.data()["links"], [{"label": "decisions 1 to 59, ARCHIVE", "url": "https://example.test/moved"},
                                                {"label": "The run (report)", "url": "https://example.test/a_(b)"}])
        self.assertEqual(self.ok("link", "the run (report)", "--remove").out, "links: decisions 1 to 59, ARCHIVE\n")
        self.ok("link", "Decisions 1 to 59, archive", "--remove")
        self.run_cli("render")
        self.assertNotIn("See also", self.ledger.with_name("decisions.md").read_text(encoding="utf-8"))

    def test_link_refuses_what_would_put_more_than_a_name_on_the_page(self):
        self.ok("link", "Archive", "https://example.test/archive")
        before = self.ledger.read_bytes()
        for args, needles in ((["link", "Archive"], ["--remove", "not both"]),
                              (["link", "Archive", "https://x.test", "--remove"], ["not both"]),
                              (["link", "Elsewhere", "--remove"], ["no link labelled Elsewhere", "Archive"]),
                              (["link", sentence(9), "https://x.test"], ["8 words", "notes file"]),
                              (["link", " ", "https://x.test"], ["8 words"]),
                              (["link", "Report", "two words"], ["no spaces"])):
            with self.subTest(args=args):
                self.refused(self.run_cli(*args), *needles)
        for n in range(4):
            self.ok("link", f"Page {n}", f"https://example.test/{n}")
        self.refused(self.run_cli("link", "One more", "https://example.test/6"), "at most 5", "--remove")
        self.ok("link", "Page 0", "https://example.test/again")  # replacing one is not one more
        self.assertNotEqual(self.ledger.read_bytes(), before)

    def test_the_rulings_table_gives_the_decision_whole(self):
        long = "Is " + sentence(29, end="?")  # 30 words, the most a form takes, and more than 140 characters
        self.assertGreater(len(long), 140)
        self.add(long)
        self.ok("shown", "D1", "--where", "reply 1")
        self.ok("answer", "D1", "--ruling", "Yes.")
        self.ok("import", "--question", sentence(30, "?"), "--ruling", "Yes.", "--at", "2026-12-14T09:30:00-06:00")
        first, second = self.rows(self.render())
        self.assertIn(f"| {long} |", first)
        self.assertIn(f"| {sentence(30, '?')} |", second)
        self.assertNotIn("…", first + second)

    def test_leaves_out_a_section_with_nothing_in_it_and_says_so_for_an_empty_ledger(self):
        self.add("A", kind="decided")
        text = self.render()
        self.assertIn("## Decided without you", text)
        for title in ("Waiting on you", "## Rulings"):
            self.assertNotIn(title, text)
        self.fresh("empty")
        self.assertIn("No decisions recorded.", self.render())

    def test_the_page_ends_by_saying_it_is_written_from_the_ledger_and_never_edited(self):
        last = "_Rendered from the decisions ledger and replaced whole after each change. An edit made on this page is lost._"
        self.assertEqual(self.render().rstrip("\n").splitlines()[-1], last)  # an empty ledger's page too
        self.use_fixture()
        text = self.render()
        self.assertEqual(text.rstrip("\n").splitlines()[-1], last)
        self.assertEqual(text.count(last), 1)

    def test_names_the_published_page_and_is_the_same_each_time(self):
        self.use_fixture()
        self.assertEqual(self.run_cli("render").err, "")  # nothing is published, so there is no page to replace
        self.ok("publish", "https://example.test/decisions")
        done = self.run_cli("render")
        self.assertEqual((done.code, done.out), (0, f"{self.ledger.with_name('decisions.md')}\n"))
        self.assertEqual(done.err.count("\n"), 1)
        for part in ("note: replace the whole content of https://example.test/decisions with this file",
                     "never edited by hand"):
            self.assertIn(part, done.err)
        first = self.ledger.with_name("decisions.md").read_text(encoding="utf-8")
        self.assertNotIn("Published at", first)  # recording a URL cannot change the uploaded bytes
        self.run_cli("render")
        self.assertEqual(self.ledger.with_name("decisions.md").read_text(encoding="utf-8"), first)

    def test_a_multi_line_question_stays_on_its_heading_line(self):
        self.add("First line\nsecond line?")
        heading = next(line for line in self.render().splitlines() if line.startswith("### D1"))
        self.assertEqual(heading, "### D1. First line second line?")

    def test_out_writes_where_asked_and_not_beside_the_ledger(self):
        self.use_fixture()
        out = self.root / "elsewhere" / "ledger.md"
        self.assertEqual(self.ok("render", "--out", str(out)).out.strip(), str(out))
        self.assertTrue(out.exists())
        self.assertFalse(self.ledger.with_name("decisions.md").exists())


class Card(CliTest):
    """The card an agent shows its owner is built from the entry's fields, the same way every time."""

    def test_an_ask_reads_question_recommendation_then_what_the_owner_needs(self):
        self.sent({"template": "approval", "question": "Backfill before Friday, or ship with new orders only?",
                   "why": "Finance asked for a tax region.", "now": "Only new orders fill the column.",
                   "example": "Order 88231 waits a week.",
                   "options": [{"text": "Backfill first. The release moves to Monday."},
                               {"text": "Ship now and backfill next week.", "recommended": {
                                   "because": "The release stays on Friday.",
                                   "gives_up": "A week of incomplete reports."}}],
                   "blocks": ["cut-release-branch", "build-41/final-check"]})
        self.assertEqual(self.ok("card", "D1").out, "\n".join([
            "**D1. Backfill before Friday, or ship with new orders only?**",
            "",
            "**Recommendation:** (b) Ship now and backfill next week. The release stays on Friday.",
            "",
            "- **Why it's asked:** Finance asked for a tax region.",
            "- **Now:** Only new orders fill the column.",
            "- **Example:** Order 88231 waits a week.",
            "- **Options:**",
            "  - (a) Backfill first. The release moves to Monday.",
            "  - (b) Ship now and backfill next week.",
            "- **Tradeoff:** A week of incomplete reports.",
            "- **Holding up:** `cut-release-branch`, `build-41/final-check`",
        ]) + "\n")

    def test_an_action_only_the_owner_can_take_lists_its_steps(self):
        self.add("Will you sign in to staging?", recommendation="Sign in today.", why="The account needs your code.",
                 now="The test has not run.", steps=["Open the console.", "Say so here."],
                 if_wait="The cutover waits.")
        card = self.ok("card", "D1").out
        self.assertIn("**Recommendation:** Sign in today.\n", card)
        self.assertIn("- **What you do:**\n  1. Open the console.\n  2. Say so here.\n- **If you wait:** The cutover "
                      "waits.\n- **Holding up:** nothing yet\n", card)
        self.assertNotIn("Options", card)
        self.assertEqual(self.entry("D1")["options"], [])

    def test_a_choice_made_without_asking_is_one_line(self):
        self.add("Workers push branches.", kind="decided", why="One pull request per run.")
        self.assertEqual(self.ok("card", "D1").out, "- **D1.** Workers push branches. Decided by the lead. One pull "
                                                    "request per run. To undo: revert it.\n")

    def test_unshown_prints_the_asks_then_the_choices_still_to_show(self):
        self.add("A?")
        self.add("B", kind="decided")
        self.add("C?")
        self.ok("shown", "D3", "--where", "reply 1")
        out = self.ok("card", "--unshown").out
        order = [out.index(marker) for marker in ("**D1. A?**", "**Decided without you**", "- **D2.** B")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("D3", out)
        self.ok("shown", "--all", "--where", "reply 2")
        self.assertEqual(self.ok("card", "--unshown").out, "nothing is waiting to be shown\n")

    def test_card_needs_ids_or_unshown_and_writes_nothing(self):
        self.add("A?")
        before = self.ledger.read_bytes()
        names = sorted(p.name for p in self.ledger.parent.iterdir())
        self.refused(self.run_cli("card"), "--unshown")
        self.refused(self.run_cli("card", "D1", "--unshown"), "not both")
        self.refused(self.run_cli("card", "D9"), "D9", "D1")
        self.ok("card", "D1")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.ledger.parent.iterdir()), names)


class ManyOptions(CliTest):
    """A card holds up to 26 options, and its recommendation is one of them."""

    def choice(self, count, recommend=1):
        """A choice form of count numbered options, with the one at recommend flagged."""
        options = [{"text": f"Choice number {index + 1}.", "then": "Done."} for index in range(count)]
        options[recommend]["recommended"] = {"because": "It costs least."}
        return {"template": "choice", "question": "Which one?", "why": "Two teams differ.",
                "now": "Nothing has started.", "options": options}

    def test_five_and_twelve_options_print_one_letter_each(self):
        for count, letters in ((5, "abcde"), (12, "abcdefghijkl")):
            with self.subTest(count=count):
                ident = self.sent(self.choice(count, recommend=count - 1))
                printed = self.ok("card", ident).out
                for index, letter in enumerate(letters):
                    self.assertIn(f"  - ({letter}) Choice number {index + 1}. Done.\n", printed)
                self.assertEqual(self.entry(ident)["recommendation"],
                                 f"({letters[-1]}) Choice number {count}. Done. It costs least.")

    def test_the_whole_card_cap_grows_only_past_four_options(self):
        def add(count, tradeoff):
            # One word of question, 31 of why, 10 of now, 8 of reason: 50 before the options, which hold 20 words
            # and then 30 each, the then being one of them.
            options = [{"text": sentence(29 if index else 19), "then": "end."} for index in range(count)]
            options[0]["recommended"] = {"because": sentence(8), "gives_up": sentence(tradeoff)}
            return self.send({"template": "choice", "question": "A?", "why": sentence(31), "now": sentence(10),
                              "options": options})

        for count, cap in ((4, 170), (5, 200), (12, 410)):
            with self.subTest(count=count):
                self.refused(add(count, 11), f"the card is {cap + 1} words", f"holds {cap}")
                self.assertEqual(add(count, 10).code, 0)

    def test_the_recommendation_is_built_from_the_option_it_names(self):
        self.sent(self.choice(3))
        self.assertEqual(self.entry("D1")["recommendation"], "(b) Choice number 2. Done. It costs least.")
        form = self.card_form("D1")
        del form["options"][1]["recommended"]
        form["options"][2]["recommended"] = {"because": "It is safest."}
        self.sent(form, "edit", "D1")
        self.assertEqual(self.entry("D1")["recommendation"], "(c) Choice number 3. Done. It is safest.")
        form = self.card_form("D1", no_recommendation="Finance has not priced any.")
        del form["options"][2]["recommended"]
        self.sent(form, "edit", "D1")
        self.assertIn("**Recommendation:** None. Finance has not priced any.\n", self.ok("card", "D1").out)

    def test_a_recommendation_apart_from_the_options_is_refused_and_nothing_is_saved(self):
        self.sent(self.choice(3))
        before = self.ledger.read_bytes()
        apart, two, bare = self.choice(3), self.choice(3), self.choice(3)
        del apart["options"][1]["recommended"]
        two["options"][2]["recommended"] = {"because": "It is safest."}
        bare["options"][1]["recommended"] = {"gives_up": "A week."}
        for form, needles in (
                (dict(apart, recommended={"because": "Take the last."}), ["the choice form has no field recommended"]),
                (dict(apart, recommendation="Take y."), ["no field recommendation", "nothing is recommended"]),
                (two, ["options[1] and options[2] are both recommended"]),
                (dict(self.choice(3), no_recommendation="Nobody can."), ["both recommends and gives no_recommendation"]),
                (bare, ["options[1].recommended.because is required"])):
            for command in (("submit",), ("edit", "D1"), ("replace", "D1")):
                with self.subTest(needles=needles, command=command[0]):
                    self.refused(self.send(form, *command), *needles)
                    self.assertEqual(self.ledger.read_bytes(), before)

    def test_one_refusal_names_every_fault(self):
        self.sent(self.choice(2))
        before = self.ledger.read_bytes()
        flag = {"because": "r"}
        many = {"template": "choice", "question": "A statement.", "why": sentence(41), "after": ["D9"],
                "options": [{"text": "x", "then": "y.", "recommended": flag},
                            {"text": sentence(30), "then": "end.", "recommended": flag}]}
        self.refused(self.send(many, "submit", "--at", "today", "--level", "low"),
                     "question mark", "why is 41 words", "both recommended", "options[1] is 31 words", "D9",
                     "--at today", "--row", "now is missing")
        one = self.card_form("D1", why=sentence(41), now=sentence(41))
        one["options"] = one["options"][1:]
        self.refused(self.send(one, "edit", "D1"), "why is 41 words", "now is 41 words", "two or more options")
        blank = {"template": "action", "question": "B?", "why": "w", "now": "n", "recommended": flag,
                 "steps": [" "], "if_wait": "x", "blocks": [5]}
        self.refused(self.send(blank), "steps is missing", "blocks[0]")
        self.refused(self.run_cli("edit", "D1", "--block", ""), "entries[0].blocks[0]")
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_a_fault_only_the_save_would_find_is_named_with_the_rest(self):
        self.add("Which one?")
        before = self.ledger.read_bytes()
        # "Decided by the lead." and "To undo: revert it." are 8 words around the why.
        self.refused(self.send(self.form("Kept it.", kind="decided", why=sentence(33)), "submit", "--level", "low",
                               "--row", "material-one", "--policy-version", "1"),
                     "why, with by and undo, is 41 words", "requires the owner")
        self.refused(self.send(self.form("", why=sentence(41))), "question is missing", "why is 41 words")
        self.refused(self.send(self.card_form("D1", why=sentence(41)), "replace", "D1", "--at", "today"),
                     "why is 41 words", "--at today")
        self.assertEqual(self.ledger.read_bytes(), before)


class AnswerSupersedes(CliTest):
    """A ruling and the decisions it replaces are one save."""

    def ruled(self, question, *flags):
        ident = self.add(question)
        self.ok("shown", ident, "--where", "reply")
        self.ok("answer", ident, "--ruling", "yes", *flags)
        return ident

    def test_one_command_records_the_ruling_and_what_it_replaces(self):
        self.ruled("One?")
        self.add("A choice", kind="decided")
        self.add("Three?")
        self.ok("shown", "D3", "--where", "reply")
        self.assertEqual(self.ok("answer", "D3", "--ruling", "no", "--supersedes", "D1", "--supersedes", "d2").out,
                         "D3 answered; superseded D1, D2\n")
        self.assertEqual([self.entry(i)["supersededBy"]["by"] for i in ("D1", "D2")], ["D3", "D3"])
        self.assertEqual([self.entry(i)["status"] for i in ("D1", "D2", "D3")], ["answered", "superseded", "answered"])
        self.assertEqual(self.entry("D1")["supersededBy"]["at"], self.entry("D3")["ruling"]["at"])

    def test_it_refuses_wherever_supersede_does_and_saves_nothing(self):
        self.ruled("In force?")  # D1
        self.ruled("Replaced already?")  # D2
        self.ruled("Its successor?", "--supersedes", "D2")  # D3
        self.add("Still open?")  # D4
        self.ruled("Owes work?")  # D5
        self.ok("consequence", "D5", "--kind", "work", "--what", "Change the form.", "--task", "one/form")
        self.ruled("Ruled later?", "--at", "2999-01-01T00:00:00Z")  # D6
        self.add("The new one?")  # D7
        self.ok("shown", "D7", "--where", "reply")
        before = self.ledger.read_bytes()
        for old, needle in (("D7", "cannot supersede itself"), ("D4", "only a decision in force"),
                            ("D2", "superseded by D3"), ("D5", "still owes D5.1"), ("D6", "not the later ruling"),
                            ("D99", "no entry")):
            with self.subTest(old=old):
                result = self.run_cli("answer", "D7", "--source", "owner", "--where", "message", "--ruling", "no",
                                      "--supersedes", "D1", "--supersedes", old)
                self.refused(result, "nothing was saved", needle)
                self.assertEqual(self.ledger.read_bytes(), before)


def sentence(count, end="."):
    return " ".join(["word"] * (count - 1) + ["end" + end])


class Limits(CliTest):
    """A card holds what the owner needs in order to choose; the script refuses more and names the notes file."""

    CAPS = {"question": 30, "recommendation": 35, "why": 40, "now": 40, "example": 60, "tradeoff": 40, "if_wait": 40}
    CALLED = {"recommendation": "because", "tradeoff": "gives_up"}  # where a form's field has another name

    def capped(self, name, text):
        fields = {"question": "A?", "why": "The owner asked.", "now": "Not begun."}
        if name in ("recommendation", "if_wait"):  # only a card with steps takes a free-text recommendation
            fields["steps"] = ["Sign in."]
        fields[name] = text
        return self.form(**fields)

    def options(self, *texts):
        """A choice form with these options, the first recommended."""
        options = [{"text": text, "then": "Done."} for text in texts]
        if options:
            options[0]["recommended"] = {"because": "r"}
        return {"template": "choice", "question": "A?", "why": "w", "now": "n", "options": options}

    def test_each_field_takes_its_cap_and_not_a_word_more(self):
        for name, cap in self.CAPS.items():
            with self.subTest(field=name):
                self.fresh("cap-" + name)
                end = "?" if name == "question" else "."
                self.refused(self.send(self.capped(name, sentence(cap + 1, end))),
                             f"{self.CALLED.get(name, name)} is {cap + 1} words", f"gives it {cap}",
                             "decisions.py notes")
                self.assertFalse(self.ledger.exists())
                self.assertEqual(self.sent(self.capped(name, sentence(cap, end))), "D1")

    def test_options_and_steps_are_few_and_short(self):
        many = [f"choice {index}" for index in range(27)]
        self.refused(self.send(self.options(*many)), "27 options were passed", "holds 26")
        self.refused(self.send(self.form("A?", options=["short", sentence(31)])), "options[1] is 31 words", "30")
        self.refused(self.send(self.form("A?", steps=[sentence(41)])), "steps[0] is 41 words", "40")
        six = [f"step {index}" for index in range(6)]
        self.refused(self.send(self.form("A?", steps=six)), "6 steps were passed", "holds 5")
        self.assertFalse(self.ledger.exists())
        self.sent(self.options(*many[:26]))
        self.sent(self.form("A?", options=["short", sentence(30)]))

    def test_the_whole_card_has_a_cap_and_an_example_raises_it(self):
        # The question is 1 word; with 25 + 40 + 40 + 40 and options of 7 and 17, the card is 170 words. The
        # recommended option's 7 words are counted once, not again in the recommendation.
        def card(second, **more):
            return self.form("A?", options=[sentence(7), sentence(second)], because=sentence(25), why=sentence(40),
                             now=sentence(40), tradeoff=sentence(40), **more)

        self.refused(self.send(card(18)), "the card is 171 words", "holds 170", "decisions.py notes")
        self.sent(card(17))
        self.sent(card(17, example=sentence(40)))  # 210 with an example
        self.refused(self.send(card(18, example=sentence(40))), "211 words", "holds 210")

    def test_an_ask_needs_what_the_owner_rules_from(self):
        def whole():
            return self.form("A?", why="w", now="n", options=["a", "b"], because="r")

        flag = whole()
        del flag["options"][0]["recommended"]
        self.refused(self.send(flag), "nothing is recommended")
        for missing in ("why", "now"):
            with self.subTest(missing=missing):
                self.refused(self.send(dict(whole(), **{missing: ""})), f"{missing} is missing")
        base = {"template": "choice", "question": "A?", "why": "w", "now": "n", "no_recommendation": "r"}
        only = {"text": "only one", "then": "Done."}
        self.refused(self.send(base), "two or more options", "has 0")
        self.refused(self.send(dict(base, options=[only])), "two or more options", "has 1")
        self.refused(self.send(dict(base, template="approval", options=[only])), "two or more options", "has 1")
        self.refused(self.send(dict(base, template="action", if_wait="x")), "steps is missing")
        self.refused(self.send(dict(whole(), steps=["s"])), "no field steps")
        self.refused(self.send(dict(whole(), if_wait="x")), "no field if_wait")
        self.refused(self.send(self.form("A?", options=["(a) first", "(b) second"])), "names an option by its letter")
        self.refused(self.send(self.form("A statement.")), "question mark")
        self.assertFalse(self.ledger.exists())

    def test_a_choice_made_without_asking_takes_the_choice_and_why(self):
        self.refused(self.send(self.form("A.", kind="decided", why="")), "why is missing")
        for field, value in (("recommendation", "x"), ("now", "x"), ("example", "x"), ("tradeoff", "x"),
                             ("options", [{"text": "x"}]), ("steps", ["x"])):
            with self.subTest(field=field):
                self.refused(self.send({**self.form("A.", kind="decided"), field: value}),
                             f"the decided form has no field {field}")
        self.refused(self.send(self.form("A.", kind="decided", why=sentence(41))), "49 words")
        self.assertFalse(self.ledger.exists())

    def test_an_edit_past_a_cap_changes_nothing(self):
        self.add("A?")
        before = self.ledger.read_bytes()
        self.refused(self.send(self.card_form("D1", why=sentence(41)), "edit", "D1"), "nothing was saved",
                     "why is 41 words")
        one = self.card_form("D1")
        one["options"] = one["options"][:1]
        self.refused(self.send(one, "edit", "D1"), "two or more options")
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_check_names_a_card_edited_by_hand_past_what_a_form_accepts(self):
        self.add("A?")
        self.add("Workers push branches", kind="decided", why="Chosen by the lead.")
        self.assertEqual(len(self.ok("check").out.splitlines()), 1)
        self.assertIn("- **D2.** Workers push branches. Decided by the lead. Chosen by the lead.",
                      self.ok("card", "D2").out)
        data = self.data()
        data["entries"][0]["why"] = sentence(41)
        self.write_ledger(data)
        out = self.ok("check").out.splitlines()  # the ledger still loads: only a form judges a card
        self.assertEqual(len(out), 2)
        for part in ("note: D1 holds a card a form would refuse", "why is 41 words", "edit"):
            self.assertIn(part, out[1])
        self.ok("summary")


class Import(CliTest):
    """A decision closed before the ledger held it, as on a page kept by hand, goes in from a form."""

    AT = "2026-12-14T09:30:00-06:00"

    def setUp(self):
        super().setUp()
        self.version_7()  # test_forms.py covers a version 8 ledger

    def test_a_ruled_decision_goes_in_closed_under_the_number_the_owner_knows(self):
        self.assertEqual(self.ok("import", "--id", "d19", "--question", "Phase 2 keeps single row actions as buttons?",
                                 "--ruling", "D19a", "--at", self.AT, "--where", "message 40").out, "D19\n")
        entry = self.entry("D19")
        self.assertEqual((entry["kind"], entry["status"], entry["legacy"], entry["shown"], entry["added"]),
                         ("ask", "answered", False, None, self.AT))
        self.assertEqual(entry["ruling"], {"text": "D19a", "at": self.AT, "where": "message 40"})
        self.assertEqual(self.data()["nextId"], 20)
        self.assertEqual(self.add("Next?"), "D20")  # a new decision is numbered on from the imported one
        self.assertEqual(self.ok("import", "--id", "D7", "--question", "An older one?", "--ruling", "Yes.",
                                 "--at", self.AT).out, "D7\n")
        self.assertEqual(self.data()["nextId"], 21)  # an id below the highest moves nothing
        self.assertEqual(self.ok("import", "--question", "No number given?", "--ruling-file", "-", "--at", self.AT,
                                 stdin=b"Do it.\n").out, "D21\n")
        self.assertEqual(self.entry("D21")["ruling"]["text"], "Do it.\n")

    def test_a_dropped_ask_and_a_vetoed_choice_go_in_closed_too(self):
        self.ok("import", "--question", "Save a 473 USD allowance?", "--withdrawn", "The Discount replaced it.",
                "--at", self.AT)
        self.ok("import", "--kind", "decided", "--question", "Skip the browser tests.", "--ruling", "No, run them.",
                "--at", self.AT)
        d1, d2 = self.entry("D1"), self.entry("D2")
        self.assertEqual((d1["status"], d1["withdrawn"]), ("withdrawn", {"at": self.AT, "reason": "The Discount replaced it."}))
        self.assertEqual((d2["kind"], d2["status"], d2["ruling"]["text"]), ("decided", "vetoed", "No, run them."))

    def test_an_imported_decision_waits_on_nobody_and_is_one_row_of_the_page(self):
        self.ok("import", "--id", "D19", "--question", "Phase 2 keeps single row actions as buttons?", "--ruling",
                "D19a", "--at", self.AT)
        self.assertEqual(self.summary(), "Decisions: none open.")
        self.assertEqual(len(self.ok("check").out.splitlines()), 1)  # no field of a card is asked of it
        self.assertEqual(self.ok("card", "--unshown").out, "nothing is waiting to be shown\n")
        page = Path(self.ok("render").out.strip()).read_text(encoding="utf-8")
        self.assertIn("| D19 | Phase 2 keeps single row actions as buttons? | Answered: \u201cD19a\u201d | "
                      "2026-12-14 |", page)
        self.assertNotIn("Waiting on you", page)
        self.refused(self.run_cli("answer", "D19", "--ruling", "Again."), "answered once")
        self.assertTrue(Path(self.ok("notes", "D19").out.strip()).is_file())  # its old card and evidence go here

    def test_import_refuses_what_it_cannot_record_as_closed(self):
        self.ok("import", "--id", "D19", "--question", "One?", "--ruling", "Yes.", "--at", self.AT)
        before = self.ledger.read_bytes()
        q = ["import", "--question", "Two?"]
        for args, needles in (
                (q + ["--ruling", "Yes."], ["--at", "submit"]),
                (q + ["--at", self.AT], ["--ruling", "--withdrawn"]),
                (q + ["--ruling", "Yes.", "--withdrawn", "Dropped.", "--at", self.AT], ["not both"]),
                (q + ["--kind", "decided", "--withdrawn", "Dropped.", "--at", self.AT], ["veto", "decided form"]),
                (q + ["--ruling", "Yes.", "--at", self.AT, "--id", "D19"], ["D19 is already in the ledger", "D20"]),
                (q + ["--ruling", "Yes.", "--at", self.AT, "--id", "19"], ["not an id", "D19"]),
                (q + ["--ruling", "  ", "--at", self.AT], ["owner's own words"]),
                (q + ["--withdrawn", " ", "--at", self.AT], ["reason"]),
                (q + ["--ruling", "Yes.", "--at", "yesterday"], ["offset"]),
                (["import", "--question", sentence(31, "?"), "--ruling", "Yes.", "--at", self.AT],
                 ["question is 31 words", "notes"])):
            with self.subTest(args=args):
                self.refused(self.run_cli(*self.on_form(args)), *needles)
        self.assertEqual(self.ledger.read_bytes(), before)


class Determination(CliTest):
    """An entry routed by orchestrating-work's determination policy records the cell that routed it, and a veto
    names the criteria whose work it invalidates without touching any other entry."""

    def routed(self, question, kind, level, row, criteria=(), evidence=()):
        more = {"level": level, "row": row, "policy_version": "1"}
        if criteria:
            more["criterion"] = list(criteria)
        if evidence:
            more["evidence"] = list(evidence)
        return self.add(question, kind=kind, **more)

    def test_the_determination_round_trips_and_its_actor_follows_the_kind(self):
        ask = self.routed("Which date wins?", "ask", "balanced", "minor-several", ["C2", "C1", "C2"],
                          ["Both dates are in the brief."])
        choice = self.routed("Kept the newer date", "decided", "high", "material-one", ["C4"],
                             ["Reverting is one edit to the plan."])
        plain = self.add("Plain?")
        self.assertEqual(self.entry(ask)["determination"],
                         {"actor": "owner", "level": "balanced", "policyVersion": 1, "row": "minor-several",
                          "criteria": ["C2", "C1"], "evidence": ["Both dates are in the brief."]})
        self.assertEqual(self.entry(choice)["determination"],
                         {"actor": "lead", "level": "high", "policyVersion": 1, "row": "material-one",
                          "criteria": ["C4"], "evidence": ["Reverting is one edit to the plan."]})
        self.assertIsNone(self.entry(plain)["determination"])
        listed = {e["id"]: e["determination"] for e in json.loads(self.ok("list", "--json").out)}
        self.assertEqual(listed, {e["id"]: e["determination"] for e in self.data()["entries"]})

    def test_a_partial_or_unknown_determination_is_refused_and_nothing_is_saved(self):
        self.add("A?")
        before = self.ledger.read_bytes()
        for flags, needles in (
                (["--level", "balanced"], ["--row", "--policy-version"]),
                (["--criterion", "C1"], ["--level", "--row", "--policy-version"]),
                (["--level", "balanced", "--row", "routine-method", "--policy-version", "1"], ["determination.row"]),
                (["--level", "extreme", "--row", "minor-one", "--policy-version", "1"], ["determination.level"]),
                (["--level", "low", "--row", "minor-one", "--policy-version", "0"], ["determination.policyVersion"])):
            with self.subTest(flags=flags):
                self.refused(self.send(self.form("B?"), "submit", *flags), *needles)
                self.assertEqual(self.ledger.read_bytes(), before)

    def test_lead_cannot_record_an_owner_only_choice(self):
        self.refused(self.send(self.form("Change the outcome", kind="decided", why="Faster"), "submit",
                               "--level", "high", "--row", "irreversible", "--policy-version", "1"),
                     "requires the owner")

    def test_a_hand_edit_that_gives_an_ask_to_the_lead_is_refused(self):
        self.routed("Which date wins?", "ask", "low", "minor-one", ["C1"])
        data = self.data()
        data["entries"][0]["determination"]["actor"] = "lead"
        self.write_ledger(data)
        self.refused(self.run_cli("check"), "entries[0].determination.actor", "owner")

    def test_a_veto_names_the_invalidated_criteria_and_leaves_other_evidence_alone(self):
        first = self.routed("Kept the newer date", "decided", "high", "material-one", ["C1", "C2"], ["E1"])
        second = self.routed("Used the short title", "decided", "balanced", "minor-one", ["C3"], ["E2"])
        third = self.add("Plain choice", kind="decided")
        kept = self.entry(second)
        result = self.ok("veto", first, "--ruling", "Use the older date.")
        self.assertEqual(result.out, f"{first} vetoed; work resting on C1, C2 is invalid until checked again\n")
        self.assertEqual(self.entry(second), kept)
        self.assertEqual(self.entry(first)["determination"]["evidence"], ["E1"])
        self.assertEqual(self.ok("veto", third, "--ruling", "No.").out, f"{third} vetoed\n")
        spec = importlib.util.spec_from_file_location("decisions_under_test", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.invalidated(module.load(self.ledger)), {"C1": [first], "C2": [first]})
        self.ok("supersede", second, "--by", third)
        self.assertEqual(module.invalidated(module.load(self.ledger)), {"C1": [first], "C2": [first], "C3": [second]})

    @unittest.skipUnless(os.name == "posix", "permission bits are POSIX")
    def test_nothing_written_is_more_open_than_the_ledger(self):
        self.add("A?")
        os.chmod(self.ledger, 0o640)  # neither the default nor owner-only, so a hard-coded mode cannot pass
        self.add("B?")
        notes = Path(self.ok("notes", "D1").out.strip())
        page = Path(self.ok("render").out.strip())
        backup = Path(str(self.ledger) + ".bak")
        for path in (self.ledger, backup, notes, page):
            with self.subTest(path=path.name):
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o640)


class Version4And5(CliTest):
    """A ledger from before entries recorded their determination and their follow-ups (schemaVersion 4), and the
    two shapes of schemaVersion 5: one recorded the determination, the other the follow-ups and supersession."""

    LEAD = {"actor": "lead", "level": "high", "policyVersion": 1, "row": "minor-one", "criteria": ["C1"],
            "evidence": ["Reverting is one edit."]}
    WORK = {"id": "D3.1", "kind": "work", "what": "Migrate the data", "tasks": ["demo/migrate"], "party": "",
            "next": "", "state": "open", "added": "2026-12-15T09:00:00Z", "implemented": None, "verified": None,
            "resolved": None, "dropped": None}

    def rewritten(self, version, missing, change=lambda entries: None):
        """Writes the fixture as `version` held it, without the entry fields in missing and with change applied,
        reads it, saves it once and returns (what was saved, today's fixture with the same change)."""
        today = json.loads(FIXTURE.read_text(encoding="utf-8"))
        change(today["entries"])
        data = copy.deepcopy(today)
        data["schemaVersion"] = version
        for entry in data["entries"]:
            for name in missing:
                del entry[name]
        self.write_ledger(data)
        before = self.ledger.read_bytes()
        self.ok("check")
        self.assertEqual(self.ledger.read_bytes(), before)  # reading changes nothing
        self.assertIn("decisions.json.bak holds the file as it was",
                      self.run_cli("link", "Archive", "https://example.test/a").err)
        return self.data(), today

    def test_version_4_gains_all_three_fields_and_a_ruling_from_before_is_not_flagged(self):
        data, today = self.rewritten(4, ("determination", "consequences", "supersededBy"))
        self.assertEqual((data["schemaVersion"], data["entries"]), (7, today["entries"]))
        self.assertIsNone(self.entry("D3")["consequences"])  # answered while holding up migrate, before follow-ups
        self.assertNotIn("missing an action link", self.ok("check").out)

    def test_version_5_with_determinations_keeps_them_and_gains_follow_ups(self):
        def routed(entries):
            entries[4]["determination"] = dict(self.LEAD)  # D5, a choice that stands
        data, today = self.rewritten(5, ("consequences", "supersededBy"), routed)
        self.assertEqual((data["schemaVersion"], data["entries"]), (7, today["entries"]))
        self.assertEqual(self.entry("D5")["determination"], self.LEAD)
        self.assertNotIn("missing an action link", self.ok("check").out)
        self.assertEqual(self.ok("veto", "D5", "--ruling", "No.").out,
                         "D5 vetoed; work resting on C1 is invalid until checked again\n")

    def test_version_5_with_follow_ups_keeps_them_and_gains_a_null_determination(self):
        def followed(entries):
            entries[2]["consequences"] = [dict(self.WORK)]  # D3, answered
        data, today = self.rewritten(5, ("determination",), followed)
        self.assertEqual((data["schemaVersion"], data["entries"]), (7, today["entries"]))
        self.assertEqual([item["id"] for item in json.loads(self.ok("obligations", "--json").out)["followUps"]],
                         ["D3.1"])
        self.assertTrue(all(entry["determination"] is None for entry in data["entries"]))


class Version2(CliTest):
    """A ledger from before the page's links and the address of published notes (schemaVersion 2)."""

    def use_version_2(self):
        """Writes the fixture as version 2 held it, and returns it as today's version holds it."""
        today = json.loads(FIXTURE.read_text(encoding="utf-8"))
        data = copy.deepcopy(today)
        data["schemaVersion"] = 2
        del data["links"], data["notesPublished"]
        for entry in data["entries"]:
            del entry["after"], entry["determination"], entry["consequences"], entry["supersededBy"]
        self.write_ledger(data)
        return today

    def test_it_is_read_as_it_is_and_the_first_save_rewrites_it(self):
        old = self.use_version_2()
        before = self.ledger.read_bytes()
        self.ok("summary")
        self.ok("check")
        self.assertIn("## Waiting on you", Path(self.ok("render").out.strip()).read_text(encoding="utf-8"))
        self.assertEqual(self.ledger.read_bytes(), before)  # reading changes nothing
        done = self.run_cli("link", "Archive", "https://example.test/archive")
        self.assertEqual((done.code, done.out), (0, "links: Archive\n"))
        self.assertEqual(done.err.count("\n"), 1)
        self.assertTrue(done.err.startswith("note: "), done.err)
        self.assertIn("decisions.json.bak holds the file as it was", done.err)
        self.assertNotIn("card", done.err)  # only a version 1 file holds cards to move
        data = self.data()
        self.assertEqual((data["schemaVersion"], data["notesPublished"], data["entries"]), (7, None, old["entries"]))
        self.assertEqual(self.ledger.with_name("decisions.json.bak").read_bytes(), before)
        self.assertFalse(self.ledger.with_name("decisions").exists())
        self.ok("publish-notes", "https://example.test/notes")  # the file is in today's shape: nothing more is said


class Version3(CliTest):
    """A ledger from before an ask could name the asks to answer first (schemaVersion 3)."""

    def test_it_is_read_and_ordered_and_the_first_save_gives_each_entry_its_after(self):
        today = json.loads(FIXTURE.read_text(encoding="utf-8"))
        data = copy.deepcopy(today)
        data["schemaVersion"] = 3
        for entry in data["entries"]:
            del entry["after"], entry["determination"], entry["consequences"], entry["supersededBy"]
        self.write_ledger(data)
        before = self.ledger.read_bytes()
        self.assertEqual([line.split()[0] for line in self.ok("list", "--status", "open").out.splitlines()], ["D1", "D2"])
        self.assertEqual(self.ledger.read_bytes(), before)  # reading changes nothing
        done = self.run_cli("edit", "D2", "--after", "D1")
        self.assertEqual((done.code, done.out), (0, "D2 edited\n"))
        self.assertIn("decisions.json.bak holds the file as it was", done.err)
        data = self.data()
        today["entries"][1]["after"] = ["D1"]
        self.assertEqual((data["schemaVersion"], data["entries"]), (7, today["entries"]))


class Priority(CliTest):
    """Open asks have one order, derived from what each holds up, and every command prints them in it."""

    def weights(self, run="demo", slug="demo", **tasks):
        """What a run's recorder says of its unfinished tasks: name=(ready, [the tasks behind it])."""
        path = self.root / ".orchestrate" / run / "decision-weights.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schemaVersion": 1, "rootSlug": slug, "tasks": {
            name: {"ready": ready, "behind": behind} for name, (ready, behind) in tasks.items()}}), encoding="utf-8")
        return path

    def order(self):
        return [line.split()[0] for line in self.ok("list", "--status", "open").out.splitlines()]

    def priority(self, ident):
        self.ok("render")  # the recorder's weights may have changed since the last save
        return next(line for line in self.ok("card", ident).out.splitlines() if line.startswith("- **Priority:**"))

    def test_without_a_run_more_blocks_come_first_then_the_oldest_then_the_lowest_id(self):
        at = "2026-12-14T09:00:00+00:00"
        self.add("A?", at="2026-12-15T09:00:00+00:00")  # D1 blocks nothing
        self.add("B?", blocks=["docs"], at=at)  # D2
        self.add("C?", blocks=["lint", "release", "lint"], at=at)  # D3
        self.add("D?", blocks=["report"], at=at)  # D4: as old as D2, with a higher id
        self.add("E?", at="2026-12-13T09:00:00+00:00")  # D5: the oldest, blocks nothing
        self.assertEqual(self.order(), ["D3", "D2", "D4", "D5", "D1"])
        self.assertEqual(self.priority("D3"), "- **Priority:** 1 of 5. Holds up 2 things.")  # lint counts once
        self.assertEqual(self.priority("D2"), "- **Priority:** 2 of 5. Holds up 1 thing.")
        self.assertEqual(self.priority("D1"), "- **Priority:** 5 of 5. Holds nothing up.")

    def test_every_output_uses_the_one_order_whatever_order_the_ids_are_passed_in(self):
        self.add("A?")
        self.add("B", kind="decided")
        self.add("C?", blocks=["docs"])
        self.add("D?", blocks=["lint", "release"])
        cards = self.ok("card", "D1", "D3", "D4").out
        unshown = self.ok("card", "--unshown").out
        page = Path(self.ok("render").out.strip()).read_text(encoding="utf-8")
        for out, marks in ((cards, ("**D4.", "**D3.", "**D1.")), (unshown, ("**D4.", "**D3.", "**D1.", "- **D2.**")),
                           (page, ("In priority order: ", "### D4.", "### D3.", "### D1.", "- **D2.**"))):
            at = [out.index(mark) for mark in marks]
            self.assertEqual(at, sorted(at), out)
        self.assertIn("- **Priority:** 2 of 3. Holds up 1 thing.", page)
        self.assertEqual([line.split(";")[1] for line in self.ok("list").out.splitlines()],
                         [" priority 1 of 3", " priority 2 of 3", " priority 3 of 3", " not yet shown"])
        self.assertEqual([e["id"] for e in json.loads(self.ok("list", "--json").out)], ["D4", "D3", "D1", "D2"])
        self.assertIn("(D4 blocks lint, D4 blocks release, D3 blocks docs)", self.summary())

    def test_one_open_ask_has_no_priority_line(self):
        self.add("A?", blocks=["docs"])
        self.add("B", kind="decided")
        self.assertNotIn("Priority", self.ok("card", "D1").out)
        page = Path(self.ok("render").out.strip()).read_text(encoding="utf-8")
        self.assertNotIn("riority", page)
        self.assertEqual(self.ok("list", "--status", "open").out.split(";")[1], " blocks docs")

    def test_in_a_run_the_work_that_waits_on_the_answer_outranks_the_number_of_blocks(self):
        # D1 is older, has more blocks and lets two tasks start; D2 blocks one task that six others wait on.
        self.add("A?", blocks=["demo/x", "demo/y"])
        self.add("B?", blocks=["demo/a"])
        self.assertEqual(self.order(), ["D1", "D2"])  # before the run says anything
        self.weights(x=(True, []), y=(True, []), a=(True, ["b", "c", "d", "e", "f", "g"]))
        self.assertEqual(self.order(), ["D2", "D1"])
        self.assertEqual(self.priority("D2"), "- **Priority:** 1 of 2. 1 task can start once you answer, and 6 more "
                                              "wait behind.")
        self.assertEqual(self.priority("D1"), "- **Priority:** 2 of 2. 2 tasks can start once you answer.")
        self.assertIn("(D2 blocks demo/a, D1 blocks demo/x, D1 blocks demo/y)", self.summary())

    def test_an_answer_that_lets_work_start_now_comes_before_one_that_frees_nothing_yet(self):
        self.add("A?", blocks=["demo/n"])  # nine tasks wait behind n, which waits on other work too
        self.add("B?", blocks=["demo/r"])
        self.weights(n=(False, list("abcdefghi")), r=(True, []))
        self.assertEqual(self.order(), ["D2", "D1"])
        self.assertEqual(self.priority("D1"), "- **Priority:** 2 of 2. 10 tasks wait on it, none able to start yet.")

    def test_a_task_two_asks_block_starts_on_neither_answer_alone(self):
        self.add("A?", blocks=["demo/r"])
        self.add("B?", blocks=["demo/r"])
        self.add("C?", blocks=["demo/q"])
        self.weights(r=(True, ["s"]), q=(True, []))
        self.assertEqual(self.order(), ["D3", "D1", "D2"])
        self.assertEqual(self.priority("D1"), "- **Priority:** 2 of 3. 2 tasks wait on it, none able to start yet.")

    def test_with_as_much_work_waiting_the_answer_that_starts_more_of_it_now_comes_first(self):
        self.add("A?", blocks=["demo/a", "review"])  # older; a and the task behind it wait: one can start
        self.add("B?", blocks=["demo/c", "demo/d"])  # c and d wait: both can start
        self.weights(a=(True, ["b"]), c=(True, []), d=(True, []))
        self.assertEqual(self.order(), ["D2", "D1"])

    def test_a_task_behind_two_blocked_tasks_is_counted_once(self):
        self.add("A?", blocks=["demo/a", "demo/b"])  # a, b and the one task behind both: 3
        self.add("B?", blocks=["demo/d"])  # d and the three behind it: 4
        self.weights(a=(True, ["c"]), b=(True, ["c"]), d=(True, ["e", "f", "g"]))
        self.assertEqual(self.order(), ["D2", "D1"])
        self.assertEqual(self.priority("D1"), "- **Priority:** 2 of 2. 2 tasks can start once you answer, and 1 more "
                                              "waits behind.")

    def test_a_block_is_matched_to_its_own_run_and_a_file_that_does_not_fit_adds_nothing(self):
        self.add("A?", blocks=["other/a", "x", "y"])
        self.add("B?", blocks=["demo/a"])
        self.weights(a=(True, ["b"]))
        self.assertEqual(self.order(), ["D2", "D1"])  # other/a is no task of the run named demo
        for broken in ("not json", "[]", json.dumps({"rootSlug": "demo", "tasks": {"a": "ready"}}),
                       json.dumps({"rootSlug": 7, "tasks": {"a": {"ready": True, "behind": []}}})):
            self.weights().write_text(broken, encoding="utf-8")
            self.assertEqual(self.order(), ["D1", "D2"], broken)
        self.weights(run="elsewhere", a=(True, []))  # the slug comes from the file, not from the folder's name
        self.assertEqual(self.order(), ["D2", "D1"])

    def test_an_ask_named_in_after_is_placed_before_the_ask_that_names_it(self):
        self.add("A?", blocks=["lint", "docs", "release"])
        self.add("B?", blocks=["report"])
        self.add("C?")
        self.assertEqual(self.order(), ["D1", "D2", "D3"])
        self.ok("shown", "--all", "--where", "reply 1")
        self.assertEqual(self.ok("edit", "D1", "--after", "D3", "--after", "D3").out, "D1 edited\n")
        self.assertEqual((self.entry("D1")["after"], self.entry("D1")["shown"]["where"]), (["D3"], "reply 1"))
        self.assertEqual(self.order(), ["D3", "D1", "D2"])
        self.assertEqual(self.priority("D3"), "- **Priority:** 1 of 3. D1 waits on this answer; holds nothing up.")
        card = self.ok("card", "D1").out.splitlines()
        self.assertEqual(card[-2:], ["- **Priority:** 2 of 3. Holds up 3 things.", "- **Answer first:** D3"])
        self.ok("answer", "D3", "--ruling", "Yes.")
        self.assertEqual(self.order(), ["D1", "D2"])  # an answered ask orders nothing
        self.assertNotIn("Answer first", self.ok("card", "D1").out)
        self.ok("edit", "D1", "--no-after")
        self.assertEqual(self.entry("D1")["after"], [])

    def test_after_takes_only_another_open_ask_and_never_makes_a_circle(self):
        self.add("A?")
        self.add("B?")
        self.add("C", kind="decided")
        self.add("D?")
        self.ok("shown", "D4", "--where", "reply 1")
        self.ok("answer", "D4", "--ruling", "Yes.")
        for ident, said in (("D1", "names the ask itself"), ("D9", "names no entry"), ("D3", "is standing"),
                            ("D4", "is answered")):
            self.refused(self.run_cli("edit", "D1", "--after", ident), f"--after {ident}", said)
        self.refused(self.send(self.form("E?", after=["D9"])), "nothing was saved", "after D9 names no entry")
        self.refused(self.send(self.form("F", kind="decided", after=["D1"])), "the decided form has no field after")
        self.refused(self.run_cli("edit", "D3", "--after", "D1"), "takes no --after")
        self.refused(self.run_cli("edit", "D1", "--after", "D2", "--no-after"), "--after or --no-after")
        self.ok("edit", "D2", "--after", "D1")
        self.assertEqual(self.add("G?", after=["D2"]), "D5")
        self.refused(self.run_cli("edit", "D1", "--after", "D5"), "would make a circle", "D5 already waits on D1")
        self.assertEqual([self.entry(ident)["after"] for ident in ("D1", "D2", "D5")], [[], ["D1"], ["D2"]])
        self.assertEqual([line.split()[0] for line in self.ok("list", "--status", "open").out.splitlines()],
                         ["D1", "D2", "D5"])


class Notes(CliTest):
    def test_notes_makes_the_file_once_beside_the_ledger_and_never_replaces_it(self):
        self.add("Which base branch?")
        target = self.ledger.parent / "decisions" / "D1.md"
        self.assertEqual(self.ok("notes", "d1").out, f"{target}\n")
        text = target.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# D1 notes: Which base branch?\n"))
        for heading in ("## Evidence", "## Ruled out", "## What each answer sets in motion"):
            self.assertIn(heading, text)
        target.write_text("mine\n", encoding="utf-8")
        self.assertEqual(self.ok("notes", "D1").out, f"{target}\n")
        self.assertEqual(target.read_text(encoding="utf-8"), "mine\n")
        self.refused(self.run_cli("notes", "D7"), "D7")
        self.assertIn(f"- **Detail:** `{target}`", self.ok("card", "D1").out)

    def test_notes_leaves_the_ledger_as_it_is(self):
        self.add("A?")
        self.ok("shown", "D1", "--where", "reply 1")
        before = self.ledger.read_bytes()
        self.ok("notes", "D1")
        self.assertEqual(self.ledger.read_bytes(), before)  # writing notes does not ask for the card to be shown again


class EarlierShape(CliTest):
    """A ledger from before cards had fields (schemaVersion 1) is read, and the first save rewrites it."""

    def use_version_1(self, change=None):
        data = json.loads(VERSION_1.read_text(encoding="utf-8"))
        if change:
            change(data)
        self.write_ledger(data)
        return data

    def test_reading_changes_nothing_and_every_read_command_works(self):
        self.use_version_1()
        before = self.ledger.read_bytes()
        self.assertEqual(self.summary(), "Decisions: 2 open, 1 blocking (D1 blocks final-check, D1 blocks open-pr); "
                                         f"1 decided without you, 2 not yet shown. Details: {self.ledger.with_suffix('.md')}")
        self.assertEqual(len(self.ok("list").out.splitlines()), 6)
        self.assertIn("### D1. Which branch does the final pull request target?", Path(
            self.ok("render", "--out", str(self.root / "page.md")).out.strip()).read_text(encoding="utf-8"))
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.ledger.parent.iterdir()), ["decisions.json"])

    def test_check_names_the_open_asks_that_still_lack_fields(self):
        self.use_version_1()
        out = self.ok("check").out.splitlines()
        self.assertEqual(len(out), 2)
        self.assertTrue(out[0].startswith("ok: "))
        self.assertIn("D1, D2 were recorded before cards had fields", out[1])
        self.assertIn("edit", out[1])

    def test_the_first_save_rewrites_the_file_and_keeps_every_card_in_its_notes_file(self):
        old = self.use_version_1()
        before = self.ledger.read_bytes()
        self.ok("render")
        result = self.run_cli("shown", "D2", "--where", "reply 20")
        self.assertEqual((result.code, result.out), (0, "marked shown: D2\n"))
        self.assertEqual(result.err.count("\n"), 1)
        self.assertTrue(result.err.startswith("note: "), result.err)
        self.assertIn("6 earlier card(s)", result.err)
        data = self.data()
        self.assertEqual((data["schemaVersion"], data["links"], data["notesPublished"]), (7, [], None))
        self.assertTrue(all("card" not in entry and entry["legacy"] and entry["after"] == [] for entry in data["entries"]))
        for entry in old["entries"]:
            notes = (self.ledger.parent / "decisions" / f"{entry['id']}.md").read_text(encoding="utf-8")
            self.assertIn(entry["card"].rstrip(), notes)
        self.assertEqual(self.ledger.with_name("decisions.json.bak").read_bytes(), before)
        self.assertEqual([(e["id"], e["status"], e["ruling"], e["blocks"]) for e in data["entries"]],
                         [(e["id"], e["status"], e["ruling"], e["blocks"]) for e in old["entries"]])
        again = self.run_cli("shown", "D5", "--where", "reply 21")
        self.assertEqual((again.code, again.err), (0, ""))  # the file is in today's shape, so nothing more is said

    def test_a_short_card_of_a_choice_becomes_its_why_and_a_notes_file_that_exists_gains_the_card(self):
        def change(data):
            data["entries"][4]["recommendation"] = ""
        old = self.use_version_1(change)
        kept = self.ledger.parent / "decisions" / "D1.md"
        kept.parent.mkdir()
        kept.write_text("already here\n", encoding="utf-8")
        self.assertEqual(self.run_cli("publish", "https://example.test/d").code, 0)
        d5 = self.entry("D5")
        # the card opened with its question as a bold title, which the card built today prints already
        self.assertEqual((d5["legacy"], d5["why"]), (False, "Chosen because the recorder already uses state.json."))
        self.assertIn("**Name the file decisions.json.**", old["entries"][4]["card"])
        self.assertFalse((self.ledger.parent / "decisions" / "D5.md").exists())
        notes = kept.read_text(encoding="utf-8")
        self.assertTrue(notes.startswith("already here\n"), notes)
        self.assertIn(old["entries"][0]["card"].rstrip(), notes)
        self.ok("publish", "https://example.test/d", "--revision", json.loads(self.ok("publication").out)["revision"])
        self.assertIn(f"- **D5.** Name the file decisions.json. {d5['why']}", self.ok("card", "D5").out)

    def test_an_earlier_ask_is_answered_as_it_stands_and_a_form_for_its_card_fills_every_field(self):
        self.use_version_1()
        self.assertEqual(self.run_cli("edit", "D1", "--block", "open-pr").code, 0)  # what it blocks is not its card
        self.assertTrue(self.entry("D1")["legacy"])
        self.assertIsNotNone(self.entry("D1")["shown"])
        shown = self.run_cli("card", "D1")
        self.assertIn("**D1. Which branch does the final pull request target?**", shown.out)
        self.assertIn("- **Card as first shown:** `", shown.out)
        self.assertEqual(shown.code, 0)
        self.assertEqual(shown.err.count("\n"), 1)  # the card of an earlier ask lacks what the owner chooses from
        for part in ("note: D1 was recorded before cards had fields", "incomplete", "edit"):
            self.assertIn(part, shown.err)
        read = self.run_cli("new", "--from", "D1")
        self.assertIn('note: D1 recommends "Target main."', read.err)  # no field can hold it, so it is asked again
        form = json.loads(read.out)
        form["options"][0]["recommended"] = {"because": "It is the default."}
        before = self.ledger.read_bytes()
        self.refused(self.send(form, "edit", "D1"), "replace D1")
        self.refused(self.send(form, "replace", "D1"), "why is missing", "now is missing")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.sent(dict(form, why="Two branches are active.", now="No pull request is open."), "replace", "D1")
        new = self.entry("D7")
        self.assertEqual((new["legacy"], new["shown"], new["options"]), (False, None, ["main", "release"]))
        self.assertIn("- **Why it's asked:** Two branches are active.", self.ok("card", "D7").out)  # and no note
        self.assertNotIn("D1", self.ok("check").out.splitlines()[1])
        self.ok("shown", "D2", "--where", "reply 30")
        self.ok("answer", "D2", "--ruling", "Name them.")  # an earlier ask the owner saw is ruled on as it stands
        self.assertEqual(self.entry("D2")["status"], "answered")

    def test_notes_asked_for_before_the_first_save_still_end_with_the_earlier_card(self):
        """`notes` writes its file without saving the ledger. The first save after it must still move the card,
        since that save replaces the only other copy, decisions.json.bak, on the save after."""
        old = self.use_version_1()
        target = Path(self.ok("notes", "D1").out.strip())
        self.assertNotIn(old["entries"][0]["card"].rstrip(), target.read_text(encoding="utf-8"))
        self.assertEqual(self.data()["schemaVersion"], 1)
        target.write_text(target.read_text(encoding="utf-8") + "The dry run took 5 h 48 m.\n", encoding="utf-8")
        self.assertEqual(self.run_cli("shown", "D2", "--where", "reply 20").code, 0)
        self.assertEqual(self.run_cli("shown", "D5", "--where", "reply 21").code, 0)  # replaces decisions.json.bak
        notes = target.read_text(encoding="utf-8")
        for part in ("# D1 notes: Which branch does the final pull request target?", "## Evidence",
                     "The dry run took 5 h 48 m.", "## Card as first shown", old["entries"][0]["card"].rstrip()):
            self.assertIn(part, notes)
        self.assertEqual(notes.count(old["entries"][0]["card"].rstrip()), 1)


class Importing(unittest.TestCase):
    """Another script imports decisions.py; the functions it needs are plain."""

    @classmethod
    def setUpClass(cls):
        sys.dont_write_bytecode = True
        spec = importlib.util.spec_from_file_location("decisions_under_test", SCRIPT)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_importing_prints_nothing_and_writes_nothing(self):
        done = subprocess.run([sys.executable, "-B", "-I", "-c",
                               "import importlib.util, sys\n"
                               "spec = importlib.util.spec_from_file_location('d', sys.argv[1])\n"
                               "spec.loader.exec_module(importlib.util.module_from_spec(spec))",
                               str(SCRIPT)], cwd=str(self.root), env={"PATH": str(self.root)},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertFalse((SCRIPT.parent / "__pycache__").exists())

    def test_uses_only_the_standard_library_and_syntax_python_3_9_reads(self):
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"), feature_version=(3, 9))
        fallback = {"__future__", "argparse", "datetime", "functools", "hashlib", "importlib", "json", "os", "pathlib", "re", "shlex", "shutil", "stat", "sys"}
        known = getattr(sys, "stdlib_module_names", fallback)
        used = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        used |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        self.assertTrue(used)
        self.assertEqual(used - set(known), set())

    def test_load_returns_the_ledger_and_treats_a_missing_file_as_no_decisions(self):
        ledger = self.module.load(FIXTURE)
        self.assertEqual([e["id"] for e in ledger["entries"]], ["D1", "D2", "D3", "D4", "D5", "D6"])
        missing = self.module.load(self.root / "nothing" / "decisions.json")
        self.assertEqual(missing["entries"], [])
        self.assertEqual(self.module.summary_line(missing, "x"), "Decisions: none open.")
        self.assertFalse((self.root / "nothing").exists())

    def test_load_refuses_a_ledger_that_does_not_fit_with_the_path_of_the_fault(self):
        data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        data["entries"][2]["status"] = "bogus"
        path = self.root / "decisions.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(self.module.Refusal) as caught:
            self.module.load(path)
        self.assertIn("entries[2].status", str(caught.exception))
        self.assertIn(str(path), str(caught.exception))

    def test_counts_open_asks_and_the_summary_line(self):
        ledger = self.module.load(FIXTURE)
        counts = self.module.counts(ledger)
        self.assertEqual({key: counts[key] for key in ("open", "blocking", "decided", "unshown")},
                         {"open": 2, "blocking": 1, "decided": 1, "unshown": 2})
        self.assertEqual(self.module.open_asks(ledger), [
            {"id": "D1", "question": "Which branch does the final pull request target?", "blocks": ["final-check", "open-pr"]},
            {"id": "D2", "question": "Should the report name the owner?", "blocks": []}])
        self.assertEqual([(item["id"], item["rank"], item["of"], item["frees"], item["stalled"], item["blocks"],
                           item["reason"]) for item in self.module.ranked(ledger)],
                         [("D1", 1, 2, 0, 0, 2, "holds up 2 things"), ("D2", 2, 2, 0, 0, 0, "holds nothing up")])
        self.assertEqual(self.module.summary_line(ledger, "/some/decisions.json"),
                         "Decisions: 2 open, 1 blocking (D1 blocks final-check, D1 blocks open-pr); "
                         "1 decided without you, 2 not yet shown. Details: /some/decisions.md")

    def test_open_asks_hands_out_copies(self):
        ledger = self.module.load(FIXTURE)
        self.module.open_asks(ledger)[0]["blocks"].append("changed")
        self.assertEqual(ledger["entries"][0]["blocks"], ["final-check", "open-pr"])

    def test_a_task_name_in_blocks_is_matched_exactly_as_stored(self):
        ledger = self.module.empty()
        ledger["entries"].append(copy.deepcopy(self.module.load(FIXTURE)["entries"][0]))
        ledger["entries"][0]["blocks"] = [" Final Check "]
        ledger["nextId"] = 2
        self.assertEqual(self.module.open_asks(ledger)[0]["blocks"], [" Final Check "])

    def test_default_path_finds_the_repository_root(self):
        (self.root / "r" / ".git").mkdir(parents=True)
        (self.root / "r" / "a" / "b").mkdir(parents=True)
        self.assertEqual(self.module.default_path(self.root / "r" / "a" / "b"),
                         (self.root / "r").resolve() / ".nthplusio-skills" / "decisions.json")


class AfterAMerge(CliTest):
    """A merge of two branches that each added decisions is repaired in the file: the .bak is local and holds only
    this side's last save, so a hint that names it would lose both branches' entries."""

    def merged(self, change):
        self.add("A?")
        self.add("B?")  # the second save leaves decisions.json.bak, holding D1 alone
        self.assertTrue(Path(str(self.ledger) + ".bak").exists())
        data = self.data()
        change(data)
        self.write_ledger(data)

    def assert_merge_repair(self, result):
        self.refused(result, "After a merge", "references/ledger.md", "both sides", "nextId", "notes file")
        self.assertNotIn(".bak", result.err)
        self.assertNotIn("in its card", result.err)  # a card is built from the entry, so it holds no id to change

    def test_a_repeated_id_is_sent_to_the_merge_repair_not_the_backup(self):
        def twice(data):
            data["entries"].append({**data["entries"][1], "question": "C?"})  # the other branch's D2
        self.merged(twice)
        for command in (["summary"], ["check"], ["list"]):
            self.assert_merge_repair(self.run_cli(*command))

    def test_a_next_id_not_above_every_id_is_sent_to_the_merge_repair(self):
        self.merged(lambda data: data.update(nextId=2))
        self.assert_merge_repair(self.run_cli("check"))

    def test_git_conflict_markers_are_sent_to_the_merge_repair(self):
        self.add("A?")
        self.add("B?")
        text = self.ledger.read_text(encoding="utf-8")
        self.ledger.write_text(text.replace('  "nextId": 3,', '<<<<<<< HEAD\n  "nextId": 3,\n=======\n  "nextId": 4,\n'
                                            '>>>>>>> other\n'), encoding="utf-8")
        result = self.run_cli("check")
        self.assert_merge_repair(result)
        self.assertIn("conflict marker", result.err)

    def test_a_fault_a_merge_does_not_make_still_points_at_the_backup(self):
        self.merged(lambda data: data["entries"][0].update(status="bogus"))
        self.refused(self.run_cli("check"), "decisions.json.bak")


class ShowAndAnswer(CliTest):
    def test_shown_needs_the_place_the_owner_saw_the_cards(self):
        self.add("A?")
        before = self.ledger.read_bytes()
        for where in ([], ["--where", "  "]):
            with self.subTest(where=where):
                self.refused(self.run_cli("shown", "D1", *where), "--where", "conversation")
                self.refused(self.run_cli("shown", "--all", *where), "--where")
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_shown_records_when_the_owner_saw_the_card_with_at(self):
        self.add("A?")
        self.add("B?")
        self.ok("shown", "D1", "--where", "old record", "--at", "2026-11-05T10:00:00-06:00")
        self.assertEqual(self.entry("D1")["shown"], {"at": "2026-11-05T10:00:00-06:00", "where": "old record"})
        before = self.ledger.read_bytes()
        for bad in ("2026-11-05T10:00:00", "yesterday", "2026-13-05T10:00:00Z"):
            with self.subTest(at=bad):
                self.refused(self.run_cli("shown", "D2", "--where", "x", "--at", bad), "--at")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.ok("shown", "D2", "--where", "reply 2")
        self.assertRegex(self.entry("D2")["shown"]["at"], MOMENT)

    def test_cards_shown_on_the_published_page_stay_shown_in_every_thread_until_it_changes(self):
        page = "https://example.test/decisions"
        for question in ("A?", "B?", "C?"):
            self.add(question)
        self.ok("publish", page, "--revision", json.loads(self.ok("publication").out)["revision"])
        self.ok("shown", "D1", "D2", "--where", page)  # shown on the page, the owner's document
        self.ok("publish", page, "--revision", json.loads(self.ok("publication").out)["revision"])
        self.ok("shown", "D3", "--where", "https://example.test/threads/T-old#3")
        ids = lambda: [line.split()[0] for line in self.ok("list", "--not-shown-in", "T-new").out.splitlines()]
        self.assertEqual(ids(), ["D3"])
        self.ok("publish", "https://example.test/moved")
        self.assertEqual(ids(), ["D1", "D2", "D3"])
        self.ok("publish", page)
        self.assertEqual(ids(), ["D3"])
        self.ok("publish", "--clear")
        self.assertEqual(ids(), ["D1", "D2", "D3"])

    def test_answer_refuses_an_ask_whose_current_card_the_owner_has_not_seen(self):
        self.add("A?")
        before = self.ledger.read_bytes()
        self.refused(self.run_cli("answer", "D1", "--ruling", "yes"), "D1", "not recorded as shown", "shown D1")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.ok("shown", "D1", "--where", "reply 1")
        self.sent(self.card_form("D1", question="A, reworded?"), "replace", "D1")  # the changed card is not yet seen
        self.refused(self.run_cli("answer", "D2", "--ruling", "yes"), "D2", "shown")
        self.ok("shown", "D2", "--where", "reply 2")
        self.ok("answer", "D2", "--ruling", "yes")
        self.add("B", kind="decided")  # a veto needs no showing
        self.ok("veto", "D3", "--ruling", "no")

    def test_a_claimed_card_is_neither_shown_nor_sent_twice(self):
        self.add("A?")
        self.add("B", kind="decided")
        self.add("C?")
        self.assertEqual(self.ok("shown", "D1", "D2", "--claim").out, "claimed: D1, D2\n")
        self.assertIn("1 decided without you, 3 not yet shown (2 claimed, delivery unconfirmed). Details", self.summary())
        cards = self.run_cli("card", "--unshown")
        self.assertIn("C?", cards.out)
        self.assertNotIn("A?", cards.out)
        self.assertEqual(cards.err.count("reconcile-card"), 2)
        for flags in (("--unshown",), ("--not-shown-in", "receipt")):  # no place matches a claim, whatever its text
            listed = self.ok("list", *flags).out
            self.assertEqual((listed.count("claimed, delivery unconfirmed;"), listed.count("not yet shown;")), (2, 1))
        before = self.ledger.read_bytes()
        self.refused(self.run_cli("answer", "D1", "--ruling", "yes", "--source", "owner", "--where", "message 4"),
                     "unconfirmed", "shown D1 --where", "card D1")
        self.refused(self.send(self.card_form("D1", question="A, reworded?"), "edit", "D1"), "replace D1")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertEqual(self.ok("shown", "--all", "--where", "reply 1").out, "marked shown: D3\n")
        self.ok("shown", "D1", "--where", "reply 2")
        self.ok("answer", "D1", "--ruling", "yes")
        self.ok("veto", "D2", "--ruling", "no")  # a veto needs no showing
        self.assertNotIn("claimed", self.summary())

    def test_a_claim_is_made_only_by_its_flag_and_never_over_a_delivery(self):
        for kind in ("ask", "ask", "decided"):
            self.add("Card?", kind=kind)
        self.ok("shown", "D1", "--where", "reply 1")
        self.ok("veto", "D3", "--ruling", "no")
        self.ok("shown", "D2", "--claim")
        phrase = self.entry("D2")["shown"]["where"]
        before = self.ledger.read_bytes()
        for args in (("D2", "--claim", "--where", "reply 2"), ("--all", "--claim"), ("D2", "--where", phrase),
                     ("D1", "D2", "--claim"), ("D3", "--claim")):
            with self.subTest(args=args):
                self.refused(self.run_cli("shown", *args), "claim")
                self.assertEqual(self.ledger.read_bytes(), before)
        self.ok("shown", "D2", "--claim")  # a sender that confirmed the card never left claims it again

    def test_in_a_new_thread_not_shown_in_returns_the_cards_shown_only_in_another(self):
        self.add("A?")  # shown in the old thread
        self.add("B?")  # never shown
        self.add("C?")  # shown in the new thread already
        self.add("D", kind="decided")  # shown in the old thread
        self.add("E?")  # answered: closed, never returned
        self.ok("shown", "D1", "D4", "D5", "--where", "https://example.test/threads/T-old#12")
        self.ok("shown", "D3", "--where", "https://example.test/threads/T-new#3")
        self.ok("answer", "D5", "--ruling", "yes")
        ids = lambda *flags: [line.split()[0] for line in self.ok("list", *flags).out.splitlines()]
        self.assertEqual(ids("--unshown"), ["D2"])  # the old thread's showing still counts here
        self.assertEqual(ids("--not-shown-in", "T-new"), ["D1", "D2", "D4"])
        cards = json.loads(self.ok("list", "--not-shown-in", "T-new", "--json").out)
        self.assertEqual([e["id"] for e in cards], ["D1", "D2", "D4"])
        self.ok("shown", "D1", "D2", "D4", "--where", "https://example.test/threads/T-new#4")
        self.assertEqual(ids("--not-shown-in", "T-new"), [])

    def test_with_no_arguments_it_prints_every_command_as_help_says(self):
        help_text = self.ok("--help", ledger=False).out
        self.assertIn("no arguments", help_text)
        result = self.ok(ledger=False)
        for command in ("new", "submit", "import", "card", "notes", "shown", "answer", "veto", "withdraw", "edit",
                        "replace", "publish", "publish-notes", "link", "render", "list", "check", "summary"):
            self.assertIn(f"decisions.py {command} ", result.out)
        self.assertNotIn("decisions.py add ", result.out)
        self.assertIn("--not-shown-in", result.out)


class Text(unittest.TestCase):
    """What the skill's text tells an agent, checked by its commands and rules rather than whole sentences."""

    def text(self, name):
        return (SKILL / name).read_text(encoding="utf-8")

    def test_later_replies_give_the_summary_line_and_no_card_is_repeated_as_a_reminder(self):
        body = self.text("SKILL.md")
        later = [line for line in body.splitlines() if re.search(r"later repl", line, re.I) and "`summary`" in line]
        self.assertTrue(later, "SKILL.md must tell the agent to run `summary` in later replies")
        self.assertTrue(any(re.search(r"no card", line, re.I) for line in later), later)
        self.assertIsNone(re.search(r"reminder is an ask", body, re.I))
        self.assertIsNone(re.search(r"repeat the (full )?card", body, re.I))
        self.assertIn("shows it once", body)  # the description

    def test_the_text_names_one_ledger_per_repository_and_no_other_home(self):
        for name in ("SKILL.md", "references/ledger.md"):
            with self.subTest(file=name):
                body = self.text(name)
                self.assertIn(".nthplusio-skills/decisions.json", body)
                self.assertIn("<rootSlug>/<task>", body)
                self.assertIsNone(re.search(r"queue is the ledger", body))
                self.assertIsNone(re.search(r"workspace>?/decisions\.json|decisions\.json` in (a|the) run's workspace",
                                            body))
                self.assertIsNone(re.search(r"run's ledger", body))
        self.assertIn("**Without files**", self.text("SKILL.md"))

    def test_the_text_sends_detail_to_the_notes_file_and_the_card_to_the_script(self):
        body = self.text("SKILL.md")
        for command in ("`card`", "`notes`", "`render`"):
            self.assertIn(command, body)
        self.assertIsNone(re.search(r"--card\b", body + self.text("references/ledger.md")))
        self.assertIsNone(re.search(r"<details>", body))
        self.assertIn(".nthplusio-skills/decisions/", body)

    def test_the_text_makes_the_published_page_the_rendered_file_and_nothing_else(self):
        body = self.text("SKILL.md")
        page = [line for line in body.splitlines() if line.startswith("- **Give the user a page.**")]
        self.assertEqual(len(page), 1)
        for part in ("`render`", "`publish`", "whole"):
            self.assertIn(part, page[0])
        self.assertRegex(page[0], r"[Nn]ever write or edit that page")
        self.assertIn("`import`", body)
        reference = self.text("references/ledger.md")
        self.assertIn("- `import FILE", reference)
        self.assertRegex(reference, r"`publish \(URL \| --clear\)`[^\n]*never edit")

    def test_the_reference_states_the_caps_the_script_enforces(self):
        body = self.text("references/ledger.md")
        spec = importlib.util.spec_from_file_location("decisions_for_caps", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
        for name, cap in module.CAPS.items():
            called = module.FIELD_NAMES.get(name, name)
            # a line names the field, alone or in a list of fields that share a cap
            line = (rf"- the recommendation\b[^\n]*: {cap}" if name == "recommendation" else
                    rf"- (`\w+`, )*`{called}`(, `\w+`)*: {cap}")
            self.assertRegex(body, re.compile(f"^{line}$", re.M), name)
        self.assertRegex(body, re.compile(rf"^- an option's `because`: {module.REASON_CAP}$", re.M))
        (options, option_cap), (steps, step_cap) = module.ITEM_CAPS["options"], module.ITEM_CAPS["steps"]
        self.assertRegex(body, re.compile(rf"^- an option\b[^\n]*: {option_cap}, at most {options}\b", re.M))
        self.assertRegex(body, re.compile(rf"^- a step: {step_cap}, at most {steps}$", re.M))
        self.assertIn(f"{module.CARD_CAP} words", body)
        self.assertIn(f"{module.CARD_CAP_WITH_EXAMPLE} with an example", body)

    def test_the_example_lines_carry_every_count_the_script_prints(self):
        body = self.text("SKILL.md")
        example = re.search(r"\*\*Without files\*\*.*", body).group(0)
        for part in ("open", "blocking", "decided without you", "not yet shown", "none open; 1 decided without you"):
            self.assertIn(part, example)

    def test_the_reference_says_how_to_repair_a_merge_and_that_the_ledger_is_committed(self):
        body = self.text("references/ledger.md")
        self.assertIn("## After a merge", body)
        self.assertIn("nextId", body)
        self.assertRegex(body, r"[Cc]ommit the ledger")
        self.assertRegex(body, r"`answer`[^\n]*not recorded as shown")

    @unittest.skipUnless((SKILL.parents[2] / ".git").exists() and (SKILL.parents[2] / ".gitignore").exists(),
                         "outside the pack's repository")
    def test_the_repository_tracks_the_ledger_and_ignores_its_side_files(self):
        root = SKILL.parents[2]
        paths = [".nthplusio-skills/decisions.json", ".nthplusio-skills/decisions/D1.md",
                 ".nthplusio-skills/decisions.json.bak", ".nthplusio-skills/decisions.json.tmp",
                 ".nthplusio-skills/decisions.md", ".nthplusio-skills/decisions-notes.md"]
        git = shutil.which("git")
        if git is None:
            self.skipTest("git is not installed")
        done = subprocess.run([git, "-C", str(root), "check-ignore", "--no-index", *paths], capture_output=True,
                              text=True)
        self.assertEqual(done.stdout.split(), paths[2:])  # the ledger and the notes files are tracked


STAMP = {"at": "2026-12-16T09:00:00Z", "evidence": "PR 14 merged to main"}


class FollowUps(CliTest):
    """What a ruling set in motion is recorded apart from the ruling, so an answered ask stays answered while its
    work or referral is owed, and the summary says what is still owed."""

    def ruled(self, question="Ship the export?", blocks=("demo/export",), at="2026-12-15T09:00:00-06:00"):
        ident = self.add(question, blocks=blocks)
        self.ok("shown", ident, "--where", "reply 1")
        self.ok("answer", ident, "--ruling", "Yes, ship it.", "--at", at)
        return ident

    def follow_ups(self):
        return json.loads(self.ok("obligations", "--json").out)

    def test_a_referral_stays_open_after_the_answer_and_the_owner_counts_stay_exact(self):
        ident = self.ruled(blocks=())
        self.assertEqual(self.ok("consequence", ident, "--kind", "referral", "--what", "Confirm the export rate limit",
                                 "--party", "Vendor support", "--next", "Support replies to ticket").out, "D1.1\n")
        self.assertEqual(self.entry("D1")["status"], "answered")
        data = self.follow_ups()
        self.assertEqual({k: data["counts"][k] for k in ("open", "answered", "followUps", "referred", "toDo")},
                         {"open": 0, "answered": 1, "followUps": 1, "referred": 1, "toDo": 0})
        self.assertEqual((data["followUps"][0]["stage"], data["followUps"][0]["party"], data["followUps"][0]["next"]),
                         ("referred", "Vendor support", "Support replies to ticket"))
        self.assertEqual(self.summary(), "Decisions: none open; 0 decided without you, 0 not yet shown; "
                                         f"1 follow-up open (1 with an outside party). Details: {self.ledger.with_suffix('.md')}")
        self.assertEqual(self.ok("obligations").out,
                         "- **D1.1** with an outside party. Confirm the export rate limit. Responsible: Vendor support. "
                         "Next: Support replies to ticket. From D1, ruled 2026-12-15.\n")
        self.refused(self.run_cli("implemented", "D1.1", "--evidence", "PR 14 merged to main"), "referral", "resolve")
        self.refused(self.run_cli("resolve", "D1.1", "--outcome", "ok"), "only claims the result")
        self.ok("resolve", "D1.1", "--outcome", "Vendor confirmed 60 requests a minute")
        self.assertEqual((self.entry("D1")["status"], self.entry("D1")["consequences"][0]["state"]),
                         ("answered", "resolved"))
        self.assertEqual(self.summary(), "Decisions: none open.")
        self.assertEqual(self.ok("obligations").out, "Nothing is owed after a ruling.\n")

    def test_work_is_implemented_then_verified_and_each_step_needs_evidence(self):
        self.ruled()
        self.ok("consequence", "D1", "--kind", "work", "--what", "Ship the export", "--task", "demo/export")
        self.assertIn("1 follow-up open (1 to do). ", self.summary())
        self.refused(self.run_cli("verified", "D1.1", "--evidence", "ran npm test, 41 passed"), "implemented D1.1")
        for claim in ("done", "all done and fixed", "tested ok"):
            with self.subTest(claim=claim):
                self.refused(self.run_cli("implemented", "D1.1", "--evidence", claim), "only claims the result")
        self.assertEqual(self.entry("D1")["consequences"][0]["state"], "open")
        self.ok("implemented", "D1.1", "--evidence", "PR 14 merged to main", "--at", "2026-12-16T10:00:00-06:00")
        self.assertIn("1 follow-up open (1 awaiting proof). ", self.summary())
        self.assertEqual(self.follow_ups()["followUps"][0]["implemented"]["evidence"], "PR 14 merged to main")
        self.refused(self.run_cli("verified", "D1.1", "--evidence", "pr 14 merged to MAIN"), "repeats the evidence")
        self.refused(self.run_cli("implemented", "D1.1", "--evidence", "PR 15 merged to main"), "implemented")
        self.ok("verified", "D1.1", "--evidence", "ran npm test on main, 41 passed")
        self.assertEqual(self.summary(), "Decisions: none open.")
        done = self.entry("D1")["consequences"][0]
        self.assertEqual((done["state"], done["implemented"]["evidence"], done["verified"]["evidence"]),
                         ("verified", "PR 14 merged to main", "ran npm test on main, 41 passed"))

    def test_an_answered_ask_that_held_work_up_and_records_nothing_is_flagged_until_a_follow_up_is_recorded(self):
        self.ruled()
        self.ruled("Rename the file?", blocks=())
        self.assertTrue(self.summary().endswith(f"; 1 missing an action link. Details: {self.ledger.with_suffix('.md')}"), self.summary())
        self.assertIn("D1 is missing an action link", self.ok("check").out)
        self.assertEqual(self.ok("obligations").out,
                         "- **D1** missing an action link: answered while holding up work, and no follow-up is "
                         "recorded (held up `demo/export`); record one with consequence D1.\n")
        self.assertEqual(self.follow_ups()["missingLinks"][0]["decision"], "D1")  # D2 held nothing up
        self.ok("consequence", "D1", "--kind", "none", "--what", "The answer needs no follow-up.")
        self.assertEqual(self.summary(), "Decisions: none open.")
        self.assertEqual(self.entry("D1")["consequences"][0]["state"], "resolved")

    def test_work_with_no_task_link_is_flagged_until_one_is_linked(self):
        self.ruled(blocks=())
        self.ok("consequence", "D1", "--kind", "work", "--what", "Ship the export")
        self.assertIn("1 follow-up open (1 to do), 1 missing an action link. ", self.summary())
        self.assertIn("No task link.", self.ok("obligations").out)
        self.ok("update", "D1.1", "--task", "demo/export", "--task", "https://example.test/pull/14")
        self.assertIn("1 follow-up open (1 to do). ", self.summary())
        self.assertEqual(self.entry("D1")["consequences"][0]["tasks"], ["demo/export", "https://example.test/pull/14"])
        self.ok("update", "D1.1", "--no-tasks")
        self.assertIn("missing an action link", self.summary())

    def test_a_follow_up_must_say_what_kind_it_is(self):
        open_ask = self.add("Still open?")
        self.refused(self.run_cli("consequence", open_ask, "--kind", "none", "--what", "Nothing."), "answer it first")
        self.ruled("Ruled?", blocks=())  # D2
        before = self.ledger.read_bytes()
        for args, needles in (
                (["--kind", "work", "--what", "Ship", "--party", "Vendor"], ["--party and --next belong to a referral"]),
                (["--kind", "referral", "--what", "Ask", "--party", "Vendor"], ["a referral needs --next"]),
                (["--kind", "referral", "--what", "Ask", "--next", "Reply"], ["a referral needs --party"]),
                (["--kind", "none", "--what", "Nothing", "--task", "demo/x"], ["--task links work"]),
                (["--kind", "work", "--what", " "], ["needs --what"]),
                (["--kind", "work", "--what", " ".join(["word"] * 31)], ["--what is 31 words", "notes"])):
            with self.subTest(args=args):
                self.refused(self.run_cli("consequence", "D2", *args), *needles)
        self.assertEqual(self.ledger.read_bytes(), before)
        self.ok("consequence", "D2", "--kind", "work", "--what", "Ship", "--task", "demo/x")
        self.refused(self.run_cli("consequence", "D2", "--kind", "none", "--what", "Nothing."), "already has D2.1")
        self.ok("drop", "D2.1", "--reason", "The owner cancelled the export")
        self.ok("consequence", "D2", "--kind", "none", "--what", "Nothing follows from this.")
        self.refused(self.run_cli("consequence", "D2", "--kind", "work", "--what", "Ship", "--task", "x"),
                     "says nothing follows")
        self.refused(self.run_cli("drop", "D2.1", "--reason", "Again"), "already dropped")
        self.refused(self.run_cli("implemented", "D2.9", "--evidence", "PR 14 merged"), "holds no follow-up D2.9")
        self.refused(self.run_cli("update", "D2"), "not a follow-up id")

    def test_a_standing_choice_is_superseded_by_a_later_ruling_and_stops_counting(self):
        self.add("Name the file decisions.json.", kind="decided", at="2026-12-14T10:00:00-06:00")
        self.ruled("Use the shorter name?", blocks=())  # D2, ruled 12-15
        self.assertIn("1 decided without you", self.summary())
        self.ok("supersede", "D1", "--by", "D2", "--reason", "The owner chose the shorter name",
                "--at", "2026-12-15T09:05:00-06:00")
        self.assertEqual((self.entry("D1")["status"], self.entry("D1")["supersededBy"]["by"]), ("superseded", "D2"))
        self.assertEqual(self.summary(), "Decisions: none open.")
        page = Path(self.ok("render").out.strip()).read_text(encoding="utf-8")
        self.assertNotIn("## Decided without you", page)
        self.assertIn("| D1 | Name the file decisions.json. | Superseded by D2: The owner chose the shorter name | 2026-12-15 |",
                      page)
        self.refused(self.run_cli("veto", "D1", "--ruling", "No."), "superseded by D2")
        self.refused(self.run_cli("supersede", "D1", "--by", "D2"), "only a decision in force")
        changed = self.form("Name the file decisions.json.", kind="decided", why="Changed")
        self.refused(self.send(changed, "edit", "D1"), "superseded")

    def test_only_a_later_ruling_supersedes(self):
        self.ruled("Early?", blocks=(), at="2026-12-10T09:00:00-06:00")  # D1
        self.add("Name it.", kind="decided", at="2026-12-14T10:00:00-06:00")  # D2
        open_ask = self.add("Not yet?")  # D3
        for args, needles in ((["D2", "--by", "D1"], ["not the later ruling", "D1", "D2"]),
                              (["D2", "--by", "D2"], ["cannot supersede itself"]),
                              (["D2", "--by", open_ask], ["only a ruling the owner has made", "answer or veto"]),
                              ([open_ask, "--by", "D1"], ["only a decision in force"]),
                              (["D2", "--by", "D9"], ["holds no entry D9"])):
            with self.subTest(args=args):
                self.refused(self.run_cli("supersede", *args), *needles)
        self.assertEqual(self.entry("D2")["supersededBy"], None)

    def test_superseding_an_answered_ask_keeps_it_answered_and_settles_what_it_owed(self):
        self.ruled("Ship the export?", blocks=())  # D1, ruled 12-15
        self.ok("consequence", "D1", "--kind", "work", "--what", "Ship the export", "--task", "demo/export")
        self.ruled("Hold the export?", blocks=(), at="2026-12-16T09:00:00-06:00")  # D2
        self.refused(self.run_cli("supersede", "D1", "--by", "D2"), "still owes D1.1", "--drop-open")
        self.assertEqual(self.entry("D1")["supersededBy"], None)
        self.assertEqual(self.ok("supersede", "D1", "--by", "D2", "--drop-open").out,
                         "D1 superseded by D2; dropped D1.1\n")
        old = self.entry("D1")
        self.assertEqual((old["status"], old["supersededBy"]["by"], old["consequences"][0]["state"],
                          old["consequences"][0]["dropped"]["reason"]), ("answered", "D2", "dropped", "Replaced by D2."))
        self.assertEqual(self.summary(), "Decisions: none open.")  # nothing owed, and D1 still counts as answered
        self.refused(self.run_cli("consequence", "D1", "--kind", "none", "--what", "Nothing."), "D2 replaced it")
        self.assertIn("superseded by D2", self.ok("list").out)
        self.ruled("New date?", blocks=(), at="2026-12-17T09:00:00-06:00")
        for old, new in (("D1", "D3"), ("D2", "D1")):
            self.refused(self.run_cli("supersede", old, "--by", new), "D1 was superseded by D2")

    def test_only_an_unreplaced_answer_or_standing_choice_is_in_force(self):
        self.add("Open?")  # D1
        self.add("Withdrawn?")  # D2
        self.ok("withdraw", "D2", "--reason", "moot")
        self.add("Reworded?")  # D3, replaced by D4 before any ruling
        self.sent(self.card_form("D3", question="Clearer?"), "replace", "D3")
        for question in ("Stands.", "Vetoed.", "Overtaken."):  # D5 to D7
            self.add(question, kind="decided", at="2026-12-14T10:00:00-06:00")
        self.ok("veto", "D6", "--ruling", "No.")
        self.ruled("Older?", blocks=())  # D8, ruled 12-15
        self.ruled("Later?", blocks=(), at="2026-12-16T09:00:00-06:00")  # D9
        self.ok("supersede", "D7", "--by", "D9")
        self.ok("supersede", "D8", "--by", "D9")
        spec = importlib.util.spec_from_file_location("decisions_under_test", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual({e["id"]: (e["kind"], e["status"], module.in_force(e)) for e in self.data()["entries"]}, {
            "D1": ("ask", "open", None), "D2": ("ask", "withdrawn", None), "D3": ("ask", "superseded", None),
            "D4": ("ask", "open", None), "D5": ("decided", "standing", "choice"), "D6": ("decided", "vetoed", None),
            "D7": ("decided", "superseded", None), "D8": ("ask", "answered", None),
            "D9": ("ask", "answered", "ruling")})

    def test_a_superseded_ruling_is_not_flagged_for_lacking_a_follow_up(self):
        self.ruled()  # D1 holds work up and records nothing
        self.ruled("Replace it?", blocks=(), at="2026-12-16T09:00:00-06:00")
        self.assertIn("1 missing an action link", self.summary())
        self.ok("supersede", "D1", "--by", "D2")
        self.assertEqual(self.summary(), "Decisions: none open.")

    def test_obligations_json_lists_the_oldest_ruling_first_with_the_fields_a_report_reads(self):
        self.ruled("Second?", blocks=(), at="2026-12-16T09:00:00-06:00")  # D1
        self.ruled("First?", blocks=(), at="2026-12-14T09:00:00-06:00")  # D2
        self.ok("consequence", "D1", "--kind", "work", "--what", "Do the second", "--task", "demo/second")
        self.ok("consequence", "D2", "--kind", "referral", "--what", "Ask the vendor", "--party", "Vendor",
                "--next", "Vendor replies")
        data = self.follow_ups()
        self.assertEqual(list(data), ["counts", "followUps", "missingLinks"])
        self.assertEqual([item["id"] for item in data["followUps"]], ["D2.1", "D1.1"])
        self.assertEqual(sorted(data["followUps"][1]), sorted(
            ["id", "decision", "question", "kind", "stage", "state", "what", "tasks", "party", "next", "ruled", "where",
             "added", "implemented", "flags", "superseded"]))
        self.assertEqual(data["counts"], {"open": 0, "answered": 2, "decided": 0, "unshown": 0, "followUps": 2,
                                          "toDo": 1, "awaitingProof": 0, "referred": 1, "missingLinks": 0,
                                          "superseded": 0})

    def test_a_ledger_from_before_follow_ups_is_read_unflagged_and_the_first_save_upgrades_it(self):
        self.ledger.parent.mkdir(parents=True)
        shutil.copyfile(VERSION_4, self.ledger)
        before = self.ledger.read_bytes()
        self.assertEqual(self.summary(), "Decisions: 2 open, 1 blocking (D1 blocks final-check, D1 blocks open-pr); "
                                         f"1 decided without you, 2 not yet shown. Details: {self.ledger.with_suffix('.md')}")
        self.assertEqual(self.ok("obligations").out, "Nothing is owed after a ruling.\n")
        self.assertEqual(self.ok("check").out.count("\n"), 1)  # D3 held work up, and it was ruled before follow-ups
        self.assertEqual(self.ledger.read_bytes(), before)
        done = self.run_cli("consequence", "D3", "--kind", "work", "--what", "Migrate the data", "--task", "demo/migrate")
        self.assertEqual((done.code, done.out), (0, "D3.1\n"))
        self.assertIn("decisions.json.bak holds the file as it was", done.err)
        data = self.data()
        self.assertEqual(data["schemaVersion"], 7)
        self.assertEqual([(e["id"], e["supersededBy"], None if e["consequences"] is None else len(e["consequences"]))
                          for e in data["entries"]],
                         [("D1", None, 0), ("D2", None, 0), ("D3", None, 1), ("D4", None, 0), ("D5", None, 0),
                          ("D6", None, None)])  # D6 is vetoed, ruled before follow-ups
        self.assertEqual(self.ledger.with_name("decisions.json.bak").read_bytes(), before)

    def test_import_records_a_closed_decision_as_ruled_before_follow_ups(self):
        self.version_7()
        self.ok("import", "--question", "Use the shorter name?", "--ruling", "Yes.", "--at", "2026-11-02T09:00:00-06:00",
                "--id", "D19")
        self.assertIsNone(self.entry("D19")["consequences"])
        self.assertEqual(self.summary(), "Decisions: none open.")
        self.ok("consequence", "D19", "--kind", "none", "--what", "Nothing follows from this.")
        self.assertEqual(len(self.entry("D19")["consequences"]), 1)

    def test_a_ledger_whose_follow_ups_break_the_rules_is_refused_naming_the_field(self):
        self.ruled(blocks=())
        self.ok("consequence", "D1", "--kind", "work", "--what", "Ship", "--task", "demo/x")
        self.ok("consequence", "D1", "--kind", "referral", "--what", "Ask", "--party", "Vendor", "--next", "Reply")

        base = self.data()

        def edit(mutate):
            data = copy.deepcopy(base)
            mutate(data)
            return data

        cases = {
            "entries[0].consequences[0].id": lambda d: d["entries"][0]["consequences"][0].update(id="D9.1"),
            "entries[0].consequences[1].id": lambda d: d["entries"][0]["consequences"][1].update(id="D1.1"),
            "entries[0].consequences[0].implemented": lambda d: d["entries"][0]["consequences"][0].update(state="implemented"),
            "entries[0].consequences[1].state": lambda d: d["entries"][0]["consequences"][1].update(
                state="verified", implemented=STAMP, verified=STAMP),
            "entries[0].consequences[0].state": lambda d: d["entries"][0]["consequences"][0].update(
                state="resolved", resolved={"at": "2026-12-16T09:00:00Z", "outcome": "Settled."}),
            "entries[0].consequences[1]": lambda d: d["entries"][0]["consequences"][1].update(party=""),
            "entries[0].supersededBy.by": lambda d: d["entries"][0].update(
                supersededBy={"by": "D7", "at": "2026-12-16T09:00:00Z", "reason": ""}),
            "entries[0].ruling": lambda d: d["entries"][0].update(status="superseded"),
        }
        for fault, mutate in cases.items():
            with self.subTest(fault=fault):
                self.fresh("fault-" + re.sub(r"\W+", "-", fault))
                self.write_ledger(edit(mutate))
                self.refused(self.run_cli("check"), str(self.ledger), fault)

    def test_the_page_lists_what_is_owed_and_is_unchanged_without_follow_ups(self):
        self.use_fixture()
        page = Path(self.ok("render").out.strip()).read_text(encoding="utf-8")
        self.assertNotIn("Still owed", page)
        self.ok("consequence", "D3", "--kind", "work", "--what", "Migrate the data", "--task", "demo/migrate")
        self.ok("implemented", "D3.1", "--evidence", "PR 22 merged to main", "--at", "2026-12-16T10:00:00-06:00")
        page = Path(self.ok("render").out.strip()).read_text(encoding="utf-8")
        self.assertIn("Still owed: 1 follow-up open (1 awaiting proof).", page)
        self.assertIn("## Still owed after a ruling", page)
        self.assertIn("- **D3.1** implemented, awaiting proof. Migrate the data. Tracked in `demo/migrate`. "
                      "Implemented 2026-12-16: PR 22 merged to main. From D3, ruled 2026-12-14.", page)
        self.assertLess(page.index("## Still owed"), page.index("## Rulings"))


class SharedWords(unittest.TestCase):
    def test_the_shared_text_calls_a_conversation_by_the_packs_term(self):
        """A "thread" is what one harness calls a conversation; its own reference may say so."""
        for name in ("SKILL.md", "references/ledger.md"):
            with self.subTest(name):
                found = [line for line in (SKILL / name).read_text().splitlines() if re.search(r"\bthreads?\b", line, re.I)
                         and "https://example.com/threads/" not in line]
                self.assertEqual(found, [])


class SharedCopies(unittest.TestCase):
    """The skills CLI installs each skill folder alone, so a skill that uses decisions.py carries a copy of it
    and of the schema; this skill owns both and tests the copies."""

    def test_every_copy_matches_this_skill(self):
        owned = {"scripts/decisions.py": (SKILL / "scripts/decisions.py").read_bytes(),
                 "config/decisions.section.json": (SKILL / "config/decisions.section.json").read_bytes(),
                 "assets/decisions.schema.json": (SKILL / "assets/decisions.schema.json").read_bytes()}
        for skill in sorted(SKILL.parent.iterdir()):
            for path, content in owned.items():
                copy_path = skill / path
                if skill != SKILL and copy_path.exists():
                    with self.subTest(copy=f"{skill.name}/{path}"):
                        self.assertEqual(copy_path.read_bytes(), content,
                                         f"copy decision-needed/{path} to {skill.name}/{path}")


if __name__ == "__main__":
    unittest.main()
