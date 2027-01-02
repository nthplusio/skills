"""No run starts on a goal its owner has not approved, and what they approved reaches the workers."""

import json
import subprocess
import sys

from test_acceptance import GoalRuns
from test_claude_messages import SESSION, ClaudeSession
from test_intake import AmpFixture
from test_run import SCRIPT, Workspace, ago, goal_file, task

GOAL = SCRIPT.with_name("goal.py")


class Approval(Workspace):
    def goal(self):
        return json.loads((self.workspace / "goal.json").read_text())

    def not_started(self, reason):
        self.assertIn(reason, self.refused("init"))
        self.assertFalse((self.workspace / "state.json").exists())
        self.assertFalse(list(self.workspace.parent.glob("goals/*.json")))

    def test_a_new_goal_without_a_current_approval_starts_nothing(self):
        self.plan(task("a"))
        approved = self.goal()
        (self.workspace / "goal.json").unlink()
        self.not_started("load defining-goals")
        for change, reason in (({"approval": None}, "has not approved it"), ({"shown": None}, "has not been shown"),
                               ({"story": "A different one."}, "changed after the owner saw it"),
                               ({"approval": {**approved["approval"], "words": approved["approval"]["words"] + " but skip the docs"}},
                                "has not approved it")):
            with self.subTest(reason=reason):
                (self.workspace / "goal.json").write_text(json.dumps({**approved, **change}))
                self.not_started(reason)
        (self.workspace / "goal.json").write_text(json.dumps(approved))
        started = self.ok("init")
        self.assertEqual((started["approval"]["code"], started["approval"]["verifiedBy"]), (goal_file.code(approved), None))

    def test_the_plan_cannot_drift_from_what_was_approved(self):
        approved_plan = {"acceptanceCriteria": ["it works", "it is fast"], "decisionAreas": ["Colour"]}
        self.plan(task("a"), **approved_plan)
        goal = self.goal()
        for change, reason in (({"acceptanceCriteria": ["it works"]}, "plan.acceptanceCriteria differs"),
                               ({"acceptanceCriteria": ["it works", "it is fast", "it is red"]}, "plan.acceptanceCriteria differs"),
                               ({"goal": "Ship something else"}, "plan.goal differs"), ({"decisionAreas": []}, "Colour")):
            with self.subTest(change=change):
                self.plan(task("a"), **{**approved_plan, **change})
                (self.workspace / "goal.json").write_text(json.dumps(goal))
                self.not_started(reason)

    def test_a_continuation_and_a_second_level_lead_need_no_new_approval(self):
        self.plan(task("a"))
        goal = self.ok("init")["goal"]
        for slug, writer, flags in (("next", "lead", ("--goal", goal)), ("slice", "sublead", ("--depth", 2))):
            self.workspace = self.workspace.parent / slug
            self.workspace.mkdir()
            self.plan(task("a"), rootSlug=slug)
            (self.workspace / "goal.json").unlink()
            self.assertIsNone(self.ok("init", *flags, writer=writer)["approval"])


