"""Run with python3 -B -m unittest discover -s <this directory> -v.

The outcome breakdown in plan.json: whether planning, not only a decision reference, accounts for the goal before the
lead may wait. Every case drives run.py as a lead does, one process per command, so nothing survives in memory."""

import json
import subprocess
import sys
import unittest

import test_run as base
from test_run import AMP_LIKE, FIELDS, task
from test_continuation import Checkpoint, later

WORKER = {"handle": "T-dates", "model": "anthropic/claude-opus-5-5", "effort": "medium", "state": "working",
          "archived": False, "uniqueEvidence": []}


def outcome(text, *criteria, **extra):
    return {"outcome": text, "criteria": list(criteria or ["R1"]), **extra}


class Horizons(Checkpoint):
    """A run without seats: one worker slot, so the pool is full while a runs."""
    settings = {"limits": {"concurrent": 1, "dispatches": 10}, "retry": {"rounds": 0}}

    def tasks(self):
        return (task("a", pathsAllowed=[]), task("b", pathsAllowed=[], dependsOn=["a"]),
                task("final", "verifier", dependsOn=["a", "b"]))

    def replan(self, *outcomes, **top):
        self.plan(*self.tasks(), outcomes=list(outcomes), **top)
        self.ok("sync")

    def item(self, ident):
        return next(o for o in self.ok("next")["planning"]["outcomes"] if o["id"] == ident)

    def actions(self, report):
        return [item["what"] for item in report["refusals"] if item["kind"] == "actionable-work"]

    def test_later_work_with_nothing_in_its_way_is_planned_now_even_with_the_pool_full(self):
        self.start(*self.tasks(), outcomes=[outcome("Import runs", tasks=["a", "b"]), outcome("Write the guide")])
        self.launch("a")
        self.seen("a")
        out = self.ok("next")
        self.assertEqual((out["free"], out["launchable"]), (0, []))
        self.assertEqual([(o["id"], o["horizon"], o["state"]) for o in out["planning"]["outcomes"]],
                         [("O1", "current", "planned"), ("O2", "remaining", "unplanned")])
        report = self.check(safe=False)
        self.assertEqual(len(self.actions(report)), 1)
        self.assertIn("O2", self.actions(report)[0])

    def test_a_named_dependency_makes_the_wait_legitimate_until_it_clears(self):
        self.start(*self.tasks(), outcomes=[outcome("Import runs", tasks=["a"]), outcome("Write the guide", after=["a"])])
        self.launch("a")
        self.seen("a")
        self.assertEqual(self.item("O2")["blockers"], ["a"])
        self.assertEqual(self.ok("next")["planning"]["blockers"], {"O2": ["a"]})
        self.assertEqual(self.check()["verdict"], "awaiting_event")
        self.finish("a")
        self.assertEqual((self.item("O1")["horizon"], self.item("O2")["state"]), ("done", "unplanned"))
        self.assertTrue(any("O2" in what for what in self.actions(self.check(safe=False))))

    def test_an_open_decision_blocks_its_design_until_answered_and_then_reopens_it(self):
        ident = self.decide("add", "--question", "Which format?", *FIELDS).split()[0]
        self.start(*self.tasks(), outcomes=[outcome("Import runs", tasks=["a"]),
                                            outcome("Export runs", after=[ident])])
        self.launch("a")
        self.seen("a")
        self.ok("review-decisions", "--impact", "The export format waits on the owner")
        self.decide("shown", ident, "--where", "reply 1")
        self.assertEqual(self.item("O2")["blockers"], [ident])
        self.assertEqual(self.check()["verdict"], "awaiting_event")
        self.decide("answer", ident, "--source", "owner", "--where", "owner message", "--ruling", "CSV")
        queue = self.ok("next")["decisionQueue"]
        self.assertTrue(queue["reviewRequired"])
        self.assertEqual(self.item("O2")["state"], "unplanned")
        self.assertTrue(any("O2" in what for what in self.actions(self.check(safe=False))))

    def test_finished_work_reopens_review_of_the_criteria_its_outcome_serves(self):
        self.start(*self.tasks(), decisionAreas=["Rollout order", "Naming"],
                   outcomes=[outcome("Roll out", "A1", tasks=["a"])])
        settle = ("review-decisions", "--impact", "Nothing to choose yet", "--area", "A1", "settled",
                  "Only one order works", "--area", "A2", "settled", "Names follow the existing scheme")
        self.ok(*settle)
        self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], [])
        self.launch("a")
        self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], [])  # a launch is not progress
        self.finish("a")
        queue = self.ok("next")["decisionQueue"]
        self.assertEqual((queue["gaps"], queue["reviewRequired"]), (["A1"], True))
        self.ok(*settle[:7])
        self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], [])

    def test_ruling_reopens_the_outcome_of_the_task_it_held(self):
        ident = self.ask("a")
        self.start(*self.tasks(), decisionAreas=["Import format", "Guide title"],
                   outcomes=[outcome("Import runs", "A1", tasks=["a"])])
        self.ok("review-decisions", "--impact", "Review independent choices", "--area", "A1", "settled",
                "Source fixes the format", "--area", "A2", "settled", "Title matches previous guide")
        self.show(ident)
        self.decide("answer", ident, "--source", "owner", "--where", "owner message", "--ruling", "Use main")
        self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], ["A1"])

    def test_work_no_check_covers_is_surfaced_for_verification(self):
        self.start(task("a", pathsAllowed=[]), task("b", pathsAllowed=["packages/b/**"]),
                   task("check-a", "verifier", verifies="a", dependsOn=["b"]),
                   outcomes=[outcome("Import runs", tasks=["a", "b"])])
        self.assertEqual(self.item("O1")["unchecked"], ["b"])
        self.assertTrue(any("O1" in what and "check" in what for what in self.actions(self.check(safe=False))))

    def test_the_plan_refuses_an_outcome_it_cannot_follow(self):
        for bad, why in ((outcome("x", tasks=["nope"]), "nope"), (outcome("x", "R9"), "R9"),
                         (outcome("x", after=["ghost"]), "ghost"), (outcome("x", tasks=["a"], after=["b"]), "dependsOn"),
                         ({"outcome": "x"}, "criteria"), (outcome("x", phase="later"), "phase")):
            self.plan(*self.tasks(), outcomes=[bad])
            self.assertIn(why, self.refused("init"))
        self.plan(*self.tasks(), outcomes=[outcome("x", tasks=["a"])])
        self.assertNotIn("outcomes", " ".join(self.ok("check")["warnings"]))

    def test_a_run_without_outcomes_reads_as_before(self):
        self.start(*self.tasks())
        self.launch("a")
        self.seen("a")
        self.assertEqual(self.ok("next")["planning"]["outcomes"], [])
        self.assertEqual(self.check()["verdict"], "awaiting_event")


