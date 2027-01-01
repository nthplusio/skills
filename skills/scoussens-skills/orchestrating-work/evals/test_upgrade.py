"""Lead-wide upgrades exercised through fresh CLI processes, including the old reader when available."""

from contextlib import contextmanager
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from pathlib import Path

import test_acceptance
import test_intake
import test_operations
import test_run as base
from test_intake import CardFixture

# The same ask for the decisions.py of an earlier version, which takes the recommendation as free text.
OLD_FIELDS = ("--recommendation", "Target main, so the work ships with the next release.", "--why", base.WHY,
              "--now", base.NOW, *(arg for option in base.OPTIONS for arg in ("--option", option)))


class UpgradeStart(test_intake.HistoricalCards):
    previous = "2126327610db91f273f44a804bb5d2c06da7e201"
    inventory = test_operations.Operations.inventory

    def test_finished_reviewer_switched_after_delivery_before_upgrade(self):
        brief, report = self.root / "review.md", self.root / "result.md"
        call = ("dispatch", "--task", "review", "--handle-id", "T-check", "--brief", brief, "--route", "transfer")
        finish = ("complete", "--task", "review", "--attempt", 1, "--handle-id", "T-check",
                  "--result", "finished", "--handoff", report)
        with self.previous_writer():
            self.publish()
            self.enter()
            self.observe()
            result = self.attempt("dates")
            brief.write_text(self.quality("brief", "--task", "review").stdout)
            seat = self.ok("reserve", "--task", "review")
            worker = {"handle": "T-check", "title": seat["title"], "state": "idle", "archived": False,
                      "model": seat["model"], "routes": ["transfer"], "collect": ["report"]}
            self.inventory(worker)
            send = self.ok(*call, "--prepare")["send"]
            delivery = {"id": send["id"], "state": "received"}
            self.inventory({**worker, "delivery": delivery})
            actual = f"{base.SONNET}@high"
            done = {**worker, "model": actual, "delivery": {**delivery, "result": "reply-2"}}
            report.write_text("## Verification\nunit-test-verified\n## Target\ndates\nFindings: []\n")
            self.inventory(done)
            self.assertIn("observe delivery", self.refused(*call, "--evidence", "reply-2"))
            self.refused("release", "--task", "review", "--evidence", "reply-2")
            self.refused(*finish)
        self.upgrade()
        obs = self.inventory(done)
        action, = [a for a in self.ok("reconcile")["actions"] if a["do"] == "dispatch"]
        self.assertIn(f"--model {actual}", action["command"])
        self.assertIn("--reason", action["command"])
        self.assertIn("--evidence reply-2", action["command"])
        call += ("--evidence", "reply-2")
        self.refused(*call)
        self.refused(*call, "--model", actual, "--reason", " ")
        reason = "Owner switched the reviewer before work started"
        self.refused(*call, "--model", seat["model"], "--reason", reason)
        self.refused(*call, "--model", actual, "--reason", reason, "--evidence", "old")
        self.ok(*call, "--model", actual, "--reason", reason)
        self.refused(*call, "--model", actual, "--reason", reason)
        attempt, = self.row("review")["history"]
        self.assertEqual(attempt["reservation"]["model"], seat["model"])
        self.assertEqual((attempt["model"], attempt["send"]["model"]), (actual, actual))
        self.assertEqual(attempt["send"]["receipt"], obs["id"])
        exception, = json.loads((self.workspace / "lifecycle.json").read_bytes())["exceptions"]
        self.assertEqual((exception["task"], exception["attempt"], exception["reason"]), ("review", 1, reason))
        self.inventory(worker)
        self.refused(*finish)
        self.inventory(done)
        self.ok(*finish)
        own = self.quality("check", "--criterion", "R1", "--reviewer", "T-check", "--producer", "T-check",
                           "--outcome", "pass", "--method", "compare", "--expected", "none", "--observed", "none",
                           "--result-file", result)
        self.assertIn("no producer approves its own", own.stderr)
        self.check("--result-file", result)


class UpgradeAttachedCard(unittest.TestCase):
    def test_old_request_and_card_receipts_reserve_without_relinking(self):
        archive = subprocess.run(["git", "archive", "--format=zip",
                                  "008c7a2a50e8231be8c92b79924cda2a791b9505:skills/scoussens-skills/orchestrating-work"],
                                 cwd=base.SKILL.parents[2], capture_output=True)
        if archive.returncode:
            self.skipTest("The pre-repair recorder is unavailable in this checkout")
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder)
            with zipfile.ZipFile(io.BytesIO(archive.stdout)) as source:
                source.extractall(old)
            case = test_intake.AttachedCard()
            self.addCleanup(case.doCleanups)
            script = old / "scripts/run.py"
            with patch.multiple(base, SCRIPT=script, DECISIONS=old / "scripts/decisions.py"), \
                    patch.object(test_acceptance, "SCRIPT", script):
                case.setUp()
                case.prepare("D1a")
                self.assertIn("different source part", case.quality("brief", "--task", "convert", "--decision", "D1").stderr)
                self.assertIn("different source part", case.refused("reserve", "--task", "convert"))
            ledger = case.root / ".nthplusio-skills/decisions.json"
            original = ledger.read_bytes()
            goal = case.workspace.parent / "goals" / f"{case.goal}.json"
            before = json.loads(goal.read_bytes())
            subprocess.check_output([sys.executable, "-B", base.SCRIPT.with_name("recover.py"), "migrate", "--root", case.root,
                                     "--handle", "lead", "--previous-skill", old, "--apply", "--cutover"], env=case.env)
            case.enter()
            case.observe()
            case.reserve()
            self.assertEqual(ledger.read_bytes(), original)
            after = json.loads(goal.read_bytes())
            for field in ("routes", "rulings"):
                self.assertEqual(after[field], before[field])


