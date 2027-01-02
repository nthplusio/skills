"""A run set up for a harness the recorder has no conversation reader for: delivery, answers, vetoes and the follow-up
hold all work from commands that name no harness, and nothing asks for a receipt it cannot produce. A run set up with a
reader never takes the lead's word, whatever the environment holds."""

import ast
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_acceptance as goals
import test_intake
import test_quality
from test_run import DECISIONS, SCRIPT, ago, asked, decided, revised, task

sys.path.insert(0, str(SCRIPT.parent))
import decisions  # noqa: E402
import intake  # noqa: E402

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
LEADS_WORD = "rest on the lead's word"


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


# Words for one harness's interface. A message any lead can be shown uses the pack's terms instead.
ONE_INTERFACE = re.compile(
    r"Amp (answer|hook|account|owner|thread)|amp threads export|lead thread|this thread's|\borb\b|Claude Code session|"
    r"retry (amp|claude)-sources|\b(one|a|as a|this) button\b|authenticated Amp|Amp hook only|thread's link|thread ID|"
    r"thread and message|ampcode\.com", re.I)


class SharedMessages(unittest.TestCase):
    def test_no_message_or_help_text_names_one_interface(self):
        files = [path for path in sorted(SCRIPT.parent.glob("*.py"))] + [SCRIPT.parent.parent / "assets/state.schema.json"]
        for path in files:
            text = path.read_text()
            if path.suffix == ".py":
                tree = ast.parse(text)
                documented = [tree, *(n for n in ast.walk(tree)
                                      if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)))]
                prose = {id(n.body[0].value) for n in documented if ast.get_docstring(n, clean=False) is not None}
                if path.name == "recover.py":
                    prose.discard(id(tree.body[0].value))  # printed as its help
                text = "\n".join(n.value for n in ast.walk(tree)
                                 if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in prose)
            with self.subTest(path.name):
                self.assertEqual([line for line in text.splitlines() if ONE_INTERFACE.search(line)], [])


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


