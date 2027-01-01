"""Owner decisions asked once across PRs, and answers that unblock every PR they gate."""
import os
os.environ["NTHPLUSIO_SKILLS_CONFIG"] = os.devnull  # read no personal config; a test that needs one patches this
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ledger
from render_round import render, summary_markdown
from decision_fixtures import assessment
from test_report import fixture

WORDS = "accept adr:183"
SKILL_TEXT = (Path(__file__).resolve().parents[1] / "SKILL.md").read_text(encoding="utf-8")
LEDGER = Path(".nthplusio-skills/decisions.json")
VERSION_7 = {"schemaVersion": 7, "published": None, "notesPublished": None, "links": [], "nextId": 1, "entries": []}


def adr_gated(number, *others, head="a" * 40, base="b" * 40):
    """A PR gated by the owner accepting ADR 183, plus any other decisions."""
    item = assessment(number, kind="decision", owner="Product owner", head=head, base=base)
    item["decisions"][0].update(id=f"adr-{number}", subject="adr:183", criterion="ADR 183 is accepted",
                                summary="Accept ADR 183, which this PR implements", recommend="accept",
                                unblock="Mark ADR 183 Accepted")
    item["decisions"] += others
    return item


def evidence_gap():
    gap = assessment(kind="evidence", owner="Operator")["decisions"][0]
    return {**gap, "id": "staging-run"}