class UpgradeNumbered(test_intake.HistoricalCards):
    previous = "00f74b7d87859b01d7c63a865083058e77424952"

    def test_refresh_only_the_two_recorded_answers_and_reserve(self):
        with self.previous_writer():
            first = self.show()
            bare = self.answer("b", protocolMessageID="bare")
            self.publish(first, bare)
            self.ok("reply-card", "--source-ref", "bare", "--principal", "owner", "--text", "b", *self.writer())
            second = self.show("D2", question="Which second date?")
            third = self.show("D3", question="Which units?", block="two/dates")
            self.ledger("replace", "D3", "--now", "Unsettled units")
            self.ledger("render")
            # The old reader silently dropped D3. This recorded D2 receipt must still refresh.
            last = self.show("D5", question="Which calendar?", block="one/review")
            answer = self.answer("All recommended")
            self.publish(first, bare, second, third, last, answer)
            self.ok("reply-card", *self.source, "--text", "All recommended", *self.writer())
            ignored = self.answer("a", protocolMessageID="ignored")
            messages = [first, bare, second, third, last, answer, ignored]
            self.publish(*messages)
        path = self.root / ".nthplusio-skills/decisions.json"
        goal = self.workspace.parent / "goals" / f"{self.goal}.json"
        original, links = path.read_bytes(), json.loads(goal.read_bytes())["rulings"]
        self.assertEqual(set(links), {"D1", "D2"})
        self.upgrade()
        self.observe()
        for source, words in (("ignored", "a"), ("bare", "b"), ("M-original", "All recommended")):
            why = self.refused("reply-card", "--source-ref", source, "--principal", "owner", "--text", words, *self.writer())
            self.assertIn("one ready-made reply" if words == "All recommended" else "card number", why)
        self.assertEqual([(r["id"], r["part"]) for r in json.loads(self.lookup().stdout) if r["kind"] == "ruling"],
                         [("bare", "D1"), ("M-original", "D2")])
        self.ok("link-ruling", "--decision", "D1", "--purpose", "design", "--part", "D1",
                "--source-ref", "bare", "--principal", "owner", *self.writer())
        self.link("D2")
        for source, words in (("bare", "b"), ("M-original", "All recommended")):
            self.refused("reply-card", "--source-ref", source, "--principal", "owner", "--text", words,
                         "--part", "D5", *self.writer())
        for item in self.ok("next")["intake"]:
            self.ok("route", "--request", item["id"], "--role", "lead", "--disposition", "clarification",
                    "--reason", "Checked the earlier answers", *self.writer())
        self.ok("review-decisions", "--impact", "Check both dates", "--area", "R1", "research", "dates")
        args = ("brief", "--task", "dates", "--decision", "D1", "--decision", "D2")
        for index in (0, 1, 2, 4, 5):
            with self.subTest(changed=index):
                changed = messages.copy()
                changed[index] = {**changed[index], "protocolMessageID": "different"}
                self.publish(*changed)
                self.assertNotEqual(self.quality(*args).returncode, 0)
        self.publish(*messages)
        brief = self.quality(*args)
        self.assertEqual(brief.returncode, 0, brief.stderr)
        self.ok("reserve", "--task", "dates")
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(json.loads(goal.read_bytes())["rulings"], links)


