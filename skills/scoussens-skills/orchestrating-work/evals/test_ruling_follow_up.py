"""A lead cannot end the turn in which it recorded an owner's ruling until that ruling has a follow-up or a
recorded reason that nothing follows."""

import json
import re
import shlex
import subprocess
import sys

import test_acceptance as goals
import test_continuation as checkpoint
import test_reviews
from test_run import SCRIPT, ago, asked, decided, keep_version_7
import decisions  # test_run puts scripts/ on the path


class RulingFollowUp(goals.GoalRuns):
    decide = checkpoint.Checkpoint.decide
    write, claim = test_reviews.Cards.write, test_reviews.Cards.claim
    reconcile, reply = test_reviews.Cards.reconcile, test_reviews.Cards.reply

    def setUp(self):
        super().setUp()
        self.ledger = self.root / ".nthplusio-skills/decisions.json"
        self.use("one")
        self.plan_run()
        self.ok("init", "--watchdog")
        self.enter()

    def plan_run(self, **more):
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"], **more)

    def ask(self, question="Which time zone?"):
        return self.decide(*asked(question, ("Use UTC", "Use local time"), blocks=["one/dates"]))

    def show(self, key):
        self.ok("review-decisions", "--impact", "Compare dates", "--area", "R1", "research", "dates")
        card = self.claim(key)
        self.reconcile(card, self.delivery(card))
        return card

    def answered(self):
        """The id of an ask the owner answered through reply-card."""
        key = self.ask()
        self.reply(self.show(key), "choice", "Use UTC")
        return key

    def held(self):
        """What stop-check asks about each ruling with no follow-up, by decision."""
        done = self.run_cli("stop-check")
        report = json.loads(done.stdout)
        out = {a["subject"]: a["do"] for a in report["refusals"] if a["type"] == "ruling-follow-up"}
        if out:
            self.assertEqual((done.returncode, report["verdict"]), (1, "continue"), done.stderr)
        return out

    def run_printed(self, step, kind):
        """Run the consequence command of this kind exactly as the refusal prints it, with its blanks filled."""
        command, = [c for c in re.findall(r"`([^`]+)`", step) if f"--kind {kind} " in c]
        command = re.sub(r"<rootSlug/task>", "one/dates", command)
        command = re.sub(r"<[^>]+>", "'Both sources agree'", command)
        done = subprocess.run(shlex.split(command), capture_output=True, text=True, env=self.env, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_each_printed_command_clears_the_ruling_and_a_dropped_follow_up_does_not(self):
        key = self.answered()
        step = self.held()[key]
        self.assertIn(key, step)
        self.assertIn(step, self.ok("next")["doNow"])
        for kind in ("work", "referral", "none"):
            with self.subTest(kind=kind):
                follow = self.run_printed(step, kind)
                self.enter()
                self.assertEqual(self.held(), {})
                self.decide("drop", follow, "--reason", "Ask again")
                self.enter()
                self.assertEqual(list(self.held()), [key])
        self.assertTrue(decisions.in_records(self.ledger))  # version 8

    def test_the_turn_end_hook_and_a_paused_run_still_hold_the_ruling(self):
        self.answered()
        hook = subprocess.run([sys.executable, "-B", SCRIPT, "leads", "--root", self.root, "--handle", "lead",
                               "--watchdog"], capture_output=True, text=True, check=True, env=self.env)
        self.assertIn("owed-follow-up", hook.stdout)
        self.original("stop", "pause", "Pause until Monday", at=ago(0), release="until Monday")
        self.ok("record", "--kind", "pause", "--scope", "goal", "--principal", "owner", "--source-ref", "stop",
                "--text", "Pause until Monday", *self.writer())
        self.assertEqual(list(self.held()), ["D1"])

    def test_resume_releases_no_ruling_this_run_recorded(self):
        key = self.answered()
        step = self.held()[key]
        for times in (1, 2):
            with self.subTest(resumes=times):
                self.enter()
                self.assertEqual(self.held(), {key: step})
                self.assertIn(step, self.ok("next")["doNow"])

        other = self.ask("Which calendar?")
        self.decide("shown", other, "--where", "lead")
        self.decide("answer", other, "--ruling", "Use UTC", "--source", "owner", "--where", f"reply-{other}")
        self.assertEqual(list(self.held()), [key])  # answered in the ledger, and this run has not recorded it
        self.link_answer(other, purpose="design")
        self.assertEqual(list(self.held()), [key, other])
        self.decide("supersede", key, "--by", other, "--reason", "The calendar settles the zone")
        self.assertEqual(list(self.held()), [other])
        self.assertTrue(decisions.in_records(self.ledger))  # version 8

    def test_a_ruling_recorded_without_the_mark_is_never_held(self):
        keep_version_7(self.ledger)
        key = self.answered()
        self.assertEqual(list(self.held()), [key])
        path, = (self.workspace.parent / "goals").glob("*.json")
        record = json.loads(path.read_text())
        del record["rulings"][key]["recordedIn"]  # as the recorder wrote it before it marked rulings
        path.write_text(json.dumps(record))
        self.enter()
        self.ok("reply-card", "--source-ref", "choice", "--principal", "owner", "--conversation", "lead",
                "--text", "Use UTC", *self.writer())  # repeating an earlier record does not make it new
        self.assertEqual(self.held(), {})

    def test_a_veto_and_a_deferral_are_not_rulings(self):
        choice = self.decide(*decided("Use UTC.", "Dates agree."))
        self.plan_run(decisionIds=[choice])  # a choice holds no task, so the plan names it
        self.ok("sync", seen=False)
        self.reply(self.show(choice), "objection", "Use local time", kind="veto")
        later = self.ask()
        self.reply(self.show(later), "later", "Ask me later", kind="defer")
        self.assertEqual(self.held(), {})
        ruled = self.answered()
        self.assertEqual(list(self.held()), [ruled])


if __name__ == "__main__":
    import unittest

    unittest.main()
