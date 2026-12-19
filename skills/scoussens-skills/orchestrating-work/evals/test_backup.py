"""A remote branch protects only the commits it actually contains."""

import tempfile
from test_run import Repository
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
        self.ok("grant", "--action", "push", "--target", "safe/copies/run", "--principal", "owner",
                "--authenticated", "--source-channel", "owner-direct", "--source-ref", "msg-1", *self.write_args())
        why = self.refused("effect", "--intend", "push", "--target", "safe/copies/run", "--commit", self.tip,
                           *self.write_args())
        self.assertIn("durable checkpoint", why)
        self.assertEqual(self.ok("next")["pendingEffects"], [])
