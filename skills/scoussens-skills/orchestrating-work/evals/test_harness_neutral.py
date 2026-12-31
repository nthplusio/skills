"""A lead in a harness the recorder has no conversation reader for, with no adapter: delivery, answers, vetoes and the
follow-up hold all work from commands that name no harness, and nothing asks for a receipt it cannot produce."""

import json
import os
import re
import subprocess
import sys
import unittest

import test_acceptance as goals
import test_intake
import test_quality
from test_run import DECISIONS, FIELDS, SCRIPT, task

# The harnesses' own references may name them. Every other file of the skill speaks the pack's terms.
ADAPTER_PROSE = ("amp.md", "claude-code.md", "codex.md", "cursor.md", "stop.md")
# A harness's name, or a tool only one harness has.
ONE_HARNESS = re.compile(
    r"\b(Amp|Claude|Codex|Cursor|Grok|Gemini|Copilot|orb)\b|\b(amp|claude)-(sources|code)\b|\b(AMP|CLAUDE|CODEX|CURSOR)_[A-Z]|"
    r"send_thread_message|create_thread|read_thread|find_thread|update_thread|get_thread_status|wait_for_threads|"
    r"ask_user_choice|subagent_stop|download_thread_changes|SendMessage|ListAgents|AskUserQuestion|notify_when_idle|"
    r"coordinatorAgentId|ampStamp|ampTimeline")
# How many lines of each shared file held one at commit c935dd1. Every file not listed held none.
HELD = {"references/briefs.md": 1, "references/decisions.md": 2, "references/intake.md": 3,
        "references/lifecycle.md": 1, "references/quality.md": 1, "references/recovery.md": 4}
# Every variable an adapter or a built-in reader starts from. Without them the recorder can see no conversation.
ADAPTERS = ("ORCHESTRATE_OBSERVATIONS", "AMP_CURRENT_THREAD_ID", "AMP_USER_ID", "CLAUDE_CODE_SESSION_ID")


class SharedProse(unittest.TestCase):
    def test_the_shared_files_name_no_harness_more_often(self):
        skill = SCRIPT.parent.parent
        for path in [skill / "SKILL.md", *sorted((skill / "references").glob("*.md"))]:
            if path.name in ADAPTER_PROSE:
                continue
            name = path.relative_to(skill).as_posix()
            found = [line for line in path.read_text().splitlines() if ONE_HARNESS.search(line)]
            with self.subTest(name):
                self.assertLessEqual(len(found), HELD.get(name, 0),
                                     "\n".join(["move what is new to that harness's reference:", *found]))


class AmpReply(test_intake.CardFixture):
    """The other built-in reader: a reply it verifies holds the turn like any recorded ruling."""

    def test_a_recorded_reply_holds_the_turn_until_followed_up(self):
        card, reply = self.show(), self.answer("D1a")
        self.publish(card, reply)
        self.enter()
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())

        def held():
            report = json.loads(self.run_cli("stop-check").stdout)
            return ("ruling-follow-up", "D1") in [(a["type"], a["subject"]) for a in report["refusals"]]

        self.assertTrue(held())
        self.ledger("consequence", "D1", "--kind", "none", "--what", "The planned task covers it")
        self.assertFalse(held())


