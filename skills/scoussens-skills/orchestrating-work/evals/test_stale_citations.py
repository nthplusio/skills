"""The recorder names each requirement that rests on a superseded decision until the lead amends it or says why it
stands. Run with python3 -B -m unittest discover -s <this directory> -v."""

import json
import subprocess
import sys

import test_acceptance as goals
from test_quality import Quality
from test_run import DECISIONS, asked, task


class Citations(Quality):
    def supersede(self, ident, *args):
        """A later answer that replaces the decision ident, or with other flags a part of it. Returns its id."""
        later = self.ask()
        self.decide("shown", later, "--where", "this thread")
        self.decide("answer", later, "--ruling", "this way", "--source", "owner", "--where", f"reply-{later}",
                    *(args or ("--supersedes", ident)))
        return later

    def cited(self):
        """{subject: what} of each citation next asks about."""
        return {a["subject"]: a["what"] for a in self.next()["actions"] if a["type"] == "stale-citation"}

    def stops(self):
        done = self.run_cli("stop-check")
        return [a["subject"] for a in json.loads(done.stdout)["refusals"] if a["type"] == "stale-citation"]

    def keep(self, line, decision, reason="The line records the history", call=None):
        return (call or self.ok)("keep-citation", "--line", line, "--decision", decision, "--reason", reason,
                                 "--writer", "lead", "--seen", self.next()["token"])

    def test_a_criterion_is_named_until_it_is_amended(self):
        old = self.ask(ruling="this way")
        self.start(task("a", acceptance=[f"a does what {old} says"]))
        self.q_ok("freeze")
        self.assertEqual(self.cited(), {})
        new = self.supersede(old)
        self.assertEqual(self.cited(), {f"a.1:{old}": f"criterion a.1 cites {old}, which {new} superseded"})
        self.assertEqual(self.stops(), [f"a.1:{old}"])
        self.q_ok("amend", "--decision", self.decided(), "--criterion", "a.1", "--retire")
        self.assertEqual((self.cited(), self.stops()), ({}, []))

    def test_a_reason_keeps_a_citation_until_the_line_or_the_replacement_changes(self):
        old = self.ask(ruling="this way")
        self.start(task("a", acceptance=[f"a does what {old} says"]))
        new = self.supersede(old)
        line = f"a.1:{old}"
        self.assertEqual(self.cited(), {line: f"acceptance line a.1 cites {old}, which {new} superseded"})
        self.assertIn("say why", self.keep("a.1", old, "because", call=self.refused))
        self.assertIn("no citation", self.keep("R1", old, call=self.refused))
        self.keep("a.1", old)
        self.assertEqual((self.cited(), self.stops()), ({}, []))
        self.q_ok("freeze")  # the same words under the same id
        self.assertEqual(self.cited(), {})
        last = self.supersede(new)
        self.assertEqual(self.cited(), {line: f"criterion a.1 cites {old}, which {new} superseded; {last} now stands "
                                              "in its place"})

    def replace_part(self, later, old):
        self.decide("shown", later, "--where", "this thread")
        self.decide("answer", later, "--ruling", "this way", "--source", "owner", "--where", "reply",
                    "--supersedes-part", old, "the closing hour")

    def noted(self, ident):
        return [notice.split(". It stays")[0] for notice in self.next()["notices"] if f"cites {ident}" in notice]

    def test_a_decision_superseded_in_part_is_noted_and_holds_no_turn(self):
        old, later = self.ask(ruling="this way"), self.ask()
        self.decide("migrate")  # only a version 8 ledger records a part
        self.start(task("a", acceptance=[f"a does what {old} says"]))
        self.replace_part(later, old)
        self.assertEqual(self.noted(old),
                         [f"acceptance line a.1 cites {old}, which {later} superseded in part: the closing hour"])
        self.assertEqual((self.cited(), self.stops()), ({}, []))

    def test_an_amendment_resting_on_a_decision_superseded_in_part_is_noted(self):
        self.start(task("a", acceptance=["a holds"]))
        self.q_ok("freeze")
        basis, later = self.decided(), self.ask()
        self.decide("migrate")
        self.q_ok("amend", "--decision", basis, "--criterion", "a.1", "--text", "a holds on staging")
        self.replace_part(later, basis)
        self.assertEqual(self.noted(basis),
                         [f"amendment A1 of a.1 cites {basis}, which {later} superseded in part: the closing hour"])


class Delivered(goals.GoalRuns):
    def plan(self, *tasks, **top):
        super().plan(*tasks, **{**top, "acceptanceCriteria": ["Do not invent a date, as D1 says"]})

    def decide(self, *args):
        ledger = str(self.root / ".nthplusio-skills/decisions.json")
        done = subprocess.run([sys.executable, "-B", str(DECISIONS), *args, "--ledger", ledger], capture_output=True,
                              text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)

    def answer(self, ident, *args):
        self.decide("shown", ident, "--where", "this thread")
        self.decide("answer", ident, "--ruling", f"{ident}a", "--source", "owner", "--where", f"reply-{ident}", *args)

    def cited(self):
        return [a["subject"] for a in self.ok("next")["actions"] if a["type"] == "stale-citation"]

    def test_an_open_goal_is_asked_about_a_supersession_and_a_delivered_one_is_not(self):
        self.decide(*asked("Which calendar?"))
        self.answer("D1")
        self.begin("one")
        self.accept()
        self.close()
        self.decide(*asked("Which calendar now?"))
        self.answer("D2", "--supersedes", "D1")
        self.assertEqual(self.cited(), ["R1:D1"])
        self.deliver(self.ok)
        self.assertEqual((self.ok("next")["delivery"], self.cited()), ("delivered", []))
