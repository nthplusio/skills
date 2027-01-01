"""An answer in the owner's own words reaches workers as settled only after the owner has seen what it holds.
Run with python3 -B -m unittest discover -s <this directory> -v."""

import json
import subprocess
import sys

import test_acceptance as goals
import test_reviews
from test_quality import Quality
from test_run import DECISIONS, asked, task
import decisions  # test_run puts scripts/ on the path

QUESTION = "Backfill the existing orders before the release, or ship with new orders only?"
WORDS = 'Neither. "This quarter" first, the rest can wait.'
HOLDS = "Backfill this quarter's orders before the release and the rest next week."


class Briefs(Quality):
    def decide(self, *args):
        done = subprocess.run([sys.executable, "-B", str(DECISIONS), *args], cwd=self.root, capture_output=True,
                              text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)

    def setUp(self):
        super().setUp()
        self.start(task("a"), task("b"))
        self.q_ok("freeze")
        self.decide(*asked(QUESTION, ("Backfill first.", "Ship now."), because="It is faster.", why="Finance asked.",
                           now="Nothing is built.", blocks=["demo/a"]))
        self.decide("shown", "D1", "--where", "reply 1")
        self.decide("answer", "D1", "--choice", "other", "--words", WORDS, "--holds", HOLDS, "--where", "message 2")

    def line(self):
        criteria, self.after = self.q_ok("brief", "--task", "a").split("Criteria digest:")
        found, = [line for line in criteria.splitlines() if line.startswith("- D1 ")]
        return found

    def show(self, purpose="design", **permission):
        """Record the showing, then tie the ruling to the owner's message, as for any answer that holds a task."""
        self.decide("shown", "D1", "--where", "reply 3")
        ruling = json.loads((self.root / ".nthplusio-skills/decisions/D1.json").read_text())["ruling"]
        self.original(ruling["where"], "ruling", ruling["words"], at=ruling["at"], purpose=purpose, **permission)
        self.ok("link-ruling", "--decision", "D1", "--purpose", purpose, "--principal", "owner", "--source-ref",
                ruling["where"], "--writer", "lead", "--seen", self.ok("next")["token"])

    def steps(self):
        return [a["do"] for a in self.ok("next")["actions"] if a["type"] == "confirm-reading"]

    def test_a_brief_quotes_the_sentence_as_settled_only_after_the_showing(self):
        before = self.line()
        self.assertIn(f"- D1 {QUESTION} Owner's words: “{WORDS}” The lead's reading is not yet confirmed", before)
        self.assertNotIn(HOLDS, before + self.after)
        earlier = self.brief_file("a")
        self.show()
        self.assertIn(f"- D1 {QUESTION} Holds: {HOLDS} Shown to the owner: reply 3 [", self.line())
        self.assertIn(f"- D1 (blocks it)  {QUESTION}  Holds: {HOLDS} Shown to the owner: reply 3\n", self.after)
        self.assertIn("quotes criteria digest",
                      self.refused("dispatch", "--task", "a", "--handle-id", "T-a", "--brief", earlier))
        self.assertTrue(decisions.in_records(self.root / ".nthplusio-skills/decisions.json"))  # version 8

    def test_a_task_waits_until_the_showing_and_again_after_a_veto(self):
        def assert_held():
            view = self.ok("next")
            self.assertEqual((view["launchable"], view["awaitingDecision"]), (["b"], {"a": ["D1"]}))
            self.assertFalse([g for g in view["gates"] if "D1" in g.get("asks", [])])
            self.assertIn("answered in the owner's own words and not yet confirmed",
                          self.refused("reserve", "--task", "a"))

        assert_held()
        step, = self.steps()
        self.assertIn(f"D1: I read your answer as: {HOLDS} Reply 'no' to correct it.", step)
        self.assertIn("shown D1 --where", step)
        self.show()
        self.assertEqual((self.ok("next")["launchable"], self.steps()), (["a", "b"], []))
        self.decide("veto", "D1", "--ruling", "No, only Ohio.")
        assert_held()
        step, = self.steps()
        self.assertIn("answer D1 --holds", step)
        self.assertIn("not yet confirmed", self.line())

    def test_a_veto_of_the_sentence_restores_the_wording_an_amendment_changed_under_it(self):
        self.show("amend", criterion="R1")
        amend = ("amend", "--decision", "D1", "--criterion", "R1", "--text")
        self.q_ok(*amend, "this quarter's orders are backfilled")

        def wording():
            found, = [c["text"] for c in self.q_ok("status")["criteria"] if c["id"] == "R1"]
            return found

        self.assertEqual(wording(), "this quarter's orders are backfilled")
        self.decide("veto", "D1", "--ruling", "No, only Ohio.")
        self.assertEqual(wording(), "it works")
        # A sentence the owner accepts later brings nothing back by itself, and can carry a new amendment.
        self.decide("answer", "D1", "--holds", "Backfill Ohio's orders first.")
        self.decide("shown", "D1", "--where", "reply 5")
        self.assertEqual(wording(), "it works")
        self.q_ok(*amend, "Ohio's orders are backfilled")
        self.assertEqual(wording(), "Ohio's orders are backfilled")


class Replies(goals.GoalRuns):
    """The reply path keeps the words; the sentence is the lead's next action."""

    decide = test_reviews.Cards.decide
    write = test_reviews.Cards.write
    claim = test_reviews.Cards.claim
    reconcile = test_reviews.Cards.reconcile
    reply = test_reviews.Cards.reply

    def setUp(self):
        super().setUp()
        self.ledger = self.root / ".nthplusio-skills/decisions.json"

    def confirm(self, sentence, where):
        self.decide("answer", "D1", "--holds", sentence)
        self.decide("shown", "D1", "--where", where)

    def test_next_asks_for_the_sentence_and_the_original_reply_still_authorizes_the_work(self):
        self.begin("one")
        self.decide(*asked("Calendar for one?", blocks=["one/dates"]))
        self.ok("review-decisions", "--impact", "Confirm the calendar", "--area", "R1", "research", "dates")
        card = self.claim("D1")
        self.reconcile(card, self.delivery(card))
        self.reply(card, "choice", "Use whatever the source used.")
        record = json.loads((self.ledger.with_suffix("") / "D1.json").read_text())
        self.assertEqual((record["ruling"]["words"], record.get("holds")), ("Use whatever the source used.", None))
        step, = [a["do"] for a in self.ok("next")["actions"] if a["type"] == "confirm-reading"]
        self.assertIn("answer D1 --holds", step)
        self.confirm("Keep each date in its source's calendar.", "reply 9")
        self.decide("consequence", "D1", "--kind", "none", "--what", "Both sources keep their calendars")
        self.ok("review-decisions", "--impact", "Keep source calendars", "--area", "R1", "research", "dates")
        self.enter()
        self.observe()
        view = self.ok("next")
        self.assertEqual((view["launchable"], view["awaitingDecision"]), (["dates"], {}))
        self.assertFalse(view["decisionQueue"]["pendingReplies"])
        self.accept()
        self.assertNotIn("R1", self.ok("next")["quality"]["gaps"])
        self.decide("veto", "D1", "--ruling", "No, convert them all.")
        self.assertIn("D1", self.ok("next")["quality"]["gaps"]["R1"])
        self.confirm("Convert every date to UTC.", "reply 12")
        self.assertIn("D1", self.ok("next")["quality"]["gaps"]["R1"])  # checked under the sentence they vetoed
