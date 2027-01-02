"""Run with python3 -B -m unittest discover -s <this directory> -v.

The outcome breakdown in plan.json: whether planning, not only a decision reference, accounts for the goal before the
lead may wait. Seat checks use the same frozen settings and seat resolver as run.py."""

from itertools import permutations
import json
import subprocess
import sys
import unittest

import test_acceptance as goals
import test_operations
import test_run as base
from test_run import AMP_LIKE, asked, task
from test_continuation import Checkpoint, later
from test_receipts import with_inboxes

sys.path.insert(0, str(base.SCRIPT.parent))
import lifecycle
import planning
import skills_config

WORKER = {"handle": "T-dates", "model": "anthropic/claude-opus-5-5", "effort": "medium", "state": "working",
          "archived": False, "uniqueEvidence": []}


def outcome(text, *criteria, **extra):
    return {"outcome": text, "criteria": list(criteria or ["R1"]), **extra}


class SeatBalance(goals.GoalRuns):
    settings = {"limits": {"concurrent": 8},  # Two generated orders share the host pool.
                "seats": {"lead": "openai/gpt-6.3-astra@high", "general": "openai/gpt-6.3-astra@high",
                          "judgment": "openai/gpt-6.3-astra@xhigh", "mechanical": "openai/gpt-6.3-astra@medium",
                          "verifier": "openai/gpt-6.3-astra@high"}}

    def workers(self, above, total):
        return [{"name": f"part{i}", "type": "worker", "scopedGoal": f"Resolve conflict {i}",
                 "seat": "judgment" if i < above else "general",
                 "seatReason": f"Conflicting rules in section {i}"} for i in range(total)]

    def setUp(self):
        super().setUp()
        self.settings = skills_config.resolve(self.root, "orchestrate", base.SKILL / "config/orchestrate.section.json",
                                              personal=self.root / "absent.json")["values"]

    def check(self, tasks, **top):
        return planning.check_seats({"tasks": tasks, **top}, self.settings, lifecycle)[:2]

    def inventory(self):
        return [{"handle": a["agentId"], "state": "idle", "model": a["model"], "uniqueEvidence": [],
                 "archived": a["agentId"] in self.archived} for r in self.state()["tasks"] for a in r["history"]]

    def observe(self):
        return test_operations.Operations.inventory(self, *self.inventory())

    def fail_worker(self, name):
        handle = f"T-{name}"
        brief = self.root / f"{name}.md"
        brief.write_text(self.quality("brief", "--task", name).stdout)
        slot = self.ok("reserve", "--task", name)
        self.send_assignment(name, handle, "--brief", brief, "--route", "transfer", "--collect", "report")
        self.observe()
        self.ok("complete", "--task", name, "--result", "error", "--handle-id", handle, "--attempt", 1)
        return slot

    def escalate(self, name):
        self.ok("reassess", "--task", name, "--evidence", "Worker missed conflicting rules twice",
                "--approach", "Derive a precedence table first", "--capability-failure")

    def test_coordination_plan_refused_even_with_reasons(self):
        tasks = self.workers(20, 31)
        tasks.extend({"name": name, "type": "verifier", "seat": "verifier", "seatReason": "Independent check"}
                     for name in ("first", "final"))
        errors, warnings = self.check(tasks)
        self.assertIn("20 of 31", errors[0])
        self.assertEqual(len(warnings), 20)

    def test_adopting_seats_excludes_only_finished_launches_without_effort(self):
        self.start(task("old", model=base.SONNET, pathsAllowed=[]))
        self.dispatch("old", "--route", "transfer")
        self.finish("old", goals.HANDOFF)
        old = dict(self.workers(0, 1)[0], name="old")
        self.plan(old, *self.workers(0, 1))
        synced = self.ok("sync", seen=False)
        self.assertEqual(synced["added"], ["part0"])
        slot = self.ok("reserve", "--task", "part0")
        for result in (synced, slot):
            warnings = [w for w in result["warnings"] if "old" in w and "effort" in w]
            self.assertEqual(len(warnings), 1)
            self.assertIn(base.SONNET, warnings[0])
        self.assertEqual(self.row("old")["model"], base.SONNET)
        self.assertEqual(slot["model"], self.settings["seats"]["general"])

    def test_majority_counts_ranked_history_but_not_a_finished_unranked_worker(self):
        self.start(task("old", model=base.SONNET, pathsAllowed=[]),
                   task("high", model=self.settings["seats"]["judgment"], pathsAllowed=[]))
        for name in ("old", "high"):
            self.dispatch(name, "--route", "transfer")
            self.finish(name, goals.HANDOFF)
        old, high = self.workers(0, 2)
        old.update(name="old")
        high.update(name="high", seatReason="Resolve conflicting dates")
        self.plan(old, high, *self.workers(1, 3))
        warnings = self.ok("sync", seen=False)["warnings"]
        self.assertEqual([w.split(":")[0] for w in warnings if "ranks above" in w], ["high", "part0"])
        self.plan(old, high, *self.workers(2, 3))
        self.assertIn("3 of 4 worker tasks", self.refused("sync", seen=False))
        self.plan(old, high, *self.workers(1, 2))
        self.assertIn("2 of 3 worker tasks", self.refused("sync", seen=False))

    def test_adopting_seats_still_requires_effort_for_every_live_or_future_launch(self):
        old = task("old", model=base.SONNET, pathsAllowed=[])
        new = self.workers(0, 1)[0]
        config = self.root / ".nthplusio-skills" / "config.json"
        settings = json.loads(config.read_text())
        settings["sections"]["orchestrate"]["seats"]["mechanical"] = base.SONNET
        config.write_text(json.dumps(settings))
        self.plan(dict(new, seat="mechanical"))
        self.assertIn(f"cannot rank {base.SONNET};", self.refused("init"))
        for state in ("pending", "reserved", "running", "retry"):
            with self.subTest(state=state):
                self.use(state)
                self.start(old, rootSlug=state)
                if state == "reserved":
                    self.ok("reserve", "--task", "old")
                if state in ("running", "retry"):
                    self.dispatch("old", "--route", "transfer")
                if state == "retry":
                    self.ok("complete", "--task", "old", "--result", "error")
                # An edited seat cannot replace a reservation or a running model.
                next_seat = "general" if state in ("reserved", "running") else "mechanical"
                self.plan(dict(new, name="old", seat=next_seat), new, rootSlug=state)
                self.assertIn(f"cannot rank {base.SONNET};", self.refused("sync", seen=False))
                if state in ("pending", "retry"):
                    self.plan(dict(new, name="old"), new, rootSlug=state)
                    self.ok("sync", seen=False)
                    self.assertEqual(self.ok("reserve", "--task", "old")["model"], self.settings["seats"]["general"])

    def test_init_sync_and_reserve_rank_the_actual_retry_before_writing(self):
        self.plan(*self.workers(3, 4))
        refusal = self.refused("init")
        self.assertIn("3 of 4", refusal)
        self.assertEqual(refusal.count("ranks above the lead"), 3)
        init = self.start(*self.workers(1, 4))
        self.assertEqual(sum("ranks above the lead" in w for w in init["warnings"]), 1)
        self.plan(*self.workers(3, 4))
        self.assertIn("3 of 4", self.refused("sync", seen=False))
        self.plan(*self.workers(2, 4))
        sync = self.ok("sync", seen=False)
        warnings = [w for w in sync["warnings"] if "ranks above the lead" in w]
        self.assertEqual(len(warnings), 2)
        self.enter()
        self.observe()
        slot = self.fail_worker("part2")
        self.assertEqual(slot["warnings"], warnings)
        self.assertEqual(self.ok("next")["retry"][0]["suggestedModel"], slot["model"])
        self.escalate("part2")
        before = self.ok("next")["token"]
        refusal = self.refused("reserve", "--task", "part2")
        self.assertIn("3 of 4", refusal)
        self.assertEqual(refusal.count("ranks above the lead"), 3)
        self.assertEqual(self.ok("next")["token"], before)
        revised = self.workers(2, 4)
        revised[2]["seat"] = "mechanical"
        self.plan(*revised)
        self.ok("sync", seen=False)
        self.assertEqual(self.ok("reserve", "--task", "part2")["model"], "openai/gpt-6.3-astra@medium")

    def two_failures(self):
        self.start(*self.workers(1, 4))
        self.enter()
        self.observe()
        self.fail_worker("part1")
        self.fail_worker("part2")
        self.escalate("part1")

    def test_every_launch_command_holds_new_work_past_the_seat_limit(self):
        self.two_failures()  # part0 and part1 now need the stronger model; escalating part2 makes three of four.
        brief = self.root / "part0.md"
        brief.write_text(self.quality("brief", "--task", "part0").stdout)
        self.ok("reserve", "--task", "part0")
        for name in ("part2", "part3"):
            test_operations.Operations.grant(self, f"allow-{name}", "launch", name)
        op = self.ok("effect", "--intend", "launch", "--target", "part3", *self.writer())["operation"]["id"]
        self.escalate("part2")

        view = self.ok("next")
        reason = view["preflight"]["part2"]["fresh"]
        self.assertEqual(reason["kind"], "seat-balance")
        self.assertIn("3 of 4 worker tasks", reason["message"])
        self.assertEqual(view["launchable"], [])
        steps = [a for a in view["actions"] if "3 of 4" in a["what"] + a["do"]]
        self.assertEqual([(a["type"], a["subject"]) for a in steps], [("diagnose", "seats")])
        self.assertIn("lead's own model is the owner's decision", steps[0]["do"])
        self.assertEqual(sum(steps[0]["do"] in step for step in view["doNow"]), 1)
        stop = self.run_cli("stop-check", writer=None, seen=False)
        self.assertEqual((stop.returncode, json.loads(stop.stdout)["verdict"]), (1, "continue"))

        before = (self.workspace / "lifecycle.json").read_bytes()
        for call in (("reserve", "--task", "part2"),
                     ("effect", "--intend", "launch", "--target", "part2", *self.writer()),
                     ("effect", "--check", op, *self.writer())):
            with self.subTest(call=call[:2]):
                self.assertIn(reason["message"], self.refused(*call))
        self.assertEqual((self.workspace / "lifecycle.json").read_bytes(), before)
        self.assertIsNone(self.row("part3")["reserved"])

        # The limit holds new work only: the worker already reserved gets its brief and is recorded.
        self.send_assignment("part0", "T-part0", "--brief", brief, "--route", "transfer", "--collect", "report")
        self.assertEqual(self.row("part0")["status"], "running")

        self.ok("effect", "--settle", op, "--outcome", "absent", "--evidence", "never launched", *self.writer())
        revised = self.workers(1, 4)
        revised[2]["seat"] = "mechanical"
        self.plan(*revised)
        self.ok("sync", seen=False)
        self.observe()
        self.assertIsNone(self.ok("next")["preflight"]["part2"]["fresh"])
        self.ok("reserve", "--task", "part2")

    def test_finished_work_past_the_seat_limit_waits_for_the_owner(self):
        self.start(*self.workers(2, 4))
        self.enter()
        self.observe()
        strong = self.settings["seats"]["judgment"]
        for name in ("part0", "part1", "part2"):
            self.finish_on(name, strong if name == "part2" else None)  # The host moved part2 to a stronger model.
        self.observe()
        view = self.ok("next")
        self.assertEqual(view["preflight"]["part3"]["fresh"]["kind"], "seat-balance")
        self.assertFalse([a for a in view["actions"] if a["subject"] in ("seats", "part3")])
        gate, = [g for g in view["gates"] if g.get("subject") == "seats"]
        self.assertEqual(gate["party"], "the owner")
        self.assertIn("plan.leadModel", gate["recovery"])
        lowered = [{**t, "seat": "mechanical"} for t in self.workers(2, 4)]
        self.plan(*lowered)
        self.assertIn("lowering seats cannot clear this", self.refused("sync", seen=False))
        self.plan(*self.workers(2, 4), leadModel=strong)
        self.ok("sync", seen=False)
        self.observe()
        self.assertIsNone(self.ok("next")["preflight"]["part3"]["fresh"])

    def finish_on(self, name, switched=None):
        """Finish one attempt, on another model when the host changed it after the brief was sent."""
        brief, handoff, handle = self.root / f"{name}.md", self.root / f"{name}.out.md", f"T-{name}"
        brief.write_text(self.quality("brief", "--task", name).stdout)
        slot = self.ok("reserve", "--task", name)
        worker = {"handle": handle, "title": slot["title"], "state": "idle", "archived": False, "model": slot["model"],
                  "routes": ["transfer"], "collect": ["report"]}
        others = self.inventory()
        test_operations.Operations.inventory(self, worker, *others)
        call = ("dispatch", "--task", name, "--handle-id", handle, "--brief", brief, "--route", "transfer", "--collect", "report")
        send = self.ok(*call, "--prepare")["send"]
        worker.update(state="working", delivery={"id": send["id"], "state": "received"}, model=switched or slot["model"])
        test_operations.Operations.inventory(self, worker, *others)
        self.ok(*call, *(("--model", switched, "--reason", "The host switched it") if switched else ()))
        self.observe()
        handoff.write_text(goals.HANDOFF)
        self.ok("complete", "--task", name, "--attempt", 1, "--handle-id", handle, "--result", "finished", "--handoff", handoff)

    def test_generated_live_membership_across_plan_edits(self):
        for first, second in permutations(("start", "fail")):
            with self.subTest(order=(first, second)):
                self.use(first)
                tasks = self.workers(2, 5)
                standard = self.settings["seats"]["general"]

                def balanced():
                    # Count actual commitments, not the names or roles left in the edited plan.
                    workers = [r for r in self.state()["tasks"] if r["type"] == "worker" and r["status"] != "pruned"]
                    high = [r["name"] for r in workers if
                            (r["reserved"]["assignment"]["model"] if r["reserved"] else r["model"]) != standard]
                    self.assertLessEqual(2 * len(high), len(workers), high)

                self.start(*tasks, rootSlug=first)
                balanced()
                self.enter()
                self.observe()
                for step in (first, second):
                    name = "part0" if step == "start" else "part4"
                    handle = f"{first}-{name}"
                    brief = self.root / f"{name}.md"
                    brief.write_text(self.quality("brief", "--task", name).stdout)
                    self.ok("reserve", "--task", name)
                    balanced()
                    self.send_assignment(name, handle, "--brief", brief, "--route", "transfer", "--collect", "report")
                    balanced()
                    self.observe()
                    if step == "fail":
                        self.ok("complete", "--task", name, "--result", "error", "--handle-id", handle, "--attempt", 1)
                        balanced()
                self.escalate("part4")
                balanced()
                for edit in (None, {"type": "verifier", "seat": "verifier", "dependsOn": ["part3"]},
                             {"seat": "general"}, {"name": "replacement", "seatReason": "Another conflict"}):
                    revised = ([{**tasks[0], **edit}] if edit else []) + tasks[1:]
                    self.plan(*revised, rootSlug=first)
                    with self.subTest(edit=edit):
                        majority = "4 of 6" if edit and "name" in edit else "3 of 5"
                        self.assertIn(majority, self.refused("sync", seen=False))

                # A new standard worker really does make three of six safe.
                revised[0].update(seat="general", acceptance=["Compare the replacement"])
                self.plan(*revised, rootSlug=first)
                synced = self.ok("sync", seen=False)
                self.assertEqual(synced["stillRunning"], ["part0"])
                balanced()
                self.quality("freeze").check_returncode()
                self.enter()
                self.observe()
                for name in (("part4", "part1") if first == "start" else ("part1", "part4")):
                    warnings = self.ok("reserve", "--task", name)["warnings"]
                    self.assertCountEqual([w.split(":")[0] for w in warnings], ["part0", "part1", "part4"])
                    balanced()
                self.observe()
                self.ok("complete", "--task", "part0", "--result", "error", "--handle-id", f"{first}-part0", "--attempt", 1)
                balanced()
                self.archived.update(self.handles())
                self.ok("record-close", "--evidence", self.observe()["id"], *self.writer())
                balanced()

    def test_two_pending_retries_block_every_first_reservation_but_allow_recording_an_early_start(self):
        self.two_failures()
        self.escalate("part2")
        token = self.ok("next")["token"]
        for name in ("part1", "part2", "part0"):
            self.assertIn("3 of 4", self.refused("reserve", "--task", name, seen=token))
        self.assertIn("3 of 4", self.refused("sync", seen=token))
        self.assertEqual(self.ok("next")["token"], token)

        brief = self.root / "early.md"
        brief.write_text(self.quality("brief", "--task", "part0").stdout)
        worker = {"handle": "T-early", "title": f"{self.state()['run']['runId']} part0 a1", "state": "working",
                  "model": self.settings["seats"]["judgment"], "archived": False,
                  "routes": ["transfer"], "collect": ["report"]}
        with_inboxes(self, worker, *self.inventory(), inboxes={"T-early": brief})
        slot = self.ok("reserve", "--task", "part0", "--reuse", "T-early")
        self.assertIn("Do not send", slot["next"])
        self.assertIn("3 of 4", " ".join(slot["warnings"]))
        self.ok("dispatch", "--task", "part0", "--handle-id", "T-early", "--brief", brief, "--route", "transfer")

    def test_retry_majority_counts_reserved_running_and_finished_work_without_blocking_receipts(self):
        self.two_failures()
        warnings = [w for w in self.ok("sync")["warnings"] if "ranks above the lead" in w]
        self.assertEqual([w.split(":")[0] for w in warnings], ["part0", "part1"])
        brief = self.root / "retry.md"
        brief.write_text(self.quality("brief", "--task", "part1").stdout)
        self.assertEqual(self.ok("reserve", "--task", "part1")["warnings"], warnings)
        self.escalate("part2")

        def blocked():
            token = self.ok("next")["token"]
            for args in (("sync",), ("reserve", "--task", "part2"), ("reserve", "--task", "part0")):
                error = self.refused(*args, seen=token)
                self.assertIn("3 of 4", error)
                self.assertIn("part0, part1, part2", error)
                self.assertIn("raise the lead", error)
            self.assertEqual(self.ok("next")["token"], token)

        blocked()
        self.send_assignment("part1", "T-retry", "--brief", brief, "--route", "transfer", "--collect", "report")
        blocked()
        report = self.root / "handoff.md"
        report.write_text(goals.HANDOFF)
        self.observe()
        self.ok("complete", "--task", "part1", "--result", "finished", "--handoff", report,
                "--handle-id", "T-retry", "--attempt", 2)
        self.archived.update(self.handles())
        obs = self.observe()["id"]
        self.assertCountEqual(self.ok("record-close", "--evidence", obs, *self.writer())["recorded"], self.handles())
        blocked()

    def test_equal_passes_half_warns_one_more_fails_even_on_retry(self):
        self.assertEqual(self.check(self.workers(0, 4)), ([], []))
        tasks = self.workers(2, 4)
        tasks[0]["seat"] = "judgment"
        errors, warnings = self.check(tasks)
        self.assertEqual(errors, [])
        self.assertEqual([w.split(":")[0] for w in warnings], ["part0", "part1"])
        tasks[2]["seat"] = "judgment"
        errors, warnings = self.check(tasks)
        self.assertIn("3 of 4", errors[0])
        self.assertEqual(len(warnings), 3)
        self.start(*self.workers(2, 4))
        self.enter()
        self.observe()
        self.fail_worker("part2")
        self.escalate("part2")
        self.assertIn("3 of 4", self.refused("reserve", "--task", "part0"))

    def test_above_standard_even_under_lead_needs_its_own_reason(self):
        tasks = self.workers(2, 2)
        lead = "openai/gpt-6.3-astra@max"
        self.assertEqual(self.check(tasks, leadModel=lead), ([], []))
        for reason in ("  CONFLICTING rules in section 0 ", lifecycle.SEATS["judgment"][1], "  ", None):
            if reason is None:
                del tasks[1]["seatReason"]
            else:
                tasks[1]["seatReason"] = reason
            errors, warnings = self.check(tasks, leadModel=lead)
            self.assertIn("part1: give a task-specific seatReason", errors[0])
            self.assertEqual(warnings, [])

    def test_explicit_model_rank_beats_name_and_effort(self):
        self.settings["model_ranks"] = [["z/lead"], ["a/worker"]]
        self.settings["seats"].update(lead="z/lead@max", general="a/worker@low")
        self.assertIn("1 of 1", self.check(self.workers(0, 1))[0][0])
        self.assertIn("model_ranks", self.check(self.workers(1, 1))[0][0])

    def test_profile_switch_warns_for_verifier_without_counting_it_as_a_worker(self):
        self.settings.update(modelLimits={"primary": "exhausted"}, backup_seats={
            "lead": "other/model@medium", "general": "other/model@medium", "verifier": "other/model@high"})
        errors, warnings = self.check(self.workers(0, 1) + [{"name": "audit", "seat": "verifier", "type": "verifier"}])
        self.assertIn("audit: give a task-specific seatReason", errors[0])
        self.assertEqual(warnings, ["audit: other/model@high ranks above the lead other/model@medium"])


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
        ident = self.decide(*asked("Which format?")).split()[0]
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
    dates = {"name": "dates", "type": "worker", "scopedGoal": "Reconcile the two dates", "seat": "judgment",
             "seatReason": "Two sources disagree"}
    review = {"name": "review", "type": "verifier", "seat": "verifier", "seatReason": "Check both sources",
              "scopedGoal": "Review the finding", "dependsOn": ["dates"]}
    criteria = ["Every reader sees one date", "Each date names its source"]

    def setUp(self):
        super().setUp()
        self.discover("Amp", **AMP_LIKE)
        self.ledger = self.root.resolve() / ".nthplusio-skills" / "decisions.json"
        self.ident = self.decide(*asked("Which calendar?")).split()[0]
        self.decide("shown", self.ident, "--where", "reply 1")

    def decide(self, *args):
        said = []
        for command in base.as_recorded(self.ledger, args):
            done = subprocess.run([sys.executable, "-B", str(base.DECISIONS), *command, "--ledger", str(self.ledger)],
                                  capture_output=True, text=True, env=self.env, cwd=self.root)
            self.assertEqual(done.returncode, 0, done.stderr)
            said.append(done.stdout.strip())
        return said[0]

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
        done = self.run_cli("stop-check")
        return done.returncode, json.loads(done.stdout)

    def assert_only_monitor_missing(self):
        code, report = self.check()
        self.assertEqual((code, report["verdict"], report["canEndTurn"]), (1, "continue", False))
        self.assertEqual([(r["type"], r["subject"]) for r in report["refusals"]], [("unverified-wake", "monitor")])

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
        source = self.decide(*asked("Which edition?")).split()[0]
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
        self.assert_only_monitor_missing()

    def test_independent_design_dependencies_clear_the_planning_hold(self):
        self.begin(outcomes=[outcome("Calendar determines date conversion", "R1", after=[self.ident]),
                             outcome("Calendar determines which source edition to cite", "R2", after=[self.ident])])
        self.ok("review-decisions", "--impact", "Conversion and edition both need the calendar",
                "--area", "R1", "decision", self.ident, "--area", "R2", "decision", self.ident)
        self.launch_dates()
        self.assert_only_monitor_missing()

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
        self.assert_only_monitor_missing()
        # An earlier recorder accepted one narrow card for both broad criteria; a fresh process reads what it saved.
        state = json.loads((self.workspace / "state.json").read_text())
        state["run"]["decisionReview"]["coverage"] = {key: {"kind": "decision", "detail": self.ident}
                                                      for key in ("R1", "R2")}
        (self.workspace / "state.json").write_text(json.dumps(state))
        self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], ["R1", "R2"])
        code, report = self.check()
        self.assertEqual((code, report["verdict"]), (1, "continue"))
        self.assertIn("decision planning needs review", [item["what"] for item in report["refusals"]])

    def test_a_breakdown_lets_a_decision_serve_its_part(self):
        self.begin(outcomes=[outcome("Pick one date", "R1", "R2", tasks=["dates", "review"])])
        self.assertIn("R2", self.refused("review-decisions", "--impact", "Pick one calendar",
                                         "--area", "R1", "decision", self.ident, "--area", "R2", "decision", self.ident))
        self.ok("review-decisions", "--impact", "The calendar fixes one part", "--area", "R1", "decision", self.ident,
                "--area", "R2", "settled", "The reconciled date carries its source")
        self.launch_dates()
        self.assert_only_monitor_missing()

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
        self.send_assignment("review", "T-review", "--handle-kind", "thread", "--brief", brief, "--route", "transfer")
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
