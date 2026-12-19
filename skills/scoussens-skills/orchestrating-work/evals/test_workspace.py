"""Recorder contracts for work that needs neither a branch nor a repository."""

import json
import subprocess
import sys
from test_run import SCRIPT, Workspace


class Assignment(Workspace):
    research = {"name": "dates", "type": "worker", "scopedGoal": "Reconcile the two dates",
                "seat": "worker_judgment", "seatReason": "Two sources disagree"}

    def enter(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "resume", "--root", self.root,
                                 "--handle", "lead"], env=self.env, capture_output=True, check=True)
        self.assertLessEqual(len(result.stdout), 4096)
        card = json.loads(result.stdout)
        self.assertFalse(card["faults"])
        return card

    def observe(self, *workers):
        path = self.root / "inventory.json"
        path.write_text(json.dumps(workers))
        return self.ok("observe", "--writer", "lead", "--seen", self.ok("next")["token"],
                       "--source", "fake host", "--file", path)

    def quality(self, command, *args):
        return subprocess.run([sys.executable, "-B", SCRIPT.with_name("quality.py"), command, self.workspace,
                               "--writer", "lead", "--seen", self.ok("next")["token"], *args],
                              capture_output=True, check=True, env=self.env, text=True).stdout

    def test_seat_and_determination_survive_new_processes(self):
        self.start(self.research, repoUrl=None, baseBranch=None, determination="high")
        self.assertEqual(self.ok("next")["determination"], {"level": "high", "version": 1, "source": "run"})
        self.assertIn("observe", self.refused("reserve", "--task", "dates"))
        self.enter()
        self.observe()
        reserved = self.ok("reserve", "--task", "dates")
        self.assertEqual(reserved["model"], "anthropic/claude-opus-5-5@medium")
        self.assertEqual(reserved["seatReason"], "Two sources disagree")

    def test_unknown_authority_or_seat_does_not_launch(self):
        for change, reason in (({"seat": "verifier"}, "does not match"),
                               ({"model": "another/model@low"}, "disagrees"),
                               ({"seatReason": ""}, "seatReason")):
            self.plan({**self.research, **change})
            self.assertIn(reason, self.refused("init"))
        self.start(self.research, ledgerRequired=True, baseBranch=None, repoUrl=None)
        self.assertIn("ledger missing", self.refused("reserve", "--task", "dates"))

    def test_explicit_root_ledger_holds_work_without_git(self):
        ledger = self.root / ".nthplusio-skills" / "decisions.json"
        ledger.write_text("{not valid")
        self.start(self.research, baseBranch=None, repoUrl=None)
        state = self.ok("next")
        self.assertEqual(state["launchable"], [])
        self.assertEqual(state["decisions"]["ledger"], str(ledger))
        ledger.unlink()
        self.assertIn("ledger missing", self.ok("next")["decisions"]["fault"])

    def test_config_changes_require_refresh(self):
        self.start(self.research, repoUrl=None, baseBranch=None)
        config = self.root / ".nthplusio-skills" / "config.json"
        config.write_text(json.dumps({"schema_version": 1, "sections": {"orchestrate": {
            "seats": {"worker_judgment": "provider/selected@medium"}}}}))
        self.assertEqual(self.ok("next")["determination"]["level"], "balanced")
        self.ok("sync", "--refresh-settings")
        self.enter()
        self.observe()
        self.assertEqual(self.ok("reserve", "--task", "dates")["model"], "provider/selected@medium")

    def test_replay_after_reset_requires_the_same_seat_and_evidence(self):
        self.env["ORCHESTRATE_STORE"] = str(self.root / "store")
        self.start(self.research, repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        self.enter()
        self.observe()
        before = self.ok("next")
        brief = self.root / "brief.md"
        brief.write_text(self.quality("brief", "--task", "dates"))
        self.assertNotIn("Repository:", brief.read_text())
        self.assertIn("Do not invent a date", brief.read_text())
        self.assertIn("before", self.refused("reserve", "--task", "dates", seen=before["token"]))
        self.ok("reserve", "--task", "dates")
        self.dispatch("dates", "--brief", brief, "--route", "transfer", "--collect", "wait")
        worker = {"handle": "T-dates", "model": "anthropic/claude-opus-5-5", "effort": "medium", "state": "idle"}
        self.observe(worker)
        card = self.enter()
        self.assertIn(["attempt-running", "demo/dates"], card["obligations"]["items"])
        self.assertTrue(self.ok("next")["lifecycle"]["observationGap"])
        self.observe({**worker, "effort": "low"})
        handoff = self.root / "result.md"
        handoff.write_text("## Status\nsuccess\n## Branch\n(no branch)\n## Verification\nunit-test-verified\n")
        self.assertIn("mismatched", self.refused("complete", "--task", "dates", "--result", "finished", "--handoff", handoff, "--attempt", "1", "--handle-id", "T-dates"))
        self.observe(worker)
        self.ok("complete", "--task", "dates", "--result", "finished", "--handoff", handoff, "--attempt", "1", "--handle-id", "T-dates")
        self.assertFalse(self.ok("next")["goalAccepted"])
        self.quality("check", "--criterion", "R1", "--reviewer", "independent", "--outcome", "pass",
                     "--method", "compare sources", "--expected", "no date", "--observed", "inconclusive",
                     "--result-file", handoff)
        current = self.ok("next")
        self.assertTrue(current["storage"]["current"])
        self.assertTrue(current["goalAccepted"])
        self.assertFalse(current["closeout"])
        self.assertEqual(current["lifecycle"]["counts"]["finishedStillOpen"], 1)
        receipt = ("--kind", "delivery", "--principal", "owner", "--source-ref", "msg-2", "--authenticated",
                   "--text", "Reviewed the date finding", "--writer", "lead")
        self.ok("record", *receipt, "--seen", current["token"])
        self.assertEqual(self.ok("next")["delivery"], "delivered")
        self.assertEqual(self.enter()["closedGoals"], 1)
        self.observe(worker)
        handoff.write_text(handoff.read_text() + "!")
        self.assertFalse(self.ok("next")["goalAccepted"])
        self.assertIn("effect", self.refused("close", "--handle-id", "T-dates", "--owner-agreed"))
        (self.workspace / "quality.json").unlink()
        self.assertIn("recovery fault", self.refused("next"))

    def test_transfer_moves_the_pointer_and_fences_the_previous_writer(self):
        self.env["ORCHESTRATE_STORE"] = str(self.root / "store")
        self.start(self.research, repoUrl=None, baseBranch=None)
        self.enter()
        grant = self.ok("grant", "--action", "transfer", "--target", "lead", "--recipient", "new",
                        "--principal", "owner", "--authenticated", "--source-channel", "owner-direct",
                        "--source-ref", "msg-1", "--writer", "lead", "--seen", self.ok("next")["token"])["grant"]
        args = ("--grant", grant["id"], "--checkpoint", self.ok("reconcile")["checkpoint"],
                "--from", "lead", "--seen", self.ok("next")["token"], "--writer")
        self.assertIn("exact new writer", self.refused("transfer", *args, "wrong"))
        self.ok("transfer", *args, "new")
        result = subprocess.run([sys.executable, "-B", SCRIPT, "resume", "--handle", "new", "--root", self.root],
                                capture_output=True, check=True, env=self.env)
        card = json.loads(result.stdout)
        self.assertEqual(card["ownershipRevision"], 2)
        self.assertTrue(card["storage"]["current"])
        self.assertIn("only writer is new", self.refused("reserve", "--task", "dates"))
