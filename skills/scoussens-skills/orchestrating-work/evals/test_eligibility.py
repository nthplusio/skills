"""Run with python3 -B -m unittest discover -s <this directory> -v.

Eligibility: plan holds, superseded tasks, and the launches kept for the final check."""

import test_run as base
from test_run import task


class Holds(base.Workspace):
    settings = {"limits": {"concurrent": 2, "dispatches": 6}, "retry": {"rounds": 2}}

    def fail_once(self, name="a"):
        self.dispatch(name)
        self.finish(name, "## Status\nblocked\n")

    def test_a_held_retry_waits_for_its_gate_and_keeps_its_history(self):
        self.start(task("a"), task("b"), task("final", "verifier", dependsOn=["a", "b"]))
        self.fail_once()
        self.assertEqual([r["task"] for r in self.ok("next")["retry"]], ["a"])

        self.plan(task("a", hold="waiting for the vendor's approval"), task("b"),
                  task("final", "verifier", dependsOn=["a", "b"]))
        said = self.ok("sync")
        self.assertEqual(said["externalHolds"], {"a": "waiting for the vendor's approval"})
        found = self.ok("next")
        self.assertEqual(found["externalHolds"], {"a": "waiting for the vendor's approval"})
        self.assertEqual((found["retry"], found["launchable"], found["settled"]), ([], ["b"], False))
        self.assertIn("a", found["waiting"].get("final", []))
        self.assertEqual(self.refused("reserve", "--task", "a").count("on hold in plan.json"), 1)
        self.assertIn("waiting for the vendor's approval", self.refused("dispatch", "--task", "a", "--handle-id", "T-a2"))
        self.assertEqual((self.row("a")["attempts"], len(self.row("a")["history"])), (1, 1))
        # The decision weights treat it as not ready, so an owner decision is not what holds it.
        self.assertFalse(self.weights()["a"]["ready"])

        self.dispatch("b")
        self.finish("b")
        self.integrate("b")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["settled"]), ([], False))  # held work is not settled work
        self.assertTrue(any("outside gate" in step for step in found["doNow"]))

        # Deleting hold and syncing releases it; the first attempt still counts.
        self.plan(task("a"), task("b"), task("final", "verifier", dependsOn=["a", "b"]))
        self.ok("sync")
        found = self.ok("next")
        self.assertEqual((found["externalHolds"], [r["task"] for r in found["retry"]]), ({}, ["a"]))
        self.assertEqual(found["retry"][0]["attempt"], 2)

    def test_a_hold_needs_a_reason(self):
        for reason in ("", "   ", 5):
            with self.subTest(reason=reason):
                self.plan(task("a", hold=reason))
                self.assertIn("a: hold", self.refused("init"))

    def test_a_hold_does_not_stop_a_running_task_or_start_one_that_is_done(self):
        self.start(task("a"), task("b"))
        self.dispatch("a")
        self.plan(task("a", hold="gate"), task("b", hold="gate"))
        self.ok("sync")
        found = self.ok("next")
        self.assertEqual(found["externalHolds"], {"b": "gate"})  # a runs on: only its next launch could be held
        self.finish("a")
        self.assertEqual(self.ok("next")["externalHolds"], {"b": "gate"})

    def weights(self):
        import json
        return json.loads((self.workspace / "decision-weights.json").read_text())["tasks"]


