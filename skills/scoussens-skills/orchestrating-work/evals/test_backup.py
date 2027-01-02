"""A remote branch protects only the commits it actually contains."""

import json
import subprocess
import sys
import tempfile
from test_run import DECISIONS, SCRIPT, Repository, as_recorded, asked, decided
import test_workspace


class Backup(Repository):
    def setUp(self):
        super().setUp()
        remote = tempfile.TemporaryDirectory()
        self.addCleanup(remote.cleanup)
        self.git("init", "--bare", "-q", remote.name)
        self.git("remote", "add", "safe", remote.name)
        self.git("add", ".nthplusio-skills/config.json")
        self.tip = self.commit("settings")
        self.start(test_workspace.Assignment.research)

    def write_args(self):
        return "--writer", "lead", "--seen", self.ok("next")["token"]

    def backup(self, call, commit=None):
        return call("backup", "--remote", "safe", "--branch", "copies/run", "--commit", commit or self.tip,
                    *self.write_args())

    def test_plan_and_decisions_are_verified_against_the_backed_up_commit(self):
        config = self.root / ".nthplusio-skills/config.json"
        settings = json.loads(config.read_text())
        settings["sections"]["decisions"]["ledger"] = "decisions-demo.json"
        config.write_text(json.dumps(settings))

        def decide(*args):
            for command in as_recorded(self.root / ".nthplusio-skills/decisions-demo.json", args):
                subprocess.run([sys.executable, "-B", DECISIONS, *command], cwd=self.root,
                               env=self.env, check=True, capture_output=True)

        decide(*asked("Which date?", blocks=["demo/dates"]))
        decide(*asked("Other run?", blocks=["other/dates"]))
        decide(*decided("Use UTC", "Compare dates consistently"))
        self.plan({**test_workspace.Assignment.research, "brief": "private instructions"}, decisionIds=["D3"],
                  decisionAreas=["Date selection"])
        self.ok("sync", seen=False)
        self.assertEqual(self.ok("next")["repositoryPlan"]["state"], "missing")
        record = self.ok("plan-record", *self.write_args())["repositoryPlan"]
        self.assertEqual(record["decisionIds"], ["D1", "D3"])
        plan = self.root / record["path"]
        self.assertIn("[Decision ledger](../../.nthplusio-skills/decisions-demo.json)", plan.read_text())
        self.assertIn("- D1: open · Which date?", plan.read_text())
        self.assertIn("- D3: standing · Use UTC", plan.read_text())
        self.assertIn("A1 · Date selection · review needed", plan.read_text())
        for secret in ("Other run?", "private instructions", "pushBranches", "github.com"):
            self.assertNotIn(secret, plan.read_text())
        decide("shown", "D1", "--where", "reply 1")
        decide("answer", "D1", "--source", "owner", "--where", "reply 2", "--ruling", "Use the earlier date")
        decide("notes", "D1")
        decide(*asked("Change the date?"))
        decide("shown", "D4", "--where", "reply 3")
        decide("answer", "D4", "--source", "owner", "--where", "reply 4", "--ruling", "Use the later date")
        decide("supersede", "D1", "--by", "D4")
        self.assertEqual(self.ok("next")["repositoryPlan"]["state"], "stale")
        record = self.ok("plan-record", *self.write_args())["repositoryPlan"]
        self.assertEqual(record["decisionIds"], ["D1", "D3", "D4"])
        self.assertIn("- D1: answered (replaced by D4)", plan.read_text())
        self.assertIn(".nthplusio-skills/decisions-demo.json", record["files"])
        self.assertIn(".nthplusio-skills/decisions-demo/D1.md", record["files"])
        self.tip = self.commit("plan alone", record["path"])
        self.git("push", "safe", "HEAD:refs/heads/copies/run")
        self.assertFalse(self.backup(self.ok)["backup"]["lastVerified"]["planAndDecisionsIncluded"])
        self.tip = self.commit("rulings and notes", *record["files"])
        self.git("push", "safe", "HEAD:refs/heads/copies/run")
        self.assertTrue(self.backup(self.ok)["backup"]["lastVerified"]["planAndDecisionsIncluded"])
        self.ok("plan-record", *self.write_args())
        current = self.ok("next")["repositoryPlan"]
        self.assertTrue(current["committed"])
        self.assertFalse(current["readyToConsolidate"])

    def test_refresh_preserves_human_edits_and_consolidated_outcomes(self):
        path = self.root / "docs/plans/demo.md"
        self.ok("plan-record", *self.write_args())
        for text in (path.read_text() + "Owner correction\n", "<!-- orchestration-result: demo -->\n# Final\n",
                     "<!-- orchestration-outcome: demo -->\n# Final\n"):
            path.write_text(text)
            self.refused("plan-record", *self.write_args())
            self.assertEqual(path.read_text(), text)
        self.assertEqual(self.ok("next")["repositoryPlan"]["state"], "consolidated")

    def test_new_checkout_finds_the_plan_without_granting_leadership(self):
        record = self.ok("plan-record", *self.write_args())["repositoryPlan"]
        self.commit("active plan", record["path"])
        self.assertEqual(self.ok("receipt", "--in-place", "--task", "dates")["unowned"], [])
        self.write(record["path"], "unrecognized edit")
        self.refused("receipt", "--in-place", "--task", "dates")
        self.assertEqual(self.report()["unowned"], [record["path"]])
        with tempfile.TemporaryDirectory() as clone:
            self.git("clone", "-q", str(self.root), clone)
            result = subprocess.run([sys.executable, "-B", SCRIPT, "resume", "--root", clone, "--handle", "new"],
                                    check=True, capture_output=True, env=self.env)
            card = json.loads(result.stdout)
            self.assertEqual(card["repositoryPlans"], 1)
            self.assertIsNone(card["role"])

    def test_readback_is_exact_and_never_pushes(self):
        self.assertIn("could not verify", self.backup(self.refused))
        self.assertEqual(self.git("ls-remote", "safe"), "")
        self.git("push", "safe", "HEAD:refs/heads/other", f"{self.first}:refs/heads/copies/run")
        self.assertIn("could not verify", self.backup(self.refused))
        self.assertIn("HEAD", self.backup(self.refused, self.first))
        self.assertIsNone(self.ok("next")["backup"]["lastVerified"])

    def test_backup_survives_reentry_but_does_not_cover_edits_or_delivery(self):
        self.git("push", "safe", "HEAD:refs/heads/copies/run")
        before = self.ok("next")
        receipt = self.backup(self.ok)["backup"]
        self.assertFalse(receipt["uncommitted"])
        self.assertTrue(receipt["headMatches"])
        self.assertEqual(receipt["lastVerified"]["commit"], self.tip)
        self.write("packages/draft")
        state = self.ok("next")
        self.assertTrue(state["backup"]["uncommitted"])
        self.assertEqual(state["delivery"], before["delivery"])
        self.assertFalse(state["goalAccepted"])
        self.assertEqual(state["storage"]["class"], "local-only")
        self.commit("more work")
        self.assertFalse(self.ok("next")["backup"]["headMatches"])
        self.git("remote", "set-url", "safe", "somewhere-else")
        self.assertFalse(self.ok("next")["backup"]["destinationMatches"])

    def test_deleting_private_records_does_not_remove_them_from_history(self):
        path = ".orchestrate/private-note"
        self.write(path)
        self.commit("private", path)
        (self.root / path).unlink()
        tip = self.commit("remove", path)
        self.assertIn("private .orchestrate", self.backup(self.refused, tip))

    def test_granted_effect_without_recovery_does_not_leave_a_pending_intent(self):
        self.permission("msg-1", "push", "safe/copies/run")
        self.ok("grant", "--action", "push", "--target", "safe/copies/run", "--principal", "owner",
                "--authenticated", "--source-channel", "owner-direct", "--source-ref", "msg-1", *self.write_args())
        why = self.refused("effect", "--intend", "push", "--target", "safe/copies/run", "--commit", self.tip,
                           *self.write_args())
        self.assertIn("durable checkpoint", why)
        self.assertEqual(self.ok("next")["pendingEffects"], [])
