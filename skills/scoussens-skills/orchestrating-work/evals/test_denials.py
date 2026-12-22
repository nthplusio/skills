"""An owner can prohibit launch even when a task needs no kickoff rule."""

from datetime import datetime

from test_acceptance import GoalRuns, WORKER
import test_operations
import test_preflight
from test_run import ago, task


OWNER = ("--principal", "owner", "--source-channel", "owner-direct", "--authenticated")


class LaunchDenials(GoalRuns):
    inventory = test_operations.Operations.inventory

    def deny(self, target, ref="stop"):
        self.permission(ref, "launch", target, "deny")
        return self.ok("grant", *OWNER, "--action", "launch", "--target", target, "--deny",
                       "--source-ref", ref, *self.writer())["grant"]["id"]

    def revoke(self, denial):
        self.original("release", "revoke", "Lift the prohibition", grant=denial)
        self.ok("grant", *OWNER, "--revoke", denial, "--source-ref", "release", *self.writer())

    def assert_reservation_held(self, name, denial):
        view = self.ok("next")
        action, = [a for a in view["actions"] if a["type"] == "reservation" and a["subject"] == name]
        self.assertIn(denial, action["do"])
        self.assertIn(action["do"], view["doNow"])
        self.assertEqual(self.verdict()["next"]["do"], action["do"])
        self.assertIn(denial, " ".join(view["notices"]))
        self.assertEqual(view["preflight"][name]["fresh"]["kind"], "authority")
        for advice in (action["do"], *view["notices"], *view["doNow"]):
            self.assertNotIn("dispatch", advice)

    def test_prefix_deny_blocks_new_attempt_and_direct_dispatch_only_for_matching_tasks(self):
        self.start(task("build"), task("docs"))
        self.assertEqual(self.ok("next")["launchable"], ["build", "docs"])
        self.deny("bu*")
        view = self.ok("next")
        self.assertEqual(view["launchable"], ["docs"])
        self.assertEqual(view["preflight"]["build"]["fresh"]["kind"], "authority")
        for command in (("reserve",), ("dispatch", "--handle-id", "T-build")):
            self.assertIn("prohibited launch", self.refused(*command, "--task", "build"))
        self.dispatch("docs")
        self.assertEqual(self.row("docs")["status"], "running")

    def test_expired_denial_restores_default_at_the_exact_deadline(self):
        self.start(task("build"))
        until = ago(-5)
        self.permission("temporary", "launch", "build", "deny", until=until)
        self.ok("grant", *OWNER, "--action", "launch", "--target", "build", "--deny", "--until", until,
                "--source-ref", "temporary", *self.writer())
        self.assertEqual(self.ok("next")["launchable"], [])
        at = datetime.fromisoformat(until)
        _, view, _ = test_preflight.Preflight.command(self, at, "next", self.workspace)
        self.assertEqual(view["launchable"], ["build"])
        code, _, error = test_preflight.Preflight.command(self, at, "reserve", self.workspace, "--task", "build",
                                                         "--writer", "lead", "--seen", view["token"])
        self.assertEqual(code, 0, error)

    def test_existing_unseated_reservation_cannot_bypass_a_later_denial(self):
        self.start(task("build"))
        self.ok("reserve", "--task", "build")
        self.assert_reservation_held("build", self.deny("*"))
        self.assertIn("prohibited launch", self.refused("dispatch", "--task", "build", "--handle-id", "T-build"))
        self.assertEqual(self.row("build")["attempts"], 0)

    def test_reconcile_pending_launch_before_releasing_a_denied_reservation(self):
        self.start(task("build"))
        self.ok("reserve", "--task", "build")
        test_operations.Operations.grant(self, "allow", "launch", "build")
        op = self.ok("effect", "--intend", "launch", "--target", "build", *self.writer())["operation"]["id"]
        denial = self.deny("build")
        self.assertIn(op, self.verdict()["next"]["do"])
        self.assertIn(denial, self.refused("effect", "--check", op, *self.writer()))
        self.ok("effect", "--settle", op, "--outcome", "absent", "--evidence", "host listing", *self.writer())
        self.assert_reservation_held("build", denial)
        self.ok("release", "--task", "build")
        self.assertEqual(self.ok("next")["launchable"], [])

    def test_deny_outweighs_allow_for_reuse_and_fresh_launch_until_revoked(self):
        self.start(self.research)
        self.enter()
        self.ok("adopt", "--handle-id", "T-old", "--note", "Retain the prior finding")
        self.inventory({**WORKER, "handle": "T-old", "archived": False, "routes": ["transfer"], "collect": ["report"]})
        test_operations.Operations.grant(self, "allow", "launch", "dates")
        denial = self.deny("dates")
        view = self.ok("next")
        self.assertFalse(any(a["type"] in ("launch", "reuse") for a in view["actions"]))
        options = view["preflight"]["dates"]
        for reason, route in ((options["fresh"], ()), (options["reuse"]["T-old"], ("--reuse", "T-old"))):
            self.assertEqual(reason["kind"], "authority")
            self.assertIn(denial, self.refused("reserve", "--task", "dates", *route))
        self.assertIn(denial, self.refused("effect", "--intend", "launch", "--target", "dates", *self.writer()))
        self.revoke(denial)
        self.ok("reserve", "--task", "dates", "--reuse", "T-old")
        self.assert_reservation_held("dates", self.deny("dates", "stop-reuse"))

    def test_reserved_send_stops_but_a_delivery_receipt_still_counts(self):
        test_operations.Operations.assignment(self)
        self.inventory(self.worker)
        denial = self.deny("dates")
        self.assert_reservation_held("dates", denial)
        self.assertIn(denial, self.refused(*self.call))
        self.assertIn(denial, self.refused(*self.call, "--prepare"))
        self.assertNotIn("send", self.row("dates")["reserved"])
        report = self.ok("reconcile")
        self.assertNotIn("dispatch --prepare", str(report["actions"]))
        self.assertTrue(any(denial in h["why"] for h in report["holds"]))
        self.revoke(denial)
        self.assertIn("dispatch --prepare", self.verdict()["next"]["do"])
        send = self.ok(*self.call, "--prepare")["send"]
        self.deny("*", "stop-all")
        view = self.ok("next")
        for advice in (view["notices"][0], view["doNow"][0], self.verdict()["next"]["do"]):
            self.assertIn(send["id"], advice)
            self.assertIn("Do not resend", advice)
        self.assertIn(send["id"], self.refused(*self.call, "--prepare"))
        self.inventory({**self.worker, "state": "working", "delivery": {"id": send["id"], "state": "received"}})
        self.ok(*self.call)
        self.assertEqual(self.row("dates")["attempts"], 1)