class NoReader(goals.GoalRuns):
    harness = "Codex"

    def setUp(self):
        super().setUp()
        for name in ADAPTERS:
            self.env.pop(name, None)
        self.use("one")
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("init")
        self.enter()

    def decide(self, *args):
        done = subprocess.run([sys.executable, "-B", DECISIONS, *args, "--ledger",
                               self.root / ".nthplusio-skills/decisions.json"], env=self.env, capture_output=True,
                              text=True, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def entry(self, ident):
        entries = json.loads((self.root / ".nthplusio-skills/decisions.json").read_text())["entries"]
        return next(e for e in entries if e["id"] == ident)

    def settle(self):
        self.decide("render")
        view = self.ok("next")
        if view["decisionQueue"]["reviewRequired"]:
            self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")

    def ask(self, question="Which time zone?", block="one/dates"):
        key = self.decide("add", "--question", question, *FIELDS, "--block", block)
        self.settle()
        return key

    def claim(self, key, call=None):
        done = (call or self.ok)("claim-card", "--decision", key, *self.writer())
        return done["receipt"][0]["id"]

    def reconcile(self, claim, receipt, call=None):
        return (call or self.ok)("reconcile-card", "--claim", claim, "--receipt", receipt, *self.writer())

    def answered(self, question="Which time zone?", words="(a)", where="message-2"):
        key = self.ask(question)
        self.decide("shown", key, "--where", "message-1")
        self.decide("answer", key, "--ruling", words, "--source", "owner", "--where", where)
        self.settle()
        return key

    def link(self, key, purpose="design", where="message-2", call=None):
        return (call or self.ok)("link-ruling", "--decision", key, "--purpose", purpose, "--source-ref", where,
                                 "--principal", "owner", *self.writer())

    def told(self):
        """Every instruction stop-check and next print."""
        done = self.run_cli("stop-check")
        report = json.loads(done.stdout)
        view = self.ok("next")
        return "\n".join([report["next"]["do"], *(a["do"] for a in report["refusals"]),
                          *(g.get("recovery") or g.get("what") or "" for g in report["gates"]), *view["doNow"]])

    def assert_asks_nothing_impossible(self):
        told = self.told()
        self.assertNotRegex(told, r"reply-card|host receipt|observation")
        return told

    def held(self):
        report = json.loads(self.run_cli("stop-check").stdout)
        return [a["subject"] for a in report["refusals"] if a["type"] == "ruling-follow-up"]

    def test_a_claimed_line_and_card_are_delivered_on_the_leads_word(self):
        line = self.decide("add", "--kind", "decided", "--question", "Keep the newer date.", "--why", "Sources agree.")
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"], decisionIds=[line])
        self.ok("sync", seen=False)
        self.settle()
        card = self.ask()
        for key in (card, line):
            with self.subTest(key=key):
                self.assertIn("--receipt", self.assert_asks_nothing_impossible())
                claim = self.claim(key)
                self.assertIn(claim, self.assert_asks_nothing_impossible())
                self.assertEqual(self.reconcile(claim, f"message-{key}")["receipt"]["state"], "delivered")
                self.assertEqual(self.entry(key)["shown"]["where"], f"message-{key}")
                self.assertNotIn(claim, self.told())

    def test_a_card_never_sent_is_released_and_claimed_again(self):
        key = self.ask()
        claim = self.claim(key)
        self.assertEqual(self.reconcile(claim, "absent")["receipt"]["state"], "absent")
        self.assertNotIn(claim, self.told())
        again = self.claim(key)
        self.assertNotEqual(again, claim)
        self.assertEqual(self.reconcile(again, "message-1")["receipt"]["state"], "delivered")

    def test_a_claim_on_a_replaced_question_blocks_nothing(self):
        claim = self.claim(self.ask())
        replacement = self.decide("replace", "D1", "--now", "A third source turned up.")
        self.settle()
        self.assertNotIn(claim, self.assert_asks_nothing_impossible())
        self.claim(replacement)

    def test_the_awaiting_and_answered_steps_name_only_shared_commands(self):
        key = self.ask()
        self.decide("shown", key, "--where", "message-1")
        self.settle()
        self.observe()
        told = self.assert_asks_nothing_impossible()
        self.assertRegex(told, r"decisions\.py answer .*link-ruling")
        why = self.refused("reply-card", "--source-ref", "message-2", "--principal", "owner", "--text", "(a)",
                           *self.writer())
        self.assertIn("decisions.py answer or veto, then run link-ruling", why)

    def test_a_design_ruling_is_taken_on_the_leads_word_and_holds_the_turn(self):
        for harness in ("Codex", "Cursor", "Claude Code", "Tidewater"):
            with self.subTest(harness=harness):
                if harness != "Codex":
                    self.doCleanups()
                    self.harness = harness
                    self.setUp()
                self.assertEqual(self.ok("next")["harness"], harness)
                key = self.answered()
                self.assertIn("link-ruling", self.assert_asks_nothing_impossible())  # its task is held until then
                self.link(key)
                self.enter()
                self.assertEqual(self.held(), [key])
                brief = self.quality("brief", "--task", "dates", "--decision", key)
                self.assertEqual(brief.returncode, 0, brief.stderr)
                self.assertRegex(brief.stdout, rf"- {key} Which time zone\? Holds: .+ \[")
                self.observe()
                self.ok("reserve", "--task", "dates")
                self.decide("consequence", key, "--kind", "none", "--what", "The planned task covers it")
                self.assertEqual(self.held(), [])

    def test_the_leads_word_carries_no_limit_or_requirement_change(self):
        key = self.answered()
        for purpose in ("amend", "budget", "limitation"):
            with self.subTest(purpose=purpose):
                self.assertIn("only --purpose design", self.link(key, purpose, call=self.refused))
        self.assertIn("message-2", self.link(key, where="message-9", call=self.refused))
        open_ask = self.ask("Which calendar?")
        self.assertIn("current answered ask", self.link(open_ask, call=self.refused))

    def test_an_adapter_is_still_asked_wherever_one_exists(self):
        key = self.answered()
        for name, value in (("ORCHESTRATE_OBSERVATIONS", str(self.host_file)), ("AMP_CURRENT_THREAD_ID", "other"),
                            ("CLAUDE_CODE_SESSION_ID", "other")):
            with self.subTest(name=name):
                self.env[name] = value
                self.assertRegex(self.link(key, call=self.refused), "observation")
                del self.env[name]
        self.link(key)


class NoReaderVeto(test_quality.Quality):
    """A lone veto, recorded with decisions.py, can satisfy later checks without any reply to quote."""

    def setUp(self):
        super().setUp()
        for name in ADAPTERS:
            self.env.pop(name, None)

    def link(self, key, where):
        self.ok("link-ruling", "--decision", key, "--purpose", "design", "--source-ref", where, "--principal", "owner",
                "--writer", "lead", "--seen", self.ok("next")["token"])

    def test_a_veto_that_replaces_a_cited_answer_is_linked_and_the_check_passes(self):
        old = self.ask(ruling="Use UTC")
        choice = self.decided()
        self.start(task("a"), decisionIds=[choice])
        self.q_ok("freeze")
        self.link(old, f"reply-{old}")
        self.check("R1", extra=("--decision", old)).check_returncode()
        self.decide("shown", choice, "--where", "message-1")
        self.decide("veto", choice, "--ruling", "Use local time", "--where", "message-2")
        self.decide("supersede", old, "--by", choice)
        self.assertIn(choice, self.check("R1").stderr)
        self.link(choice, "message-2")
        self.check("R1").check_returncode()


if __name__ == "__main__":
    unittest.main()
