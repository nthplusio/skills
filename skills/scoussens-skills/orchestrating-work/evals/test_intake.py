"""Public recorder replays. The private adapter file is separate from the writer's commands and relays."""

import json
import shutil
import subprocess
import sys

from test_acceptance import GoalRuns
from test_run import SCRIPT


class Intake(GoalRuns):
    planner = {"role": "planner", "scope": "date conventions", "seat": "worker_judgment",
               "contribution": "research only", "discussion": "prepare calendar questions",
               "independence": "do not approve own work", "end": "calendar agreed"}

    def write(self, cmd, *args, reject=False):
        return (self.refused if reject else self.ok)(cmd, *args, *self.writer())

    def record(self, kind, source, words, *args, reject=False):
        return self.write("record", "--kind", kind, "--source-ref", source, "--principal", "owner",
                          "--authenticated", "--text", words, *args, reject=reject)

    def test_delivery_waits_for_a_disposition_and_confirmed_ack_without_rechecking(self):
        self.begin("one")
        accepted = self.accept()
        self.assertTrue(accepted["goalWide"]["accepted"])
        words = "Choose a calendar"
        key = self.write("intake", "--host", "fixture", "--conversation", "planner", "--source-ref", "m17",
                         "--scope", "goal", "--revision", "v1", "--intent", "design", "--outcome", words)["receipt"]["id"]
        route = ("route", "--request", key, "--role", "lead", "--disposition", "attach", "--link", "dates",
                 "--principal", "owner", "--reason", "Covered by dates")
        self.assertIn("observation", self.write(*route, reject=True))
        self.assertIn("Pending design request", self.deliver(self.refused))
        self.original("m17", "ruling", words, conversation="planner", intent="design", outcome=words, revision="v2")
        self.assertIn("revision", self.write(*route, reject=True))
        self.assertFalse(self.ok("next")["goalAccepted"])
        host = self.original("m17", "ruling", words, conversation="planner", intent="design", outcome=words)
        receipt = self.write(*route)["receipt"]
        changes = self.ok("next")["decisionQueue"]["changes"]
        self.assertIn("request:" + key, [change["id"] for change in changes])
        self.ok("review-decisions", "--impact", "The calendar cannot establish a missing date",
                "--area", "R1", "settled", "The source dates remain unknown")
        ack = ("acknowledge", "--request", key, "--presenter", "lead")
        self.assertIn("unconfirmed", self.write(*ack, reject=True))
        self.enter()
        self.observe()
        out = self.ok("next")
        self.assertEqual([r["id"] for r in out["intake"]], [key])
        self.assertTrue(out["quality"]["allCovered"])
        self.assertFalse(out["goalAccepted"])
        self.assertFalse(out["goalWide"]["accepted"])
        self.assertEqual(self.verdict()["verdict"], "continue")
        self.assertIn("Pending design request", self.deliver(self.refused))
        host["deliveries"] = [{"id": "ack", "route": receipt["id"], "to": "planner", "presenter": "lead",
                               "state": "delivered"}]
        self.host_file.write_text(json.dumps(host))
        self.write(*ack)
        out = self.ok("next")
        self.assertEqual(out["intake"], [])
        self.assertEqual(out["quality"], accepted["quality"])
        self.assertTrue(out["goalAccepted"])
        self.assertTrue(out["goalWide"]["accepted"])
        self.assertEqual(self.deliver(self.ok)["status"], "delivered")

    def test_a_siblings_pending_request_holds_only_its_goal(self):
        goal = self.begin("one")["goal"]
        self.accept()
        self.begin("two", goal)
        self.accept()
        self.use("one")
        self.observe()
        self.assertTrue(self.wide()["accepted"])
        self.write("intake", "--host", "fixture", "--conversation", "planner", "--source-ref", "m17",
                   "--scope", "goal", "--revision", "v1", "--intent", "design", "--outcome", "Choose a calendar")
        self.use("two")
        self.assertIn("one: Pending design request", self.deliver(self.refused))
        out = self.ok("next")
        self.assertTrue(out["goalAccepted"])
        self.assertFalse(out["goalWide"]["accepted"])
        self.begin("unrelated")
        self.enter()
        self.observe()
        self.assertFalse(self.ok("next")["intake"])
        self.ok("reserve", "--task", "dates")

    def test_only_missed_requests_for_this_goal_hold_delivery_before_intake_sync(self):
        self.begin("other")
        words = "Choose a calendar"
        self.original("m1", "ruling", words, conversation="planner", intent="design", outcome=words)
        self.use("demo")
        self.start(self.research, self.review, mandates=[self.planner], repoUrl=None, baseBranch=None)
        self.accept()
        self.write("assign-role", "--role", "planner", "--handle-id", "planner", "--next-action", "Check calendar")
        host = self.original("m2", "ruling", "Thanks", conversation="planner")
        host["messages"][-1]["parts"] = {}
        host["ranges"] = [{"conversation": "planner", "after": None, "messages": ["m1", "m2"],
                           "through": "m2", "complete": True}]
        self.host_file.write_text(json.dumps(host))
        self.assertTrue(self.wide()["accepted"])
        host = self.original("m3", "ruling", words, conversation="planner", intent="design", outcome=words)
        host["ranges"][0].update(messages=["m1", "m2", "m3"], through="m3")
        self.host_file.write_text(json.dumps(host))
        self.assertIn("Unread messages for planner", self.deliver(self.refused))
        key = self.write("intake", "--host", "fixture", "--conversation", "planner", "--source-ref", "m3",
                         "--scope", "goal", "--revision", "v1", "--intent", "design", "--outcome", words)["receipt"]["id"]
        self.assertEqual([r["id"] for r in self.ok("next")["intake"]], [key])
        self.assertIn("Pending design request", self.deliver(self.refused))
        route = self.write("route", "--request", key, "--role", "lead", "--disposition", "decline",
                           "--reason", "No date to convert")["receipt"]
        self.ok("review-decisions", "--impact", "No conversion is needed for an unknown date")
        host["deliveries"] = [{"id": "sent", "route": route["id"], "to": "planner", "presenter": "lead",
                               "state": "delivered"}]
        self.host_file.write_text(json.dumps(host))
        self.write("acknowledge", "--request", key, "--presenter", "lead")
        self.assertTrue(self.wide()["accepted"])
        self.original("m3", "ruling", words, conversation="planner", intent="design", outcome=words, revision="v2")
        self.assertIn("conflicting", self.write("intake-sync", "--role", "planner", reject=True))
        self.assertIn("Unread messages for planner", self.deliver(self.refused))

    def test_restored_receipts_preserve_the_request_obligation_and_active_pause(self):
        self.begin("one")
        words = "Check the third source"
        self.original("m", "correction", words, conversation="planner", intent="implement", outcome=words)
        forward = ("intake", "--host", "fixture", "--conversation", "planner", "--source-ref", "m",
                   "--scope", "goal", "--revision", "v1", "--intent", "implement", "--outcome", words)
        receipt = self.write(*forward)["receipt"]
        event = ("correction", "m", words, "--conversation", "planner")
        self.record(*event)
        self.original("p", "pause", "Hold", release="Owner confirmation")
        self.record("pause", "p", "Hold")
        self.assertTrue(self.ok("next")["storage"]["current"])
        shutil.rmtree(self.workspace.parent)
        subprocess.run([sys.executable, "-B", SCRIPT, "restore", "--handle", "lead"], env=self.env,
                       check=True, capture_output=True)
        self.assertEqual(self.write(*forward)["receipt"], receipt)
        self.assertTrue(self.record(*event)["unchanged"])
        out = self.ok("next")
        self.assertEqual(out["pause"]["source"], "p")
        self.assertEqual([d["id"] for d in out["directiveGaps"]], [receipt["id"]])
        self.assertIn("pause", self.refused("reserve", "--task", "dates"))

    def test_flag_quotations_authorship_scope_revision_and_replay(self):
        self.begin("one")
        source = ("correction", "original", "Use the third source")
        self.assertIn("observation", self.record(*source, reject=True))
        self.original("different", "correction", source[2])
        self.record(*source, reject=True)
        self.original("original", "correction", source[2], author="specialist")
        self.record(*source, reject=True)
        self.original("original", "correction", source[2], scope="two")
        self.record(*source, reject=True)
        host = self.original("original", "correction", source[2])
        host["ownershipRevision"] += 1
        self.host_file.write_text(json.dumps(host))
        self.record(*source, reject=True)
        host["ownershipRevision"] -= 1
        self.host_file.write_text(json.dumps(host))
        self.record(*source[:2], "Use the first source", reject=True)
        first = self.record(*source)
        replay = self.record(*source)
        self.assertTrue(replay["unchanged"])
        self.assertEqual(first["id"], replay["id"])
        self.original("original", "correction", source[2], revision="v2")
        self.assertIn("conflicting", self.record(*source, reject=True))
        self.assertEqual(len(self.ok("next")["directiveGaps"]), 1)

    def test_attaching_work_requires_a_recorded_instruction_and_current_original(self):
        self.begin("one")
        self.enter()
        self.observe()
        words = "Compare dates"
        host = self.original("build", "directive", words, conversation="other", intent="implement", outcome=words,
                             changed=False)
        request = self.write("intake", "--host", "fixture", "--conversation", "other", "--source-ref", "build",
                             "--scope", "goal", "--revision", "v1", "--intent", "implement", "--outcome", words)["receipt"]
        route = ("route", "--request", request["id"], "--role", "lead", "--reason", "One producer",
                 "--disposition", "attach", "--principal", "owner", "--link", "dates")
        self.assertIn("record", self.write(*route, reject=True))
        event = self.record("directive", "build", words, "--conversation", "other")
        self.assertEqual(event["id"], request["id"])
        self.write(*route)
        self.plan({**self.research, "request": request["id"]}, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        self.assertEqual(self.ok("next")["launchable"], ["dates"])
        host["messages"][0]["revision"] = "v2"
        self.host_file.write_text(json.dumps(host))
        self.assertIn("request changed", self.refused("reserve", "--task", "dates"))

    def test_transferred_work_cannot_disappear_when_a_member_withdraws(self):
        goal = self.begin("one")["goal"]
        self.begin("two", goal)
        self.original("more", "correction", "Check C too")
        key = self.record("correction", "more", "Check C too")["id"]
        resolve = ("resolve-directive", "--request", key, "--reason", "Reassign the source check")
        self.write(*resolve, "--transfer", "one")
        self.use("one")
        self.write(*resolve, "--transfer", "two", reject=True)
        self.use("two")
        self.withdraw(self.ok)
        self.write(*resolve, "--clarify", reject=True)
        self.use("one")
        self.assertIn("transfer", self.withdraw(self.refused, source="drop-one"))
        self.assertEqual([item["id"] for item in self.ok("next")["directiveGaps"]], [key])

    def test_rule_without_message_rechecks_revocation_and_cannot_replace_consent(self):
        self.start({**self.research, "launchRule": "rule"}, self.review)
        self.enter()
        self.observe()
        self.assertIn("kickoff rule", self.refused("reserve", "--task", "dates"))
        host = self.original("rule", "grant", "Allow internal worker launches", author="policy",
                             action="launch", effect="allow", target="dates")
        rule = host["messages"].pop()
        rule.pop("conversation")
        rule.update(active=True, requiresOwner=False, restrictions="Internal research only")
        host["rules"] = [rule]
        self.host_file.write_text(json.dumps(host))
        grant = ("grant", "--principal", "policy", "--source-channel", "host-rule", "--source-ref", "rule",
                 "--authenticated", "--target", "dates", "--action", "launch")
        self.write(*grant)
        self.assertEqual(self.ok("next")["launchable"], ["dates"])
        op = self.write("effect", "--intend", "launch", "--target", "dates")["operation"]["id"]
        self.assertTrue(self.write("effect", "--check", op)["authorized"])
        rule["active"] = False
        self.host_file.write_text(json.dumps(host))
        self.write("effect", "--check", op, reject=True)
        self.write("effect", "--settle", op, "--outcome", "absent", "--evidence", "host listing")
        self.assertIn("kickoff rule", self.refused("reserve", "--task", "dates"))
        self.write(*grant, reject=True)
        rule.update(active=True, requiresOwner=True)
        self.host_file.write_text(json.dumps(host))
        self.write(*grant, reject=True)

    def test_late_pause_and_stale_releases_cannot_displace_the_latest_owner_hold(self):
        self.begin("one")
        self.enter()
        self.observe()
        for source, at in (("newer", "2026-01-02T00:00:00Z"), ("older", "2026-01-02T00:45:00+01:00")):
            self.original(source, "pause", "Hold", at=at, release=f"Release {source}")
            self.record("pause", source, "Hold")
        self.enter()
        self.observe()
        self.assertEqual(self.ok("next")["pause"]["source"], "newer")
        for ref in ("older", "newer"):
            self.original(f"stale-{ref}", "resume", "Go", pauseRef=ref, at="2026-01-01T23:55:00Z")
            self.record("resume", f"stale-{ref}", "Go", "--pause-ref", ref, reject=True)
        held = self.ok("next")
        self.assertIn("Release newer", held["pause"]["condition"])
        self.assertEqual(held["launchable"], [])
        self.assertIn("pause", self.refused("reserve", "--task", "dates"))
        self.original("go", "resume", "Go", pauseRef="newer", at="2026-01-02T00:01:00Z")
        self.record("resume", "go", "Go", "--pause-ref", "newer")
        self.original("late", "pause", "Hold", at="2026-01-01T23:50:00Z", release="Release late")
        self.record("pause", "late", "Hold")
        self.enter()
        self.observe()
        self.assertEqual(self.ok("next")["launchable"], ["dates"])

    def test_member_pause_keeps_sibling_live_and_survives_an_unrelated_release(self):
        goal = self.begin("one")["goal"]
        self.begin("two", goal)
        self.enter()
        self.observe()
        self.use("one")
        self.observe()
        self.original("hold", "pause", "Hold one", scope="one", release="Owner confirms sources")
        self.record("pause", "hold", "Hold one", "--scope", "one")
        self.assertFalse(self.ok("next")["launchable"])
        self.assertIn("pause", self.refused("reserve", "--task", "dates"))
        self.use("two")
        self.assertEqual(self.ok("next")["launchable"], ["dates"])
        self.original("release", "resume", "Release", pauseRef="hold")
        self.record("resume", "release", "Release", "--pause-ref", "hold", reject=True)
        self.use("one")
        self.assertIn("confirms sources", self.ok("next")["pause"]["condition"])
        self.original("go", "resume", "Go", scope="one", pauseRef="hold")
        self.record("resume", "go", "Go", "--scope", "one", "--pause-ref", "hold")
        self.assertEqual(self.ok("next")["launchable"], ["dates"])

    def test_changed_result_needs_a_linked_amendment_check_and_each_members_disposition(self):
        goal = self.begin("one")["goal"]
        self.accept()
        self.begin("other", goal)
        self.accept()
        self.use("one")
        self.observe()
        words = "Compare three sources before accepting a date"
        host = self.original("third", "correction", words, scope="one", purpose="amend", criterion="R1")
        key = self.record("correction", "third", words, "--scope", "one")["id"]
        self.assertIn("resolve-directive", self.refused("review-decisions", "--impact", "No impact on the result"))
        resolve = ("resolve-directive", "--request", key, "--reason", "The date must now have three sources")
        self.write(*resolve, "--criterion", "R1", reject=True)
        self.write(*resolve, "--unaffected", "--disclosed", "fiction", reject=True)
        self.withdraw(self.refused)
        ledger = self.root / ".nthplusio-skills/decisions.json"
        subprocess.run([sys.executable, "-B", SCRIPT.with_name("decisions.py"), "import", "--ledger", ledger,
                        "--kind", "ask", "--question", "How many sources?", "--ruling", words,
                        "--where", "third", "--at", host["messages"][0]["at"]], check=True, capture_output=True, env=self.env)
        amend = ("amend", "--criterion", "R1", "--decision", "D1", "--text", words)
        self.assertIn("link-ruling", self.quality(*amend).stderr)
        self.write("link-ruling", "--source-ref", "third", "--principal", "owner", "--purpose", "amend", "--decision", "D1")
        updated = self.quality(*amend)
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None, acceptanceCriteria=[words])
        self.ok("sync", seen=False)
        self.write(*resolve, "--amendment", "A1")
        self.attempt("review")
        queue = self.ok("next")["decisionQueue"]
        change = next(c for c in queue["changes"] if c["id"] == "directive:" + key)
        self.assertEqual(change["areas"], ["R1"])
        self.assertIn("Q1", change["affected"])
        self.assertIn("--change", self.refused("review-decisions", "--impact", "No impact on the result",
                                               "--area", "R1", "settled", "The owner already decided"))
        self.ok("review-decisions", "--impact", "Check the new source", "--area", "R1", "settled",
                "The owner required three sources in D1")
        self.assertEqual(self.state()["run"]["decisionReview"]["links"][key]["amendment"], "A1")
        proof = self.root / "three.md"
        proof.write_text("A: April 1, B: April 2, C: April 2. No verified date.")
        self.check("--result-file", proof)
        self.assertFalse(self.ok("next")["goalAccepted"])
        check = self.quality("check", "--criterion", "R1", "--reviewer", self.handles()[-1], "--outcome", "pass",
                             "--method", "read A, B and C", "--expected", "no date", "--observed", "C agrees only with B",
                             "--result-file", proof, "--directive", key)
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertTrue(self.ok("next")["goalAccepted"])
        self.deliver(self.refused)
        self.use("other")
        self.observe()
        self.assertTrue(self.ok("next")["quality"]["allCovered"])
        self.assertFalse(self.ok("next")["goalAccepted"])
        reason = "Only the first run researched the disputed date"
        host["deliveries"] = [{"id": "sent", "request": key, "to": "owner", "state": "delivered", "text": reason}]
        self.host_file.write_text(json.dumps(host))
        self.write("resolve-directive", "--request", key, "--reason", reason, "--unaffected", "--disclosed", "sent")
        self.assertTrue(self.wide()["accepted"])
        self.begin("later", goal)
        self.assertEqual(self.ok("next")["directiveGaps"][0]["id"], key)
        self.write("resolve-directive", "--request", key, "--reason", reason, "--unaffected", "--disclosed", "sent")
        self.withdraw(self.ok)
        self.use("one")
        self.deliver(self.ok)
        proof.write_text("Only A and B")
        self.assertFalse(self.wide()["accepted"])

    def test_missed_parts_replay_and_replacement_with_pending_ack(self):
        self.start({**self.research, "mandate": "planner"}, self.review, mandates=[self.planner])
        self.assertIn("research only", self.quality("brief", "--task", "dates").stdout)
        role = ("assign-role", "--role", "planner", "--next-action", "Check calendar")
        self.assertIn("unavailable", self.write(*role)["receipt"]["routing"])
        self.write(*role, "--handle-id", "old", "--claim", "calendar", "--evidence", "source.pdf")
        args = ("intake", "--host", "fixture", "--conversation", "old", "--source-ref", "m1", "--part", "a",
                "--scope", "goal", "--revision", "v1", "--intent", "design", "--outcome")
        request = self.write(*args, "Choose a calendar")["receipt"]
        self.assertEqual(self.write(*args, "Choose a calendar")["receipt"], request)
        self.assertIn("conflicting", self.write(*args, "Implement it", reject=True))
        route = ("route", "--request", request["id"], "--role", "planner", "--reason", "Already planned",
                 "--disposition", "attach", "--principal", "owner", "--link", "dates")
        self.assertIn("unavailable", self.write(*route, reject=True))
        self.original("m0", "ruling", "Use UTC", conversation="old", intent="design", outcome="Use UTC")
        for part, outcome in (("a", "Choose a calendar"), ("b", "Choose a timezone")):
            host = self.original("m1", "ruling", "Calendar and timezone", conversation="old", part=part,
                                 intent="design", outcome=outcome)
        page = {"conversation": "old", "after": None, "through": "m1", "complete": False, "messages": ["m1"]}
        host["ranges"] = [page]
        sync = ("intake-sync", "--role", "planner")
        self.host_file.write_text(json.dumps(host))
        self.assertIn("gap", self.ok("reconcile")["intakeRanges"]["planner"])
        self.assertIsNone(self.write(*sync)["receipt"]["cursor"])
        page.update(complete=True, messages=["m0", "missing", "m1"])
        self.host_file.write_text(json.dumps(host))
        self.assertIsNone(self.write(*sync)["receipt"]["cursor"])
        self.assertEqual(len(self.ok("next")["intake"]), 1)
        page.update(messages=["m0", "m1"])
        self.host_file.write_text(json.dumps(host))
        self.assertIn("intake-sync", str(self.ok("reconcile")["intake"]))
        replay = self.write(*sync)["receipt"]
        self.assertEqual(replay["cursor"], "m1")
        self.assertEqual(len(set(replay["requests"])), 3)
        self.assertIn(request["id"], replay["requests"])
        disposition = self.write(*route)["receipt"]
        self.assertEqual(self.write(*route)["receipt"], disposition)
        self.assertIn("before resending", str(self.ok("reconcile")["intake"]))
        ack = ("acknowledge", "--request", request["id"], "--presenter")
        self.assertIn("unconfirmed", self.write(*ack, "old", reject=True))
        replacement = self.write(*role, "--handle-id", "new")["receipt"]
        self.assertEqual(replacement["claims"], ["calendar"])
        self.assertEqual(replacement["evidence"], ["source.pdf"])
        self.assertCountEqual(replacement["pending"], replay["requests"])
        self.assertIn("current assigned", self.write(*ack, "old", reject=True))
        host["deliveries"] = [{"id": "ack", "route": disposition["id"], "to": "old", "presenter": "new", "state": "delivered"}]
        self.host_file.write_text(json.dumps(host))
        self.assertEqual(self.write(*ack, "new")["receipt"]["ack"], "ack")
        self.assertTrue(self.write(*ack, "new")["unchanged"])
        self.assertEqual(len(self.ok("next")["intake"]), 2)
        self.plan({**self.research, "request": request["id"]}, self.review, mandates=[self.planner])
        self.ok("sync", seen=False)
        self.enter()
        self.observe()
        self.assertIn("implementation request", self.refused("reserve", "--task", "dates"))