class Superseded(base.Workspace):
    settings = {"limits": {"concurrent": 2, "dispatches": 8}, "retry": {"rounds": 2}}

    def swap(self):
        """a used its one attempt and failed; a2 replaces it, and the final check follows a."""
        self.start(task("a", maxAttempts=1), task("final", "verifier", dependsOn=["a"]))
        self.dispatch("a")
        self.finish("a", "## Status\nblocked\n")
        self.assertEqual([e["task"] for e in self.ok("next")["exhausted"]], ["a"])
        self.plan(task("a", maxAttempts=1, supersededBy=["a2"]), task("a2"),
                  task("final", "verifier", dependsOn=["a"]))
        return self.ok("sync")

    def test_an_exhausted_task_is_replaced_and_the_final_check_waits_for_integrated_evidence(self):
        said = self.swap()
        # The final check covers a2 through a: no coverage warning.
        self.assertFalse([w for w in said["warnings"] if "no final check" in w])
        found = self.ok("next")
        self.assertEqual((found["exhausted"], found["launchable"]), ([], ["a2"]))
        self.assertEqual(found["superseded"], {"a": {"by": ["a2"], "waitingOn": ["a2"]}})
        self.assertEqual(found["waiting"], {"final": ["a2"]})
        self.assertFalse(found["settled"])

        self.dispatch("a2")
        self.finish("a2", "## Status\nblocked\n")  # failing evidence does not stand in for a
        self.assertEqual(self.ok("next")["superseded"]["a"]["waitingOn"], ["a2"])
        self.dispatch("a2")
        self.finish("a2")
        found = self.ok("next")
        self.assertEqual((found["toIntegrate"], found["launchable"], found["waiting"]), (["a2"], [], {"final": ["a2"]}))
        self.integrate("a2")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["superseded"]["a"]["waitingOn"]), (["final"], []))
        self.dispatch("final")
        self.finish("final", "## Verification\nlive-ui-verified\n")
        found = self.ok("next")
        # The failed original no longer blocks closure or allPassed; its history stays on record.
        self.assertEqual((found["settled"], found["allPassed"], found["exhausted"]), (True, True, []))
        self.assertEqual((self.row("a")["attempts"], self.row("a")["resultStatus"], len(self.row("a")["history"])),
                         (1, "blocked", 1))
        self.assertIn("a", self.ok("report") and (self.workspace / "report.md").read_text())

    def test_a_replacement_needs_its_own_work_integrated_not_only_passed(self):
        self.swap()
        self.dispatch("a2")
        self.finish("a2")
        self.assertIn("a2", self.ok("next")["waiting"]["final"])
        self.assertIn("not recorded as integrated", self.refused("dispatch", "--task", "final", "--handle-id", "T-f"))

    def test_a_superseded_task_never_launches(self):
        self.start(task("a"), task("b"))
        self.plan(task("a", supersededBy=["b"]), task("b"))
        self.ok("sync")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["ready"]), (["b"], ["b"]))
        self.assertIn("superseded by b", self.refused("reserve", "--task", "a"))
        self.assertIn("superseded by b", self.refused("dispatch", "--task", "a", "--handle-id", "T-a"))

    def test_supersession_follows_a_chain_of_replacements(self):
        self.start(task("a"), task("b"), task("c"), task("final", "verifier", dependsOn=["a"]))
        self.plan(task("a", supersededBy=["b"]), task("b", supersededBy=["c"]), task("c"),
                  task("final", "verifier", dependsOn=["a"]))
        self.ok("sync")
        self.assertEqual(self.ok("next")["waiting"], {"final": ["c"]})

    def test_supersession_loops_and_bad_links_are_refused(self):
        cases = {
            "a loop": ([task("a", supersededBy=["b"]), task("b", supersededBy=["a"])], "a -> b -> a"),
            "a loop through dependsOn": ([task("a", supersededBy=["b"]), task("b", dependsOn=["a"])], "a -> b -> a"),
            "itself": ([task("a", supersededBy=["a"])], "supersededBy names the task itself"),
            "a stranger": ([task("a", supersededBy=["zzz"])], "zzz, which is not a task"),
            "twice": ([task("a", supersededBy=["b", "b"]), task("b")], "more than once"),
            "empty": ([task("a", supersededBy=[])], "a: supersededBy"),
            "a check for work": ([task("a", supersededBy=["v"]), task("v", "verifier", dependsOn=["a"])], "only replace"),
        }
        for label, (tasks, message) in cases.items():
            with self.subTest(label):
                self.plan(*tasks)
                self.assertIn(message, self.refused("check"))

    def test_a_check_of_a_superseded_task_must_move_with_it(self):
        self.plan(task("a", supersededBy=["b"]), task("b"), task("check", "verifier", verifies="a"))
        self.assertIn("check: verifies a, which is superseded by b", self.refused("check"))


class FinalReserve(base.Workspace):
    settings = {"limits": {"concurrent": 3, "dispatches": 4}, "retry": {"rounds": 2}}

    def test_two_launches_for_two_retries_and_the_final_check_leave_the_final_one_and_a_shortfall(self):
        self.start(task("a"), task("b"), task("final", "verifier", dependsOn=["a", "b"]))
        for name in ("a", "b"):
            self.dispatch(name)
            self.finish(name, "## Status\nblocked\n")
        found = self.ok("next")
        # Two launches are left; both retries and the final check need three.
        self.assertEqual(found["launches"], {"total": 4, "used": 2, "left": 2})
        self.assertEqual(found["launchNeeds"], {"minimumRemaining": 3, "left": 2, "shortfall": 1,
                                                "keptForFinal": 1, "withheld": ["b"]})
        self.assertEqual(found["launchable"], ["a"])
        self.assertTrue([n for n in found["notices"] if "needs at least 3 more launch" in n and "shortfall of 1" in n])
        self.assertEqual(found["launches"]["total"], 4)  # the recorder does not raise the limit
        # One retry may take a launch; the second would eat the one the final check needs.
        self.dispatch("a")
        said = self.refused("dispatch", "--task", "b", "--handle-id", "T-b2")
        self.assertIn("kept for the final check", said)
        self.assertEqual(self.row("b")["attempts"], 1)
        self.finish("a")
        self.integrate("a")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["launchNeeds"]["minimumRemaining"],
                          found["launchNeeds"]["shortfall"]), ([], 2, 1))
        self.assertIn("kept for the final check", self.refused("dispatch", "--task", "b", "--handle-id", "T-b3"))

    def test_the_final_check_takes_the_launch_kept_for_it(self):
        self.start(task("a"), task("final", "verifier", dependsOn=["a"]))
        self.dispatch("a")
        self.finish("a")
        self.integrate("a")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["launchNeeds"]["shortfall"], found["launchNeeds"]["keptForFinal"]),
                         (["final"], 0, 1))
        self.dispatch("final")
        self.assertEqual(self.ok("next")["launchNeeds"]["keptForFinal"], 0)

    def test_a_plan_with_room_for_everything_withholds_nothing(self):
        self.start(task("a"), task("final", "verifier", dependsOn=["a"]))
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["launchNeeds"]["withheld"], found["launchNeeds"]["shortfall"]),
                         (["a"], [], 0))
        self.assertFalse([n for n in found["notices"] if "needs at least" in n])