class UpgradeReplies(CardFixture):
    settings = {**CardFixture.settings, "seats": base.OLD_NAMES}

    def begin(self, slug):
        self.use(slug)
        self.old = Path(self.briefs.name) / "previous"
        archive = subprocess.run(["git", "archive", "--format=zip",
                                  "461be1f1e6fc360416681c5b5e81ee9917ed8b2a:skills/scoussens-skills/orchestrating-work"],
                                 cwd=base.SKILL.parents[2], capture_output=True)
        if archive.returncode:
            shutil.copytree(base.SKILL, self.old)
            (self.old / "SKILL.md").write_text("Previous instructions\n")
        else:
            with zipfile.ZipFile(io.BytesIO(archive.stdout)) as source:
                source.extractall(self.old)
        self.plan(self.research, self.review, rootSlug=slug, repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        with patch.object(base, "DECISIONS", self.old / "scripts/decisions.py"):
            self.publish(self.show(at=base.ago(3)), self.answer("D1a", createdAt=base.ago(2)))
            self.record_answer("Use UTC", at=base.ago(1))
            self.ledger("render")
        # A shallow checkout runs today's recorder here, which would look for the owner's approval in the lead's conversation.
        env = {k: v for k, v in self.env.items() if k != "AMP_CURRENT_THREAD_ID"}
        return json.loads(subprocess.check_output([sys.executable, "-B", self.old / "scripts/run.py", "init",
                                                   self.workspace, "--root", self.root, "--writer", "lead"], env=env))

    def recover(self, command, *args):
        return json.loads(subprocess.check_output([sys.executable, "-B", base.SCRIPT.with_name("recover.py"), command,
                                                   "--root", self.root, "--handle", "lead", *args], env=self.env))

    @contextmanager
    def trial(self):
        trial = self.recover("rehearse")
        root = Path(trial["root"])
        self.addCleanup(shutil.rmtree, root.parent)
        with patch.multiple(self, root=root, workspace=root / ".orchestrate/one"):
            with patch.dict(self.env, ORCHESTRATE_STORE=trial["store"]):
                self.enter()
                yield

    def test_real_trial_without_live_resume_then_rollback_and_upgrade(self):
        original = self.state()
        flags = ("--apply", "--cutover", "--previous-skill", self.old)
        self.recover("migrate", *flags)
        with self.trial():
            self.observe()
            self.assertIn("link-ruling", self.refused("reserve", "--task", "dates"))
        self.assertTrue(self.recover("rollback")["ok"])
        self.recover("rollback", *flags)
        self.assertEqual(self.state(), original)
        self.recover("migrate", *flags)
        with self.trial():
            self.link()
            self.assertIn("Do not launch", self.reserve_dates()["next"])
            self.assertIn("Rehearsal ends", self.refused("dispatch", "--task", "dates", "--handle-id", "T-trial",
                                                        "--prepare", brief=False))
        self.assertTrue(self.recover("rollback")["ok"])
        self.assertFalse(self.row("dates")["reserved"])
        self.enter()
        self.link()
        self.reserve_dates()
        self.assertFalse(self.recover("rollback")["ok"])

    def test_closed_window_recovers_forward_from_published_runtime(self):
        previous = Path(self.briefs.name) / "earlier"
        shutil.copytree(self.old, previous)
        (previous / "SKILL.md").write_text("Before the published version\n")

        def old(skill, command, *args, script="recover"):
            return json.loads(subprocess.check_output([sys.executable, "-B", skill / f"scripts/{script}.py", command,
                                                       "--root", self.root, "--handle", "lead", *args], env=self.env))

        # Go through a real generation change so resume has a rollback window to close.
        old(previous, "migrate", "--apply", "--cutover", "--previous-skill", self.old)
        self.assertFalse(old(previous, "resume", script="run")["faults"])
        old(self.old, "migrate", "--apply", "--cutover", "--previous-skill", previous)
        self.assertTrue(old(self.old, "rollback")["ok"])
        self.assertFalse(old(self.old, "resume", script="run")["faults"])
        self.assertFalse(old(self.old, "rollback")["ok"])
        old(self.old, "save")
        digest = self.recover("migrate")["source"]
        self.recover("migrate", "--apply", "--cutover", "--source", digest, "--previous-skill", self.old)
        with self.trial():
            self.link()
            self.reserve_dates()
        self.assertTrue(self.recover("rollback")["ok"])
        self.enter()
        self.link()
        self.reserve_dates()


class UpgradeLaunchScope(CardFixture):
    def begin(self, slug):
        self.old = Path(self.briefs.name) / "previous"
        archive = subprocess.run(["git", "archive", "--format=zip",
                                  "6b4a41e3a3dc98c343a576bc89eefda04ff59cd2:skills/scoussens-skills/orchestrating-work"],
                                 cwd=base.SKILL.parents[2], capture_output=True)
        if archive.returncode:
            self.skipTest("The pre-scope recorder is unavailable in this checkout")
        with zipfile.ZipFile(io.BytesIO(archive.stdout)) as source:
            source.extractall(self.old)
        with patch.object(base, "SCRIPT", self.old / "scripts/run.py"):
            return super().begin(slug)

    def upgrade(self, *, recorded):
        options = ("Limit this goal to 5 worker starts.", "Remove the worker start limit.")
        words = "D1a. " + options[0] if recorded else "D1b. " + options[1]
        with patch.multiple(base, SCRIPT=self.old / "scripts/run.py", DECISIONS=self.old / "scripts/decisions.py"):
            card = self.show(options=options, question=f"Worker start limit for goal {self.goal}?")
            self.publish(card, self.answer(words))
            self.ok("reply-card", *self.source, "--text", words, *self.writer())
            if recorded:
                self.ok("budget", "--decision", "D1", "--ceiling", 5, *self.writer())
        subprocess.check_output([sys.executable, "-B", base.SCRIPT.with_name("recover.py"), "migrate", "--root", self.root,
                                 "--handle", "lead", "--previous-skill", self.old, "--apply", "--cutover"], env=self.env)
        self.enter()

    def test_recorded_limit_survives_resume_and_live_recheck(self):
        self.upgrade(recorded=True)
        self.assertEqual(self.ok("next")["launchBudget"]["remaining"], 5)
        self.assertTrue(self.ok("budget", "--decision", "D1", "--ceiling", 5, *self.writer())["unchanged"])
        self.reserve_dates()
        self.assertEqual(self.ok("next")["launchBudget"]["remaining"], 4)

    def test_link_without_a_recorded_limit_cannot_release_after_upgrade(self):
        self.upgrade(recorded=False)
        why = self.refused("budget", "--decision", "D1", "--unlimited", *self.writer())
        self.assertIn("show a new launch card", why)
        self.refused("reserve", "--task", "dates")


class UpgradeEarlierReferences(test_intake.HistoricalCards):
    """Schema 8 let the lead's saved file name an owner message by link and keep its ID in the revision."""
    previous = "461be1f1e6fc360416681c5b5e81ee9917ed8b2a"
    settings = {**CardFixture.settings, "seats": base.OLD_NAMES}
    link_to = "https://example.test/threads/lead#message-"

    def recorded(self, number, kind, words, **permission):
        """Record one answered decision from a saved observation, as the schema 8 lead did."""
        source, at = f"{self.link_to}{number}", base.ago(0)
        host = self.original(source, kind, words, at=at, revision=f"M-{number}:0", **permission)
        self.host_file.write_text(json.dumps({**host, "host": "Amp"}))
        if kind == "directive":
            self.ok("record", "--kind", kind, "--source-ref", source, "--principal", "owner", "--text", words, *self.writer())
        key = f"D{number}"
        self.ledger("add", "--at", at, "--question", f"What did message {number} settle?", *OLD_FIELDS,
                    "--block", "one/dates" if kind == "directive" else "Launches")
        self.ledger("render")
        self.ledger("shown", key, "--where", "lead", "--at", at)
        self.record_answer(words, key, where=source, at=at)
        self.ledger("render")
        self.ok("link-ruling", "--decision", key, "--source-ref", source, "--principal", "owner",
                "--purpose", permission["purpose"], *self.writer())
        return self.owner(words, protocolMessageID=f"M-{number}", createdAt=at)

    def migrate(self, *messages):
        self.env.pop("ORCHESTRATE_OBSERVATIONS")
        self.latest = self.owner("Status?", protocolMessageID="M-latest")
        self.publish(*messages, self.latest)
        self.upgrade()
        self.observe()
        for gap in self.ok("next")["directiveGaps"]:
            self.ok("resolve-directive", "--request", gap["id"], "--criterion", "R1", "--reason", "Covers it", *self.writer())
        self.ok("review-decisions", "--impact", "Keep the basis", "--area", "R1", "research", "dates")

    def test_work_ruling_survives_only_while_its_message_does(self):
        with self.previous_writer():
            self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)
            self.publish()
            message = self.recorded(1, "directive", "Check three sources.", purpose="design", changed=False)
        self.migrate(message)
        meta = message["meta"]
        changed = {
            "words": {**message, "content": [{"type": "text", "text": "Check two sources."}]},
            "edit mark": {**message, "editedAt": base.ago(0)},
            "revision": {**message, "protocolMessageVersion": 1},
            "time": {**message, "createdAt": base.ago(0)},
            "relay": {**message, "meta": {**meta, "fromExecutorThreadID": "worker"}},
            "author": {**message, "meta": {**meta, "fromUserID": "other"}},
            "no author": {**message, "meta": {}},
            "another message": {**message, "protocolMessageID": "M-2"},
        }
        for item in self.ok("next")["intake"]:
            self.ok("route", "--request", item["id"], "--role", "lead", "--disposition", "status", "--reason", "Asked",
                    *self.writer())
        brief = self.quality("brief", "--task", "dates", "--decision", "D1")
        self.assertEqual(brief.returncode, 0, brief.stderr)

        def view(*messages):
            self.publish(*messages, self.latest)
            self.enter()
            self.observe()
            state = self.ok("next")
            return state["directiveGaps"][0]["step"], state["launchable"]

        for name, original in [*changed.items(), ("deleted", None)]:
            with self.subTest(changed=name):
                step, launchable = view(*filter(None, [original]))
                self.assertIn("original observations", step)
                self.assertEqual(launchable, [])
                self.refused("reserve", "--task", "dates")
        step, launchable = view(message)
        self.assertNotIn("original", step)
        self.assertEqual(launchable, ["dates"])
        self.ok("reserve", "--task", "dates")

    def test_other_owner_messages_survive_only_while_unedited(self):
        def say(number, kind, words, **permission):
            source, at = f"{self.link_to}{number}", base.ago(0)
            host = self.original(source, kind, words, at=at, revision=f"M-{number}:0", **permission)
            self.host_file.write_text(json.dumps({**host, "host": "Amp"}))
            messages.append(self.owner(words, protocolMessageID=f"M-{number}", createdAt=at))
            return "--source-ref", source, "--principal", "owner"

        def view():
            state = self.ok("next")
            queue = state["decisionQueue"]
            return (bool(state.get("pause")), queue["deferred"], queue["parallel"],
                    any("changed or unavailable" in item["what"] for item in state["intake"]))

        messages = []
        with self.previous_writer():
            self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)
            self.publish()
            self.ledger("add", "--question", "Which date?", *OLD_FIELDS, "--block", "one/dates")
            self.ledger("render")
            self.ledger("shown", "D1", "--where", "lead", "--at", base.ago(0))
            pause = say(1, "pause", "Pause work", release="Owner says go")
            self.ok("record", "--kind", "pause", *pause, "--text", "Pause work", *self.writer())
            release = say(2, "resume", "Go again", pauseRef=pause[1])
            self.ok("record", "--kind", "resume", *release, "--text", "Go again", "--pause-ref", pause[1], *self.writer())
            card = self.ok("next")["decisionQueue"]["cardDigests"]["D1"]
            self.ok("reply-card", *say(3, "defer", "Later", decision="D1", card=card), "--text", "Later", *self.writer())
            self.ok("reply-card", *say(4, "parallel", "Ask several", enabled=True), "--text", "Ask several", *self.writer())
            source = say(5, "request", "Compare calendars", intent="design", outcome="A comparison")
            request = self.ok("intake", "--host", "Amp", "--conversation", "lead", *source[:2], "--revision", "M-5:0",
                              "--scope", "goal", "--intent", "design", "--outcome", "A comparison", *self.writer())["receipt"]["id"]
            self.ok("route", "--request", request, "--role", "lead", "--disposition", "attach", "--link", "dates",
                    "--reason", "Compare", "--principal", "owner", *self.writer())
            kept = view()
        self.assertEqual(kept, (False, ["D1"], True, False))
        self.env.pop("ORCHESTRATE_OBSERVATIONS")
        self.publish(*messages)
        self.upgrade()
        self.assertEqual(view(), kept)
        self.publish(*({**message, "editedAt": base.ago(0)} for message in messages))
        self.enter()
        self.assertEqual(view(), (True, [], False, True))

    def test_saved_launch_release_needs_the_owners_exact_words(self):
        with self.previous_writer():
            self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)
            self.publish()
            limit = self.recorded(1, "ruling", "Stop at five", purpose="budget", ceiling=5)
            self.ok("budget", "--decision", "D1", "--ceiling", 5, *self.writer())
            release = self.recorded(2, "ruling", "2a and remove the limit", purpose="budget", ceiling=None)
            self.ok("budget", "--decision", "D2", "--unlimited", *self.writer())
        self.migrate(limit, release)
        budget = self.ok("next")["launchBudget"]
        self.assertEqual((budget["decision"], budget["remaining"]), ("D2", 0))
        self.assertIn("show a new launch card", budget["reason"])
        self.assertIn("show a new launch card", self.refused("reserve", "--task", "dates"))
        five, remove = self.launch_options(5)
        card = self.show("D3", (remove, five), question=f"Worker start limit for goal {self.goal}?")
        words = "D3a. " + remove
        self.publish(limit, release, self.latest, card, self.answer(words, protocolMessageID="M-3"))
        self.ok("reply-card", "--part", "D3", "--source-ref", "M-3", "--principal", "owner", "--text", words, *self.writer())
        self.ok("budget", "--decision", "D3", "--unlimited", *self.writer())
        self.enter()
        budget = self.ok("next")["launchBudget"]
        self.assertEqual((budget["decision"], budget["ceiling"], budget["reason"]), ("D3", None, None))


