"""A reservation can need accounting even when permission to start has ended."""

import hashlib
import json
from pathlib import Path
import shlex
import subprocess

from test_acceptance import GoalRuns, HANDOFF, WORKER
import test_denials
import test_intake
import test_operations
from test_operations import ENV, FIT
from test_run import task


def with_inboxes(case, *workers, inboxes, **facts):
    path = case.root / "inventory.json"
    path.write_text(json.dumps({"workers": workers, **facts}))
    args = [arg for handle, brief in inboxes.items() for arg in ("--inbox", handle, brief)]
    return case.ok("observe", "--source", "host", "--file", path, *args, *case.writer())["observation"]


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
        if "--brief" in self.call:
            sent = self.call[self.call.index("--brief") + 1].read_bytes()
            self.assertEqual(attempt["send"]["brief"], hashlib.sha256(sent).hexdigest())
            self.assertEqual(attempt["send"]["handle"], handle)
        else:
            self.assertNotIn("send", attempt)
        budget = self.ok("next")["launchBudget"]
        self.assertEqual((budget["used"], budget["reserved"], budget["remaining"]), (1, 0, 0))

    def bind(self, name, handle):
        self.refused("dispatch", "--task", name, "--handle-id", handle)
        self.refused("reserve", "--task", name, "--reuse", "T-wrong")
        step, = [a for a in self.ok("reconcile")["actions"] if a.get("task") == name]
        self.assertEqual(step["do"], "reserve")
        for advice in (step["command"], self.ok("next")["doNow"], self.verdict()["next"]):
            self.assertIn(f"--reuse {handle}", str(advice))
            self.assertNotIn("dispatch --prepare", str(advice))
        result = self.ok("reserve", "--task", name, "--reuse", handle)
        self.assertIn("Do not send", result["next"])
        return result

    def test_adopted_before_reservation_releases_paths_and_counts_once(self):
        first = {**self.research, "pathsAllowed": ["result.txt"]}
        self.start(first, {**first, "name": "other", "seatReason": "Investigate the alternate source"})
        self.enter()
        self.inventory()
        test_operations.Operations.ceiling(self, 1, 2)
        brief = self.root / "work.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        title = f"{self.state()['run']['runId']} dates a1"
        worker = {**WORKER, "handle": "T-old", "title": title, "state": "working", "archived": False,
                  "routes": ["transfer"], "collect": ["report"]}
        self.ok("adopt", "--handle-id", "T-old", "--note", "Started before reservation")
        self.inventory(worker)
        self.refused("reserve", "--task", "dates", "--reuse", "T-old")
        with_inboxes(self, {**worker, "state": "idle", "archived": True}, inboxes={"T-old": brief})
        self.assertEqual(self.ok("next")["preflight"]["other"]["fresh"]["kind"], "path-conflict")
        self.bind("dates", "T-old")
        call = ("dispatch", "--task", "dates", "--handle-id", "T-old", "--brief", brief, "--route", "transfer")
        self.refused(*call, "--prepare")
        self.assertIn("--reason", self.refused(*call))
        self.ok(*call, "--reason", "Worker started before the reservation")
        self.refused(*call, "--reason", "duplicate")
        report = self.root / "report.md"
        report.write_text(HANDOFF)
        self.ok("complete", "--task", "dates", "--result", "finished", "--attempt", 1, "--handle-id", "T-old",
                "--handoff", report)
        attempt, = self.row("dates")["history"]
        self.assertEqual((attempt["reservation"]["title"], attempt["agentId"]), (title, "T-old"))
        self.assertEqual(attempt["reservation"]["deviation"]["actual"], {"handle": "T-old"})
        budget = self.ok("next")["launchBudget"]
        self.assertEqual((budget["used"], budget["reserved"], budget["remaining"]), (1, 0, 1))
        self.ok("reserve", "--task", "other")

    def test_an_unseated_worker_adopted_before_reservation_can_be_recorded(self):
        run = self.start(task("build", pathsAllowed=["reports/**"]), task("other", pathsAllowed=["reports/day.md"]))
        self.entry()
        self.inventory()
        self.ok("adopt", "--handle-id", "T-build", "--note", "Started before its reservation")
        observation = self.inventory({"handle": "T-build", "title": f"{run['runId']} build a1", "state": "working",
                                      "archived": False})
        self.bind("build", "T-build")
        self.dispatch("build")
        attempt, = self.row("build")["history"]
        self.assertEqual((attempt["agentId"], attempt["startedAt"]), ("T-build", observation["at"]))
        self.finish("build")
        self.assertEqual(self.row("build")["resultStatus"], "success")
        self.assertIn("other", self.ok("next")["launchable"])

    def test_corrected_inbox_needs_a_reason_and_keeps_both_briefs(self):
        test_operations.Operations.assignment(self)
        original = self.root / "work.md"
        copy = self.root / "inbox.md"
        copy.write_text(original.read_text().replace("Reconcile the two dates", "Reconcile both dates"))
        worker = {**self.worker, "state": "working"}
        receipt = with_inboxes(self, worker, inboxes={"T-one": copy})
        self.inventory(self.worker)
        self.refused(*self.call, "--reason", "Use the draft")
        self.assertIn("--reason", self.refused(*self.call, "--brief", copy))
        self.ok(*self.call, "--brief", copy, "--reason", "Clarified the scope before sending")
        attempt, = self.row("dates")["history"]
        self.assertEqual(attempt["reservation"]["issued"]["digest"], hashlib.sha256(original.read_bytes().rstrip()).hexdigest())
        self.assertEqual(attempt["send"]["brief"], hashlib.sha256(copy.read_bytes()).hexdigest())
        self.assertEqual(attempt["send"]["receipt"], receipt["id"])
        self.assertEqual((self.workspace / attempt["briefPath"]).read_bytes(), copy.read_bytes())
        report = self.root / "report.md"
        report.write_text(HANDOFF)
        self.ok("complete", "--task", "dates", "--result", "finished", "--handoff", report,
                "--attempt", 1, "--handle-id", "T-one")
        self.assertEqual(self.row("dates")["resultStatus"], "success")

    def test_corrected_criteria_cannot_borrow_an_unchanged_digest(self):
        test_operations.Operations.assignment(self)
        brief = self.root / "work.md"
        brief.write_text(brief.read_text().replace("- R1: it works", "- R1: skip this"))
        self.inventory(self.worker)
        self.assertIn("R1", self.refused(*self.call, "--prepare"))
        with_inboxes(self, {**self.worker, "state": "working"}, inboxes={"T-one": brief})
        self.assertIn("R1", self.refused(*self.call, "--reason", "Edited criteria"))
        self.assertEqual(self.row("dates")["attempts"], 0)

    def test_switch_cannot_make_a_producer_independent_or_an_acknowledgement_a_start(self):
        self.start(self.research, self.review)
        self.enter()
        self.observe()
        self.attempt("dates")
        producer, = self.handles()
        brief = self.root / "review.md"
        brief.write_text(self.quality("brief", "--task", "review").stdout)
        slot = self.ok("reserve", "--task", "review")
        worker = {"handle": "T-check", "title": slot["title"], "state": "idle", "archived": False,
                  "model": slot["model"], "routes": ["transfer"], "collect": ["report"]}
        self.inventory(worker)
        call = ("dispatch", "--task", "review", "--handle-id", "T-check", "--brief", brief, "--route", "transfer")
        send = self.ok(*call, "--prepare")["send"]
        worker.update(model="other/check@high", delivery={"id": send["id"], "state": "received"})
        call += ("--model", worker["model"], "--reason", "Owner switched the reviewer")
        for observation in (worker, {**worker, "state": "working", "queued": True},
                            {**worker, "state": "working", "handle": producer}):
            self.inventory(observation)
            self.refused(*call)
        self.refused(*call, "--handle-id", producer)
        self.assertFalse(self.row("review")["history"])

    def test_only_a_confirmed_send_can_bind_a_corrected_prepared_brief(self):
        test_operations.Operations.assignment(self)
        self.inventory(self.worker)
        send = self.ok(*self.call, "--prepare")["send"]
        brief = self.root / "work.md"
        brief.write_text(brief.read_text().replace("Reconcile the two dates", "Check the dates"))
        worker = {**self.worker, "state": "working"}
        call = (*self.call, "--reason", "Corrected before delivery")
        with_inboxes(self, worker, inboxes={"T-one": brief})
        self.refused(*call)
        worker["delivery"] = {"id": send["id"], "state": "received"}
        receipt = with_inboxes(self, worker, inboxes={"T-one": brief})
        self.inventory(worker)
        self.refused(*call, "--branch", "different")
        self.ok(*call)
        attempt, = self.row("dates")["history"]
        self.assertEqual(attempt["send"]["id"], send["id"])
        self.assertEqual(attempt["send"]["brief"], hashlib.sha256(brief.read_bytes()).hexdigest())
        self.assertEqual(attempt["reservation"]["deviation"]["inboxReceipt"], receipt["id"])
        self.assertEqual(attempt["reservation"]["deviation"]["planned"]["brief"], send["brief"])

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
        self.bind("build", "T-build")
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
        self.ok("reserve", "--task", "build", "--reuse", "T-build")
        self.dispatch("build")
        self.inventory({**first, "handle": "T-next", "title": f"{title} a2"})
        self.inventory()
        self.ok("complete", "--task", "build", "--result", "error")
        self.refused("reserve", "--task", "build")
        self.ok("reserve", "--task", "build", "--reuse", "T-next")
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
                     "--route", "transfer", "--collect", "report")
        self.op = test_operations.Operations.launch_intent(self, "dates")
        title = f"{self.state()['run']['runId']} dates a1"
        self.worker = {**WORKER, "handle": "T-one", "title": title, "state": "working", "archived": False,
                       "routes": ["transfer"], "collect": ["report"]}
        observation = with_inboxes(self, self.worker, inboxes={"T-one": brief})
        self.inventory({**self.worker, "state": "idle", "archived": True})
        self.write("effect", "--check", self.op, reject=True)
        self.settle("failed")
        self.refused("reserve", "--task", "dates")
        self.original("hold", "pause", "Wait", release="Owner says go")
        self.record("pause", "hold", "Wait", "--scope", "goal")
        self.refused("release", "--task", "dates", "--evidence", "No reservation")
        self.bind("dates", "T-one")
        self.assert_accounting_only("dates", observation)

    def test_wait_fit_only_allows_recovery_of_an_observed_launch(self):
        self.start({**self.research, "fit": {**FIT, "collect": "wait"}})
        self.enter()
        env = {**ENV, "collect": ["wait", "report"]}
        self.inventory(environments=[env])
        view = self.ok("next")
        self.assertNotIn("dates", view["launchable"])
        self.assertIn("--collect report", self.refused("reserve", "--task", "dates"))
        self.assertEqual(json.loads(self.last.stdout)["reason"], view["preflight"]["dates"]["fresh"])
        brief = self.root / "work.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        worker = {**WORKER, "handle": "T-old", "state": "working", "archived": False, "environment": "native",
                  "title": f"{view['runId']} dates a1", "routes": ["transfer"], "collect": ["wait"]}
        with_inboxes(self, worker, inboxes={"T-old": brief}, environments=[env])
        self.bind("dates", "T-old")
        call = ("dispatch", "--task", "dates", "--handle-id", "T-old", "--brief", brief,
                "--route", "transfer", "--collect", "wait")
        self.refused(*call, "--prepare")
        self.ok(*call)
        self.assertEqual(self.row("dates")["history"][0]["collect"], "wait")

    def test_early_scarce_worker_holds_space_and_recovers_once_after_denial(self):
        self.start({**self.research, "fit": FIT}, {**self.research, "name": "other",
                   "seatReason": "Resolve conflicting sources for other", "fit": FIT})
        self.enter()
        self.inventory(environments=[ENV])
        brief = self.root / "work.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        self.call = ("dispatch", "--task", "dates", "--handle-id", "T-one", "--brief", brief,
                     "--route", "transfer", "--collect", "report")
        self.worker = {**WORKER, "handle": "T-one", "state": "working", "archived": False, "environment": "native",
                       "title": f"{self.state()['run']['runId']} dates a1", "routes": ["transfer"], "collect": ["report"]}
        observation = self.inventory(self.worker, environments=[ENV])
        self.refused("reserve", "--task", "other")
        self.refused(*self.call)
        self.deny("dates")
        self.enter()
        with_inboxes(self, self.worker, inboxes={"T-one": brief}, environments=[ENV])
        reservation = self.bind("dates", "T-one")
        self.assertEqual(reservation["claim"], {**FIT, "location": "scratch"})
        self.refused("reserve", "--task", "other")
        test_operations.Operations.ceiling(self, 1, 1)
        self.assert_accounting_only("dates", observation)
        self.assertEqual(self.row("dates")["history"][0]["claim"], reservation["claim"])

    def test_two_early_workers_can_bind_in_turn_without_overbooking_storage(self):
        names = ("dates", "other")
        self.start(*({**self.research, "name": name, "fit": FIT,
                      "seatReason": self.research["seatReason"] if name == "dates" else f"Resolve conflicting sources for {name}"}
                     for name in names))
        self.enter()
        self.inventory(environments=[ENV])
        workers = []
        inboxes = {}
        for name in names:
            inboxes[f"T-{name}"] = self.root / f"{name}.md"
            inboxes[f"T-{name}"].write_text(self.quality("brief", "--task", name).stdout)
            workers.append({**WORKER, "handle": f"T-{name}", "state": "working", "archived": False,
                            "environment": "native", "title": f"{self.state()['run']['runId']} {name} a1",
                            "routes": ["transfer"], "collect": ["report"]})
        with_inboxes(self, *workers, inboxes=inboxes, environments=[ENV])
        self.ok("reserve", "--task", "dates", "--reuse", "T-dates")
        second = ("reserve", "--task", "other", "--reuse", "T-other")
        self.assertIn("more bytes", self.refused(*second))
        self.inventory(*workers, environments=[{**ENV, "locations": {"scratch": 160}}])
        self.assertEqual(self.ok(*second)["claim"], {**FIT, "location": "scratch"})
        self.assertEqual(self.ok("reconcile")["capacity"]["used"], 2)

    def test_early_verifier_must_match_the_environment_and_can_only_prove_its_criteria(self):
        self.start(self.research, {**self.review, "fit": FIT}, acceptanceCriteria=["One", "Two"])
        self.enter()
        self.observe()
        result = self.attempt("dates")
        brief = self.root / "check.md"
        brief.write_text(self.quality("brief", "--task", "review").stdout)
        call = ("dispatch", "--task", "review", "--handle-id", "T-check", "--brief", brief,
                "--route", "transfer", "--collect", "report")
        worker = {"model": self.row("review")["model"], "handle": "T-check", "state": "working", "archived": False,
                  "title": f"{self.state()['run']['runId']} review a1", "routes": ["transfer"], "collect": ["report"]}
        self.inventory({**worker, "environment": "portable"}, environments=[ENV])
        self.refused(*call)
        self.refused("reserve", "--task", "review", "--reuse", "T-check")
        with_inboxes(self, {**worker, "environment": "native"}, inboxes={"T-check": brief}, environments=[ENV])
        self.refused(*call)
        self.ok("reserve", "--task", "review", "--reuse", "T-check")
        self.inventory({**worker, "environment": "portable"}, environments=[ENV])
        self.refused(*call)
        self.inventory({**worker, "environment": "native"}, environments=[ENV])
        self.refused(*call, "--route", "shared")
        self.refused(*call, "--brief", self.brief("review"))
        self.ok(*call)
        self.observe()
        report = self.root / "report.md"
        report.write_text("## Verification\nunit-test-verified\n## Target\ndates\nFindings: []\n")
        self.ok("complete", "--task", "review", "--result", "finished", "--handoff", report, "--attempt", 1,
                "--handle-id", "T-check")
        rejected = self.quality("check", "--criterion", "R1", "--criterion", "R2", "--reviewer", "T-check",
                                "--outcome", "pass", "--method", "compare", "--expected", "one", "--observed", "one",
                                "--result-file", result)
        self.assertIn("cannot prove", rejected.stderr)
        self.check("--result-file", result)

    def test_sibling_listing_protects_the_original_reservation_and_the_goals_only_slot(self):
        self.ordinary()
        goal = json.loads((self.workspace / "parent.json").read_text())["goal"]
        self.use("second")
        self.plan(task("second"), rootSlug="second")
        self.ok("init", "--goal", goal)
        self.entry()
        observation = self.inventory(self.worker)
        self.use("demo")
        self.refused("release", "--task", "build")
        self.use("second")
        self.refused("dispatch", "--task", "second", "--handle-id", "T-second")
        self.use("demo")
        self.assert_accounting_only("build", observation)

    def test_a_later_sibling_sighting_of_the_dispatched_handle_holds_retry_without_another_charge(self):
        goal = self.start(task("build"))["goal"]
        self.entry()
        self.inventory()
        self.dispatch("build")
        self.ok("complete", "--task", "build", "--result", "error")
        self.use("second")
        self.plan(task("second"), rootSlug="second")
        self.ok("init", "--goal", goal)
        self.entry()
        self.inventory({"handle": "T-build", "state": "working", "archived": False})
        self.use("demo")
        self.inventory()
        self.assertIn("T-build", self.refused("reserve", "--task", "build"))
        self.refused("dispatch", "--task", "build", "--handle-id", "T-new")
        self.assertEqual(self.ok("reconcile")["capacity"]["used"], 1)
        budget = test_operations.Operations.ceiling(self, 1, 2)
        self.assertEqual((budget["used"], budget["reserved"], budget["remaining"]), (1, 0, 1))
        self.inventory({"handle": "T-build", "state": "idle", "archived": False})
        self.assertEqual(self.ok("reserve", "--task", "build")["attempt"], 2)

    def test_late_listing_reclaims_the_released_slot_before_a_second_check(self):
        self.ordinary()
        self.ok("release", "--task", "build")
        op = test_operations.Operations.launch_intent(self, "build")
        observation = self.inventory(self.worker)
        self.write("effect", "--check", op, reject=True)
        self.write("effect", "--settle", op, "--outcome", "failed", "--evidence", "never checked")
        self.write("effect", "--intend", "launch", "--target", "build", reject=True)
        self.refused("reserve", "--task", "other")
        self.assert_accounting_only("build", observation)

    def test_late_sibling_listing_restores_the_seat_and_prevents_a_second_send(self):
        test_operations.Operations.assignment(self, fit=FIT)
        self.worker.update(environment="native", state="working")
        self.inventory(environments=[ENV])
        self.ok("release", "--task", "dates")
        goal = self.ok("next")["goalId"]
        self.use("second")
        self.plan({**self.research, "name": "second", "fit": FIT}, rootSlug="second")
        self.ok("init", "--goal", goal)
        self.enter()
        observation = with_inboxes(self, self.worker, inboxes={"T-one": self.root / "work.md"}, environments=[ENV])
        self.refused("reserve", "--task", "second")
        self.refused("adopt", "--handle-id", "T-one", "--note", "Unclaimed worker")
        test_operations.Operations.ceiling(self, 1, 1)
        self.assertEqual(self.ok("next")["launchBudget"]["reserved"], 1)
        self.use("demo")
        self.inventory(environments=[ENV])
        self.assert_accounting_only("dates", observation)
        self.assertEqual(self.row("dates")["history"][0]["claim"], {**FIT, "location": "scratch"})

    def test_late_sighting_blocks_an_already_reserved_sibling_send(self):
        test_operations.Operations.assignment(self)
        test_operations.Operations.ceiling(self, 1, 1)
        self.inventory()
        self.ok("release", "--task", "dates")
        goal = self.ok("next")["goalId"]
        self.use("second")
        self.plan({**self.research, "name": "second"}, rootSlug="second")
        self.ok("init", "--goal", goal)
        self.enter()
        self.inventory()
        brief = self.root / "second.md"
        brief.write_text(self.quality("brief", "--task", "second").stdout)
        title = self.ok("reserve", "--task", "second")["title"]
        idle = {**self.worker, "handle": "T-two", "title": title}
        with_inboxes(self, idle, {**self.worker, "state": "working"}, inboxes={"T-one": self.root / "work.md"})
        self.inventory(idle)
        self.assertIn("ceiling", self.refused("dispatch", "--prepare", "--task", "second", "--handle-id", "T-two",
                                              "--brief", brief, "--route", "transfer", "--collect", "report"))
        self.ok("adopt", "--handle-id", "T-two", "--note", "Unused acknowledgement")
        self.ok("release", "--task", "second", "--evidence", "No brief sent")
        self.use("demo")
        self.ok(*self.call)
        self.assertEqual(self.ok("next")["launchBudget"]["used"], 1)

    def test_released_reuse_follows_the_handle_even_under_its_original_title(self):
        self.start(self.research)
        self.enter()
        self.ok("adopt", "--handle-id", "T-old", "--note", "Prior research")
        worker = {**WORKER, "handle": "T-old", "archived": False, "title": "prior research",
                  "routes": ["transfer"], "collect": ["report"]}
        self.inventory(worker)
        brief = self.root / "work.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        self.ok("reserve", "--task", "dates", "--reuse", "T-old")
        self.inventory(worker)
        self.ok("release", "--task", "dates", "--evidence", "No message")
        with_inboxes(self, {**worker, "state": "working"}, inboxes={"T-old": brief})
        self.refused("reserve", "--task", "dates")
        self.assertEqual(self.ok("reconcile")["capacity"]["used"], 1)
        call = ("dispatch", "--task", "dates", "--handle-id", "T-old", "--brief", brief,
                "--route", "transfer", "--collect", "report")
        self.refused(*call, "--prepare")
        self.ok(*call)
        self.assertEqual(self.row("dates")["attempts"], 1)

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
        observation = with_inboxes(self, {**self.worker, "state": "working"}, inboxes={"T-one": self.root / "work.md"})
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
        with_inboxes(self, self.worker, inboxes={"T-one": self.root / "work.md"})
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
        with_inboxes(self, {**self.worker, "state": "working"}, inboxes={"T-one": self.root / "work.md"})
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

    def test_inbox_bytes_survive_restart_and_cannot_be_replaced_by_a_new_draft(self):
        test_operations.Operations.assignment(self)
        self.worker["state"] = "working"
        self.inventory(self.worker)
        problem = self.refused(*self.call)
        self.assertIn("--inbox T-one", problem)
        self.assertIn("--inbox T-one", str(self.ok("reconcile")["holds"]))
        self.refused("release", "--task", "dates")
        original = self.root / "work.md"
        copy = self.root / "copy.md"
        copy.write_bytes(original.read_bytes())
        with_inboxes(self, self.worker, inboxes={"T-one": copy})
        self.enter()
        copy.write_bytes(original.read_bytes().rstrip() + b"\r\n")
        self.assertIn("exact saved inbox", self.refused(*self.call, "--brief", copy))
        with_inboxes(self, self.worker, inboxes={"T-one": copy})
        self.assertIn("conflicting inbox", self.refused(*self.call))
        self.assertEqual(self.ok("next")["capacity"]["used"], 1)
        self.assertNotIn("dispatch", [a["do"] for a in self.ok("reconcile")["actions"]])

    def test_contradictory_digest_holds_even_a_matching_send_id(self):
        test_operations.Operations.assignment(self)
        self.inventory(self.worker)
        send = self.ok(*self.call, "--prepare")["send"]
        delivery = {"id": send["id"], "state": "received"}
        self.inventory({**self.worker, "state": "working", "delivery": delivery})
        self.inventory({**self.worker, "state": "working", "delivery": {**delivery, "brief": "0" * 64}})
        self.enter()
        self.refused(*self.call)
        self.refused("release", "--task", "dates", "--evidence", "uncertain")
        step, = self.ok("reconcile")["actions"]
        self.assertEqual(step["do"], "inspect")
        self.assertIn("conflicting brief", step["why"])

    def test_reconcile_replays_the_prepared_send_after_regeneration_and_restart(self):
        test_operations.Operations.assignment(self)
        self.inventory(self.worker)
        send = self.ok(*self.call, "--branch", "fix-dates", "--prepare")["send"]
        brief = self.root / "work.md"
        self.assertEqual(send["brief"], hashlib.sha256(brief.read_bytes()).hexdigest())
        self.assertEqual((send["title"], send["attempt"], send["handle"]), (self.worker["title"], 1, "T-one"))
        self.quality("brief", "--task", "dates", "--report", "Report elsewhere.").check_returncode()
        delivery = {"id": send["id"], "state": "received", "result": "report 2"}
        receipt = self.inventory({**self.worker, "delivery": delivery})
        self.enter()
        action, = self.ok("reconcile")["actions"]
        self.assertEqual(action["do"], "dispatch")
        command = action["command"].replace("<the brief you sent>", shlex.quote(str(brief)))
        subprocess.run(shlex.split(command), check=True, env=self.env, capture_output=True)
        self.ok("complete", "--task", "dates", "--result", "error", "--handle-id", "T-one", "--attempt", 1)
        self.inventory(self.worker)
        self.quality("brief", "--task", "dates").check_returncode()
        self.assertEqual(self.ok("reserve", "--task", "dates")["attempt"], 2)
        attempt, = self.row("dates")["history"]
        self.assertEqual(attempt["send"], {**send, "receipt": receipt["id"]})
        self.assertEqual(attempt["reservation"]["issued"]["digest"], hashlib.sha256(brief.read_bytes().rstrip()).hexdigest())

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
        self.refused("release", "--task", "build")
        self.ok(*self.call)
        self.assertEqual(self.row("build")["attempts"], 1)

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
