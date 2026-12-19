"""Recorder contracts for work that needs neither a branch nor a repository."""

import json
from test_run import Workspace


class Assignment(Workspace):
    research = {"name": "dates", "type": "worker", "scopedGoal": "Reconcile the two dates",
                "seat": "worker_judgment", "seatReason": "Two sources disagree"}

    def test_seat_and_determination_survive_new_processes(self):
        self.start(self.research, repoUrl=None, baseBranch=None, determination="high")
        self.assertEqual(self.ok("next")["determination"], {"level": "high", "version": 1, "source": "run"})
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
        self.assertEqual(self.ok("reserve", "--task", "dates")["model"], "provider/selected@medium")