class OwnerDecisionTests(unittest.TestCase):
    """On a ledger a project already keeps at version 7."""

    VERSION = 7

    def start(self):
        LEDGER.parent.mkdir()
        LEDGER.write_text(json.dumps(VERSION_7))

    def setUp(self):
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        def login(command, **kwargs):
            self.assertEqual(command, ["gh", "api", "user", "--jq", ".login"])
            return subprocess.CompletedProcess(command, 0, "reviewer\n", "")

        client = patch.object(ledger, "subprocess")
        client.start().run.side_effect = login
        self.addCleanup(client.stop)
        for active in (patch.dict(os.environ, XDG_STATE_HOME=state.name),
                       patch.object(ledger, "repo_slug", return_value="owner/repo")):
            active.start()
            self.addCleanup(active.stop)
        self.files = state.name
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(state.name)
        Path(".git").mkdir()
        self.start()

    def reads(self, ident, words):
        """Whether the ledger takes the words only as a reading: at version 8, anything but a letter pick."""
        return self.VERSION == 8 and not re.fullmatch(rf"{ident}\s*[ab]", words)

    def recording(self, ident, words, where):
        """The command SKILL.md gives to record the owner's words on this ledger."""
        command = re.search(r"`decisions\.py (answer <ID> [^`]*)`", SKILL_TEXT)[1]
        if self.reads(ident, words):
            added = re.search(r"add `(--choice[^`]*)`", SKILL_TEXT)
            command += " " + added[1] if added else ""
        named = {"<ID>": ident, "<message>": where, "<excerpt>": words, "<what now holds>": f"{words}.",
                 "<the letter of the option whose action they named>": "a" if words.startswith("accept") else "b"}
        for placeholder, value in named.items():
            command = command.replace(f'"{placeholder}"', placeholder).replace(placeholder, shlex.quote(value))
        return shlex.split(command)

    def answer(self, ident, words, where):
        said = self.shared(*self.recording(ident, words, where))
        if self.reads(ident, words):
            self.assertIn("To confirm", said)
            self.shared("shown", ident, "--where", "thread-1")

    def entries(self):
        return ledger.decisions.load(ledger.decisions.default_path())["entries"]

    def shared(self, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            self.assertEqual(ledger.decisions.main(list(args)), 0, output.getvalue())
        return output.getvalue().strip()

    def ask(self, words=None, key="adr:183"):
        form = Path(self.files) / "ask.json"
        form.write_text(json.dumps({
            "template": "approval", "question": "Accept ADR 183?", "why": "The author needs a ruling.",
            "now": "Review is blocked.", "blocks": [f"review:{key}"],
            "options": [{"text": "accept: unblock", "recommended": {"because": WORDS}},
                        {"text": "reject: keep blocked"}]}))
        ident = self.shared("submit", str(form))
        self.publish()
        self.shared("shown", ident, "--where", "thread-1")
        if words:
            self.answer(ident, words, "message-2")
        return ident

    def publish(self):
        status = json.loads(self.shared("publication"))
        self.shared("publish", "https://example.test/decisions", "--revision", status["revision"])

    def cli(self, *argv):
        out = io.StringIO()
        with patch.object(sys, "argv", ["ledger.py", *argv]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                ledger.main()
            except SystemExit as stop:
                return out.getvalue() + str(stop.code or ""), stop.code
        return out.getvalue(), 0

    def save(self, *items):
        path = Path(self.files) / "assessments.json"
        path.write_text(json.dumps({"repository": "owner/repo", "assessments": list(items)}))
        rid, _ = self.cli("start", "main")
        self.assertEqual(self.cli("record", rid.strip(), str(path))[1], 0)
        return path

    def test_only_the_current_owner_ruling_for_this_key_can_clear_it(self):
        path = self.save(adr_gated(17))
        before = path.read_bytes()
        argv = ("decide", "adr:183", "--answer", "accept", "--assessments", str(path))
        self.assertNotEqual(self.cli(*argv, "--instruction", WORDS)[1], 0)
        old = self.ask(WORDS)
        new = self.ask("reject adr:183")
        self.shared("supersede", old, "--by", new)
        referred = self.ask()
        self.shared("refer", referred, "--party", "Review board", "--where", "message-3")
        for ident in ("D999", self.ask(), referred, old, new, self.ask("accept adr:184")):
            with self.subTest(ident=ident):
                out, code = self.cli(*argv, "--decision-id", ident)
                self.assertNotEqual(code, 0, out)
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(len(ledger.assessment_history("owner/repo")), 1)

    def test_an_answer_to_a_card_with_no_confirmed_delivery_clears_nothing(self):
        self.save(adr_gated(17))
        ident = self.ask(WORDS)
        path = ledger.decisions.default_path()
        if ledger.decisions.in_records(path):
            path = path.with_suffix("") / f"{ident}.json"
        saved = json.loads(path.read_text())
        entry = saved if "shown" in saved else saved["entries"][0]
        entry["shown"]["where"] = "Claimed for delivery; no receipt yet"  # as ledgers saved before the check
        path.write_text(json.dumps(saved))
        argv = ("decide", "adr:183", "--answer", "accept", "--decision-id", ident)
        out, code = self.cli(*argv)
        self.assertNotEqual(code, 0)
        self.assertIn("delivery is unconfirmed", out)
        self.publish()
        self.shared("shown", ident, "--where", "thread-1")
        self.assertEqual(self.cli(*argv)[1], 0)

    def test_disputed_push_stops_only_the_bound_action(self):
        from decision_fixtures import authority, HEAD
        permission = authority(level="moderate", prs=(17, 18))
        key = f"write:owner/repo:17:push-fix:{HEAD}"
        ident = self.ask("accept " + key, key)
        def check(n=17, head=HEAD):
            ledger.check_authority(permission, "owner/repo", n, "push-fix", head=head)
        check()
        with self.assertRaisesRegex(ValueError, "head"):
            check(head="d" * 40)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertNotEqual(ledger.decisions.main(["answer", ident, "--source", "owner", "--where", "message-3",
                                                       "--ruling", "reject " + key]), 0)
        with self.assertRaisesRegex(ValueError, ident):
            check()
        check(18)
        ledger.check_authority(permission, "owner/repo", 17, "comment", head=HEAD)

    def test_consultation_cannot_authorize_a_pr_until_a_distinct_owner_reply(self):
        self.save(adr_gated(17))
        ident = self.ask()
        self.shared("refer", ident, "--party", "Reviewer", "--where", "message-3")
        argv = ("decide", "adr:183", "--answer", "accept", "--decision-id", ident)
        for source in ("message-3", "owner reply 03", "reviewer reply 4", "the security specialist"):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertNotEqual(ledger.decisions.main(self.recording(ident, WORDS, source)), 0)
            self.assertIn("separate owner message", err.getvalue())
            self.assertNotEqual(self.cli(*argv)[1], 0)
        self.answer(ident, WORDS, "message-5")
        self.publish()
        page = ledger.decisions.default_path().with_suffix(".md").read_text()
        self.assertIn("Consulted Reviewer at message-3", page)
        self.assertIn("Owner message: message-5", page)
        self.assertEqual(self.cli(*argv)[1], 0)
        self.assertEqual(ledger.assessments("owner/repo")[17]["decisions"][0]["waiver"]["where"], "message-5")

    def test_letter_matches_the_shown_option_and_only_its_gate(self):
        self.save(adr_gated(17))
        argv = ("decide", "adr:183", "--answer", "accept", "--decision-id")
        ident = self.ask("D1 a")
        for other in (self.ask("D2 b"), self.ask("D3 a", "adr:1830"), self.ask("D1 a"),
                      self.ask("D5 a or b"), self.ask("D6 z")):
            self.assertNotEqual(self.cli(*argv, other)[1], 0)
        self.assertEqual(len(ledger.assessment_history("owner/repo")), 1)
        self.assertEqual(self.cli(*argv, ident)[1], 0)
        waiver = ledger.assessments("owner/repo")[17]["decisions"][0]["waiver"]
        self.assertEqual((waiver["source"], waiver["where"], waiver["decision_id"]), ("D1 a", "message-2", "D1"))
        self.assertEqual(waiver["ruled_at"], ledger.decisions.load(ledger.decisions.default_path())["entries"][0]["ruling"]["at"])

    def test_compact_card_reply_keeps_the_exact_excerpt(self):
        self.save(adr_gated(17))
        ident = self.ask("D1a")
        out, code = self.cli("decide", "adr:183", "--answer", "accept", "--decision-id", ident)
        self.assertEqual(code, 0, out)
        self.assertEqual(ledger.assessments("owner/repo")[17]["decisions"][0]["waiver"]["source"], "D1a")

    def test_settings_refusal_is_not_an_absent_ledger(self):
        with patch.object(ledger.decisions, "default_path", side_effect=ledger.decisions.Refusal("invalid settings")):
            out, code = self.cli("waiting")
        self.assertNotEqual(code, 0)
        self.assertIn("invalid settings", out)

    def test_rescope_preserves_the_owners_follow_up(self):
        self.save(adr_gated(17))
        ident = self.ask("rescope adr:183 to follow-up #90")
        argv = ("decide", "adr:183", "--answer", "rescope", "--decision-id", ident)
        self.assertNotEqual(self.cli(*argv)[1], 0)
        self.assertNotEqual(self.cli(*argv, "--scope", "something else")[1], 0)
        self.assertEqual(self.cli(*argv, "--scope", "follow-up #90")[1], 0)
        waiver = ledger.assessments("owner/repo")[17]["decisions"][0]["waiver"]
        self.assertEqual(waiver["scope"], "follow-up #90")

    def test_waiting_and_closing_require_the_current_publication(self):
        rid = self.cli("start", "main")[0].strip()
        for name in ("scope.json", "scope.related.json", "report.json"):
            Path(name).write_text("[]")
        end = ("end", rid, "--scope", "scope.json", "--report", "report.json")
        self.ask()
        self.publish()
        self.ask(WORDS)
        status = json.loads(self.shared("publication"))
        for argv in (("waiting",), end):
            out, code = self.cli(*argv)
            self.assertNotEqual(code, 0, out)
            self.assertIn(status["action"], out)
            self.assertNotIn("Waiting on you", out)
        self.assertIsNotNone(ledger.open_round("main", "owner/repo"))
        self.publish()
        self.assertEqual(self.cli("waiting")[1], 0)
        self.assertEqual(self.cli(*end)[1], 0)

    def test_replacing_an_applied_waiver_reopens_saved_and_exported_assessments(self):
        path = self.save(adr_gated(17))
        old = self.ask(WORDS)
        argv = ("decide", "adr:183", "--assessments", str(path))
        self.assertEqual(self.cli(*argv, "--answer", "accept", "--decision-id", old)[1], 0)
        saved = ledger.assessments("owner/repo")[17]
        ledger.require_resolved(saved)
        new = self.ask("reject adr:183")
        self.shared("supersede", old, "--by", new)
        self.publish()
        for item in (saved, json.loads(path.read_text())["assessments"][0]):
            with self.assertRaisesRegex(ValueError, "unresolved"):
                ledger.require_resolved(item)
            self.assertEqual(item["decisions"][0]["waiver"]["decision_id"], old)
        for extra in ((), ("--assessments", str(path))):
            self.assertIn("adr:183 · #17", self.cli("waiting", *extra)[0])
        self.assertEqual(self.cli(*argv, "--answer", "reject", "--decision-id", new)[1], 0)
        self.assertIn("Waiting on you: nothing", self.cli("waiting")[0])
        self.assertTrue(ledger.unresolved(ledger.assessments("owner/repo")[17]))

    def test_one_answer_clears_every_pr_it_gates_and_names_what_still_blocks(self):
        path = self.save(adr_gated(17), adr_gated(18, evidence_gap()))
        out, code = self.cli("decide", "adr:183", "--answer", "accept", "--decision-id", self.ask(WORDS),
                             "--assessments", str(path))
        self.assertEqual(code, 0, out)
        self.assertIn("#17 clear", out)
        self.assertIn("#18 still blocked: Operator: Run the live workflow and attach its result (18/staging-run)", out)
        self.assertNotIn("adr:183)", out)
        saved = ledger.assessments("owner/repo")
        self.assertEqual(ledger.unresolved(saved[17]), [])
        waiver = saved[17]["decisions"][0]["waiver"]
        self.assertEqual(waiver["decision_id"], "D1")
        self.assertEqual((waiver["source"], waiver["criterion"]), (WORDS, "ADR 183 is accepted"))
        # The round's file carries the answer too, so the write helpers see the same record.
        bundle = json.loads(path.read_text())
        self.assertEqual([len(ledger.unresolved(a)) for a in bundle["assessments"]], [0, 1])
        self.publish()
        out, _ = self.cli("waiting", "--assessments", str(path))
        self.assertIn("18/staging-run · #18", out)
        self.assertNotIn("adr:183", out)

    def test_clear_names_the_head_its_saved_assessment_reviewed(self):
        # Live: "#3582 clear" while #3582's head had moved past its saved assessment.
        self.save(adr_gated(17))
        out, code = self.cli("decide", "adr:183", "--answer", "accept", "--decision-id", self.ask(WORDS))
        self.assertEqual(code, 0, out)
        self.assertIn("#17 clear at aaaaaaaaa: nothing unresolved in its saved assessment of that head", out)
        self.assertIn("if the PR's head has moved, review or carry it first", out)

    def test_record_refuses_a_closed_round_and_decide_still_answers_into_it(self):
        path = self.save(adr_gated(17))
        rid = ledger.assessments("owner/repo")[17]["round"]
        ledger.round_end(rid, [], "owner/repo", reconciliation=[])
        out, code = self.cli("record", rid, str(path))
        self.assertNotEqual(code, 0)
        self.assertIn(f"round {rid} closed at", out)
        self.assertIn("run `ledger.py start <base>`", out)
        self.assertEqual(len(ledger.assessment_history("owner/repo")), 1)
        # An owner's answer can come after the round closed; it is saved beside the record it answers.
        out, code = self.cli("decide", "adr:183", "--answer", "accept", "--decision-id", self.ask(WORDS))
        self.assertEqual(code, 0, out)
        self.assertEqual([a["round"] for a in ledger.assessment_history("owner/repo")], [rid, rid])

    def test_history_keeps_the_earlier_assessment_beside_the_answered_one(self):
        self.save(adr_gated(17), adr_gated(18))
        self.cli("decide", "adr:183", "--answer", "waive", "--decision-id", self.ask("waive adr:183"))
        history = [a for a in ledger.assessment_history("owner/repo") if a["number"] == 17]
        self.assertEqual(len(history), 2)
        self.assertNotIn("waiver", history[0]["decisions"][0])
        self.assertEqual(history[1]["decisions"][0]["waiver"]["source"], "waive adr:183")
        self.assertEqual(history[0]["round"], history[1]["round"])

    def test_reject_records_the_answer_and_keeps_both_blocked(self):
        self.save(adr_gated(17), adr_gated(18))
        out, code = self.cli("decide", "adr:183", "--answer", "reject", "--decision-id", self.ask("reject adr:183"))
        self.assertEqual(code, 0, out)
        self.assertIn("#17 still blocked", out)
        self.assertIn("#18 still blocked", out)
        self.assertIn("rejected", out)
        saved = ledger.assessments("owner/repo")
        self.assertEqual(saved[17]["decisions"][0]["rejected"]["source"], "reject adr:183")
        self.assertEqual(saved[17]["decisions"][0]["rejected"]["decision_id"], "D1")
        self.assertEqual(len(ledger.unresolved(saved[18])), 1)
        # Answered, so it is not asked again.
        self.publish()
        self.assertIn("Waiting on you: nothing", self.cli("waiting")[0])

    def test_an_owner_answer_cannot_waive_code_or_unfinished_review(self):
        code_gate = assessment(17, kind="code", owner="Author")
        code_gate["decisions"][0]["subject"] = "adr:183"
        self.save(adr_gated(18), code_gate)
        before = len(ledger.assessment_history("owner/repo"))
        out, code = self.cli("decide", "adr:183", "--answer", "waive", "--decision-id", self.ask("waive adr:183"))
        self.assertNotEqual(code, 0)
        self.assertIn("code decision", out)
        self.assertEqual(len(ledger.assessment_history("owner/repo")), before)
        ident = self.ask("accept 17/criterion-1", "17/criterion-1")
        out, code = self.cli("decide", "17/criterion-1", "--answer", "accept", "--decision-id", ident)
        self.assertNotEqual(code, 0)
        self.assertEqual(len(ledger.assessment_history("owner/repo")), before)

    def test_an_open_subject_decision_holds_approval_at_should_fix(self):
        # Live #3717: the INT-3042 owner's sign-off was should-fix, and decide printed the PR as clear.
        signoff = adr_gated(3717)
        signoff["decisions"][0].update(severity="should-fix", subject="ticket:INT-3042")
        evidence = assessment(3718, kind="evidence", owner="Operator")
        evidence["decisions"][0].update(id="screens", severity="should-fix", subject="ticket:INT-3042")
        path = self.save(signoff, evidence)
        ident = self.ask("reject 3718/screens", "3718/screens")
        out, code = self.cli("decide", "3718/screens", "--answer", "reject", "--decision-id", ident)
        self.assertNotEqual(code, 0, out)  # the key is the subject, not the id
        self.publish()
        out, _ = self.cli("waiting", "--assessments", str(path))
        self.assertIn("Waiting on you: 1 decision(s)", out)
        self.assertIn("ticket:INT-3042 · #3717, #3718", out)
        ident = self.ask("reject ticket:INT-3042", "ticket:INT-3042")
        out, code = self.cli("decide", "ticket:INT-3042", "--answer", "reject", "--decision-id", ident)
        self.assertIn("#3717 still blocked", out)
        self.assertNotIn("clear", out)

    def test_a_decision_another_person_answers_waits_on_someone_else(self):
        # Live #3717: the author's screenshots were listed under "Waiting on you".
        screenshots = assessment(3717, kind="evidence", owner="il-bilal (author)")
        screenshots["decisions"][0].update(id="screenshots", subject="evidence:3717-screenshots", owner_login="il-bilal")
        mine = adr_gated(3716)
        mine["decisions"][0]["owner_login"] = "reviewer"
        path = self.save(screenshots, mine)
        out, _ = self.cli("waiting", "--assessments", str(path))
        yours, others = out.split("Waiting on someone else:")
        self.assertIn("Waiting on you: 1 decision(s)", yours)
        self.assertIn("adr:183 · #3716", yours)
        self.assertNotIn("3717", yours)
        self.assertIn("evidence:3717-screenshots · #3717 · il-bilal (author)", others)

    def test_the_report_does_not_ask_the_user_what_an_author_owes(self):
        # Live round 11: four decisions the authors owed sat under "Waiting on you" in the report.
        records, proposals = [], []
        for number in (3716, 3717):
            _, record = fixture()
            record.update(number=number, reviewer="reviewer", reviewed_at=None)
            records.append(record)
        mine = adr_gated(3716, head=records[0]["head"], base=records[0]["base"])
        mine["decisions"][0]["owner_login"] = "reviewer"
        screenshots = assessment(3717, kind="evidence", owner="il-bilal (author)", head=records[1]["head"],
                                 base=records[1]["base"])
        screenshots["decisions"][0].update(id="screenshots", owner_login="il-bilal")
        bundle = {"repository": records[0]["repository"], "assessments": [mine, screenshots]}
        page = render(records, "main", assessments=bundle)
        yours, others = page.split('<section class="waiting">')[1:3]
        self.assertIn("Waiting on you · 1 decision", yours)
        self.assertNotIn("3717", yours)
        self.assertIn("Waiting on someone else · 1", others)
        self.assertIn("<strong>3717/screenshots</strong> · #3717 · il-bilal (author)", others)
        self.assertNotIn("accept 3717/screenshots", others)
        summary = summary_markdown(records, bundle)
        yours, others = summary.split("**Waiting on you · 1**")[1].split("**Waiting on someone else · 1**")
        self.assertNotIn("3717", yours)
        self.assertIn("`3717/screenshots` (#3717): il-bilal (author)", others)
        # Assessed this round without a new review: the summary says so instead of "not reviewed".
        self.assertNotIn("not reviewed", summary)
        self.assertIn("assessed ", summary)

    def test_the_report_asks_a_decision_shared_by_two_prs_once(self):
        records, proposals = [], []
        for number in (482, 483):
            _, record = fixture()
            record["number"] = number
            records.append(record)
            proposals.append(adr_gated(number, head=record["head"], base=record["base"]))
        page = render(records, "main", assessments={"repository": records[0]["repository"], "assessments": proposals})
        waiting = page.split('<section class="waiting">', 1)[1].split("</section>", 1)[0]
        self.assertIn("Waiting on you · 1 decision", waiting)
        self.assertEqual(waiting.count("<li"), 1)
        self.assertIn("<strong>adr:183</strong> · #482, #483", waiting)
        self.assertIn("Recommended: accept", waiting)


class NewProjectOwnerDecisionTests(OwnerDecisionTests):
    """With no ledger yet, so the first ask creates a version 8 one."""

    VERSION = 8

    def start(self):
        self.assertFalse(LEDGER.exists())


class MigratedOwnerDecisionTests(OwnerDecisionTests):
    """On a ledger a project moved to version 8."""

    VERSION = 8

    def start(self):
        LEDGER.parent.mkdir()
        LEDGER.write_text(json.dumps(VERSION_7))
        self.shared("migrate")


if __name__ == "__main__":
    unittest.main()
