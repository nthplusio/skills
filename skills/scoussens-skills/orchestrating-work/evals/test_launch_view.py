"""Ask eligibility.py directly whether a task may start, on a real run read at a set time.

test_preflight.py checks that next, reserve and effect give the same answer. Here each refusal kind has one state that
raises it, and the state next to it that does not wherever a mistake could hide."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
import subprocess
import sys
from unittest.mock import patch

from test_acceptance import GoalRuns, HANDOFF, WORKER
from test_operations import ENV, FIT
from test_run import DECISIONS, SCRIPT, as_recorded, asked, task
import test_denials
import test_operations
import test_planning
import test_receipts

sys.path.insert(0, str(SCRIPT.parent))
import eligibility  # noqa: E402
import intake  # noqa: E402
import run as recorder  # noqa: E402

THREAD, SUBAGENT = recorder.fallback_kinds()
CLOSES = {"pushBranches": False, "openPullRequest": False, "offLimits": [], "closeWorkers": True}
SEND = {"kind": THREAD, "route": "transfer", "collect": "report"}


class Launches(GoalRuns):
    inventory = test_operations.Operations.inventory
    grant = test_operations.Operations.grant
    ceiling = test_operations.Operations.ceiling
    launch_intent = test_operations.Operations.launch_intent
    assignment = test_operations.Operations.assignment
    entry = test_receipts.ReservationReceipts.entry
    deny = test_denials.LaunchDenials.deny

    def view(self, after=timedelta()):
        with patch.dict(os.environ, self.env, clear=True), intake.invocation():
            return eligibility.read(recorder.Run(self.workspace, at=datetime.now(timezone.utc) + after))

    def kind(self, name, stage="reserve", handle=None, after=timedelta(), **how):
        """The kind of the first refusal, or None when the task may start."""
        refusal, terms = self.view(after).check(name, stage, handle, **how)
        self.assertEqual(refusal is None, terms is not None)
        return refusal and refusal.get("kind", refusal["message"])

    def ask(self, *blocks):
        done = subprocess.run([sys.executable, "-B", str(DECISIONS), *asked("Which branch?", blocks=blocks),
                               "--ledger", str(self.root / ".nthplusio-skills/decisions.json")],
                              env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def pair(self, **extra):
        return ({**self.research, **extra},
                {**self.research, "name": "other", "seatReason": "Resolve conflicting sources for other", **extra})


class Attempts(Launches):
    """What the task itself has left to do."""
    settings = {"limits": {"concurrent": 6}, "retry": {"rounds": 0}}

    def test_each_state_of_an_attempt(self):
        self.start(task("free"), task("running"), task("done"), task("garbled"), task("failed"), task("gone"),
                   task("after", dependsOn=["running"]), task("final", "verifier", dependsOn=["done"]))
        for name in ("running", "done", "garbled", "failed"):
            self.dispatch(name)
        self.finish("done")
        self.finish("garbled", "no headings here")
        self.finish("failed", "## Status\nblocked\n")
        self.plan(*[t for t in json.loads((self.workspace / "plan.json").read_text())["tasks"] if t["name"] != "gone"])
        self.ok("sync")
        for name, kind in {"free": None, "running": "running", "done": "passed", "garbled": "resend",
                           "failed": "attempts", "gone": "missing-task", "after": "dependency",
                           "final": "integration"}.items():
            with self.subTest(name):
                self.assertEqual(self.kind(name), kind)
        self.integrate("done")
        self.assertIsNone(self.kind("final"))

    def test_a_failed_final_check_waits_for_a_fix(self):
        self.start(task("a"), task("final", "verifier", dependsOn=["a"], maxAttempts=3))
        self.dispatch("a")
        self.finish("a")
        self.integrate("a")
        self.dispatch("final")
        self.finish("final", "## Verification\nverifier-failed\n")
        self.assertEqual(self.kind("final"), "final-hold")

    def test_plan_and_owner_holds(self):
        self.start(task("held", hold="vendor access"), task("old", supersededBy=["new"]), task("new"), task("asked"))
        self.ask("demo/asked")
        for name, kind in {"held": "plan-hold", "old": "superseded", "asked": "decision", "new": None}.items():
            with self.subTest(name):
                self.assertEqual(self.kind(name), kind)

    def test_a_reservation_waits_for_its_worker_unless_the_task_is_held_since(self):
        self.start(task("a"), task("b"))
        self.ok("reserve", "--task", "a")
        self.assertEqual(self.kind("a"), "reserved")
        self.assertIsNone(self.kind("a", "dispatch", "T-a", **SEND))
        self.ask("demo/a")
        refusal, _ = self.view().check("a")
        self.assertEqual((refusal["kind"], refusal["blockedBy"]["kind"]), ("unused", "decision"))

    def test_records_that_cannot_be_trusted_hold_every_task(self):
        self.start(task("a"))
        self.quality("freeze").check_returncode()
        self.plan(task("a"), task("new", acceptance=["Loads"]))
        self.ok("sync")
        self.assertEqual(self.kind("a"), "quality-drift")
        ledger = self.root / ".nthplusio-skills/decisions.json"
        self.quality("freeze").check_returncode()
        self.assertIsNone(self.kind("a"))
        ledger.write_text("{")
        self.assertEqual(self.kind("a"), "ledger-fault")
        ledger.unlink()
        (self.workspace / "quality.json").write_text("{")
        self.assertEqual(self.kind("a"), "quality-fault")


class Scope(Launches):
    """What the owner, the goal and other operations allow."""

    def test_owner_limits_and_prohibitions(self):
        self.start(*self.pair(), {**self.research, "name": "third", "seatReason": "Compare both archives"})
        self.enter()
        self.inventory()
        self.assertIsNone(self.kind("dates"))
        self.deny("dat*")
        self.assertEqual((self.kind("dates"), self.kind("other")), ("authority", None))
        self.ceiling(1, 1)
        self.ok("reserve", "--task", "other")
        self.assertEqual(self.kind("third"), "launch-budget")
        self.original("msg-7", "pause", "Pause until Monday", release="Monday")
        self.ok("record", "--kind", "pause", "--scope", "goal", "--principal", "owner", "--source-ref", "msg-7",
                "--authenticated", "--text", "Pause until Monday", *self.writer())
        self.assertEqual(self.kind("third"), "pause")

    def test_a_withdrawn_run_launches_nothing(self):
        self.begin("one")
        self.enter()
        self.observe()
        self.withdraw(self.ok)
        self.assertEqual(self.kind("dates"), "ended")

    def test_an_open_launch_blocks_every_check_but_its_own(self):
        self.start(*self.pair())
        self.enter()
        self.inventory()
        op = self.launch_intent("dates")
        self.assertEqual((self.kind("dates"), self.kind("other")), ("pending-effect", None))
        self.assertIsNone(self.kind("dates", "launch", effect=op))
        self.assertEqual(self.kind("dates", "launch", effect="op-other"), "pending-effect")

    def test_a_changed_decision_is_reviewed_first(self):
        self.start(*self.pair())
        self.enter()
        self.inventory()
        self.ask("demo/dates")
        self.ok("review-decisions", "--impact", "Nothing decided yet", "--area", "R1", "settled",
                "Neither source provides a reliable date")
        ledger = self.root / ".nthplusio-skills/decisions.json"
        for args in (("shown", "D1", "--where", "reply 1"),
                     ("answer", "D1", "--source", "owner", "--where", "owner message", "--ruling", "Use main")):
            for command in as_recorded(ledger, args):
                subprocess.run([sys.executable, "-B", DECISIONS, *command, "--ledger", ledger], env=self.env,
                               check=True, capture_output=True)
        self.link_answer("D1", "design")
        self.assertEqual((self.kind("dates"), self.kind("other")), ("decision-review", None))


class Slots(Launches):
    settings = {"limits": {"concurrent": 2, "hours": 1}}

    def finish_open(self, name):
        """Finish a task whose agent the lead may close, so until then it holds a slot."""
        self.finish(name)
        self.integrate(name)

    def test_slots_paths_and_hours(self):
        self.start(task("a"), task("b"), task("c"), task("clash", pathsAllowed=["packages/a/sub/**"]), authority=CLOSES)
        self.dispatch("a", "--route", "shared")
        self.assertEqual((self.kind("b"), self.kind("clash")), (None, "path-conflict"))
        self.assertIsNone(self.kind("clash", "dispatch", "T-clash", **SEND))  # It works in its own checkout.
        self.assertEqual(self.kind("clash", "dispatch", "T-clash", **{**SEND, "route": "shared"}), "path-conflict")
        self.dispatch("b")
        self.assertEqual(self.kind("c"), "concurrent")
        self.finish_open("a")
        self.assertEqual(self.kind("c"), "open-workers")
        self.assertIsNone(self.kind("c", handle="T-a"))
        self.assertEqual(self.kind("c", handle="T-stranger"), "open-workers")
        self.ok("close", "--handle-id", "T-a")
        self.assertIsNone(self.kind("c"))
        self.assertEqual(self.kind("c", after=timedelta(hours=1)), "hours")
        self.assertEqual(self.kind("c", handle="T-stranger"), "reuse")

    def test_a_handle_does_one_job(self):
        self.start(task("a"), task("b"), authority=CLOSES)
        self.dispatch("a")
        self.assertEqual(self.kind("b", "dispatch", "T-a", **SEND), "busy-handle")
        self.finish_open("a")
        self.ok("reserve", "--task", "b", "--reuse", "T-a")
        self.assertEqual(self.kind("b", "dispatch", "T-b", **SEND), "wrong-handle")
        self.assertIsNone(self.kind("b", "dispatch", "T-a", **SEND))
        self.ok("release", "--task", "b")
        self.ok("close", "--handle-id", "T-a")
        self.assertEqual(self.kind("b", "dispatch", "T-a", **SEND), "closed")

    def test_runs_under_one_root_share_slots(self):
        self.start(task("a"))
        self.dispatch("a")
        self.use("second")
        self.start(task("b"), task("c"), rootSlug="second")
        self.assertIsNone(self.kind("c"))
        self.dispatch("b")
        self.assertEqual(self.kind("c"), "shared-capacity")

    def test_an_unreadable_run_hides_the_free_slots(self):
        self.start(self.research)
        self.enter()
        self.inventory()
        broken = self.root / ".orchestrate/broken/state.json"
        broken.parent.mkdir()
        broken.write_text("{")
        self.assertEqual(self.kind("dates"), "capacity-unknown")


class Workers(Launches):
    """What the host shows of the worker, for a run whose plan names seats."""

    def test_a_reservation_needs_a_fresh_listing_without_its_title(self):
        self.start(self.research)
        self.enter()
        self.assertEqual(self.kind("dates"), "inventory")
        title = f"{self.state()['run']['runId']} dates a1"
        self.inventory({**WORKER, "handle": "T-old", "title": title})
        self.assertEqual(self.kind("dates"), "matching-title")
        self.inventory()
        self.assertIsNone(self.kind("dates"))
        self.assertIsNone(self.kind("dates", after=timedelta(minutes=14)))
        self.assertEqual(self.kind("dates", after=timedelta(minutes=16)), "inventory")
        self.assertEqual(self.kind("dates", "prepare", "T-old", **SEND), "reservation-required")
        self.assertEqual(self.kind("dates", "dispatch", "T-old", **SEND), "reservation-required")

    def test_the_idle_worker_must_match_its_seat_before_the_brief_goes_out(self):
        self.assignment()
        for change, kind in (({}, None), ({"effort": "low"}, "model"), ({"state": "blocked"}, "reuse"),
                             ({"routes": ["shared"]}, "worker-fit"), ({"title": "another"}, "matching-title")):
            with self.subTest(change=change):
                self.inventory({**self.worker, **change})
                self.assertEqual(self.kind("dates", "prepare", "T-one", **SEND), kind)
        self.inventory(self.worker, profiles={"primary": {"state": "limited", "evidence": "quota exceeded"}})
        self.assertEqual(self.kind("dates", "prepare", "T-one", **SEND), "provider")

    def test_a_worker_of_another_run_is_not_available(self):
        self.use("first")
        self.start(self.research, rootSlug="first")
        self.enter()
        self.inventory()
        self.ok("adopt", "--handle-id", "T-one", "--note", "Idle since an earlier question")
        self.use("demo")
        self.assignment()
        self.inventory(self.worker)
        self.assertEqual(self.kind("dates", "prepare", "T-one", **SEND), "sibling-handle")

    def test_a_sent_brief_is_recorded_once_and_never_sent_again(self):
        self.assignment()
        self.inventory(self.worker)
        send = self.ok(*self.call, "--prepare")["send"]
        self.assertEqual(self.kind("dates", "prepare", "T-one", **SEND), "delivery")
        self.assertEqual(self.kind("dates", "dispatch", "T-one", **SEND), "delivery")
        self.inventory({**self.worker, "state": "working", "delivery": {"id": send["id"], "state": "received"}})
        self.assertIsNone(self.kind("dates", "dispatch", "T-one", **SEND))
        self.assertEqual(self.kind("dates", "dispatch", "T-two", **SEND), "delivery")

    def test_a_worker_that_started_early_is_recorded_from_its_inbox(self):
        self.assignment()
        self.inventory({**self.worker, "state": "working"})
        self.assertEqual(self.kind("dates", "launch"), "launch-receipt")
        self.assertEqual(self.kind("dates", "dispatch", "T-one", **SEND), "brief")
        test_receipts.with_inboxes(self, {**self.worker, "state": "working"}, inboxes={"T-one": self.root / "work.md"})
        self.assertIsNone(self.kind("dates", "dispatch", "T-one", **SEND))
        self.inventory({**self.worker, "state": "working"}, {**self.worker, "handle": "T-two", "state": "working"})
        self.assertEqual(self.kind("dates", "launch"), "launch-disputed")

    def test_a_plan_edited_before_the_start_was_seen_cannot_record_it(self):
        self.assignment()
        self.inventory()
        self.ok("release", "--task", "dates")
        self.plan({**self.research, "seat": "general"})
        self.ok("sync", seen=False)
        test_receipts.with_inboxes(self, {**self.worker, "state": "working"}, inboxes={"T-one": self.root / "work.md"})
        self.assertEqual(self.kind("dates", "dispatch", "T-one", **SEND), "assignment")

    def test_an_unreserved_start_is_bound_before_anything_else(self):
        self.start(self.research)
        self.enter()
        self.inventory()
        title = f"{self.state()['run']['runId']} dates a1"
        self.inventory({**WORKER, "handle": "T-late", "title": title, "state": "working", "archived": False,
                        "routes": ["transfer"], "collect": ["report"]})
        view = self.view()
        refusal, _ = view.check("dates", "launch")
        self.assertEqual((refusal["kind"], refusal["handle"]), ("unbound", "T-late"))
        self.assertEqual(view.reservations["dates"]["state"], "unbound")

    def test_a_check_goes_to_a_worker_that_did_not_do_the_work(self):
        self.start(self.research, self.review)
        self.enter()
        self.observe()
        self.attempt("dates")
        worker = {**WORKER, "archived": False, "routes": ["transfer"], "collect": ["report"]}
        maker, = self.handles()
        self.ok("adopt", "--handle-id", "T-fresh", "--note", "Idle since an earlier question")
        self.inventory({**worker, "handle": maker}, {**worker, "handle": "T-fresh"})
        self.assertEqual(self.kind("review", handle=maker), "independence")
        self.assertIsNone(self.kind("review", handle="T-fresh"))
        self.ok("reserve", "--task", "review")
        self.assertEqual(self.kind("review", "prepare", "T-fresh", **SEND), "reuse-required")

    def test_scarce_environments_and_storage(self):
        fit = {**FIT, "environment": "native"}
        self.start(*self.pair(fit=fit))
        self.enter()
        self.inventory()
        self.assertEqual(self.kind("dates"), "environment")
        self.inventory(environments=[{**ENV, "tools": []}])
        self.assertEqual(self.kind("dates"), "worker-fit")
        self.inventory(environments=[{**ENV, "locations": {"scratch": 79}}], resources=[])
        refusal, _ = self.view().check("dates")
        self.assertEqual((refusal["kind"], refusal["shortfall"]), ("storage", 1))
        self.inventory(environments=[ENV])
        view = self.view()
        refusal, terms = view.check("dates")
        self.assertEqual((refusal, terms["claim"]["location"]), (None, "scratch"))
        # Each fits alone, but only one fits in the space both would claim.
        self.assertIsNone(view.check("other")[0])
        self.assertEqual(view.batch(["dates", "other"])["launchable"], ["dates"])
        self.assertEqual(view.batch(["other", "dates"])["launchable"], ["other"])


class DisplacedWorker(Launches):
    settings = {"limits": {"concurrent": 3}}

    def test_a_replaced_worker_must_stop_before_the_retry(self):
        self.start(task("build"), task("other"))
        self.entry()
        self.inventory()
        old = {"handle": "T-old", "state": "working", "title": self.ok("reserve", "--task", "build")["title"],
               "archived": False}
        self.inventory()
        self.ok("release", "--task", "build")
        new = {**old, "handle": "T-new", "title": self.ok("reserve", "--task", "build")["title"]}
        self.inventory(new)
        self.ok("dispatch", "--task", "build", "--handle-id", "T-new")
        self.ok("complete", "--task", "build", "--result", "error")
        self.inventory(old)
        self.assertEqual(self.kind("build"), "still-working")
        self.assertEqual(self.kind("other", handle="T-old"), "busy-handle")
        self.inventory({**old, "state": "idle"})
        self.assertIsNone(self.kind("build"))


class Seats(GoalRuns):
    view, kind = Launches.view, Launches.kind
    settings, workers = test_planning.SeatBalance.settings, test_planning.SeatBalance.workers
    inventory, observe = test_planning.SeatBalance.inventory, test_planning.SeatBalance.observe
    fail_worker, escalate = test_planning.SeatBalance.fail_worker, test_planning.SeatBalance.escalate
    two_failures = test_planning.SeatBalance.two_failures

    def test_the_seat_limit_holds_new_work_and_a_limited_profile_holds_its_seats(self):
        self.two_failures()
        self.assertIsNone(self.kind("part3"))
        self.escalate("part2")
        self.assertEqual(self.kind("part3"), "seat-balance")
        test_operations.Operations.inventory(self, *self.inventory(),
                                             profiles={"primary": {"state": "limited", "evidence": "quota exceeded"}})
        self.ok("sync", "--model-event", "primary-limited", "--evidence", "quota exceeded")
        self.assertEqual(self.kind("part3"), "model-hold")


class WhoMayTakeIt(Launches):
    """How the worker was started. These refusals have no kind: waiting does not clear them."""
    LEAD = {"kind": recorder.LEAD_KIND}

    def test_the_lead_and_its_model_take_only_the_work_the_plan_gives_them(self):
        self.start(task("code"), task("mine", agent="lead"), task("slice", "subplanner"), task("read", pathsAllowed=[]),
                   task("done"), task("check", "verifier", verifies="done"))
        self.dispatch("done")
        self.finish("done")
        fixed = {**SEND, "kind": {**SUBAGENT, "model": False}}
        for name, handle, how, said in (
                ("code", "T-code", SEND, None),
                ("code", "lead", self.LEAD, "you would run it on the lead's own model"),
                ("code", "T-code", fixed, "a subagent would run it on the lead's own model"),
                ("read", "T-read", fixed, None),
                ("mine", "lead", self.LEAD, None),
                ("mine", "T-mine", self.LEAD, "--handle-id must be the run's writer"),
                ("mine", "T-mine", fixed, "a subagent would run it on the lead's own model"),
                ("slice", "lead", self.LEAD, "records only a worker task"),
                ("check", "lead", self.LEAD, "records only a worker task"),
                ("code", "T-code", {**SEND, "route": "push"}, "does not allow pushing branches"),
                ("code", "T-code", {"kind": {**THREAD, "workspace": "isolated"}}, "cannot see unpushed commits")):
            with self.subTest(name=name, handle=handle, how=how):
                refusal, _ = self.view().check(name, "dispatch", handle, **how)
                self.assertEqual(refusal is None, said is None)
                self.assertIn(said or "", (refusal or {"message": ""})["message"])
                self.assertNotIn("kind", refusal or {})

    def test_support_goes_to_a_delegate(self):
        self.start({**self.research, "support": "integration"})
        refusal, _ = self.view().check("dates", "prepare", "T-one", **{**SEND, "kind": SUBAGENT})
        self.assertIn("support requires a delegate", refusal["message"])
        self.use("plain")
        self.start(task("a"), rootSlug="plain")
        refusal, _ = self.view().check("a", "prepare", "T-a", **SEND)
        self.assertIn("requires a seated assignment", refusal["message"])


class Questions(Launches):
    """The view answers the same whatever it was asked before."""
    settings = {"limits": {"concurrent": 5}}

    def test_answers_do_not_depend_on_earlier_questions(self):
        self.start(*self.pair(fit=FIT), {**self.research, "name": "open", "seatReason": "Compare both archives"},
                   self.review)
        self.enter()
        self.inventory(environments=[ENV])
        self.ok("adopt", "--handle-id", "T-old", "--note", "Idle since an earlier question")
        self.quality("brief", "--task", "open").check_returncode()
        title = self.ok("reserve", "--task", "open")["title"]
        idle = {**WORKER, "archived": False, "routes": ["transfer"], "collect": ["report"], "environment": "native"}
        self.inventory({**idle, "handle": "T-old"}, {**idle, "handle": "T-new", "title": title, "environment": "plain"},
                       environments=[ENV])
        questions = [(name, "reserve", handle, {}) for name in ("dates", "other", "open", "review")
                     for handle in (None, "T-old")]
        questions += [("open", "prepare", handle, SEND) for handle in ("T-new", "T-old")]

        def answer(view, asked):
            return {(name, stage, handle): deepcopy(view.check(name, stage, handle, **how))
                    for name, stage, handle, how in asked}

        view = self.view()
        first = answer(view, questions)
        self.assertGreater(len({refusal and refusal["kind"] for refusal, _ in first.values()}), 2)
        self.assertIn("claim", first["dates", "reserve", None][1])
        self.assertEqual(answer(view, questions), first)
        self.assertEqual(answer(view, reversed(questions)), first)
        sorted_, batch = view.sort(), view.batch(["dates", "other"])
        self.assertEqual(answer(view, questions), first)
        self.assertEqual((view.sort(), view.batch(["dates", "other"])), (sorted_, batch))
        for asked in questions:
            with self.subTest(alone=asked[:3]):
                self.assertEqual(answer(self.view(), [asked]), {asked[:3]: first[asked[:3]]})

    def test_the_terms_of_one_stage_do_not_reach_another(self):
        self.start(task("a"))
        view = self.view()
        reserve = deepcopy(view.check("a"))
        _, dispatch = view.check("a", "dispatch", "T-a", **{**SEND, "route": "shared"})
        self.assertEqual(dispatch["route"], "shared")
        self.assertNotIn("route", reserve[1])
        self.assertEqual(view.check("a"), reserve)


class Sorting(Launches):
    settings = {"limits": {"concurrent": 2}, "retry": {"rounds": 1}}  # The failed worker stays open for its retry.

    def test_tasks_sort_by_what_they_wait_on_and_the_batch_leaves_out_shared_paths(self):
        self.start(task("again"), task("a"), task("inside", pathsAllowed=["packages/a/sub/**"]), task("c"), task("d"),
                   task("held", hold="vendor"), task("after", dependsOn=["a"]))
        self.dispatch("again")
        self.finish("again", "## Status\nblocked\n")
        view = self.view()
        self.assertEqual(view.free, 2)
        tasks = view.sort()
        self.assertEqual(tasks["ready"], ["a", "inside", "c", "d"])
        self.assertEqual([(r["task"], r["attempt"], r["of"]) for r in tasks["retry"]], [("again", 2, 2)])
        self.assertEqual((tasks["waiting"], tasks["held"], tasks["exhausted"]), ({"after": ["a"]}, {}, []))
        self.assertEqual(tasks["preflight"]["held"]["fresh"]["kind"], "plan-hold")
        batch = view.batch([*tasks["ready"], "again"])
        self.assertEqual((batch["launchable"], batch["serialized"]), (["a", "c"], {"inside": "a"}))
        batch = view.batch(["inside", "a", "again"])  # The caller's order decides which one goes first.
        self.assertEqual((batch["launchable"], batch["serialized"]), (["inside", "again"], {"a": "inside"}))


class Paths(Launches):
    def shared(self, *pairs):
        """The pairs of (pathsAllowed, pathsForbidden) that the batch keeps apart, each pair in a run of its own."""
        found = []
        for index, pair in enumerate(pairs):
            self.use(f"pair{index}")
            self.start(*[task(name, pathsAllowed=allowed, pathsForbidden=forbidden)
                         for name, (allowed, forbidden) in zip(("one", "two"), pair)], rootSlug=f"pair{index}")
            if self.view().batch(["one", "two"])["serialized"]:
                found.append(pair)
        return found

    def test_overlap_is_judged_segment_by_segment(self):
        clash = [("src/**", "./src/**"), ("src/**", "/src/**"), ("src/**", "SRC/**"),
                 ("packages/*/src/**", "packages/api/**"), ("docs/a.md", "docs/*.md"), ("**/*.md", "docs/guide.md")]
        apart = [("**/*.md", "packages/api/**/*.ts"), ("*.json", "packages/api/**"),
                 ("packages/api", "packages/api-client/**"), ("docs/a.md", "docs/a.md.bak"),
                 ("src/**/*.test.ts", "src/**/*.css")]
        pairs = [tuple(([glob], []) for glob in pair) for pair in clash + apart]
        self.assertEqual(self.shared(*pairs), pairs[:len(clash)])

    def test_a_forbidden_area_is_not_shared(self):
        everything, ui = ["packages/**"], ["packages/ui/**"]
        kept = ((everything, ["packages/api/**"]), (ui, []))  # Forbidding another area leaves this one shared.
        self.assertEqual(self.shared(((everything, []), (ui, ui)), ((everything, ui), (ui, [])), kept), [kept])
