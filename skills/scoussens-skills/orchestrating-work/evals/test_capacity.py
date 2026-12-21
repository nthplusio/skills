"""Capacity follows a worker across release, replacement and changes to the plan."""

import shlex
import subprocess

from test_acceptance import GoalRuns, WORKER
from test_operations import ENV, FIT
from test_run import task
import test_operations
import test_receipts


class Capacity(GoalRuns):
    inventory = test_operations.Operations.inventory
    grant = test_operations.Operations.grant
    ceiling = test_operations.Operations.ceiling
    launch_intent = test_operations.Operations.launch_intent
    entry = test_receipts.ReservationReceipts.entry
    write = test_receipts.ReservationReceipts.write
    deny = test_receipts.ReservationReceipts.deny

    def release_build(self, ceiling=1):
        goal = self.start(task("build"), task("other"))["goal"]
        self.entry()
        self.inventory()
        self.ceiling(1, ceiling)
        self.grant("other", "launch", "other")
        title = self.ok("reserve", "--task", "build")["title"]
        self.old = {"handle": "T-old", "state": "working", "title": title, "archived": False}
        self.inventory()
        self.ok("release", "--task", "build")
        return goal

    def full(self, count):
        view = self.ok("next")
        self.assertEqual(view["launchBudget"]["remaining"], 0)
        self.assertEqual(self.ok("reconcile")["capacity"]["used"], count)
        self.assertNotIn("other", view["launchable"])
        self.assertIn("ceiling", self.refused("reserve", "--task", "other"))
        self.assertIn("ceiling", self.write("effect", "--intend", "launch", "--target", "other", reject=True))

    def replacement(self, sibling=False):
        goal = self.release_build(2)
        title = self.ok("reserve", "--task", "build")["title"]
        new = {**self.old, "handle": "T-new", "title": title}
        self.inventory(new)
        self.ok("dispatch", "--task", "build", "--handle-id", "T-new")
        self.assertEqual(self.ok("next")["launchBudget"]["remaining"], 1)
        if sibling:
            self.use("second")
            self.plan(task("sibling"), rootSlug="second")
            self.ok("init", "--goal", goal)
            self.entry()
        self.inventory(new, self.old)
        self.inventory(self.old)
        self.use("demo")
        self.entry()
        self.inventory(new)
        self.full(2)
        report = self.ok("reconcile")
        self.assertNotIn("T-old", str(report["unmatched"]))
        self.assertIn("T-old", str(report["holds"]))
        self.refused("adopt", "--handle-id", "T-old", "--note", "Unclaimed worker")

    def test_two_handles_on_the_same_attempt_consume_two_starts(self):
        self.replacement()

    def test_sibling_sighting_counts_the_old_handle_once(self):
        self.replacement(sibling=True)

    def test_two_handles_with_one_title_hold_two_slots_without_fabricating_a_receipt(self):
        self.release_build(2)
        self.inventory(self.old, {**self.old, "handle": "T-copy"})
        self.full(2)
        self.refused("dispatch", "--task", "build", "--handle-id", "T-old")
        self.assertFalse(self.ok("reconcile")["actions"])

    def removed(self, *tasks):
        self.release_build()
        self.plan(task("other"), *tasks)
        self.ok("sync", seen=False)
        self.inventory(self.old)
        self.entry()
        self.inventory()
        self.full(1)
        self.plan(task("build"), task("other"))
        self.ok("sync", seen=False)
        self.ok("dispatch", "--task", "build", "--handle-id", "T-old")
        self.full(1)

    def test_removal_cannot_free_the_original_handle(self):
        self.removed()

    def test_rename_cannot_free_the_original_handle(self):
        self.removed(task("compile"))

    def test_settle_absent_replacement_then_record_the_original_after_restart_and_denial(self):
        self.release_build()
        op = self.launch_intent("build")
        checked = self.write("effect", "--check", op)["operation"]
        self.assertNotEqual(checked["title"], self.old["title"])
        self.inventory(self.old)
        self.assertIn("--outcome absent", str(self.ok("next")["doNow"]))
        self.deny("build")
        self.entry()
        listing = self.inventory(self.old)
        for outcome in ("done", "failed"):
            self.write("effect", "--settle", op, "--outcome", outcome, "--evidence", listing["id"], reject=True)
        self.refused("dispatch", "--task", "build", "--handle-id", "T-old")
        action, = [a for a in self.ok("reconcile")["actions"] if a.get("op") == op]
        self.assertEqual((action["do"], action.get("outcome")), ("settle", "absent"))
        self.assertIn("--outcome absent", str(self.verdict()["next"]))
        subprocess.run(shlex.split(action["command"]), capture_output=True, env=self.env, check=True)
        self.full(1)
        self.ok("dispatch", "--task", "build", "--handle-id", "T-old")
        self.assertEqual(self.row("build")["attempts"], 1)
        self.full(1)

    def test_removed_worker_keeps_its_storage_during_send_preflight(self):
        other = {**self.research, "name": "other", "fit": FIT}
        self.start({**self.research, "fit": FIT}, other)
        self.enter()
        self.inventory(environments=[ENV])
        self.quality("brief", "--task", "dates").check_returncode()
        title = self.ok("reserve", "--task", "dates")["title"]
        self.inventory(environments=[ENV])
        self.ok("release", "--task", "dates")
        self.plan(other)
        self.ok("sync", seen=False)
        brief = self.root / "other.md"
        brief.write_text(self.quality("brief", "--task", "other").stdout)
        new = self.ok("reserve", "--task", "other")["title"]
        worker = {**WORKER, "handle": "T-old", "title": title, "state": "working", "archived": False,
                  "routes": ["transfer"], "collect": ["wait"], "environment": "native"}
        idle = {**worker, "handle": "T-new", "title": new, "state": "idle"}
        self.inventory(worker, idle, environments=[ENV], resources=[])
        send = ("dispatch", "--prepare", "--task", "other", "--handle-id", "T-new", "--brief", brief,
                "--route", "transfer", "--collect", "wait")
        self.assertIn("60 more bytes", self.refused(*send))
        self.held("other", "60 more bytes", "dispatch --prepare")
        self.inventory(worker, idle, environments=[{**ENV, "locations": {"scratch": 160}}])
        self.assertIn("send", self.ok(*send))

    def test_original_and_replacement_both_keep_their_claims_on_the_same_location(self):
        self.start({**self.research, "fit": FIT}, {**self.research, "name": "other", "fit": FIT})
        self.enter()
        self.inventory(environments=[ENV])
        brief = self.root / "dates.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        title = self.ok("reserve", "--task", "dates")["title"]
        self.inventory(environments=[ENV])
        self.ok("release", "--task", "dates")
        old = {**WORKER, "handle": "T-old", "title": title, "state": "working", "archived": False,
               "routes": ["transfer"], "collect": ["wait"], "environment": "native"}
        new = {**old, "handle": "T-new", "title": self.ok("reserve", "--task", "dates")["title"]}
        self.inventory(new, environments=[ENV])
        self.ok("dispatch", "--task", "dates", "--handle-id", "T-new", "--brief", brief,
                "--route", "transfer", "--collect", "wait")
        self.inventory(old, new, environments=[{**ENV, "locations": {"scratch": 239}}])
        self.assertIn("1 more byte", self.refused("reserve", "--task", "other"))
        self.inventory(old, new, environments=[{**ENV, "locations": {"scratch": 240}}])
        self.assertEqual(self.ok("reserve", "--task", "other")["claim"]["location"], "scratch")

    def held(self, task_name, why, command):
        view = self.ok("next")
        report = self.ok("reconcile")
        self.assertFalse([a for a in report["actions"] if a.get("task") == task_name and a.get("command")])
        for advice in (view["notices"], view["actions"], view["doNow"], report["holds"], self.verdict()):
            self.assertIn(why, str(advice))
            self.assertNotIn(command, str(advice))

    def test_provider_hold_blocks_send_advice_until_the_limit_clears(self):
        test_operations.Operations.assignment(self)
        self.inventory(self.worker, profiles={"primary": {"state": "limited", "evidence": "quota"}})
        self.inventory(self.worker)
        self.assertIn("usage limit", self.refused(*self.call, "--prepare"))
        self.held("dates", "usage limit", "dispatch --prepare")
        self.inventory(self.worker, profiles={"primary": {"state": "restored", "evidence": "quota restored"}})
        self.assertIn("dispatch --prepare", str(self.ok("next")["doNow"]))
        self.assertIn("send", self.ok(*self.call, "--prepare"))

    def test_release_advice_carries_the_confirmed_non_delivery_receipt(self):
        test_operations.Operations.assignment(self)
        self.inventory(self.worker)
        send = self.ok(*self.call, "--prepare")["send"]
        listing = self.inventory({**self.worker, "delivery": {"id": send["id"], "state": "absent"}})
        action, = self.ok("reconcile")["actions"]
        self.assertEqual((action["do"], action["evidence"]), ("release", listing["id"]))
        subprocess.run(shlex.split(action["command"]), capture_output=True, env=self.env, check=True)
        self.assertFalse(self.ok("next")["reserved"])

    def test_early_worker_recommendation_waits_for_enough_storage(self):
        names = ("dates", "other")
        self.start(*({**self.research, "name": name, "fit": FIT} for name in names))
        self.enter()
        self.inventory(environments=[ENV])
        workers = []
        for name in names:
            self.quality("brief", "--task", name).check_returncode()
            workers.append({**WORKER, "handle": f"T-{name}", "state": "working", "archived": False,
                            "environment": "native", "title": f"{self.state()['run']['runId']} {name} a1",
                            "routes": ["transfer"], "collect": ["wait"]})
        self.inventory(*workers, environments=[{**ENV, "locations": {"scratch": 100}}])
        self.ok("reserve", "--task", "dates", "--reuse", "T-dates")
        self.assertIn("60 more bytes", self.refused("reserve", "--task", "other", "--reuse", "T-other"))
        self.held("other", "60 more bytes", "--reuse T-other")
        self.inventory(*workers, environments=[{**ENV, "locations": {"scratch": 160}}])
        action, = [a for a in self.ok("reconcile")["actions"] if a.get("task") == "other"]
        subprocess.run(shlex.split(action["command"]), capture_output=True, env=self.env, check=True)

    def test_changed_verifier_limits_never_recommend_an_unrecordable_dispatch(self):
        review = {**self.review, "fit": FIT}
        self.start(self.research, review, acceptanceCriteria=["One", "Two"])
        self.enter()
        self.observe()
        self.attempt("dates")
        self.inventory(environments=[ENV])
        brief = self.root / "original.md"
        brief.write_text(self.quality("brief", "--task", "review").stdout)
        title = self.ok("reserve", "--task", "review")["title"]
        self.inventory(environments=[ENV])
        self.ok("release", "--task", "review")
        changed = {**review, "fit": {**FIT, "proves": ["R1", "R2"]}}
        self.plan(self.research, changed, acceptanceCriteria=["One", "Two"])
        self.ok("sync", seen=False)
        self.inventory({"model": self.row("review")["model"], "handle": "T-check", "state": "working", "archived": False,
                        "title": title, "environment": "native", "routes": ["transfer"], "collect": ["wait"]}, environments=[ENV])
        call = ("dispatch", "--task", "review", "--handle-id", "T-check", "--route", "transfer", "--collect", "wait")
        self.refused(*call, "--brief", brief)
        updated = self.root / "updated.md"
        updated.write_text(self.quality("brief", "--task", "review").stdout)
        self.refused(*call, "--brief", updated)
        self.held("review", "original", "with dispatch for review")
        self.plan(self.research, review, acceptanceCriteria=["One", "Two"])
        self.ok("sync", seen=False)
        self.assertEqual(self.quality("brief", "--task", "review").stdout, brief.read_text())
        self.assertIn("with dispatch for review", str(self.ok("reconcile")["actions"]))
        self.ok(*call, "--brief", brief)
        self.assertEqual(self.row("review")["history"][0]["claim"]["proves"], ["R1"])
