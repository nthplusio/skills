"""Run with python3 -B -m unittest discover -s <this directory> -v.

Eligibility: plan holds, superseded tasks, retries and final checks."""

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

        self.plan(task("a", hold={"party": "vendor", "release": "approves the retry"}), task("b"),
                  task("final", "verifier", dependsOn=["a", "b"]))
        said = self.ok("sync")
        self.assertEqual(said["externalHolds"], {"a": "vendor: approves the retry"})
        found = self.ok("next")
        self.assertEqual(found["externalHolds"], {"a": "vendor: approves the retry"})
        self.assertEqual((found["retry"], found["launchable"], found["settled"]), ([], ["b"], False))
        self.assertIn("a", found["waiting"].get("final", []))
        self.assertEqual(self.refused("reserve", "--task", "a").count("on hold in plan.json"), 1)
        self.assertIn("vendor: approves the retry", self.refused("dispatch", "--task", "a", "--handle-id", "T-a2"))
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
        self.assertEqual(found["externalHolds"], {})
        self.assertEqual(found["leadHolds"], {"b": "gate"})
        self.assertEqual([a["subject"] for a in found["actions"] if a["type"] == "diagnose"], ["b"])
        self.assertIn("on hold", self.refused("reserve", "--task", "b"))
        self.assertIn("on hold", self.refused("dispatch", "--task", "b", "--handle-id", "T-b"))
        self.finish("a")
        self.assertEqual(self.ok("next")["leadHolds"], {"b": "gate"})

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


class FinalCheck(base.Workspace):
    settings = {"limits": {"concurrent": 3, "dispatches": 4}, "retry": {"rounds": 2}}

    def test_both_retries_can_launch_and_the_final_check_waits_for_integration(self):
        self.start(task("a"), task("b"), task("final", "verifier", dependsOn=["a", "b"]))
        for name in ("a", "b"):
            self.dispatch(name)
            self.finish(name, "## Status\nblocked\n")
        found = self.ok("next")
        self.assertEqual(found["launches"], {"used": 2})
        self.assertNotIn("launchNeeds", found)
        self.assertEqual(found["launchable"], ["a", "b"])
        self.assertNotIn("shortfall", " ".join(found["notices"]))
        self.dispatch("a")
        self.ok("reserve", "--task", "b")
        self.dispatch("b")
        self.assertEqual(self.row("b")["attempts"], 2)
        self.finish("a")
        self.finish("b")
        self.integrate("a")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["needsIntegration"]), ([], {"final": ["b"]}))
        self.integrate("b")
        self.assertEqual(self.ok("next")["launchable"], ["final"])
        self.dispatch("final")
        self.assertEqual(self.ok("next")["launches"], {"used": 5})
