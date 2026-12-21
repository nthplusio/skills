"""A reservation can need accounting even when permission to start has ended."""

import json
from pathlib import Path

from test_acceptance import GoalRuns, WORKER
import test_denials
import test_intake
import test_operations
from test_run import task


class ReservationReceipts(GoalRuns):
    inventory = test_operations.Operations.inventory
    grant = test_operations.Operations.grant
    deny = test_denials.LaunchDenials.deny
    revoke = test_denials.LaunchDenials.revoke
    write = test_intake.Intake.write
    record = test_intake.Intake.record

    def entry(self):
        return self.ok("reconcile", "--entry", "--writer", "lead")

    def checked(self, *others):
        self.start(task("build"), *others)
        self.entry()
        self.inventory()
        self.grant("allow", "launch", "build")
        self.intent = ("effect", "--intend", "launch", "--target", "build")
        self.op = self.write(*self.intent)["operation"]["id"]
        checked = self.write("effect", "--check", self.op)["operation"]
        self.worker = {"handle": "T-build", "state": "working", "title": checked["title"], "archived": False}
        self.call = ("dispatch", "--task", "build", "--handle-id", "T-build")

    def settle(self, outcome="done", reject=False):
        return self.write("effect", "--settle", self.op, "--outcome", outcome, "--evidence", "host receipt", reject=reject)

    def published_advice(self, name):
        paths = self.ok("report")
        rows = json.loads(Path(paths["status"]).read_text())["tasks"]
        return next(r["next_action"] for r in rows if r["id"] == name), Path(paths["report"]).read_text()

    def ordinary(self):
        self.start(task("build"), task("other"))
        self.entry()
        self.inventory()
        test_operations.Operations.ceiling(self, 1, 1)
        title = self.ok("reserve", "--task", "build")["title"]
        self.worker = {"handle": "T-build", "state": "working", "title": title, "archived": False}
        self.call = ("dispatch", "--task", "build", "--handle-id", "T-build")

    def assert_accounting_only(self, name, observation):
        handle = self.worker["handle"]
        view = self.ok("next")
        self.assertFalse(view["launchable"])
        reason = view["preflight"][name]["fresh"]
        self.assertEqual((reason["kind"], reason["handle"]), ("launch-receipt", handle))
        action, = [a for a in self.ok("reconcile")["actions"] if a.get("task") == name]
        self.assertEqual((action["do"], action["handle"]), ("dispatch", handle))
        for advice in (view["notices"], view["actions"], view["doNow"], self.verdict(), *self.published_advice(name)):
            self.assertIn(reason["message"], str(advice))
            self.assertNotIn("dispatch --prepare", str(advice))
        self.refused("adopt", "--handle-id", handle, "--note", "Possibly unused")
        self.refused(*self.call, "--prepare")
        self.refused("dispatch", "--task", name, "--handle-id", "T-other")
        self.ok(*self.call)
        self.refused(*self.call)
        attempt, = self.row(name)["history"]
        self.assertEqual((attempt["agentId"], attempt["startedAt"]), (handle, observation["at"]))
        self.assertNotIn("send", attempt)
        budget = self.ok("next")["launchBudget"]
        self.assertEqual((budget["used"], budget["reserved"], budget["remaining"]), (1, 0, 0))

    def test_unreserved_start_owns_the_only_slot_before_any_launch_intent(self):
        self.start(task("build"), task("other"))
        self.entry()
        self.inventory()
        test_operations.Operations.ceiling(self, 1, 1)
        title = f"{self.state()['run']['runId']} build a1"
        self.worker = {"handle": "T-build", "title": title, "state": "working", "archived": False}
        self.call = ("dispatch", "--task", "build", "--handle-id", "T-build")
        observation = self.inventory(self.worker)
        view = self.ok("next")
        self.assertEqual(view["launchable"], [])
        self.assertEqual((self.ok("reconcile")["capacity"]["used"], view["launchBudget"]["reserved"]), (1, 1))
        self.refused("reserve", "--task", "build")
        self.grant("allow", "launch", "build")
        self.write("effect", "--intend", "launch", "--target", "build", reject=True)
        self.deny("build")
        self.entry()
        self.inventory()
        self.refused("release", "--task", "build")
        self.assertIn("ceiling", self.refused("dispatch", "--task", "other", "--handle-id", "T-other"))
        self.assert_accounting_only("build", observation)

    def test_delayed_listing_captured_before_reservation_blocks_the_unchecked_intent(self):
        self.start(task("build"))
        self.entry()
        captured = self.inventory()["at"]
        title = self.ok("reserve", "--task", "build")["title"]
        self.op = test_operations.Operations.launch_intent(self, "build")
        worker = {"handle": "T-build", "title": title, "state": "working", "archived": False}
        observation = self.inventory(worker, observedAt=captured)
        self.inventory()
        self.write("effect", "--check", self.op, reject=True)
        step, = self.ok("reconcile")["actions"]
        self.assertEqual((step["do"], step["op"], step["outcome"]), ("settle", self.op, "failed"))
        self.settle("failed")
        self.refused("release", "--task", "build")
        self.dispatch("build")
        self.assertEqual(self.row("build")["history"][0]["startedAt"], observation["at"])

    def test_sync_and_retry_do_not_forget_workers_seen_before_the_task_became_ready(self):
        self.start(task("other"))
        self.entry()
        title = f"{self.state()['run']['runId']} build"
        first = {"handle": "T-build", "title": f"{title} a1", "state": "working", "archived": False}
        self.inventory(first)
        self.inventory()
        self.plan(task("build"), task("other"))
        self.ok("sync", seen=False)
        self.refused("reserve", "--task", "build")
        self.dispatch("build")
        self.inventory({**first, "handle": "T-next", "title": f"{title} a2"})
        self.inventory()
        self.ok("complete", "--task", "build", "--result", "error")
        self.refused("reserve", "--task", "build")
        self.ok("dispatch", "--task", "build", "--handle-id", "T-next")
        self.assertEqual([a["agentId"] for a in self.row("build")["history"]], ["T-build", "T-next"])

    def test_seated_start_before_reservation_blocks_a_pending_check_and_survives_pause(self):
        self.start(self.research)
        self.enter()
        self.inventory()
        test_operations.Operations.ceiling(self, 1, 1)
        brief = self.root / "work.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        self.call = ("dispatch", "--task", "dates", "--handle-id", "T-one", "--brief", brief,
                     "--route", "transfer", "--collect", "wait")
        self.op = test_operations.Operations.launch_intent(self, "dates")
        title = f"{self.state()['run']['runId']} dates a1"
        self.worker = {**WORKER, "handle": "T-one", "title": title, "state": "working", "archived": False,
                       "routes": ["transfer"], "collect": ["wait"]}
        observation = self.inventory(self.worker)
        self.inventory({**self.worker, "state": "idle", "archived": True})
        self.write("effect", "--check", self.op, reject=True)
        self.settle("failed")
        self.refused("reserve", "--task", "dates")
        self.original("hold", "pause", "Wait", release="Owner says go")
        self.record("pause", "hold", "Wait", "--scope", "goal")
        self.refused("release", "--task", "dates", "--evidence", "No reservation")
        self.assert_accounting_only("dates", observation)

    def assert_settle_then_dispatch(self, name, observation):
        self.settle("absent", reject=True)
        self.refused("release", "--task", name)
        self.refused(*self.call)
        step, = [a for a in self.ok("reconcile")["actions"] if a.get("op") == self.op]
        self.assertEqual((step["do"], step["outcome"], step["evidence"]), ("settle", "done", observation["id"]))
        view = self.ok("next")
        for advice in (view["notices"], view["doNow"], view["actions"], self.verdict(), *self.published_advice(name)):
            self.assertIn(f"--settle {self.op} --outcome done", str(advice))
            self.assertNotIn("dispatch --prepare", str(advice))
        self.write("effect", "--settle", step["op"], "--outcome", step["outcome"], "--evidence", step["evidence"])
        self.assert_accounting_only(name, observation)

    def test_checked_worker_finishes_before_settlement_and_disappears_after_restart(self):
        self.checked(task("other"))
        test_operations.Operations.ceiling(self, 1, 1)
        observation = self.inventory(self.worker)
        self.inventory({**self.worker, "state": "idle"})
        self.deny("build")
        self.entry()
        self.inventory()
        self.assertIn("ceiling", self.refused("reserve", "--task", "other"))
        self.assert_settle_then_dispatch("build", observation)

    def test_checked_idle_worker_can_be_settled_without_a_later_hold(self):
        self.checked()
        observation = self.inventory(self.worker)
        self.inventory({**self.worker, "state": "idle"})
        self.settle()
        self.ok(*self.call)
        self.assertEqual(self.row("build")["history"][0]["startedAt"], observation["at"])

    def test_checked_seated_worker_archived_before_the_pause_can_be_recorded(self):
        test_operations.Operations.assignment(self)
        test_operations.Operations.ceiling(self, 1, 1)
        self.op = test_operations.Operations.launch_intent(self, "dates")
        self.write("effect", "--check", self.op)
        observation = self.inventory({**self.worker, "state": "working"})
        self.inventory({**self.worker, "archived": True})
        self.original("hold", "pause", "Wait", release="Owner says go")
        self.record("pause", "hold", "Wait", "--scope", "goal")
        self.assert_settle_then_dispatch("dates", observation)

    def test_ordinary_start_prevents_a_second_check_even_with_an_earlier_intent(self):
        self.ordinary()
        op = test_operations.Operations.launch_intent(self, "build")
        self.inventory(self.worker)
        advice = self.ok("next")["preflight"]["build"]["fresh"]["message"]
        self.assertIn(op, advice)
        self.assertIn(advice, self.write("effect", "--check", op, reject=True))
        self.write("effect", "--settle", op, "--outcome", "failed", "--evidence", "never checked")
        self.write("effect", "--intend", "launch", "--target", "build", reject=True)
        self.ok(*self.call)

    def test_denied_ordinary_start_keeps_the_only_slot_through_restart(self):
        self.ordinary()
        observation = self.inventory(self.worker)
        self.deny("build")
        self.refused("release", "--task", "build")
        self.entry()
        self.refused("release", "--task", "build")
        self.assertIn("ceiling", self.refused("reserve", "--task", "other"))
        self.assert_accounting_only("build", observation)
        self.assertIn("ceiling", self.refused("dispatch", "--task", "other", "--handle-id", "T-other"))

    def test_pause_does_not_erase_an_ordinary_start_or_free_its_slot(self):
        self.ordinary()
        observation = self.inventory(self.worker)
        self.original("hold", "pause", "Wait", release="Owner says go")
        self.record("pause", "hold", "Wait", "--scope", "goal")
        self.refused("release", "--task", "build", "--evidence", "No send on record")
        self.inventory()
        self.refused("release", "--task", "build")
        self.assert_accounting_only("build", observation)

    def test_seated_work_already_under_way_is_not_an_unused_acknowledgement(self):
        test_operations.Operations.assignment(self)
        self.worker["state"] = "working"
        observation = self.inventory({**self.worker, "routes": []})
        self.assertEqual(self.ok("next")["preflight"]["dates"]["fresh"]["kind"], "launch-disputed")
        self.refused(*self.call)
        self.inventory(self.worker)
        self.refused(*self.call, "--prepare")
        self.assertNotIn("send", self.row("dates")["reserved"])
        self.grant("allow", "launch", "dates")
        self.write("effect", "--intend", "launch", "--target", "dates", reject=True)
        self.inventory({**self.worker, "state": "idle"})
        self.refused(*self.call, "--prepare")
        self.deny("dates")
        test_operations.Operations.ceiling(self, 1, 0)
        self.refused("release", "--task", "dates", "--evidence", "Looks idle")
        self.refused(*self.call, "--route", "shared")
        self.assertIn("Do not send", self.refused(*self.call, "--brief", self.brief("dates")))
        self.assert_accounting_only("dates", observation)

    def test_checked_seated_start_cannot_be_settled_as_absent(self):
        test_operations.Operations.assignment(self)
        self.op = test_operations.Operations.launch_intent(self, "dates")
        self.write("effect", "--check", self.op)
        self.inventory({**self.worker, "state": "working"})
        self.deny("dates")
        self.settle("absent", reject=True)
        self.settle()
        self.refused(*self.call, "--prepare")
        self.ok(*self.call)
        self.assertEqual(self.row("dates")["attempts"], 1)

    def test_a_prepared_send_still_requires_its_exact_delivery_after_a_start(self):
        test_operations.Operations.assignment(self)
        self.inventory(self.worker)
        send = self.ok(*self.call, "--prepare")["send"]
        self.inventory({**self.worker, "state": "working"})
        self.deny("dates")
        self.refused(*self.call)
        self.refused("release", "--task", "dates", "--evidence", "No receipt")
        self.inventory({**self.worker, "delivery": {"id": send["id"], "state": "absent"}})
        self.refused("release", "--task", "dates", "--evidence", "Conflicting receipt")
        self.inventory({**self.worker, "state": "working", "delivery": {"id": send["id"], "state": "received"}})
        self.inventory()
        self.ok(*self.call)
        self.assertEqual(self.row("dates")["attempts"], 1)

    def test_partial_ordinary_start_requires_a_complete_listing_before_accounting(self):
        self.ordinary()
        path = self.root / "partial.json"
        path.write_text(json.dumps([self.worker]))
        self.write("observe", "--source", "host", "--file", path, "--partial")
        self.refused("release", "--task", "build")
        self.refused(*self.call)
        self.inventory(self.worker)
        self.use("sibling")
        self.start(task("sibling"), rootSlug="sibling")
        self.refused("dispatch", "--task", "sibling", "--handle-id", "T-build")
        self.use("demo")
        self.plan(task("other"))
        self.assertIn("reconcile", self.refused("sync", seen=False))
        self.plan(task("build"), task("other"))
        self.ok(*self.call)

    def test_ambiguous_ordinary_start_protects_the_slot_and_original_handle(self):
        self.ordinary()
        other = {**self.worker, "handle": "T-other"}
        self.inventory(self.worker)
        self.inventory(self.worker, other)
        self.refused("release", "--task", "build")
        self.refused(*self.call)
        self.inventory(other)
        self.refused("dispatch", "--task", "build", "--handle-id", "T-other")
        self.assertFalse(any(a["do"] in ("dispatch", "release") for a in self.ok("reconcile")["actions"]))
        self.inventory(self.worker)
        self.ok(*self.call)

    def test_confirmed_launch_before_a_denial_survives_restart_and_counts_once(self):
        self.checked()
        observation = self.inventory(self.worker)
        self.settle()
        self.deny("build")
        self.entry()
        self.refused("release", "--task", "build")
        self.refused("dispatch", "--task", "build", "--handle-id", "T-other")
        self.refused("reserve", "--task", "build")
        self.write("effect", "--check", self.op, reject=True)
        self.assertEqual(self.row("build")["attempts"], 0)
        view = self.ok("next")
        self.assertEqual(view["launchable"], [])
        for advice in (view["notices"][0], view["doNow"][0], self.verdict()["next"]["do"]):
            self.assertIn("T-build", advice)
            self.assertIn("dispatch", advice)
            self.assertIn("Do not", advice)
            self.assertNotIn("release", advice)
        action, = self.ok("reconcile")["actions"]
        self.assertEqual((action["do"], action["handle"]), ("dispatch", "T-build"))
        for advice in self.published_advice("build"):
            self.assertIn(view["doNow"][0], advice)
        self.ok(*self.call)
        self.refused(*self.call)
        self.assertFalse(self.ok("next")["reserved"])
        attempt, = self.row("build")["history"]
        self.assertEqual((attempt["agentId"], attempt["startedAt"]), ("T-build", observation["at"]))
        self.assertEqual(self.row("build")["attempts"], 1)

    def test_confirmed_worker_cannot_be_adopted_or_reassigned_before_accounting(self):
        self.checked(task("other"))
        self.inventory(self.worker)
        self.settle()
        self.deny("build")
        self.refused("adopt", "--handle-id", "T-build", "--note", "Unrecorded worker")
        self.refused("dispatch", "--task", "other", "--handle-id", "T-build")
        self.use("sibling")
        self.start(task("sibling"), rootSlug="sibling")
        self.refused("dispatch", "--task", "sibling", "--handle-id", "T-build")
        self.use("demo")
        self.ok(*self.call)
        self.dispatch("other")

    def test_only_one_observed_working_handle_can_be_recorded_even_without_a_hold(self):
        self.checked()
        other = {**self.worker, "handle": "T-other"}
        for listing in ([], [{**self.worker, "title": "other"}], [{**self.worker, "state": "idle"}],
                        [{**self.worker, "archived": True}], [self.worker, other], [{**self.worker, "handle": "lead"}]):
            self.inventory(*listing)
            self.settle(reject=True)
            self.refused(*self.call)
        self.inventory(self.worker)
        self.settle("absent", reject=True)
        self.entry()
        self.settle(reject=True)
        self.refused("release", "--task", "build")
        self.inventory(self.worker)
        self.settle()
        self.assertTrue(self.write(*self.intent)["duplicate"])
        self.inventory(other)
        self.refused("dispatch", "--task", "build", "--handle-id", "T-other")
        self.inventory(self.worker, other)
        self.entry()
        self.refused(*self.call)
        self.assertFalse(any(a["do"] == "dispatch" for a in self.ok("reconcile")["actions"]))
        self.inventory(self.worker)
        self.ok(*self.call)

    def test_later_attempt_does_not_inherit_the_first_receipt_or_lose_its_own_check(self):
        self.checked()
        self.inventory(self.worker)
        self.settle()
        self.ok(*self.call)
        self.ok("complete", "--task", "build", "--result", "error")
        title = self.ok("reserve", "--task", "build")["title"]
        self.assertNotEqual(title, self.worker["title"])
        denial = self.deny("build")
        self.assertIn(denial, self.refused(*self.call))
        self.revoke(denial)
        retry = self.write(*self.intent)["operation"]["id"]
        self.assertNotEqual(retry, self.op)
        self.assertEqual(self.write("effect", "--check", retry)["operation"]["title"], title)

    def test_absence_releases_an_unseated_slot_without_reusing_the_checked_title(self):
        self.checked()
        self.entry()
        self.inventory()
        self.settle("absent")
        self.ok("release", "--task", "build")
        self.assertEqual(self.row("build")["attempts"], 0)
        title = self.ok("reserve", "--task", "build")["title"]
        self.assertNotEqual(title, self.worker["title"])
        self.deny("build")
        self.inventory(self.worker)
        self.refused(*self.call)
        self.ok("release", "--task", "build")

    def dispute_release(self):
        self.original("hold", "pause", "Wait", release="Owner says go")
        self.record("pause", "hold", "Wait", "--scope", "goal")
        self.original("go", "resume", "Go", pauseRef="hold")
        self.record("resume", "go", "Go", "--scope", "goal", "--pause-ref", "hold")
        self.original("go", "resume", "Keep waiting", pauseRef="hold")
        self.enter()
        self.inventory(self.worker)

    def test_disputed_release_holds_acknowledgement_in_every_view_until_fresh_release(self):
        test_operations.Operations.assignment(self)
        self.dispute_release()
        held = self.ok("next")
        self.assertIn("go", held["pause"]["recovery"])
        self.assertIn("paused", self.refused(*self.call, "--prepare"))
        for advice in (held["notices"], held["doNow"], held["actions"], held["lifecycle"], self.ok("reconcile"),
                       self.verdict(), *self.published_advice("dates")):
            self.assertNotIn("dispatch --prepare", str(advice))
        self.assertEqual(held["preflight"]["dates"]["fresh"]["kind"], "pause")
        self.assertFalse(any(a["wakes"] for a in held["actions"]))
        self.original("fresh", "resume", "Resume now", pauseRef="hold")
        self.record("resume", "fresh", "Resume now", "--scope", "goal", "--pause-ref", "hold")
        self.assertIn("dispatch --prepare", str(self.ok("reconcile")["actions"]))
        self.ok(*self.call, "--prepare")

    def test_unused_seated_launch_is_an_acknowledgement_not_a_task_receipt(self):
        test_operations.Operations.assignment(self)
        self.grant("allow", "launch", "dates")
        intent = ("effect", "--intend", "launch", "--target", "dates")
        self.op = self.write(*intent)["operation"]["id"]
        self.write("effect", "--check", self.op)
        self.inventory(self.worker)
        self.settle()
        denial = self.deny("dates")
        self.assertIn(denial, self.refused(*self.call))
        self.assertIn(denial, self.refused(*self.call, "--prepare"))
        self.assertIn("adopt", self.verdict()["next"]["do"])
        self.ok("adopt", "--handle-id", "T-one", "--note", "Unused acknowledgement")
        self.ok("release", "--task", "dates", "--evidence", "No brief sent")
        self.assertEqual(self.row("dates")["attempts"], 0)
        self.revoke(denial)
        retry = self.write(*intent)["operation"]["id"]
        self.assertNotEqual(retry, self.op)
        self.assertNotEqual(self.write("effect", "--check", retry)["operation"]["title"], self.worker["title"])

    def test_paused_send_requires_inspection_and_allows_only_its_receipt(self):
        test_operations.Operations.assignment(self)
        self.inventory(self.worker)
        send = self.ok(*self.call, "--prepare")["send"]
        self.dispute_release()
        view = self.ok("next")
        for advice in (view["notices"], view["doNow"], view["actions"], self.ok("reconcile")["actions"],
                       *self.published_advice("dates")):
            self.assertIn(send["id"], str(advice))
            self.assertNotIn("dispatch --prepare", str(advice))
        self.refused(*self.call, "--prepare")
        self.refused("release", "--task", "dates", "--evidence", "idle")
        self.inventory({**self.worker, "state": "working", "delivery": {"id": send["id"], "state": "received"}})
        self.ok(*self.call)
        self.assertEqual(self.row("dates")["attempts"], 1)
