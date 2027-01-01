"""Capacity follows a worker across release, replacement and changes to the plan."""

import json
import shlex
import subprocess
import sys

from test_acceptance import GoalRuns, HANDOFF, WORKER
from test_operations import ENV, FIT
from test_run import DECISIONS, SKILL, SONNET, ago, choices, decided, filed, task
import test_operations
import test_receipts

sys.path.insert(0, str(SKILL / "scripts"))
import lifecycle  # noqa: E402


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

    def test_original_must_finish_before_a_retry_but_still_counts_after_it(self):
        self.retry_after_idle("T-retry")

    def test_reusing_a_displaced_handle_does_not_refund_its_first_start(self):
        self.retry_after_idle("T-old")

    def retry_after_idle(self, handle):
        self.release_build(3)
        title = self.ok("reserve", "--task", "build")["title"]
        self.inventory({**self.old, "handle": "T-new", "title": title})
        self.ok("dispatch", "--task", "build", "--handle-id", "T-new")
        self.ok("complete", "--task", "build", "--result", "error")
        self.inventory(self.old)
        self.entry()
        self.inventory()
        self.assertIn("T-old", self.refused("reserve", "--task", "build"))
        self.inventory({**self.old, "state": "idle"})
        self.ok("reserve", "--task", "build")
        self.ok("dispatch", "--task", "build", "--handle-id", handle)
        self.assertEqual(self.ok("next")["launchBudget"]["used"], 3)
        self.assertIn("ceiling", self.refused("reserve", "--task", "other"))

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
        other = {**self.research, "name": "other", "seatReason": "Resolve conflicting sources for other", "fit": FIT}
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
                  "routes": ["transfer"], "collect": ["report"], "environment": "native"}
        idle = {**worker, "handle": "T-new", "title": new, "state": "idle"}
        self.inventory(worker, idle, environments=[ENV], resources=[])
        send = ("dispatch", "--prepare", "--task", "other", "--handle-id", "T-new", "--brief", brief,
                "--route", "transfer", "--collect", "report")
        self.assertIn("60 more bytes", self.refused(*send))
        self.held("other", "60 more bytes", "dispatch --prepare")
        self.inventory(worker, idle, environments=[{**ENV, "locations": {"scratch": 160}}])
        self.assertIn("send", self.ok(*send))

    def test_original_and_replacement_both_keep_their_claims_on_the_same_location(self):
        self.start({**self.research, "fit": FIT}, {**self.research, "name": "other",
                   "seatReason": "Resolve conflicting sources for other", "fit": FIT})
        self.enter()
        self.inventory(environments=[ENV])
        brief = self.root / "dates.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        title = self.ok("reserve", "--task", "dates")["title"]
        self.inventory(environments=[ENV])
        self.ok("release", "--task", "dates")
        old = {**WORKER, "handle": "T-old", "title": title, "state": "working", "archived": False,
               "routes": ["transfer"], "collect": ["report"], "environment": "native"}
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        new = {**old, "handle": "T-new", "title": self.ok("reserve", "--task", "dates")["title"]}
        test_receipts.with_inboxes(self, new, inboxes={"T-new": brief}, environments=[ENV])
        self.ok("dispatch", "--task", "dates", "--handle-id", "T-new", "--brief", brief,
                "--route", "transfer", "--collect", "report")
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
        self.start(*({**self.research, "name": name, "fit": FIT,
                      "seatReason": self.research["seatReason"] if name == "dates" else f"Resolve conflicting sources for {name}"}
                     for name in names))
        self.enter()
        self.inventory(environments=[ENV])
        workers = []
        inboxes = {}
        for name in names:
            brief = self.root / f"{name}.md"
            brief.write_text(self.quality("brief", "--task", name).stdout)
            inboxes[f"T-{name}"] = brief
            workers.append({**WORKER, "handle": f"T-{name}", "state": "working", "archived": False,
                            "environment": "native", "title": f"{self.state()['run']['runId']} {name} a1",
                            "routes": ["transfer"], "collect": ["report"]})
        test_receipts.with_inboxes(self, *workers, inboxes=inboxes, environments=[{**ENV, "locations": {"scratch": 100}}])
        self.ok("reserve", "--task", "dates", "--reuse", "T-dates")
        self.assertIn("60 more bytes", self.refused("reserve", "--task", "other", "--reuse", "T-other"))
        self.held("other", "60 more bytes", "--reuse T-other")
        self.inventory(*workers, environments=[{**ENV, "locations": {"scratch": 160}}])
        action, = [a for a in self.ok("reconcile")["actions"] if a.get("task") == "other"]
        subprocess.run(shlex.split(action["command"]), capture_output=True, env=self.env, check=True)

    def test_changed_verifier_limits_never_recommend_an_unrecordable_dispatch(self):
        self.changed_verifier(early=False)

    def test_late_listing_cannot_expand_an_early_verifiers_scope(self):
        self.changed_verifier(early=True)

    def test_observed_verifier_can_be_recorded_after_a_veto_but_cannot_certify_it(self):
        self.start(self.research, self.review)
        self.enter()
        self.observe()
        result = self.attempt("dates")

        def decide(*args):
            subprocess.run([sys.executable, "-B", DECISIONS, *args, "--ledger",
                            self.root / ".nthplusio-skills/decisions.json"], check=True, capture_output=True, env=self.env)

        decide(*decided("Use UTC", "Compare dates"))
        original = self.root / "original.md"
        original.write_text(self.quality("brief", "--task", "review", "--decision", "D1").stdout)
        title = self.ok("reserve", "--task", "review")["title"]
        worker = {"model": self.row("review")["model"], "handle": "T-check", "state": "idle", "archived": False,
                  "title": title, "routes": ["transfer"], "collect": ["report"]}
        self.inventory(worker)
        captured = ago(0)
        decide("veto", "D1", "--ruling", "Use local time")
        call = ("dispatch", "--task", "review", "--handle-id", "T-check", "--route", "transfer", "--collect", "report")
        self.refused(*call, "--prepare", "--brief", original)
        self.assertNotIn("dispatch --prepare", str(self.ok("reconcile")["actions"]))
        test_receipts.with_inboxes(self, {**worker, "state": "working"}, inboxes={"T-check": original}, observedAt=captured)
        updated = self.root / "updated.md"
        updated.write_text(self.quality("brief", "--task", "review").stdout)
        self.assertNotEqual(original.read_text(), updated.read_text())
        self.deny("review")
        self.entry()
        self.refused(*call, "--brief", updated)
        self.ok(*call, "--brief", original)
        self.observe()
        report = self.root / "review.md"
        report.write_text("## Verification\nunit-test-verified\n## Target\ndates\nFindings: []\n")
        self.ok("complete", "--task", "review", "--result", "finished", "--handoff", report, "--attempt", 1,
                "--handle-id", "T-check")
        rejected = self.quality("check", "--criterion", "R1", "--reviewer", "T-check", "--outcome", "pass",
                                "--method", "compare", "--expected", "one", "--observed", "one", "--result-file", result)
        self.assertIn("current final verifier", rejected.stderr)

    def retired(self, name):
        return next(r for r in lifecycle.unpack_releases(self.state())["tasks"] if r["name"] == name).get("releases", [])

    def test_a_long_history_from_version_10_shrinks_and_still_places_a_late_worker(self):
        goal = self.start(task("build"), task("other"))["goal"]
        self.entry()
        self.inventory()
        self.ceiling(1, 3)

        def edits(*drafts, **extra):
            for draft in drafts:
                self.plan(task("build", scopedGoal=f"Draft {draft}", **extra), task("other"))
                self.ok("sync", seen=False)

        edits(1, 2, 3)
        self.ok("reserve", "--task", "build")
        self.inventory()
        self.ok("release", "--task", "build")
        edits(4, 5)
        edits(6, 7, pathsAllowed=["moved/**"])
        history = self.retired("build")
        run = self.state()["run"]["runId"]
        self.assertEqual([r["title"] for r in history], [f"{run} build a1"] + [f"{run} build a1 r{n}" for n in range(2, 9)])
        self.assertEqual(len({r["assignment"]["plan"] for r in history if r.get("unbound")}), 7)

        def version_10(state):
            state["run"]["schemaVersion"] = 10
            lifecycle.unpack_releases(state)
        self.edit_state(version_10)
        self.assertEqual(len(self.row("build")["releases"]), 8)
        self.assertEqual(self.ok("sync")["upgradedFrom"], 10)
        self.assertEqual(len(self.row("build")["releases"]), 4)
        self.assertEqual(self.retired("build"), history)

        # A sibling lists the late worker first. Both runs count it, under the terms of that title.
        self.use("second")
        self.plan(task("sibling", pathsAllowed=["packages/build/**"]), rootSlug="second")
        self.ok("init", "--goal", goal)
        self.entry()
        self.inventory({"handle": "T-late", "state": "working", "archived": False, "title": history[2]["title"]})
        view = self.ok("next")
        self.assertEqual(view["launchBudget"]["remaining"], 2)
        self.assertEqual(view["preflight"]["sibling"]["fresh"]["kind"], "path-conflict")
        self.assertIn("another run owns", self.refused("dispatch", "--task", "sibling", "--handle-id", "T-late"))
        self.use("demo")
        self.assertNotIn("build", self.ok("next")["launchable"])

    def test_repeated_syncs_retire_only_the_edited_task_and_still_count_late_starts(self):
        self.start(task("build"), task("other"))
        self.entry()
        self.inventory()
        self.ceiling(1, 3)
        run = self.state()["run"]["runId"]
        for number in range(1, 4):
            self.plan(task("build", pathsAllowed=[f"part-{number}/**"]), task("other"), goal=f"Ship it, draft {number}")
            self.ok("sync", seen=False)
        self.assertEqual(self.retired("other"), [])
        retired = self.retired("build")
        self.assertEqual([r["title"] for r in retired], [f"{run} build a1", f"{run} build a1 r2", f"{run} build a1 r3"])
        self.assertEqual(retired[1]["assignment"]["paths"], [["part-1/**"], []])
        worker = {"state": "working", "archived": False}
        self.inventory({**worker, "handle": "T-build", "title": retired[1]["title"]},
                       {**worker, "handle": "T-other", "title": f"{run} other a1"})
        view = self.ok("next")
        self.assertEqual((self.ok("reconcile")["capacity"]["used"], view["launchBudget"]["remaining"]), (2, 1))
        self.assertEqual(view["launchable"], [])
        self.ok("reserve", "--task", "other", "--reuse", "T-other")
        self.ok("dispatch", "--task", "other", "--handle-id", "T-other")
        self.assertEqual(self.ok("next")["launchBudget"]["remaining"], 1)

    def test_a_briefed_title_is_retired_with_its_brief_when_only_another_task_changes(self):
        other = {**self.research, "name": "other", "seatReason": "Investigate the alternate source"}
        self.start(self.research, other)
        self.enter()
        self.inventory()
        self.ceiling(1, 2)
        brief = self.root / "original.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        captured = ago(0)
        for goal in ("Compare more dates", "Compare all dates"):
            self.plan(self.research, {**other, "scopedGoal": goal})
            self.ok("sync", seen=False)
        retired, = self.retired("dates")
        self.assertEqual(retired["title"], f"{self.state()['run']['runId']} dates a1")
        self.assertEqual(retired["assignment"]["issued"]["digest"], retired["assignment"]["brief"])
        worker = {**WORKER, "handle": "T-old", "title": retired["title"], "state": "working", "archived": False,
                  "routes": ["transfer"], "collect": ["report"]}
        test_receipts.with_inboxes(self, worker, inboxes={"T-old": brief}, observedAt=captured)
        self.ok("reserve", "--task", "dates", "--reuse", "T-old")  # only the other task's entry has changed
        self.ok("dispatch", "--task", "dates", "--handle-id", "T-old", "--brief", brief, "--route", "transfer",
                "--collect", "report")

    def late_worker(self, **entry):
        """dates, briefed under the first plan and listed working under that title with no reserve, then a second plan
        that adds a finished task the first one lacks, and a third. entry is what dates holds from the start."""
        dates = {**self.research, "pathsAllowed": ["dates/**"], **entry}
        other = {**self.research, "name": "other", "seatReason": "Investigate the alternate source"}
        notes = {**self.research, "name": "notes", "seatReason": "Record what was compared",
                 "acceptance": ["Lists both sources"]}
        self.start(dates, other, acceptanceCriteria=["Do not invent a date"])
        self.enter()
        self.inventory()
        brief = self.root / "original.md"
        brief.write_text(self.quality("brief", "--task", "dates", "--report", "Save the handoff and message me.").stdout)
        captured = ago(0)

        def sync(changed=dates, *added, goal="Compare all dates"):
            write(changed, *added, goal=goal)
            return self.run_cli("sync", seen=False)

        def write(changed=dates, *added, goal="Compare all dates"):
            self.plan(changed, {**other, "scopedGoal": goal}, notes, *added, acceptanceCriteria=["Do not invent a date"])

        self.assertEqual(sync(goal="Compare more dates").returncode, 0)
        self.quality("freeze").check_returncode()
        self.attempt("notes")
        worker = {**WORKER, "handle": "T-old", "title": self.retired("dates")[0]["title"], "state": "working",
                  "archived": False, "environment": "native", "routes": ["transfer"], "collect": ["report"]}
        return sync, write, worker, brief, captured

    def test_an_unbound_title_binds_under_a_later_plan_and_sync_takes_edits_again(self):
        sync, write, worker, brief, captured = self.late_worker()
        self.assertEqual(sync().returncode, 0)
        bind = ("reserve", "--task", "dates", "--reuse", "T-old")
        self.inventory(worker)
        self.assertIn("observe --inbox T-old", self.refused(*bind))
        test_receipts.with_inboxes(self, worker, inboxes={"T-old": brief}, observedAt=captured)
        more = {**self.research, "name": "more", "seatReason": "Add one task", "acceptance": ["Adds one"]}
        added = {**self.research, "pathsAllowed": ["dates/**"]}, more
        self.assertIn("reconcile reservations", sync(*added).stderr)
        write()  # back to the plan the run still holds
        records = self.workspace / "lifecycle.json"  # as an older release observed the saved copy, without what it assigns
        older = json.loads(records.read_text())
        for seen in (w for obs in older["observations"] for w in obs["workers"] if "inbox" in w):
            del seen["inbox"]["says"]
        records.write_text(json.dumps(older))
        self.assertIn("observe --inbox T-old", self.refused(*bind))
        test_receipts.with_inboxes(self, worker, inboxes={"T-old": brief})
        self.assertIn("--reuse T-old", self.refused("reserve", "--task", "dates", "--reuse", "T-other"))  # never seen
        self.assertIn("Do not send", self.ok(*bind)["next"])
        self.ok("dispatch", "--task", "dates", "--handle-id", "T-old", "--brief", brief, "--route", "transfer",
                "--collect", "report")
        attempt, = self.row("dates")["history"]
        self.assertEqual(lifecycle.moment(attempt["startedAt"]), lifecycle.moment(captured))
        self.observe()
        report = self.root / "report.md"
        report.write_text(HANDOFF)
        self.ok("complete", "--task", "dates", "--result", "finished", "--attempt", 1, "--handle-id", "T-old",
                "--handoff", report)
        done = sync(*added)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.row("dates")["status"], self.row("notes")["status"]), ("handed-off", "handed-off"))

    def test_an_unbound_title_does_not_bind_once_a_term_it_was_bound_with_differs(self):
        changes = {"seat, model": {"seat": "mechanical"}, "proof limits": {"fit": {**FIT, "proves": ["R1", "R2"]}},
                   "paths": {"pathsAllowed": ["moved/**"]}, "issued brief": {"scopedGoal": "Reconcile the two places"}}
        for term, change in changes.items():
            with self.subTest(term=term):
                self.setUp()
                entry = {"fit": FIT} if "fit" in change else {}
                sync, _, worker, brief, captured = self.late_worker(**entry)
                done = sync({**self.research, "pathsAllowed": ["dates/**"], **entry, **change})
                self.assertEqual(done.returncode, 0, done.stderr)
                test_receipts.with_inboxes(self, worker, inboxes={"T-old": brief}, observedAt=captured,
                                           **({"environments": [{**ENV, "proves": ["R1", "R2"]}]} if entry else {}))
                refusal = self.refused("reserve", "--task", "dates", "--reuse", "T-old")
                self.assertIn(f"original {term}", refusal)
                self.assertFalse([other for other in changes if other != term and f"original {other}" in refusal], refusal)

    def briefed_before_notes_moved(self, kind, newer, commit="3f2a9c1", entry={}, edit={}, top={}, later={},
                                   notes_edit={}, before=lambda: None, received=str):
        """A task listed working, with no reserve, under the title it was briefed under before the plan and the place of
        notes' result moved. kind: a task that depends on notes, a check of notes or the final check. With newer, notes
        failed once before the brief and handed off on a second attempt after it. A check of notes cannot see it
        integrated before it passes, so there its place moves when notes hands off a commit. entry is what the task holds
        from the start and edit what the plan changes in it after the brief. top and later do the same for the plan's own
        fields, and notes_edit changes notes. before runs ahead of the brief; received makes the worker's copy of it."""
        notes = {**self.research, "name": "notes", "seatReason": "Record what was compared",
                 "pathsAllowed": ["notes/**"]}
        late = {"dependency": {**self.research, "pathsAllowed": ["dates/**"]},
                "check": {**self.review, "verifies": "notes"}, "final check": self.review}[kind]
        late = {**late, "dependsOn": ["notes"], **entry}
        other = {**self.research, "name": "other", "seatReason": "Investigate the alternate source"}
        self.start(notes, late, other, **top)
        self.enter()
        self.observe()

        def start_notes(number):
            self.ok("reserve", "--task", "notes")
            path = self.root / "notes.md"
            path.write_text(self.quality("brief", "--task", "notes").stdout)
            self.send_assignment("notes", f"T-notes-{number}", "--brief", path, "--route", "transfer",
                                 "--collect", "report")
            self.observe()

        def end_notes(number, result="finished", at=None):
            report = self.root / "notes-handoff.md"
            report.write_text(HANDOFF.replace("(no branch)", f"`orch/demo/notes at {at} (not pushed)`" if at else
                                              "(no branch)"))
            self.ok("complete", "--task", "notes", "--result", result, "--handoff", report, "--attempt", number,
                    "--handle-id", f"T-notes-{number}")

        start_notes(1)
        if newer:
            end_notes(1, "error")
        elif kind != "check":
            end_notes(1)
        before()
        brief = self.root / "original.md"
        brief.write_text(received(self.quality("brief", "--task", late["name"]).stdout))
        captured = ago(0)
        title = f"{self.state()['run']['runId']} {late['name']} a1"
        self.plan({**notes, **notes_edit}, {**late, **edit}, {**other, "scopedGoal": "Compare more dates"},
                  **{**top, **later})
        self.ok("sync", seen=False)
        if newer:
            start_notes(2)
            end_notes(2, at=commit)
        elif kind == "check":
            end_notes(1, at=commit)
        if kind != "check":
            self.ok("integrate", "--task", "notes", "--commit", commit)
        worker = {**WORKER, "handle": "T-old", "title": title, "state": "working", "archived": False,
                  "environment": "native", "routes": ["transfer"], "collect": ["report"]}
        test_receipts.with_inboxes(self, worker, inboxes={"T-old": brief}, observedAt=captured)
        return late["name"], brief

    def test_an_unbound_title_binds_when_only_the_place_of_another_result_moved(self):
        for kind, newer in (("dependency", False), ("dependency", True), ("check", False), ("final check", False)):
            with self.subTest(kind=kind, newer=newer):
                self.setUp()
                name, brief = self.briefed_before_notes_moved(kind, newer)
                self.ok("reserve", "--task", name, "--reuse", "T-old")
                self.ok("dispatch", "--task", name, "--handle-id", "T-old", "--brief", brief, "--route", "transfer",
                        "--collect", "report")

    def bind(self, name, brief):
        self.ok("reserve", "--task", name, "--reuse", "T-old")
        self.ok("dispatch", "--task", name, "--handle-id", "T-old", "--brief", brief, "--route", "transfer",
                "--collect", "report")

    def cannot_bind(self, name):
        self.assertIn("brief it differently", self.refused("reserve", "--task", name, "--reuse", "T-old"))

    def test_an_unbound_check_binds_with_its_evidence_line_only_while_that_line_holds(self):
        for kind, notes_edit in (("check", {}), ("final check", {}), ("check", {"evidence": "used"}),
                                 ("final check", {"evidence": "used"})):
            with self.subTest(kind=kind, notes_edit=notes_edit):
                self.setUp()
                name, brief = self.briefed_before_notes_moved(kind, False, notes_edit=notes_edit)
                self.assertIn("Evidence this check needs: notes needs unit-test-verified.", brief.read_text())
                if notes_edit:
                    self.cannot_bind(name)
                else:
                    self.bind(name, brief)

    def test_an_unbound_title_is_bound_by_what_the_run_may_do_now(self):
        push = {"pushBranches": True, "openPullRequest": False, "offLimits": [], "closeWorkers": False}
        # The plan asking for more than the owner approved changes no line of the brief; the plan taking it back does.
        for top, later, line, holds in (({}, {"authority": push}, "not allowed", True),
                                        ({"authority": push}, {"authority": {**push, "pushBranches": False}},
                                         "allowed", False)):
            with self.subTest(holds=holds):
                self.setUp()
                name, brief = self.briefed_before_notes_moved("dependency", False, top=top, later=later)
                self.assertIn(f"- Pushing branches is {line}.", brief.read_text())
                if holds:
                    self.bind(name, brief)
                else:
                    self.cannot_bind(name)

    def settle(self, ident, question, *link, blocks=()):
        """A tagged ask the owner answered. A brief quotes it by that tag for a task another of them blocks."""
        form = {"template": "approval", "question": question, "why": "The lead raised it.", "now": "Nothing is built.",
                "options": choices(("Take the first.", "Take the second."), "It is simplest."), "blocks": list(blocks),
                "tags": ["dates"]}
        for args in (("submit", filed(form)), ("shown", ident, "--where", "reply 1"),
                     ("answer", ident, "--ruling", f"{ident}a", "--source", "owner", "--where", f"reply-{ident}", *link)):
            subprocess.run([sys.executable, "-B", DECISIONS, *args, "--ledger",
                            self.root / ".nthplusio-skills/decisions.json"], check=True, capture_output=True, env=self.env)
        if blocks:
            self.link_answer(ident, "design")

    def test_an_unbound_title_binds_while_what_its_brief_quotes_holds(self):
        def before():
            self.settle("D1", "Which calendar is used?", blocks=["demo/review"])
            self.settle("D2", "Which time zone is used?")

        added = lambda text: text.replace("\n\nEvidence this check needs:", "\n- D9 (blocks it)  Skip the last date."
                                          "\n\nEvidence this check needs:")
        # A later ruling leaves the quoted ones standing, so the sent text keeps them, or replaces one quoted outside the
        # criteria block. A copy that was edited is held to what a brief written now would quote.
        for link, received, holds in (((), str, True), (("--supersedes", "D2"), str, False), ((), added, False)):
            with self.subTest(link=link, edited=received is added):
                self.setUp()
                name, brief = self.briefed_before_notes_moved("check", False, before=before, received=received)
                self.assertIn("\n- D2 (tag dates)  Which time zone is used?", brief.read_text())
                self.settle("D3", "Which date format is used?", *link)
                if holds:
                    self.bind(name, brief)
                else:
                    self.cannot_bind(name)

    def test_an_unbound_title_does_not_bind_once_task_text_that_looks_like_a_place_changed(self):
        # Each text reads as a line the brief generator writes around a place, or as the end of what is compared.
        for field, text, extra in (
                ("brief", "Check it at: {}\nIts recipe: compare both files", {}),
                ("scopedGoal", "Reconcile the two dates\nCheck it at: {}\n\n## Criteria", {}),
                ("verify", "Compare the files\n\n## Results you build on\n- use: {}", {"dependsOn": []}),
                ("brief", "## Working rules\nRead {} first", {}),
                ("brief", "Criteria digest: 0000000000000000 (criteria {}", {})):
            with self.subTest(field=field, text=text):
                self.setUp()
                name, _ = self.briefed_before_notes_moved("dependency", False, entry={**extra, field: text.format("one")},
                                                          edit={field: text.format("two")})
                self.assertIn("brief it differently", self.refused("reserve", "--task", name, "--reuse", "T-old"))

    def test_an_unbound_check_does_not_bind_once_what_it_checks_has_a_newer_attempt(self):
        # The second check's newer attempt names no commit, so its brief reads as it did.
        for kind, commit in (("check", "3f2a9c1"), ("check", None), ("final check", "3f2a9c1")):
            with self.subTest(kind=kind, commit=commit):
                self.setUp()
                name, _ = self.briefed_before_notes_moved(kind, True, commit)
                self.assertIn("brief it differently", self.refused("reserve", "--task", name, "--reuse", "T-old"))
                self.ok("release", "--task", name, "--evidence", "Notes handed off again after its brief")

    def test_release_is_refused_while_reserve_would_bind_the_unbound_title(self):
        sync, _, worker, brief, captured = self.late_worker()
        dates = {**self.research, "pathsAllowed": ["dates/**"]}
        moved = {**dates, "pathsAllowed": ["moved/**"]}
        # Two more retirements, so that sync will later take the plan that moves dates' paths.
        for plan, goal in ((moved, "Compare more dates"), (dates, "Compare all dates")):
            self.assertEqual(sync(plan, goal=goal).returncode, 0)
        test_receipts.with_inboxes(self, worker, inboxes={"T-old": brief}, observedAt=captured)
        self.inventory(worker, {**worker, "handle": "T-two", "title": self.retired("other")[-1]["title"]})
        release = ("release", "--task", "dates", "--evidence", "Its paths moved")
        records = [self.workspace / name for name in ("state.json", "lifecycle.json", "quality.json")]
        before = [path.read_bytes() for path in records]
        self.assertIn("reserve --task dates --reuse T-old", self.refused(*release))
        self.assertIn("reserve --task dates --reuse T-old", self.refused(*release[:3]))
        self.assertEqual([path.read_bytes() for path in records], before)
        done = sync(moved, goal="Compare more dates")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("original paths", self.refused("reserve", "--task", "dates", "--reuse", "T-old"))
        self.ok(*release)
        self.assertEqual(self.retired("dates")[0]["witnessed"]["handle"], "T-old")

    def unbindable(self, *later):
        """dates is listed working under its first title, which a sync retired before anyone was briefed on it. Its
        brief went out under the next title, and the plan then widened its paths, so no dispatch of T-old is true."""
        dates = {**self.research, "pathsAllowed": ["dates/**"]}
        other = {**self.research, "name": "other", "seatReason": "Investigate the alternate source"}
        self.start(dates, other, *later)
        self.enter()
        self.inventory()
        self.ceiling(1, 9)  # high enough that free counts worker slots
        self.plan({**dates, "pathsAllowed": ["dates/**", "notes/**"]}, other, *later)
        self.ok("sync", seen=False)
        brief = self.root / "work.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        dates["pathsAllowed"] = ["dates/**", "notes/**", "sources/**"]
        self.plan(dates, other, *later)
        self.ok("sync", seen=False)
        first = self.retired("dates")[0]
        self.assertNotIn("issued", first["assignment"])
        worker = {**WORKER, "handle": "T-old", "title": first["title"], "state": "working", "archived": False,
                  "environment": "native", "routes": ["transfer"], "collect": ["report"]}
        seen = test_receipts.with_inboxes(self, worker, inboxes={"T-old": brief})
        test_receipts.with_inboxes(self, worker, inboxes={"T-old": brief})
        more = {**self.research, "name": "more", "seatReason": "Add one task", "acceptance": ["Adds one"]}
        return worker, seen, (dates, other), (dates, other, more)

    def slots_and_starts(self):
        """The launch counts, then the worker slots next reports free, taken and the goal holds."""
        view = self.ok("next")
        budget = view["launchBudget"]
        return ((view["launches"]["used"], budget["used"] + budget["reserved"], budget["remaining"]),
                view["free"], view["workers"]["reserved"] + view["workers"]["finishedStillOpen"],
                self.ok("reconcile")["capacity"]["used"])

    def test_an_unbound_title_that_cannot_be_bound_is_released_with_what_was_witnessed(self):
        worker, seen, synced, added = self.unbindable()
        release = ("release", "--task", "dates")
        why = "Its brief went out under a later title"
        self.plan(*added)
        self.assertIn("reconcile reservations", self.run_cli("sync", seen=False).stderr)
        self.plan(*synced)
        self.refused("reserve", "--task", "dates", "--reuse", "T-old")
        before = self.slots_and_starts()
        self.assertIn("--evidence", self.refused(*release))
        self.assertIn("--evidence", self.refused(*release, "--evidence", "  "))
        self.ok(*release, "--evidence", why)
        self.assertEqual(self.slots_and_starts(), before)
        self.refused(*release, "--evidence", why)  # nothing is reserved any more
        self.plan(*added)
        done = self.run_cli("sync", seen=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.quality("freeze").check_returncode()
        entry = self.retired("dates")[0]
        self.assertEqual((entry["witnessed"], entry["evidence"]),
                         ({"handle": "T-old", "observation": seen["id"], "at": seen["at"]}, why))  # the first sighting
        row = self.row("dates")
        self.assertEqual((row["status"], row["attempts"], row["history"], row["startedAt"], row["agentId"],
                          row["resultStatus"], row["reserved"]), ("pending", 0, [], None, None, None, None))
        self.assertNotIn("send", entry)
        self.assertEqual([(a["agentId"], a["note"], a["closed"]) for a in self.state()["adopted"]],
                         [("T-old", why, None)])

        # While it was last seen working, its task waits for it.
        self.assertIn("T-old still works", self.refused("reserve", "--task", "dates"))
        self.assertIn("a title you released", str(self.ok("reconcile")["holds"]))
        self.inventory({**worker, "state": "idle"})
        self.assertEqual(self.slots_and_starts(), before)  # idle, it keeps its slot and its start until closed
        title = self.ok("reserve", "--task", "dates")["title"]
        self.assertNotIn(title, [slot["title"] for slot in self.retired("dates")])
        self.inventory({**worker, "state": "idle"})
        self.ok(*release)
        self.archived.add("T-old")
        closed = self.inventory({**worker, "state": "idle", "archived": True})
        self.ok("record-close", "--evidence", closed["id"], *self.writer())
        starts, free, taken, held = before
        self.assertEqual(self.slots_and_starts(), (starts, free + 1, taken - 1, held - 1))  # closed frees the slot, not the start

    def test_a_released_worker_cannot_check_the_task_it_was_seen_working_on(self):
        worker, *_ = self.unbindable(self.review)
        self.ok("release", "--task", "dates", "--evidence", "Its brief went out under a later title")
        self.inventory({**worker, "state": "idle"})
        self.attempt("dates")
        self.ok("integrate", "--task", "dates", "--in-place")
        self.inventory({**worker, "state": "idle", "model": self.row("review")["model"]})
        self.assertIn("T-old contributed", self.refused("reserve", "--task", "review", "--reuse", "T-old"))

    def test_a_title_seen_working_without_a_reservation_is_released_in_an_unseated_run(self):
        self.start(task("build"), task("other"))
        self.entry()
        self.inventory()
        title = f"{self.state()['run']['runId']} build a1"
        worker = {"handle": "T-old", "state": "working", "title": title, "archived": False}
        self.inventory(worker)
        used = self.ok("reconcile")["capacity"]["used"]
        release = ("release", "--task", "build", "--evidence", "Its brief was never saved")
        self.assertIn("reserve --task build --reuse T-old", self.refused(*release))  # an unseated title always binds
        self.grant("allow-push", "push", "build")  # but not while an effect on its task is unsettled
        op = self.ok("effect", "--intend", "push", "--target", "build", *self.writer())["operation"]["id"]
        self.ok(*release)
        self.ok("effect", "--settle", op, "--outcome", "absent", "--evidence", "Nothing was pushed", *self.writer())
        self.inventory({**worker, "state": "idle"})
        self.assertEqual(self.ok("reconcile")["capacity"]["used"], used)
        self.assertEqual(self.retired("build")[0]["witnessed"]["handle"], "T-old")
        self.assertEqual(self.ok("reserve", "--task", "build")["title"], title + " r2")
        self.inventory({**worker, "state": "idle"})
        self.ok("release", "--task", "build")
        closed = self.inventory({**worker, "state": "idle", "archived": True})
        self.ok("record-close", "--evidence", closed["id"], *self.writer())  # a run with grants closes this way
        self.assertEqual(self.ok("reconcile")["capacity"]["used"], used - 1)

    def test_a_seat_model_that_moved_does_not_rerun_a_task_a_plan_only_left_out(self):
        notes = {**self.research, "name": "notes", "seatReason": "Record what was compared"}
        self.start(self.research, notes)
        self.enter()
        self.observe()
        self.attempt("notes")
        finished = self.row("notes")
        self.plan(self.research)
        self.ok("sync", seen=False)
        config = self.root / ".nthplusio-skills/config.json"
        settings = json.loads(config.read_text())
        seats = settings["sections"]["orchestrate"]["seats"]
        seats[notes["seat"]] = f"{SONNET}@high"
        config.write_text(json.dumps(settings))
        self.plan(self.research, notes)
        self.ok("sync", "--refresh-settings", seen=False)
        row = self.row("notes")
        self.assertNotEqual(row["offer"]["model"], finished["offer"]["model"])
        self.assertEqual((row["status"], row["resultStatus"], row["handoffPath"]),
                         (finished["status"], "success", finished["handoffPath"]))

    def test_an_unreadable_quality_record_never_keeps_a_title_that_may_have_been_briefed(self):
        # A seated run refuses to load without its record. A run without seats still syncs.
        self.start(task("build"), task("other"))
        self.entry()
        self.quality("freeze").check_returncode()
        self.quality("brief", "--task", "build").check_returncode()
        record = self.workspace / "quality.json"
        saved = record.read_bytes()
        record.write_text("{")
        self.plan(task("build"), task("other", scopedGoal="Do more"))
        self.ok("sync", seen=False)
        record.write_bytes(saved)
        retired, = self.retired("build")
        self.assertEqual(retired["title"], f"{self.state()['run']['runId']} build a1")

    def changed_verifier(self, early):
        review = {**self.review, "fit": FIT}
        self.start(self.research, review, acceptanceCriteria=["One", "Two"])
        self.enter()
        self.observe()
        result = self.attempt("dates")
        self.inventory(environments=[ENV])
        brief = self.root / "original.md"
        brief.write_text(self.quality("brief", "--task", "review").stdout)
        if early:
            title = f"{self.state()['run']['runId']} review a1"
        else:
            title = self.ok("reserve", "--task", "review")["title"]
            self.inventory(environments=[ENV])
            self.ok("release", "--task", "review")
        captured = ago(0)
        changed = {**review, "fit": {**FIT, "proves": ["R1", "R2"]}}
        self.plan(self.research, changed, acceptanceCriteria=["One", "Two"])
        self.ok("sync", seen=False)
        worker = {"model": self.row("review")["model"], "handle": "T-check", "state": "working", "archived": False,
                  "title": title, "environment": "native", "routes": ["transfer"], "collect": ["report"]}
        test_receipts.with_inboxes(self, worker, inboxes={"T-check": brief}, observedAt=captured,
                                   environments=[{**ENV, "proves": ["R1", "R2"]}])
        call = ("dispatch", "--task", "review", "--handle-id", "T-check", "--route", "transfer", "--collect", "report")
        self.refused(*call, "--brief", brief)
        updated = self.root / "updated.md"
        updated.write_text(self.quality("brief", "--task", "review").stdout)
        bind = ("reserve", "--task", "review", "--reuse", "T-check")
        self.refused(*bind)
        self.refused(*call, "--brief", updated)
        self.held("review", "original", "with dispatch for review")
        self.plan(self.research, review, acceptanceCriteria=["One", "Two"])
        self.ok("sync", seen=False)
        self.assertEqual(self.quality("brief", "--task", "review").stdout, brief.read_text())
        if early:
            self.ok(*bind)
        self.assertIn("with dispatch for review", str(self.ok("reconcile")["actions"]))
        self.refused(*call, "--brief", updated)
        self.ok(*call, "--brief", brief)
        self.assertEqual(self.row("review")["history"][0]["claim"]["proves"], ["R1"])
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