class Limits(GoalRuns):
    def test_what_the_owner_ruled_out_reaches_the_lead_and_every_brief(self):
        self.plan(self.research, self.review, repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        path = self.workspace / "goal.json"
        goal = {**json.loads(path.read_text()), "excludes": ["Correcting the source documents"], "stopRules": ["Two sources stay unreadable"]}
        goal["shown"]["code"] = goal_file.code(goal)
        goal["approval"]["words"] = goal_file.approval_line(goal)
        path.write_text(json.dumps(goal))
        self.ok("init")
        path.unlink()  # The goal record keeps what was approved.
        self.assertEqual(self.ok("next")["goalLimits"],
                         {"excludes": ["Correcting the source documents"], "stopRules": ["Two sources stay unreadable"]})
        brief = self.quality("brief", "--task", self.research["name"])
        self.assertIn("- Not part of this goal: Correcting the source documents", brief.stdout, brief.stderr)


class Proof(GoalRuns):
    def test_the_proof_the_owner_approved_reaches_the_worker_and_the_check(self):
        self.plan(self.research, self.review, repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Save shows a message", "Nothing else changes"])
        path = self.workspace / "goal.json"
        goal = json.loads(path.read_text())
        goal["criteria"][0]["proof"], goal["criteria"][1]["proof"] = "Click Save\nin a browser", "Compare the files"
        goal["shown"]["code"] = goal_file.code(goal)
        goal["approval"]["words"] = goal_file.approval_line(goal)
        path.write_text(json.dumps(goal))
        first = self.ok("init")["goal"]
        path.unlink()
        expected = ("- R1: Save shows a message\n  - Proof the owner approved: Click Save in a browser\n"
                    "- R2: Nothing else changes\n  - Proof the owner approved: Compare the files\n")
        for name in ("dates", "review"):
            self.assertIn(expected, self.quality("brief", "--task", name).stdout)
        # A later run of the same goal has no goal file of its own.
        self.use("later")
        self.plan(self.research, self.review, rootSlug="later", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Save shows a message", "Nothing else changes"])
        (self.workspace / "goal.json").unlink()
        self.ok("init", "--goal", first)
        self.assertIn(expected, self.quality("brief", "--task", "review").stdout)


class Evidence(GoalRuns):
    """A pass counts only when its evidence is as strong as the owner, or the plan, asked for."""

    def start(self, *levels, research=None, **top):
        criteria = [f"Result {n}" for n, _ in enumerate(levels, 1)]
        self.plan({**self.research, **(research or {})}, self.review, repoUrl=None, baseBranch=None,
                  acceptanceCriteria=criteria, **top)
        path = self.workspace / "goal.json"
        goal = json.loads(path.read_text())
        for item, level in zip(goal["criteria"], levels):
            item["evidence"] = level
        goal["shown"]["code"] = goal_file.code(goal)
        goal["approval"]["words"] = goal_file.approval_line(goal)
        path.write_text(json.dumps(goal))
        self.ok("init")
        self.enter()
        self.observe()
        self.attempt("dates")

    def verdict(self, label):
        """The next attempt of the final check, reporting this label."""
        real = self.ok

        def ok(command, *args, **kwargs):
            if command == "complete":
                report = args[args.index("--handoff") + 1]
                report.write_text(report.read_text().replace("unit-test-verified", label))
            return real(command, *args, **kwargs)
        self.ok = ok
        try:
            self.attempt("review")
        finally:
            self.ok = real
        return self.row("review")["resultStatus"]

    def record(self, *criteria):
        return self.quality("check", "--criterion", *criteria, "--reviewer", self.handles()[-1], "--outcome", "pass",
                            "--method", "tried it", "--expected", "a result", "--observed", "a result", "--receipt", "the app",
                            "--observed-at", ago(0), "--fresh-until", "2999-01-01T00:00:00+00:00")

    def test_a_goal_the_owner_wants_used_is_not_accepted_on_a_type_check_or_a_test(self):
        self.start("tested", "used")
        self.assertIn("Evidence this check needs: dates, R1 need unit-test-verified; R2 needs live-ui-verified.",
                      self.quality("brief", "--task", "review").stdout)
        for label in ("type-check-only", "unit-test-verified"):
            self.assertEqual(self.verdict(label), "blocked")
            self.assertIn("passing evidence needs", self.record("R1", "R2").stderr)
            view = self.ok("next")
            self.assertFalse(view["goalAccepted"])
            self.assertEqual([r["task"] for r in view["retry"]], ["review"])  # the check runs again, not the work
        self.assertEqual(self.verdict("live-ui-verified"), "success")
        self.assertEqual(self.record("R1", "R2").returncode, 0)

    def test_a_type_check_passes_only_what_was_approved_that_way(self):
        self.start("built")
        self.assertEqual(self.verdict("type-check-only"), "success")
        self.assertEqual(self.record("R1").returncode, 0)

    def test_a_task_can_ask_for_more_than_the_goal_does(self):
        self.start("tested", research={"evidence": "used"})
        self.assertEqual(self.verdict("unit-test-verified"), "blocked")

    def test_a_check_of_part_of_the_run_cannot_pass_a_criterion_with_weaker_evidence(self):
        self.start("used")
        other = {**self.research, "name": "copy", "scopedGoal": "Write the copy", "seatReason": "Tone needs judgment",
                 "acceptance": ["The copy reads well"]}
        self.plan(self.research, other, self.review, repoUrl=None, baseBranch=None, acceptanceCriteria=["Result 1"])
        self.ok("sync", seen=False)
        self.quality("freeze").check_returncode()
        self.assertEqual(self.verdict("unit-test-verified"), "success")
        self.assertIn("R1 needs live-ui-verified", self.record("R1").stderr)


class HostApproval:
    """A host whose lead conversation the recorder can read: the file's own claim of an approval is not enough."""

    reads_approval = True

    def shown(self):
        self.use("second")
        self.plan(self.research, self.review, rootSlug="second", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        path = self.workspace / "goal.json"
        out = subprocess.run([sys.executable, "-B", GOAL, "page", path], capture_output=True, text=True, check=True).stdout
        line = goal_file.approval_line(json.loads(path.read_text()))
        self.assertIn(f"`{line}`", out)
        subprocess.run([sys.executable, "-B", GOAL, "approve", path, "--words", line, "--where", "claimed"],
                       capture_output=True, check=True)
        return line

    def refused_start(self):
        self.assertIn("no message from the owner", self.refused("init"))


class AmpApproval(HostApproval, AmpFixture):
    reads_approval = False  # until setUp has started the first run

    def reply(self, words, key="M-yes", **fields):
        return {**self.message, "protocolMessageID": key, "createdAt": ago(0), "content": [{"type": "text", "text": words}], **fields}

    def test_only_the_owners_own_line_since_the_page_was_shown_starts_the_run(self):
        self.reads_approval = True
        before = ago(1)
        line = self.shown()
        for name, message in {"nothing": self.message, "condition": self.reply(line + " but skip the docs"),
                              "early": self.reply(line, createdAt=before),
                              "relayed": self.reply(line, meta={"fromUserID": "owner", "fromExecutorThreadID": "T-1"}),
                              "someone else": self.reply(line, meta={"fromWebOrApp": True, "fromUserID": "guest"}),
                              "assistant": self.reply(line, role="assistant")}.items():
            with self.subTest(name):
                self.publish(message)
                self.refused_start()
        self.publish(self.reply(line))
        started = self.ok("init")["approval"]
        self.assertEqual((started["source"], started["verifiedBy"]), ("M-yes", "Amp"))


class ClaudeApproval(HostApproval, ClaudeSession):
    reads_approval = False

    def test_only_a_line_the_person_typed_starts_the_run(self):
        self.reads_approval = True
        line = self.shown()
        self.say(line, origin={"kind": "agent"}, turnOrigin="agent")
        self.refused_start()
        ref = self.say(line)
        started = json.loads(self.run_cli("init", writer=SESSION).stdout)
        self.assertEqual((started["approval"]["source"], started["approval"]["verifiedBy"]), (ref, "Claude Code"))
