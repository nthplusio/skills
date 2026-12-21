"""Integration contract with coordination.evaluate: a fault stops only its exact retry."""

import json
import shutil
import subprocess
import sys

from test_run import SCRIPT, SKILL, Workspace, task


class RecorderFault(Workspace):
    def diagnostic(self, action, *args, accepted=True):
        command = self.ok if accepted else self.refused
        return command("diagnostic", "--action", action["id"], "--input-digest", action["inputDigest"],
                       "--writer", "lead", "--seen", self.ok("next")["token"], *args)

    def wake(self):
        return subprocess.check_output([sys.executable, "-B", SKILL / "assets/hooks/stop.py", "codex", self.root],
                                       text=True, env=self.env, timeout=10, input=json.dumps({
                                           "hook_event_name": "Stop", "session_id": "lead", "stop_hook_active": False}))

    def test_reload_reentry_scoped_repair_and_changed_inputs(self):
        self.plan(task("a"), task("b"))
        self.ok("init", "--watchdog")
        first, second = self.ok("next")["actions"]
        self.assertEqual([first["subject"], second["subject"]], ["a", "b"])
        stale = {**first, "inputDigest": "a-different-input"}
        self.diagnostic(stale, "--failed", "reserve", accepted=False)
        self.assertIn(first["id"], self.wake())
        self.diagnostic(first, "--failed", "reserve")
        self.ok("note", "--message", "Cosmetic update, no new prerequisites")
        for _ in range(2):
            view = self.ok("next")
            self.assertEqual([action["id"] for action in view["actions"]], [second["id"]])
            self.assertIn(second["id"], self.wake())
            self.assertNotIn(first["id"], self.wake())
        self.diagnostic(second, "--failed", "reserve", "--reason", "timeout")
        self.assertEqual(self.wake(), "")
        result = self.ok("continuation-check")
        self.assertEqual(result["verdict"], "blocked")
        self.assertEqual(result["blocked"]["party"], "recorder maintainer")
        self.assertEqual({g["id"] for g in result["gates"] if g["kind"] == "recorder-fault"},
                         {first["id"], second["id"]})
        self.diagnostic(stale, "--repaired", "checked a different revision", accepted=False)
        self.diagnostic(first, "--repaired", "maintainer reproduced reserve successfully in a disposable copy")
        self.assertIn(first["id"], self.wake())
        self.assertEqual(len(self.ok("next")["actions"]), 1)
        self.plan(task("a"), task("b", scopedGoal="Use the replacement input"))
        self.ok("sync")
        self.assertEqual([action["subject"] for action in self.ok("next")["actions"]], ["a", "b"])

    def test_script_digest_changes_release_a_fault_without_modifying_the_run(self):
        self.start(task("a"))
        action, = self.ok("next")["actions"]
        self.diagnostic(action, "--failed", "reserve")
        self.assertFalse(self.ok("next")["actions"])
        # Query the private snapshot only. A different installation must not write to the bound run.
        copy = self.root / "copy"
        shutil.copytree(SKILL / "scripts", copy / "scripts")
        shutil.copytree(SKILL / "assets/hooks", copy / "assets/hooks")
        query = [sys.executable, "-B", "-c", "import health,sys; print(len(health.snapshot(sys.argv[1], 'lead')))",
                 self.workspace]
        self.assertEqual(subprocess.check_output(query, cwd=copy / "scripts"), b"1\n")
        with (copy / "scripts" / SCRIPT.name).open("a") as stream:
            stream.write("\n# Changed recorder\n")
        self.assertEqual(subprocess.check_output(query, cwd=copy / "scripts"), b"0\n")
        self.assertFalse(self.ok("next")["actions"])