class Upgrade(base.Workspace):
    long_running = True
    settings = {"limits": {"dispatches": 2, "concurrent": 4}, "seats": base.OLD_NAMES}

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.old = Path(tmp.name) / "previous skill"
        archive = subprocess.run(["git", "archive", "--format=zip",
                                  "3a5537a246aca6f7114d1f9366d131ce809e1912:skills/scoussens-skills/orchestrating-work"],
                                 cwd=base.SKILL.parents[2], capture_output=True)
        cls.legacy = not archive.returncode
        if cls.legacy:
            with zipfile.ZipFile(io.BytesIO(archive.stdout)) as source:
                source.extractall(cls.old)
            if sys.pycache_prefix and "fork_cli" in sys.modules:
                cls.addClassCleanup(setattr, subprocess, "run", subprocess.run)
                sys.modules["fork_cli"].install(cls.old / "scripts", ("run.py", "quality.py", "decisions.py"))
        else:
            # Installed packs and shallow checkouts still exercise the full cutover with a prior instruction bundle.
            shutil.copytree(base.SKILL, cls.old)
            (cls.old / "SKILL.md").write_text("Earlier instructions\n")

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name) / "store"
        self.records = self.workspace.parent
        self.env["ORCHESTRATE_STORE"] = str(self.store)
        self.ledger = self.root / ".nthplusio-skills/decisions.json"
        self.common = ("--root", self.root, "--handle", "lead")
        self.apply = ("--cutover", "--apply", "--previous-skill", self.old)
        self.plan(base.task("a", acceptance=["First"], pathsAllowed=[]), base.task("b", acceptance=["Second"]),
                  decisionAreas=["Medium", "Timing"], decisionIds=["D1"],
                  outcomes=[{"outcome": "Write", "tasks": ["a"], "criteria": ["A1"]},
                            {"outcome": "Send", "tasks": ["b"], "criteria": ["A2"]}])
        question = "When should it ship?"
        first = ("add", "--question", question, *OLD_FIELDS) if self.legacy else base.asked(question)
        # An earlier skill left a version 7 ledger, and today's would start at version 8 where history is missing.
        if not self.legacy:
            base.keep_version_7(self.ledger)
        self.decision(*first, skill=self.old)
        self.cli("init", self.workspace, "--writer", "lead", "--root", self.root, "--watchdog", skill=self.old)
        self.write("review-decisions", "--impact", "Record the basis", "--area", "A1", "settled", "Use the same format",
                   "--area", "A2", "decision", "D1", skill=self.old)
        self.write("dispatch", "--task", "a", "--handle-id", "T-a", "--brief", self.brief("a"), skill=self.old)
        self.write("reserve", "--task", "b", skill=self.old)
        if not self.legacy:
            self.permission("message-17", "archive", "T-a")
        self.write("grant", "--action", "archive", "--target", "T-a", "--principal", "owner", "--authenticated",
                   "--source-channel", "owner-direct", "--source-ref", "message-17", skill=self.old)
        self.cli("freeze", self.workspace, "--writer", "lead", script="quality", skill=self.old)
        self.before = self.cli("next", self.workspace, skill=self.old)
        self.lead = self.records / "leads/lead.json"
        self.goal = next((self.records / "goals").glob("*.json"))
        self.owned = [self.lead, self.goal, *[self.workspace / name for name in
                       ("parent.json", "state.json", "quality.json", "lifecycle.json")]]
        self.initial = self.live()

    def cli(self, *argv, script="run", skill=base.SKILL, code=0, env=None):
        proc = subprocess.run([sys.executable, "-B", skill / f"scripts/{script}.py", *map(str, argv)],
                              capture_output=True, text=True, env={**self.env, **(env or {})}, cwd=self.root)
        if code is None:
            return proc
        self.assertEqual(proc.returncode, code, f"{argv}: {proc.stderr or proc.stdout[:500]}")
        return proc.stderr if code else json.loads(proc.stdout)

    def decision(self, *args, skill=base.SKILL):
        done = self.cli(*args, "--ledger", self.ledger, script="decisions", skill=skill, code=None)
        self.assertEqual(done.returncode, 0, done.stderr)

    def write(self, command, *argv, skill=base.SKILL, code=0):
        view = self.cli("next", self.workspace, skill=skill)
        if command == "review-decisions":
            argv = (*argv, *base.review_flags(view["decisionQueue"], argv[argv.index("--impact") + 1]))
        return self.cli(command, self.workspace, "--writer", "lead", "--seen", view["token"], *argv, skill=skill, code=code)

    def recover(self, *args, **kwargs):
        return self.cli(*args, *self.common, script="recover", **kwargs)

    def live(self):
        return {p: p.read_bytes() for p in self.owned + [self.ledger]}

    def backups(self):
        for path in self.owned:
            self.assertEqual(Path(str(path) + ".bak").read_bytes(), path.read_bytes(), path)

    def test_binding_diagnoses_real_but_old_paths_before_any_epoch_change(self):
        self.recover("migrate", *self.apply)
        current = self.live()
        hook = self.root / ".amp/plugins/orchestrate-resume.ts"
        hook.parent.mkdir(parents=True)
        old = self.old / "scripts/run.py"
        hook.write_text(f"const RUN_PY = '{old}'\nconst HOOK_PROTOCOL = 1\n")
        inspected = self.recover("binding", "--recorder", old, "--quality", self.old / "scripts/quality.py")
        self.assertFalse(inspected["ok"])
        self.assertEqual(len(inspected["mismatches"]), 2)
        self.assertFalse(inspected["amp"]["ok"])
        faults = self.cli("resume", *self.common, env={"ORCHESTRATE_RUN_PY": str(old)})["faults"]
        self.assertIn("run helper", str(faults))
        self.assertIn("installed plugin hook", str(faults))
        hook.unlink()
        self.assertTrue(self.recover("binding")["ok"])
        self.assertFalse(self.recover("migrate")["migrationRequired"])
        self.assertTrue(self.recover("migrate", *self.apply)["unchanged"])
        self.assertEqual(self.live(), current)
        self.recover("hooks", "--host", "test", "--entry", "installed", "--turn-end", "disabled", "--reason", "manual only")
        self.cli("resume", *self.common, "--hook", "test")
        status = self.recover("binding")["hosts"]["test"]
        self.assertEqual((status["entry"]["status"], status["turnEnd"]["reason"]), ("exercised", "manual only"))

    def test_preview_and_migration_preserve_history_and_reopen_only_unbound_limit(self):
        preview = self.recover("migrate")
        self.assertTrue(preview["migrationRequired"])
        self.assertEqual(len(preview["runs"][0]["active"]), 2)
        self.assertEqual(len(preview["runs"][0]["grants"]), 1)
        self.assertTrue(self.cli("resume", *self.common)["faults"])
        self.assertEqual(self.live(), self.initial)
        self.assertIn("stale", self.recover("migrate", *self.apply, "--source", "old", code=1))
        self.recover("migrate", *self.apply, "--source", preview["source"])
        self.backups()
        self.assertIn("--seen", self.refused("note", "--message", "old token", seen=self.before["token"]))
        self.assertFalse(self.ok("next")["watchdog"])
        self.assertTrue(self.cli("reconcile", self.workspace)["entryNeeded"])
        if self.legacy:
            self.assertEqual(preview["runs"][0]["clarify"]["value"], 2)
            self.assertIn("owner", self.ok("next")["launchBudget"]["reason"])
        first, second = [self.cli("resume", *self.common) for _ in range(2)]
        self.assertEqual(first["obligations"], second["obligations"])
        self.assertEqual(second["faults"], [])
        before = json.loads(self.initial[self.workspace / "state.json"])["tasks"][0]["history"]
        # The only change is the agent kind's new name.
        self.assertEqual(self.row("a")["history"],
                         [dict(e, term={"owner": "delegate"}.get(e["term"], e["term"])) for e in before])
        self.assertEqual(self.ledger.read_bytes(), self.initial[self.ledger])
        self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], [])
        self.assertEqual(self.ok("next")["decisionQueue"]["open"], ["D1"])
        self.assertIn("closed", self.recover("rollback", *self.apply, code=1))

    def test_migrated_reservation_waits_for_a_current_ruling_and_fits_the_exact_ceiling(self):
        self.recover("migrate", *self.apply)
        brief = Path(self.briefs.name) / "b.md"
        generated = self.cli("brief", self.workspace, "--task", "b", "--writer", "lead", "--seen",
                             self.ok("next")["token"], script="quality", code=None)
        generated.check_returncode()
        brief.write_text(generated.stdout)
        args = ("dispatch", "--task", "b", "--handle-id", "B", "--route", "transfer", "--brief", brief)
        if self.legacy:
            self.assertIn("Confirm the former launch limit", self.refused(*args))
        for day in (15, 16):
            self.decision("import", "--kind", "ask", "--question", "Launch ceiling?", "--where", f"owner message {day}",
                          "--ruling", "Two across the goal", "--at", f"2026-12-{day}T12:00:00Z")
        self.link_answer("D2", "budget", ceiling=2)
        self.write("budget", "--decision", "D2", "--ceiling", 2)
        self.original("owner message 15", "ruling", "Only one start", at="2026-12-15T12:00:00Z",
                      purpose="budget", ceiling=1, revision="v2")
        self.assertIn("D2", self.refused(*args))
        self.assertEqual(self.ok("next")["launchBudget"]["used"], 1)
        self.decision("supersede", "D2", "--by", "D3")
        self.assertIn("replaced", self.refused(*args))
        self.assertEqual(self.row("b")["attempts"], 0)
        self.link_answer("D3", "budget", ceiling=2)
        self.write("budget", "--decision", "D3", "--ceiling", 2)
        self.ok(*args)
        budget = self.ok("next")["launchBudget"]
        self.assertEqual((budget["used"], budget["reserved"], budget["remaining"]), (2, 0, 0))

    def test_ceiling_counts_starts_and_reservations_in_successor_runs(self):
        self.recover("migrate", *self.apply)
        self.decision("import", "--kind", "ask", "--question", "How many launches?", "--where", "owner message",
                      "--ruling", "Two across the goal", "--at", "2026-12-15T12:00:00Z")
        self.assertIn("answered", self.write("budget", "--decision", "D1", "--unlimited", code=1))
        self.link_answer("D2", "budget", ceiling=2)
        budget = self.write("budget", "--decision", "D2", "--ceiling", 2)["launchBudget"]
        self.assertEqual((budget["used"], budget["reserved"], budget["remaining"]), (1, 1, 0))
        self.write("sync", "--refresh-settings")
        successor = self.records / "more"
        successor.mkdir()
        plan = json.loads((self.workspace / "plan.json").read_bytes())
        plan["rootSlug"] = "more"
        (successor / "plan.json").write_text(json.dumps(plan))
        self.cli("init", successor, "--writer", "lead", "--goal", self.goal.stem, "--root", self.root)
        out = self.cli("next", successor)
        self.assertFalse(out["launchable"])
        self.assertIn("ceiling", self.cli("reserve", successor, "--writer", "lead", "--seen", out["token"], "--task", "a", code=1))
        self.write("release", "--task", "b")
        out = self.cli("next", successor)
        self.assertEqual(out["launchBudget"]["remaining"], 1)
        self.cli("reserve", successor, "--writer", "lead", "--seen", out["token"], "--task", "a")
        self.assertIn("ceiling", self.write("reserve", "--task", "b", code=1))

    def test_refresh_retains_the_previous_context_and_superseding_ruling(self):
        self.recover("migrate", *self.apply)
        frozen = self.state()["run"]
        config = self.root / ".nthplusio-skills/config.json"
        settings = json.loads(config.read_bytes())
        settings["sections"]["orchestrate"]["limits"]["dispatches"] = 12
        config.write_text(json.dumps(settings))
        self.assertIn("limits", self.recover("migrate")["runs"][0]["changedDefaults"])
        self.write("sync", "--refresh-settings")
        refreshed = self.state()["run"]
        self.assertEqual(refreshed["policyHistory"][-1]["settings"], frozen["settings"])
        self.assertEqual(refreshed["settings"]["sources"]["limits.dispatches"], "repository")
        for day, answer in ((15, "Up to three"), (16, "Remove the limit")):
            self.decision("import", "--kind", "ask", "--question", "Launch ceiling?", "--where", f"owner message {day}",
                          "--ruling", answer, "--at", f"2026-12-{day}T12:00:00Z")
        self.link_answer("D2", "budget", ceiling=3)
        self.write("budget", "--decision", "D2", "--ceiling", 3)
        self.assertIn("new ruling", self.write("budget", "--decision", "D2", "--unlimited", code=1))
        self.decision("supersede", "D2", "--by", "D3")
        self.assertIn("replaced", self.ok("next")["launchBudget"]["reason"])
        self.link_answer("D3", "budget", ceiling=None)
        self.write("budget", "--decision", "D3", "--unlimited")
        self.assertIsNone(self.ok("next")["launchBudget"]["reason"])
        self.original("owner message 16", "ruling", "Keep the limit", at="2026-12-16T12:00:00Z",
                      purpose="budget", ceiling=3, revision="v2")
        self.assertIn("D3", self.ok("next")["launchBudget"]["reason"])
        self.decision("import", "--kind", "ask", "--question", "Launch ceiling?", "--where", "owner message 17",
                      "--ruling", "Review later", "--at", "2026-12-17T12:00:00Z")
        self.link_answer("D4", "budget")
        self.write("budget", "--decision", "D4", "--unlimited", code=1)
        history = json.loads(self.goal.read_bytes())["launchPolicy"]
        self.assertEqual([e["decision"] for e in history[-2:]], ["D2", "D3"])

    def test_keys_survive_reordering_without_giving_a_different_area_coverage(self):
        self.recover("migrate", *self.apply)
        before = self.state()["run"]["planKeys"]
        plan = json.loads((self.workspace / "plan.json").read_bytes())
        plan["decisionAreas"].reverse()
        plan["outcomes"].reverse()
        for item, ref in zip(plan["outcomes"], ("A1", "A2")):
            item["criteria"] = [ref]
        (self.workspace / "plan.json").write_text(json.dumps(plan))
        self.cli("sync", self.workspace, "--writer", "lead")
        after = self.state()["run"]["planKeys"]
        self.assertEqual(after["labels"]["A2"], before["labels"]["A1"])
        self.assertEqual(after["labels"]["O1"], before["labels"]["O2"])
        self.assertEqual(after["references"], before["references"])
        self.assertEqual(after["original"], before["original"])
        self.assertTrue(self.ok("next")["decisionQueue"]["reviewRequired"])
        plan["decisionAreas"] = ["Timings", "Timings"]
        (self.workspace / "plan.json").write_text(json.dumps(plan))
        self.cli("sync", self.workspace, "--writer", "lead")
        keys = self.state()["run"]["planKeys"]
        self.assertEqual(keys["ambiguous"], ["A1", "A2"])
        self.assertNotIn(before["labels"]["A2"], keys["labels"].values())
        self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], ["A1", "A2"])

    def unlisted(self):
        """Two goals saved before membership lists. Only the first also gets a launch question."""
        def init(name, *flags):
            path = self.records / name
            path.mkdir()
            for file in ("plan.json", "goal.json"):
                shutil.copyfile(self.workspace / file, path / file)
            self.cli("init", path, "--writer", "lead", "--root", self.root, *flags, skill=self.old)
            return self.records / "goals" / (json.loads((path / "parent.json").read_bytes())["goal"] + ".json")

        init("another", "--goal", self.goal.stem)
        config = self.root / ".nthplusio-skills/config.json"
        config.write_text(config.read_text().replace('"dispatches": 2, ', ""))
        expected = {self.goal: ["another", self.workspace.name], init("separate"): ["separate"]}
        for path in expected:
            goal = json.loads(path.read_bytes())
            del goal["members"]
            for target in (path, Path(f"{path}.bak")):
                target.write_text(json.dumps(goal))
        self.recover("save", skill=self.old)
        self.owned += [path for path in expected if path != self.goal]
        return expected

    def test_goals_without_a_membership_list_get_it_from_the_parent_links(self):
        expected = self.unlisted()
        before = self.live()
        preview = self.recover("migrate")
        self.assertTrue(preview["ok"], preview.get("fault"))
        self.assertEqual(self.live(), before)
        self.recover("migrate", *self.apply, "--source", preview["source"])
        for path, members in expected.items():
            goal = json.loads(path.read_bytes())
            self.assertEqual((goal["members"], goal["schemaVersion"], goal["revision"]),
                             (members, 2, json.loads(before[path])["revision"] + 1))
        self.backups()
        self.recover("rollback", *self.apply)
        self.assertEqual(self.live(), before)
        self.recover("migrate", *self.apply)
        trial = self.recover("rehearse")
        self.addCleanup(shutil.rmtree, Path(trial["root"]).parent)
        self.assertEqual(sorted(trial["runs"]), sorted(sum(expected.values(), [])))
        self.assertEqual(self.cli("resume", *self.common)["faults"], [])

    def test_a_lost_run_stops_the_migration_of_goals_without_a_membership_list(self):
        self.unlisted()
        before = self.live()
        link = self.records / "another/parent.json"
        saved = link.read_bytes()
        link.unlink()
        self.assertIn("another has no parent.json", self.recover("migrate", code=1))
        self.assertIn("another has no parent.json", self.recover("migrate", *self.apply, code=1))
        link.write_text(json.dumps({"schemaVersion": 1, "goal": "gone"}))
        self.assertIn("names an existing goal", self.recover("migrate", code=1))
        link.write_bytes(saved)
        shutil.move(self.records / "another", self.root / "another")
        self.assertIn("another/", self.recover("migrate")["fault"])
        shutil.move(self.root / "another", self.records / "another")
        shutil.move(self.records / "separate", self.root / "separate")
        self.assertIn("no run links to goal separate-", self.recover("migrate", code=1))
        shutil.move(self.root / "separate", self.records / "separate")
        self.assertEqual(self.live(), before)
        self.assertTrue(self.recover("migrate")["ok"])

    def test_unrelated_and_early_runs_do_not_stop_the_migration_of_goals_without_a_membership_list(self):
        self.unlisted()
        pause = self.workspace / "watchdog.paused"
        pause.write_text("paused")
        self.recover("save", skill=self.old)
        pause.unlink()
        for name, writer, version in (("theirs", "other", 7), ("early", "lead", 6)):
            state = self.state()
            state["run"].update(writer=writer, schemaVersion=version)
            (self.records / name).mkdir()
            (self.records / name / "state.json").write_text(json.dumps(state))
            shutil.copyfile(self.workspace / "plan.json", self.records / name / "plan.json")
        preview = self.recover("migrate")
        self.assertTrue(preview["ok"], preview.get("fault"))
        self.recover("migrate", *self.apply)
        self.assertEqual(self.cli("resume", *self.common)["unattached"], ["early"])

    def test_four_rotations_cannot_evict_the_rollback_generation(self):
        self.recover("migrate", *self.apply)
        preview = self.recover("rollback")
        self.assertTrue(preview["ok"])
        self.assertEqual(preview["rollback"]["runtime"], str(self.old))
        for _ in range(4):
            self.recover("save", "--rotate")
        self.recover("rollback", *self.apply, "--source", preview["source"])
        self.assertEqual(self.live(), self.initial)
        self.backups()
        self.assertEqual(self.cli("next", self.workspace, skill=self.old)["token"], self.before["token"])

    def test_old_backup_remedies_cannot_downgrade_the_records(self):
        self.recover("migrate", *self.apply)
        current = self.live()
        for path in self.owned:
            shutil.copyfile(str(path) + ".bak", path)
        self.assertTrue(self.cli("resume", *self.common, skill=self.old)["faults"])
        self.cli("note", self.workspace, "--writer", "lead", "--seen", self.before["token"], "--message", "stale",
                 skill=self.old, code=1)
        self.cli("freeze", self.workspace, "--writer", "lead", script="quality", skill=self.old, code=1)
        self.assertEqual(self.live(), current)
        self.backups()

    def test_a_pending_effect_has_to_be_settled_by_the_original_writer(self):
        if not self.legacy:
            self.permission("msg-18", "push", "work")
        self.write("grant", "--action", "push", "--target", "work", "--principal", "owner", "--authenticated",
                   "--source-channel", "owner-direct", "--source-ref", "msg-18", skill=self.old)
        op = self.write("effect", "--intend", "push", "--target", "work", skill=self.old)["operation"]["id"]
        self.cli("reconcile", self.workspace, "--entry", "--writer", "lead", skill=self.old)
        current = self.live()
        self.assertIn(op, self.recover("migrate")["unreconciled"])
        self.assertIn(op, self.recover("migrate", *self.apply, code=1))
        self.assertEqual(self.live(), current)
        self.write("effect", "--settle", op, "--outcome", "absent", "--evidence", "no remote branch", skill=self.old)
        self.recover("migrate", *self.apply)
        self.cli("reconcile", self.workspace, "--entry", "--writer", "lead")
        self.host_file.unlink(missing_ok=True)
        self.assertIn("no authenticated grant", self.write("effect", "--intend", "push", "--target", "work", code=1))
        self.permission("msg-19", "push", "work")
        self.write("grant", "--action", "push", "--target", "work", "--principal", "owner", "--authenticated",
                   "--source-channel", "owner-direct", "--source-ref", "msg-19")
        self.write("effect", "--intend", "push", "--target", "work")
        self.assertIn("reconcile effects", self.recover("rollback", *self.apply, code=1))
        self.assertFalse((self.store / "migrations/lead.rollback").exists())

    def test_policy_drift_and_unsupported_versions_cannot_start_an_epoch_or_restore(self):
        self.recover("migrate", *self.apply)
        path = self.workspace / "state.json"
        state = self.state()
        state["run"]["settings"]["limits"]["hours"] = 123
        path.write_text(json.dumps(state))
        current = self.live()
        self.assertIn("policy revision", str(self.cli("resume", *self.common)["faults"]))
        self.assertFalse(self.recover("binding")["ok"])
        self.assertEqual(self.live(), current)
        state["run"]["schemaVersion"] = 99
        path.write_text(json.dumps(state))
        current = self.live()
        self.assertIn("whole-generation", self.recover("restore", code=1))
        self.assertIn("unsupported version", self.recover("rollback", *self.apply, code=1))
        self.assertEqual(self.live(), current)

    def test_bad_fallback_or_lost_history_never_authorizes_a_cutover(self):
        path = self.workspace / "state.json.bak"
        old = path.read_bytes()
        path.write_bytes(b'{"run":{"schemaVersion":99}}')
        self.assertFalse(self.recover("migrate")["ok"])
        self.assertIn("backup", self.recover("migrate", *self.apply, code=1))
        self.assertEqual(self.live(), self.initial)
        path.write_bytes(old)
        self.recover("migrate", *self.apply)
        current = self.live()
        (self.store / "locators/lead.json").unlink()
        self.assertFalse(self.recover("rollback")["ok"])
        self.assertIn("lost", self.recover("rollback", *self.apply, code=1))
        self.assertEqual(self.live(), current)

    def test_interrupt_each_replacement_in_both_directions(self):
        if not self.legacy:
            self.permission("msg-20", "transfer", self.before["runId"], recipient="successor")
        grant = self.write("grant", "--action", "transfer", "--target", self.before["runId"], "--principal", "owner",
                           "--recipient", "successor",
                           "--authenticated", "--source-channel", "owner-direct", "--source-ref", "msg-20", skill=self.old)
        checkpoint = self.cli("reconcile", self.workspace, skill=self.old)["checkpoint"]
        token = self.cli("next", self.workspace, skill=self.old)["token"]
        self.cli("transfer", self.workspace, "--writer", "successor", "--from", "lead", "--seen", token,
                 "--grant", grant["grant"]["id"], "--checkpoint", checkpoint, skill=self.old)
        self.common = ("--root", self.root, "--handle", "successor")
        self.initial = self.live()
        for direction in ("migrate", "rollback"):
            with tempfile.TemporaryDirectory() as tmp:
                for folder in (self.records, self.store):
                    shutil.copytree(folder, Path(tmp) / folder.name)
                fenced = 0
                for step in range(1, 60):
                    for folder in (self.records, self.store):
                        shutil.rmtree(folder)
                        shutil.copytree(Path(tmp) / folder.name, folder)
                    result = self.recover(direction, *self.apply, code=None, env={"ORCHESTRATE_CRASH_AT": str(step)})
                    if result.returncode != 75:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        break
                    if (self.records / ".history-conflict").exists():
                        fenced += 1
                        self.assertFalse(list((self.records / "journal").glob("*.json")))
                        interrupted = self.live()
                        self.assertTrue(self.cli("resume", *self.common, skill=self.old)["faults"])
                        self.assertTrue(self.cli("resume", *self.common)["faults"])
                        self.assertEqual(self.live(), interrupted)
                    self.recover(direction, *self.apply)
                    self.backups()
                    locators = self.store / "locators"
                    self.assertEqual((locators / "lead.json").read_bytes(), (locators / "successor.json").read_bytes(),
                                     (direction, step))
                    if direction == "migrate":
                        copy = self.live()
                        # Schema 7 omits an unreadable lead when looking it up by its transferred handle.
                        stale = self.cli("resume", *self.common, skill=self.old)
                        self.assertNotIn("epoch", stale)
                        self.assertTrue(stale["faults"] or stale["role"] is None)
                        self.assertEqual(self.live(), copy)
                        self.assertTrue(self.recover(direction, *self.apply)["unchanged"])
                    else:
                        self.assertEqual(self.live(), self.initial)
                else:
                    self.fail(f"{direction} did not converge")
                self.assertGreaterEqual(fenced, 8)

    def test_changed_fallback_conflicts_instead_of_rotating_it(self):
        for step in range(1, 12):
            self.recover("migrate", *self.apply, code=None, env={"ORCHESTRATE_CRASH_AT": str(step)})
            if (self.records / "migrations/pending.json").exists():
                break
        backup = self.workspace / "state.json.bak"
        backup.write_text("conflicting bytes")
        self.assertIn("conflicts", self.recover("migrate", *self.apply, code=1))
        self.assertEqual(backup.read_text(), "conflicting bytes")
        self.assertTrue((self.records / ".history-conflict").exists())


if __name__ == "__main__":
    unittest.main()
