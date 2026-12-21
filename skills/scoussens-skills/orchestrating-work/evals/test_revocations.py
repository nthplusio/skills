"""A release must still be the issuer's instruction when the recorder relies on it."""

import json

from test_acceptance import GoalRuns
from test_denials import OWNER
import test_operations
from test_run import task


class Revocations(GoalRuns):
    inventory = test_operations.Operations.inventory

    def permission_id(self, ref, target, effect):
        self.permission(ref, "launch", target, effect)
        flags = ("--deny",) if effect == "deny" else ()
        return self.ok("grant", *OWNER, "--action", "launch", "--target", target, "--source-ref", ref,
                       *flags, *self.writer())["grant"]["id"]

    def release(self, grant, ref="release", at="2026-01-01T12:00:00Z"):
        self.original(ref, "revoke", "Lift the prohibition", grant=grant, at=at)
        return self.ok("grant", *OWNER, "--revoke", grant, "--source-ref", ref, *self.writer())["revoked"]

    def test_host_rule_cannot_release_owner_denial_even_with_the_same_author_name(self):
        self.start(task("build"), task("docs"))
        self.permission_id("allow", "build", "allow")
        denial = self.permission_id("stop", "build", "deny")
        host = self.original("policy", "revoke", "Internal starts allowed", action="launch", target="build", grant=denial)
        rule = host["messages"].pop()
        rule.pop("conversation")
        rule.update(active=True, requiresOwner=False, restrictions="Internal launches only")
        host["rules"] = [rule]
        self.host_file.write_text(json.dumps(host))
        self.refused("grant", "--revoke", denial, "--source-channel", "host-rule", "--source-ref", "policy",
                     "--principal", "owner", "--authenticated", *self.writer())
        self.assertEqual(self.ok("next")["launchable"], ["docs"])
        self.assertIn(denial, self.refused("reserve", "--task", "build"))
        self.assertIn(denial, self.refused("effect", "--intend", "launch", "--target", "build", *self.writer()))
        self.release(denial)
        self.ok("reserve", "--task", "build")

    def test_only_the_issuer_can_lift_the_same_prohibition_in_scope_and_in_order(self):
        self.start(task("build"))
        denial = self.permission_id("stop", "build", "deny")
        for fields in ({"author": "other-owner"}, {"at": "2026-01-01T10:59:59+01:00"}, {"scope": "demo"},
                       {"action": "archive"}, {"target": "other"}, {"recipient": "other"}, {"grant": "other"}):
            with self.subTest(fields=fields):
                ref = "wrong-" + next(iter(fields))
                host = self.original(ref, "revoke", "Release", **{"grant": denial, **fields})
                next(iter(host["owners"].values())).append("other-owner")
                self.host_file.write_text(json.dumps(host))
                self.refused("grant", "--revoke", denial, "--principal", fields.get("author", "owner"),
                             "--source-channel", "owner-direct", "--source-ref", ref, "--authenticated", *self.writer())
        self.original("relay", "revoke", "Release", grant=denial)
        self.refused("grant", "--revoke", denial, "--principal", "owner", "--source-channel", "relay",
                     "--source-ref", "relay", "--authenticated", *self.writer())
        self.assertIn(denial, self.refused("dispatch", "--task", "build", "--handle-id", "T-build"))
        self.release(denial)
        self.dispatch("build")

    def test_edited_release_holds_effect_check_and_restores_denial_after_restart(self):
        self.start(task("build"), task("docs"))
        allow = self.permission_id("allow", "build", "allow")
        denial = self.permission_id("stop", "build", "deny")
        self.release(denial)
        intent = ("effect", "--intend", "launch", "--target", "build")
        op = self.ok(*intent, *self.writer())["operation"]["id"]
        seen = self.writer()
        self.original("release", "revoke", "Keep the prohibition", grant=denial, at="2026-01-01T12:00:00Z")
        self.assertIn(denial, self.refused("effect", "--check", op, *seen))
        self.ok("effect", "--settle", op, "--outcome", "absent", "--evidence", "No launch", *self.writer())
        self.enter()
        self.assertEqual(self.ok("next")["launchable"], ["docs"])
        self.assertIn(denial, self.refused("reserve", "--task", "build"))
        self.assertIn(denial, self.refused("dispatch", "--task", "build", "--handle-id", "T-build"))
        self.assertIn(denial, self.refused(*intent, *self.writer()))
        self.original("late", "revoke", "Earlier release", grant=denial, at="2026-01-01T11:00:00Z")
        self.refused("grant", *OWNER, "--revoke", denial, "--source-ref", "late", *self.writer())
        released = self.release(denial, "confirm", "2026-01-01T13:00:00Z")
        self.assertEqual([r["source"] for r in released["priorRevocations"]], ["release"])
        self.assertEqual(released, self.release(denial, "confirm", "2026-01-01T13:00:00Z"))
        self.enter()
        self.assertIn("build", self.ok("next")["launchable"])
        new = self.ok(*intent, *self.writer())["operation"]
        self.assertEqual(new["grant"], allow)
        self.assertTrue(self.ok("effect", "--check", new["id"], *self.writer())["authorized"])

    def test_reserved_send_rechecks_the_release_after_restart(self):
        test_operations.Operations.assignment(self)
        denial = self.permission_id("stop", "dates", "deny")
        self.release(denial)
        original = self.host_file.read_bytes()
        self.original("release", "revoke", "Lift the prohibition", grant=denial, revision="v2", at="2026-01-01T12:00:00Z")
        self.enter()
        self.inventory(self.worker)
        for missing in (False, True):
            if missing:
                self.host_file.unlink()
            self.assertIn(denial, self.ok("next")["preflight"]["dates"]["fresh"]["message"])
            self.assertTrue(any(denial in h["why"] for h in self.ok("reconcile")["holds"]))
            self.assertIn(denial, self.refused(*self.call, "--prepare"))
        self.host_file.write_bytes(original)
        self.assertIn("send", self.ok(*self.call, "--prepare"))

    def test_transfer_must_check_prohibitions_as_well_as_the_named_grant(self):
        self.start(task("build"))
        target = self.ok("next")["runId"]
        args = ("grant", *OWNER, "--action", "transfer", "--target", target, "--recipient", "new")
        self.permission("permit", "transfer", target, recipient="new")
        allow = self.ok(*args, "--source-ref", "permit", *self.writer())["grant"]["id"]
        self.permission("stop", "transfer", target, "deny", recipient="new")
        denial = self.ok(*args, "--source-ref", "stop", "--deny", *self.writer())["grant"]["id"]
        self.release(denial)
        original = self.host_file.read_bytes()
        self.original("release", "revoke", "Lift the prohibition", grant=denial, recipient="other", at="2026-01-01T12:00:00Z")
        transfer = ("transfer", "--from", "lead", "--writer", "new", "--grant", allow,
                    "--checkpoint", self.ok("reconcile")["checkpoint"], "--seen", self.ok("next")["token"])
        self.assertIn(denial, self.refused(*transfer))
        self.host_file.write_bytes(original)
        self.assertEqual(self.ok(*transfer)["writer"], "new")

    def test_disputed_revocation_cannot_restore_permission_to_act(self):
        self.start(task("build"))
        allow = self.permission_id("allow", "build", "allow")
        self.original("stop", "revoke", "Withdraw permission", grant=allow)
        self.ok("grant", *OWNER, "--revoke", allow, "--source-ref", "stop", *self.writer())
        self.original("stop", "revoke", "Withdraw permission", grant=allow, revision="v2")
        self.enter()
        intent = ("effect", "--intend", "launch", "--target", "build")
        self.refused(*intent, *self.writer())
        new = self.permission_id("again", "build", "allow")
        self.assertEqual(self.ok(*intent, *self.writer())["operation"]["grant"], new)