class Unobserved(goals.GoalRuns):
    """A run whose environment holds no adapter and no session, unless a test sets one."""
    lead = "lead"  # the handle that writes now

    def setUp(self):
        super().setUp()
        for name in ADAPTERS:
            self.env.pop(name, None)
        # Harnesses discovery recorded as having no reader of their own.
        (self.root / ".nthplusio-skills/discovery.json").write_text(json.dumps(
            {"schema_version": 2, "harnesses": {"Codex": {}, "Cursor": {}, "Tidewater": {}}}))
        self.use("one")
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("init")
        self.enter()

    def run_cli(self, command, *args, **kwargs):
        return super().run_cli(command, *args, **{"writer": self.lead, **kwargs})

    def writer(self):
        return "--writer", self.lead, "--seen", self.ok("next")["token"]

    def decide(self, *args):
        done = subprocess.run([sys.executable, "-B", DECISIONS, *args, "--ledger",
                               self.root / ".nthplusio-skills/decisions.json"], env=self.env, capture_output=True,
                              text=True, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def entry(self, ident):
        entries = decisions.load(self.root / ".nthplusio-skills/decisions.json")["entries"]
        return next(e for e in entries if e["id"] == ident)

    def settle(self):
        self.decide("render")
        view = self.ok("next")
        if view["decisionQueue"]["reviewRequired"]:
            areas = [word for gap in view["decisionQueue"]["gaps"] for word in ("--area", gap, "research", "dates")]
            self.ok("review-decisions", "--impact", "Check the dates", *areas)

    def ask(self, question="Which time zone?", block="one/dates"):
        key = self.decide(*asked(question, blocks=[block]))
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

    def recorded(self):
        """Every byte delivery and rulings are saved in."""
        records = self.workspace.parent
        files = [*decisions.ledger_files(self.root / ".nthplusio-skills/decisions.json"), *records.glob("goals/*.json"),
                 *records.glob("leads/*.json")]
        return {str(path): path.read_bytes() for path in files}

    def resume_card(self):
        done = subprocess.run([sys.executable, "-B", SCRIPT, "resume", "--root", self.root, "--handle", "lead"],
                              env=self.env, capture_output=True, text=True, check=True)
        return done.stdout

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

    def assert_word_refused(self):
        key = self.ask()
        claim = self.claim(key)
        before = self.recorded()
        self.reconcile(claim, "message-1", call=self.refused)
        self.reconcile(claim, "absent", call=self.refused)
        self.assertEqual(self.recorded(), before)
        self.decide("shown", self.ask("Which calendar?", block="one/review"), "--where", "message-1")
        self.decide("answer", "D2", "--ruling", "(a)", "--source", "owner", "--where", "message-2")
        before = self.recorded()
        self.link("D2", call=self.refused)
        self.assertEqual(self.recorded(), before)

    def held(self):
        report = json.loads(self.run_cli("stop-check").stdout)
        return [a["subject"] for a in report["refusals"] if a["type"] == "ruling-follow-up"]

class NoReader(Unobserved):
    harness = "Codex"

    def test_a_claimed_line_and_card_are_delivered_on_the_leads_word(self):
        line = self.decide(*decided("Keep the newer date.", "Sources agree."))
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
        replacement = revised(self.decide, "replace", "D1", now="A third source turned up.")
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
        for harness in ("Codex", "Cursor", "Tidewater"):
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

    def test_the_leads_word_carries_no_limit_requirement_change_or_grant(self):
        key = self.answered()
        before = self.recorded()
        for purpose in ("amend", "budget", "limitation"):
            with self.subTest(purpose=purpose):
                self.assertIn("observation", self.link(key, purpose, call=self.refused))
        self.refused("grant", "--source-channel", "owner-direct", "--authenticated", "--action", "push", "--target",
                     "feature", "--source-ref", "message-2", "--principal", "owner", *self.writer())
        self.assertEqual(self.recorded(), before)
        self.assertIn("message-2", self.link(key, where="message-9", call=self.refused))
        open_ask = self.ask("Which calendar?")
        self.assertIn("current answered ask", self.link(open_ask, call=self.refused))

    def test_a_ruling_that_records_no_place_can_still_be_linked(self):
        line = self.decide(*decided("Keep the newer date.", "Sources agree."))
        self.decide("shown", line, "--where", "message-1")
        self.decide("veto", line, "--ruling", "Keep the older date.")
        self.link(line, where="message-2")

    def test_an_inherited_session_variable_changes_nothing(self):
        for name, value in (("AMP_CURRENT_THREAD_ID", "other"), ("CLAUDE_CODE_SESSION_ID", "other")):
            with self.subTest(name=name):
                self.env[name] = value
                key = self.ask(f"Which {name} zone?")
                claim = self.claim(key)
                self.assertEqual(self.reconcile(claim, f"message-{key}")["receipt"]["state"], "delivered")
                self.decide("answer", key, "--ruling", "(a)", "--source", "owner", "--where", f"reply-{key}")
                self.settle()
                self.link(key, where=f"reply-{key}")
                del self.env[name]

    def printed(self, step):
        command, = re.findall(r"`([^`]+)`", step)
        done = subprocess.run(shlex.split(command.replace("<owner>", "owner").replace("<message>", "message-2")),
                              env=self.env, capture_output=True, text=True, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_an_unlinked_veto_is_the_leads_next_step(self):
        line = self.decide(*decided("Keep the newer date.", "Sources agree."))
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"], decisionIds=[line])
        self.ok("sync", seen=False)
        self.decide("shown", line, "--where", "message-1")
        self.decide("veto", line, "--ruling", "Keep the older date.", "--where", "message-2")
        self.settle()
        report = json.loads(self.run_cli("stop-check").stdout)
        step, = [a["do"] for a in report["refusals"] if a["type"] == "link-ruling"]
        self.assertIn(f"owner's veto {line}", step)
        self.printed(step)
        report = json.loads(self.run_cli("stop-check").stdout)
        self.assertNotIn("link-ruling", [a["type"] for a in report["refusals"]])

    def owner_views(self):
        """What the owner is shown: the two files, and what the two commands that write them print."""
        report, status = self.ok("report"), self.ok("status")
        return {"report.md": (self.workspace / "report.md").read_text(),
                "status.json": json.loads((self.workspace / "status.json").read_text())["notice"],
                "report": report.get("leadsWord", ""), "status": status.get("leadsWord", "")}

    def test_the_owner_is_shown_which_run_takes_the_leads_word(self):
        for view, text in self.owner_views().items():
            with self.subTest(view=view):
                self.assertRegex(text, r"in run one, .*delivery, design rulings and goal approval rest on the lead's word")
                line, = [n for n in self.ok("next")["notices"] if LEADS_WORD in n]
                self.assertNotRegex(line, ONE_HARNESS)

    def test_the_card_of_a_lead_with_two_runs_names_the_one(self):
        goal = json.loads((self.workspace / "parent.json").read_text())["goal"]
        self.harness = "Amp"
        self.use("two")
        self.plan(self.research, self.review, rootSlug="two", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("init", "--goal", goal)
        line = json.loads(self.resume_card())["leadsWord"]
        self.assertIn("run one", line)
        self.assertNotIn("two", line)
        self.assertNotIn(LEADS_WORD, "".join(self.owner_views().values()))

    def test_resume_and_next_say_that_the_leads_word_is_taken(self):
        self.env["CLAUDE_CODE_SESSION_ID"] = "other"
        line, = [n for n in self.ok("next")["notices"] if LEADS_WORD in n]
        self.assertNotRegex(line, ONE_HARNESS)
        self.assertEqual(json.loads(self.resume_card())["leadsWord"], line)

    def test_an_unlinked_answer_is_the_leads_next_step_and_not_the_owners_block(self):
        key = self.answered()
        self.observe()
        report = json.loads(self.run_cli("stop-check").stdout)
        self.assertEqual((report["verdict"], report["blocked"]), ("continue", None))
        self.assertNotIn("the owner or host", [g.get("party") for g in report["gates"]])
        step = report["next"]["do"]
        self.assertIn(f"--decision {key} --purpose design --source-ref message-2", step)
        command, = re.findall(r"`([^`]+)`", step)
        done = subprocess.run(shlex.split(command.replace("<owner>", "owner")), env=self.env, capture_output=True,
                              text=True, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.held(), [key])


class HandedOn(Unobserved):
    """A run set up without a reader, taken over in another conversation."""
    harness = "Codex"
    research = {"name": "dates", "type": "worker", "scopedGoal": "Reconcile the two dates", "model": "lab/one-5@high",
                "pathsAllowed": ["notes/**"]}
    review = {"name": "review", "type": "verifier", "model": "lab/one-5@high", "scopedGoal": "Check both sources",
              "dependsOn": ["dates"]}

    def take_over(self, **env):
        self.env.update(env)
        self.ok("takeover", "--from", "lead", writer="new")
        for name in env:
            del self.env[name]
        self.lead = "new"

    def test_a_lead_that_can_be_read_ends_the_leads_word_for_good(self):
        for name in ("CLAUDE_CODE_SESSION_ID", "AMP_CURRENT_THREAD_ID"):
            with self.subTest(name=name):
                if name != "CLAUDE_CODE_SESSION_ID":
                    self.doCleanups()
                    self.lead = "lead"
                    self.setUp()
                self.take_over(**{name: "new"})
                self.assertIs(self.state()["run"]["reader"], True)
                self.assertNotIn(LEADS_WORD, json.dumps(self.ok("next")))

    def test_the_new_writers_first_command_in_its_own_session_ends_the_leads_word(self):
        self.take_over()  # run from a conversation the recorder cannot read
        self.assertIs(self.state()["run"]["reader"], False)
        self.env["CLAUDE_CODE_SESSION_ID"] = "new"
        self.ok("next")
        del self.env["CLAUDE_CODE_SESSION_ID"]
        self.assertIs(self.state()["run"]["reader"], True)

    def test_a_lead_that_cannot_be_read_still_has_its_word_taken(self):
        self.take_over(CLAUDE_CODE_SESSION_ID="someone-else")
        self.assertIs(self.state()["run"]["reader"], False)
        self.assertIn(LEADS_WORD, json.dumps(self.ok("next")))


class Reader(Unobserved):
    """A run set up for a harness with a reader, and then none of its session variables."""
    harness = "Claude Code"

    def test_the_leads_word_is_refused_whatever_the_environment_holds(self):
        for name in (None, "CLAUDE_CODE_SESSION_ID", "AMP_CURRENT_THREAD_ID"):
            with self.subTest(name=name):
                if name:
                    self.doCleanups()
                    self.setUp()
                    self.env[name] = "other"
                self.assert_word_refused()
                report = json.loads(self.run_cli("stop-check").stdout)
                self.assertNotIn("link-ruling", [a["type"] for a in report["refusals"]])
                self.assertNotIn(LEADS_WORD, json.dumps(self.ok("next")) + self.resume_card())

    def test_the_other_reader_and_an_alias_of_one_are_readers(self):
        (self.root / ".nthplusio-skills/discovery.json").write_text(json.dumps(
            {"schema_version": 2, "harnesses": {"Claude Code": {"aliases": ["cc"]}}}))
        for harness in ("Amp", "claude-code", "cc"):
            with self.subTest(harness=harness):
                self.harness = harness
                self.begin(harness.lower().replace(" ", "-"), self.goal())
                self.assertIs(self.state()["run"]["reader"], True)

    def goal(self):
        return json.loads((self.root / ".orchestrate/one/parent.json").read_text())["goal"]

    def test_a_run_with_a_reader_stays_strict_when_another_conversation_takes_it_over(self):
        self.use("two")
        self.plan({**HandedOn.research}, {**HandedOn.review}, rootSlug="two", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("init", "--goal", self.goal())
        self.ok("takeover", "--from", "lead", writer="new")
        self.assertIs(self.state()["run"]["reader"], True)

    def test_init_refuses_a_name_discovery_never_saved(self):
        goal = self.goal()
        for number, name in enumerate(("Claude", "ClaudeCode", "Amp CLI", "Tidewatr", "", " ")):
            with self.subTest(name=name):
                self.harness = None
                self.use(f"refused{number}")
                self.plan(self.research, self.review, rootSlug=f"refused{number}", repoUrl=None, baseBranch=None,
                          acceptanceCriteria=["Do not invent a date"])
                why = self.refused("init", "--goal", goal, "--harness", name)
                self.assertIn("harness-discovery", why)
                self.assertFalse((self.workspace / "state.json").exists())

    def test_another_harnesses_variable_does_not_send_the_run_to_that_reader(self):
        claim = self.claim(self.ask())
        self.env["AMP_CURRENT_THREAD_ID"] = "other"
        why = self.reconcile(claim, "message-1", call=self.refused)
        self.assertIn("original host observation unavailable", why)
        self.assertNotRegex(why, ONE_HARNESS)

    def test_a_run_set_up_for_that_reader_is_still_sent_to_it(self):
        for harness in ("Amp", "amp"):
            with self.subTest(harness=harness):
                self.harness = harness
                self.doCleanups()
                self.setUp()
                claim = self.claim(self.ask())
                self.env["AMP_CURRENT_THREAD_ID"] = "other"
                why = self.reconcile(claim, "message-1", call=self.refused)
                self.assertIn("requires the active lead in its own authenticated", why)
                del self.env["AMP_CURRENT_THREAD_ID"]

    def test_a_session_that_reads_the_lead_outranks_the_name_it_was_given(self):
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "lead"}):
            self.assertIs(intake.reader_for("claude", {}, "lead"), True)

    def test_a_run_that_names_no_harness_or_predates_the_record_takes_no_word(self):
        for case in ("unnamed", "predates"):
            with self.subTest(case=case):
                self.doCleanups()
                self.harness = None if case == "unnamed" else "Codex"
                self.setUp()
                if case == "predates":
                    path = self.workspace / "state.json"
                    state = json.loads(path.read_text())
                    state["run"].pop("reader", None)  # as the recorder wrote it before runs recorded this
                    path.write_text(json.dumps(state))
                self.assertNotIn("reader", self.state()["run"])
                self.assert_word_refused()


class OwnAdapter(Unobserved):
    """A harness with no reader built into the recorder, but an adapter of its own: the adapter is asked."""
    harness = "Tidewater"

    def name_adapter(self, lead="lead"):
        """Name, as a harness's adapter does, a file for this lead that lists no delivery and no owner message."""
        path = Path(self.briefs.name) / "own.json"
        path.write_text(json.dumps({"host": "Tidewater", "lead": lead, "lineage": "first", "ownershipRevision": 1,
                                    "owners": {}, "messages": []}))
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(path)

    def use_current_adapter(self):
        self.original("hello", "status", "Hi")  # an adapter file that fits the run as it now is
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)

    def set_up_again(self, slug, before):
        """A second run, set up after before() has prepared what init can see. Returns what it recorded."""
        goal = json.loads((self.workspace / "parent.json").read_text())["goal"]
        self.use(slug)
        self.plan(self.research, self.review, rootSlug=slug, repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        before()
        self.ok("init", "--goal", goal)
        return self.state()["run"]["reader"]

    def test_an_adapter_file_at_setup_records_a_reader(self):
        self.assertIs(self.set_up_again("two", self.name_adapter), True)

    def test_an_adapter_recorded_in_discovery_is_a_reader(self):
        (self.root / ".nthplusio-skills/discovery.json").write_text(json.dumps(
            {"schema_version": 2, "harnesses": {"Tidewater": {"evidence": {"adapter": "tidewater-originals"}}}}))
        self.assertIs(self.set_up_again("two", lambda: None), True)

    def test_an_adapter_for_another_lead_is_not_this_runs(self):
        self.assertIs(self.set_up_again("two", lambda: self.name_adapter("someone-else")), False)

    def test_an_adapter_is_still_asked_wherever_one_exists(self):
        self.assertIs(self.state()["run"]["reader"], False)  # recorded before the adapter was there
        self.use_current_adapter()
        self.assert_word_refused()
        self.assertNotIn(LEADS_WORD, json.dumps(self.ok("next")) + self.resume_card())

    def test_an_adapter_once_read_is_still_asked_when_no_longer_named(self):
        for read in ("next", "resume", "quality"):
            with self.subTest(read=read):
                if read != "next":
                    self.doCleanups()
                    self.setUp()
                self.use_current_adapter()
                if read == "next":
                    self.ok("next")
                elif read == "resume":
                    self.resume_card()
                else:
                    subprocess.run([sys.executable, "-B", SCRIPT.with_name("quality.py"), "freeze", self.workspace,
                                    "--writer", "lead"], env=self.env, capture_output=True, text=True)
                del self.env["ORCHESTRATE_OBSERVATIONS"]
                self.assertIs(self.state()["run"]["reader"], True)
                self.assert_word_refused()

    def unusable_files(self):
        """Each way a named file can be unusable, by the words that name the fault."""
        outside = Path(self.briefs.name)
        good = {"host": "Tidewater", "lead": "lead", "lineage": "first", "ownershipRevision": 1, "owners": {}}

        def written(path, body):
            path.write_text(body)
            return str(path)

        return {
            "does not exist": str(outside / "none.json"),
            "cannot be read as JSON": written(outside / "broken.json", "{"),
            "does not hold a host name": written(outside / "list.json", "[]"),
            "is for another lead": written(outside / "other.json", json.dumps({**good, "lead": "someone-else"})),
            "is not an absolute path": "own.json",
            "is inside the repository": written(self.root / "own.json", json.dumps(good)),
        }

    def test_a_named_file_that_cannot_be_used_never_falls_back_to_the_leads_word(self):
        claim = self.claim(self.ask())
        key = self.answered("Which calendar?")
        line = self.decide(*decided("Keep the newer date.", "Sources agree."))
        self.decide("shown", line, "--where", "message-1")
        self.decide("veto", line, "--ruling", "Keep the older date.", "--where", "message-3")
        self.settle()
        before = self.recorded()
        files = self.unusable_files()
        for fault, path in files.items():
            with self.subTest(fault):
                self.env["ORCHESTRATE_OBSERVATIONS"] = path
                for why in (self.reconcile(claim, "message-4", call=self.refused),
                            self.reconcile(claim, "absent", call=self.refused),
                            self.link(key, call=self.refused),
                            self.link(line, where="message-3", call=self.refused)):
                    self.assertIn(f"ORCHESTRATE_OBSERVATIONS names a file that {fault}", why)
                self.assertEqual(self.recorded(), before)
                self.assertIn(fault, " ".join(self.ok("next")["notices"]))
        del self.env["ORCHESTRATE_OBSERVATIONS"]
        self.assertEqual(self.reconcile(claim, "message-4")["receipt"]["state"], "delivered")
        self.link(key)
        self.link(line, where="message-3")
        self.env["ORCHESTRATE_OBSERVATIONS"] = files["is for another lead"]  # nor does a link taken before count
        brief = self.quality("brief", "--task", "dates", "--decision", key)
        self.assertEqual(brief.returncode, 1, brief.stdout)
        self.assertIn("is for another lead", brief.stderr)

    def test_a_discovery_fact_that_is_null_is_no_adapter(self):
        (self.root / ".nthplusio-skills/discovery.json").write_text(json.dumps(
            {"schema_version": 2, "harnesses": {"Tidewater": {"evidence": {"adapter": None}}}}))
        self.assertIs(self.set_up_again("two", lambda: None), False)

    def test_init_refuses_an_adapter_fact_that_names_nothing(self):
        goal = json.loads((self.workspace / "parent.json").read_text())["goal"]
        for number, fact in enumerate((True, False, 42, ["tidewater-originals"], {"name": "tidewater"})):
            with self.subTest(fact=fact):
                (self.root / ".nthplusio-skills/discovery.json").write_text(json.dumps(
                    {"schema_version": 2, "harnesses": {"Tidewater": {"evidence": {"adapter": fact}}}}))
                self.use(f"refused{number}")
                self.plan(self.research, self.review, rootSlug=f"refused{number}", repoUrl=None, baseBranch=None,
                          acceptanceCriteria=["Do not invent a date"])
                self.assertIn("harnesses.Tidewater.evidence.adapter", self.refused("init", "--goal", goal))
                self.assertFalse((self.workspace / "state.json").exists())

    def test_a_word_taken_before_the_adapter_was_there_no_longer_counts(self):
        key = self.answered()
        self.link(key)
        self.use_current_adapter()
        brief = self.quality("brief", "--task", "dates", "--decision", key)
        self.assertEqual(brief.returncode, 1, brief.stdout)
        self.assertIn("rests on the lead's word", brief.stderr)


class SiblingRuns(Unobserved):
    """A ruling taken on the lead's word in one run of a goal is not good enough for a sibling that has a reader."""
    harness = "Codex"

    def test_a_run_with_a_reader_asks_for_the_original(self):
        key = self.answered()
        self.link(key)
        goal = json.loads((self.workspace / "parent.json").read_text())["goal"]
        self.harness = "Amp"
        self.use("two")
        self.plan(self.research, self.review, rootSlug="two", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"], decisionIds=[key])
        self.ok("init", "--goal", goal)
        self.enter()
        self.observe()
        self.ok("review-decisions", "--impact", "Use the ruling", "--area", "R1", "research", "dates")
        brief = self.quality("brief", "--task", "dates", "--decision", key)
        self.assertEqual(brief.returncode, 1, brief.stdout)
        self.assertIn("rests on the lead's word", brief.stderr)
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)
        at = self.entry(key)["ruling"]["at"]
        self.original("message-2", "ruling", "(a)", at=at, purpose="design")
        self.link(key)
        self.assertEqual(self.quality("brief", "--task", "dates", "--decision", key).returncode, 0)


class NoReaderVeto(test_quality.Quality):
    """A lone veto, recorded with decisions.py, can satisfy later checks without any reply to quote."""
    harness = "Codex"

    def setUp(self):
        super().setUp()
        for name in ADAPTERS:
            self.env.pop(name, None)
        (self.root / ".nthplusio-skills/discovery.json").write_text(json.dumps(
            {"schema_version": 2, "harnesses": {"Codex": {}}}))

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
        refused = self.check("R1").stderr
        self.assertIn(f"ruling {choice} needs the original owner veto", refused)
        self.assertNotRegex(refused, ONE_HARNESS)
        command, = re.findall(r"`([^`]+)`", refused)
        done = subprocess.run(shlex.split(command.replace("<owner>", "owner")), env=self.env, capture_output=True,
                              text=True, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.check("R1").check_returncode()


if __name__ == "__main__":
    unittest.main()