class Progress(base.Workspace):
    def test_handoff_and_integration_each_reopen_the_design(self):
        self.start(task("a"), task("check", "verifier", dependsOn=["a"]), decisionAreas=["Format"],
                   outcomes=[outcome("Export data", "A1", tasks=["a"])])
        review = ("review-decisions", "--impact", "Check export format", "--area", "A1", "settled",
                  "The contract requires CSV")
        self.ok(*review)
        self.dispatch("a")
        self.assertFalse(self.ok("next")["decisionQueue"]["reviewRequired"])
        self.finish("a")
        self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], ["A1"])
        self.ok(*review)
        self.ok("integrate", "--task", "a", "--in-place")
        self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], ["A1"])


class SeatedCriteria(base.Workspace):
    """A seated run whose criteria R1 and R2 are each broader than any one decision."""
    harness = "Amp"
    dates = {"name": "dates", "type": "worker", "scopedGoal": "Reconcile the two dates", "seat": "worker_judgment",
             "seatReason": "Two sources disagree"}
    review = {"name": "review", "type": "verifier", "seat": "verifier", "seatReason": "Check both sources",
              "scopedGoal": "Review the finding", "dependsOn": ["dates"]}
    criteria = ["Every reader sees one date", "Each date names its source"]

    def setUp(self):
        super().setUp()
        self.discover("Amp", **AMP_LIKE)
        self.ledger = self.root.resolve() / ".nthplusio-skills" / "decisions.json"
        self.ident = self.decide("add", "--question", "Which calendar?", *FIELDS).split()[0]
        self.decide("shown", self.ident, "--where", "reply 1")

    def decide(self, *args):
        done = subprocess.run([sys.executable, "-B", str(base.DECISIONS), *map(str, args), "--ledger", str(self.ledger)],
                              capture_output=True, text=True, env=self.env, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def write(self, command, *args):
        return self.ok(command, *args, "--writer", "lead", "--seen", self.ok("next")["token"])

    def observe(self, *workers):
        path = self.root / "inventory.json"
        path.write_text(json.dumps(workers))
        self.write("observe", "--source", "fake host", "--file", path)

    def quality(self, command, *args):
        return subprocess.run([sys.executable, "-B", base.SCRIPT.with_name("quality.py"), command, self.workspace,
                               "--writer", "lead", "--seen", self.ok("next")["token"], *args],
                              capture_output=True, check=True, env=self.env, text=True).stdout

    def begin(self, **top):
        self.env["ORCHESTRATE_STORE"] = str(self.root / "store")
        self.plan(self.dates, self.review, repoUrl=None, baseBranch=None, acceptanceCriteria=self.criteria,
                  decisionIds=[self.ident], **top)
        self.ok("init")
        subprocess.run([sys.executable, "-B", base.SCRIPT, "resume", "--root", self.root, "--handle", "lead"],
                       env=self.env, capture_output=True, check=True)
        self.observe()

    def launch_dates(self):
        brief = self.root / "dates.brief.md"
        brief.write_text(self.quality("brief", "--task", "dates"))
        self.ok("reserve", "--task", "dates")
        self.send_assignment("dates", "T-dates", "--handle-kind", "thread", "--brief", brief, "--route", "transfer",
                             "--collect", "report")
        self.observe(WORKER)
        self.ok("inspect", "--task", "dates", "--state", "working")

    def check(self):
        done = self.run_cli("continuation-check")
        return done.returncode, json.loads(done.stdout)

    def test_a_narrow_decision_cannot_account_for_a_broad_criterion(self):
        self.begin()
        narrow = ("review-decisions", "--impact", "The calendar settles it", "--area", "R1", "decision", self.ident,
                  "--area", "R2", "decision", self.ident)
        why = self.refused(*narrow)
        self.assertIn("R1", why)
        self.assertIn("outcomes", why)

    def test_one_blocked_topic_cannot_cover_two_criteria(self):
        self.begin(outcomes=[outcome("Pick a calendar", "R1", "R2", after=[self.ident])])
        self.launch_dates()
        self.assertIn("R1", self.refused("review-decisions", "--impact", "Wait for calendar",
                                         "--area", "R1", "decision", self.ident, "--area", "R2", "decision", self.ident))
        self.assertEqual(self.check()[1]["verdict"], "continue")

    def test_a_conditional_topic_cannot_count_the_same_decision_twice(self):
        source = self.decide("add", "--question", "Which edition?", *FIELDS).split()[0]
        self.decide("shown", source, "--where", "reply 2")
        self.begin(outcomes=[outcome("Pick one date", "R1", "R2", tasks=["dates"])],
                   decisionRoutes=[{"topic": "Conversion", "after": [self.ident]},
                                   {"topic": "Calendar", "after": [self.ident]},
                                   {"topic": "Citation", "after": [self.ident, source]}])
        self.launch_dates()
        review = ("review-decisions", "--impact", "Wait for calendar", "--area", "R1")
        for kind, detail in (("decision", self.ident), ("conditional", "Conversion")):
            with self.subTest(kind=kind):
                why = self.refused(*review, kind, detail, "--area", "R2", "conditional", "Calendar")
                self.assertIn("R1, R2", why)
                self.assertEqual(self.check()[1]["verdict"], "continue")
        self.ok(*review, "decision", self.ident, "--area", "R2", "conditional", "Citation")
        self.assertEqual(self.check()[1]["verdict"], "awaiting_event")

    def test_independent_design_dependencies_allow_a_wait(self):
        self.begin(outcomes=[outcome("Calendar determines date conversion", "R1", after=[self.ident]),
                             outcome("Calendar determines which source edition to cite", "R2", after=[self.ident])])
        self.ok("review-decisions", "--impact", "Conversion and edition both need the calendar",
                "--area", "R1", "decision", self.ident, "--area", "R2", "decision", self.ident)
        self.launch_dates()
        self.assertEqual(self.check()[1]["verdict"], "awaiting_event")

    def test_retiring_the_first_criterion_does_not_renumber_the_second(self):
        self.begin()
        self.decide("answer", self.ident, "--source", "owner", "--where", "owner message", "--ruling", "Drop R1")
        self.link_answer(self.ident, criterion="R1")
        self.quality("amend", "--decision", self.ident, "--criterion", "R1", "--retire")
        for ref in ("R1", "R2"):
            self.plan(self.dates, self.review, repoUrl=None, baseBranch=None, acceptanceCriteria=self.criteria[1:],
                      decisionIds=[self.ident], outcomes=[outcome("Cite sources", ref, tasks=["dates"])])
            if ref == "R1":
                self.assertIn("R1", self.refused("check"))
                self.assertIn("R1", self.refused("sync", seen=False))
            else:
                self.ok("check")
                self.ok("sync", seen=False)
                self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], ["R2"])

    def test_a_narrow_decision_recorded_before_a_reset_does_not_clear_the_wait(self):
        self.begin(outcomes=[outcome("Pick a calendar", "R1", "R2", after=[self.ident])])
        self.ok("review-decisions", "--impact", "Both dates reviewed", "--area", "R1", "settled", "One source only here",
                "--area", "R2", "settled", "Each date already cites")
        self.launch_dates()
        self.assertEqual(self.check()[1]["verdict"], "awaiting_event")
        # An earlier recorder accepted one narrow card for both broad criteria; a fresh process reads what it saved.
        state = json.loads((self.workspace / "state.json").read_text())
        state["run"]["decisionReview"]["coverage"] = {key: {"kind": "decision", "detail": self.ident}
                                                      for key in ("R1", "R2")}
        (self.workspace / "state.json").write_text(json.dumps(state))
        self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], ["R1", "R2"])
        code, report = self.check()
        self.assertEqual((code, report["verdict"]), (1, "continue"))
        self.assertIn("decision planning needs review", [item["what"] for item in report["refusals"]])

    def test_a_breakdown_lets_a_decision_serve_its_part_and_waits_legitimately(self):
        self.begin(outcomes=[outcome("Pick one date", "R1", "R2", tasks=["dates", "review"])])
        self.assertIn("R2", self.refused("review-decisions", "--impact", "Pick one calendar",
                                         "--area", "R1", "decision", self.ident, "--area", "R2", "decision", self.ident))
        self.ok("review-decisions", "--impact", "The calendar fixes one part", "--area", "R1", "decision", self.ident,
                "--area", "R2", "settled", "The reconciled date carries its source")
        self.launch_dates()
        code, report = self.check()
        self.assertEqual((code, report["verdict"]), (0, "awaiting_event"))

    def finish_both(self):
        """Run dates and its review to success, archive both workers and check each criterion; return the result."""
        self.launch_dates()
        result = self.root / "dates.md"
        result.write_text("## Status\nsuccess\n## Branch\n(no branch)\n## Verification\nunit-test-verified\nFindings: []\n")
        self.ok("complete", "--task", "dates", "--result", "finished", "--handoff", result, "--attempt", "1",
                "--handle-id", "T-dates")
        brief = self.root / "review.brief.md"
        brief.write_text(self.quality("brief", "--task", "review"))
        self.ok("reserve", "--task", "review")
        self.send_assignment("review", "T-review", "--handle-kind", "thread", "--brief", brief, "--route", "transfer",
                             "--collect", "wait")
        workers = [{**WORKER, "state": "idle"}, {**WORKER, "handle": "T-review", "state": "idle"}]
        self.observe(*workers)
        report = self.root / "review.md"
        report.write_text("## Verification\nunit-test-verified\n## Target\ndates\nFindings: []\n")
        self.ok("complete", "--task", "review", "--result", "finished", "--handoff", report, "--attempt", "1",
                "--handle-id", "T-review")
        self.permission("msg-1", "archive", "T-*")
        self.write("grant", "--principal", "owner", "--action", "archive", "--target", "T-*",
                   "--source-channel", "owner-direct", "--source-ref", "msg-1", "--authenticated")
        for worker in workers:
            op = self.write("effect", "--intend", "archive", "--target", worker["handle"])["operation"]["id"]
            self.write("effect", "--check", op)
            worker["archived"] = True
            self.observe(*workers)
            self.write("effect", "--settle", op, "--outcome", "done", "--evidence", "host list")
        self.decide("answer", self.ident, "--source", "owner", "--where", "owner message", "--ruling", "Gregorian")
        self.link_answer(self.ident, "design")
        self.ok("review-decisions", "--impact", "Both dates reviewed", "--area", "R1", "decision", self.ident,
                "--area", "R2", "settled", "The reconciled date carries its source")
        for criterion in ("R1", "R2"):
            self.quality("check", "--criterion", criterion, "--reviewer", "T-review", "--outcome", "pass",
                         "--method", "compare sources", "--expected", "one cited date", "--observed", "one cited date",
                         "--result-file", result)
        return self.ok("next")

    def test_the_goal_is_accepted_once_every_outcome_is_done(self):
        self.begin(outcomes=[outcome("Pick one date", "R1", "R2", tasks=["dates", "review"])])
        out = self.finish_both()
        self.assertEqual([o["horizon"] for o in out["planning"]["outcomes"]], ["done"])
        self.assertTrue(out["goalAccepted"])

    def test_the_goal_is_not_accepted_while_an_outcome_remains(self):
        self.begin(outcomes=[outcome("Pick one date", "R1", "R2", tasks=["dates", "review"]),
                             outcome("Publish the date", "R1", after=["dates"])])
        out = self.finish_both()
        self.assertEqual(out["planning"]["outcomes"][1]["state"], "unplanned")
        self.assertFalse(out["planning"]["acceptsGoal"])
        self.assertFalse(out["goalAccepted"])
        self.assertEqual(self.check()[0], 1)


if __name__ == "__main__":
    unittest.main()
