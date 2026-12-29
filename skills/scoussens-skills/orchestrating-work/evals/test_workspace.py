"""Recorder contracts for work that needs neither a branch nor a repository."""

import json
import subprocess
import sys
from test_run import PINNED, SCRIPT, Workspace


class Assignment(Workspace):
    research = {"name": "dates", "type": "worker", "scopedGoal": "Reconcile the two dates",
                "seat": "judgment", "seatReason": "Two sources disagree"}

    def enter(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "resume", "--root", self.root,
                                 "--handle", "lead"], env=self.env, capture_output=True, check=True)
        self.assertLessEqual(len(result.stdout), 4096)
        card = json.loads(result.stdout)
        self.assertFalse(card["faults"])
        return card

    def observe(self, *workers, profiles=None):
        path = self.root / "inventory.json"
        path.write_text(json.dumps({"workers": workers, "profiles": profiles or {}}))
        return self.ok("observe", "--writer", "lead", "--seen", self.ok("next")["token"],
                       "--source", "fake host", "--file", path)

    def provider(self, event, evidence, *workers):
        profile, state = event.split("-")
        self.observe(*workers, profiles={profile: {"state": state, "evidence": evidence}})
        return self.ok("sync", "--model-event", event, "--evidence", evidence)

    def quality(self, command, *args):
        return subprocess.run([sys.executable, "-B", SCRIPT.with_name("quality.py"), command, self.workspace,
                               "--writer", "lead", "--seen", self.ok("next")["token"], *args],
                              capture_output=True, check=True, env=self.env, text=True).stdout

    def test_correction_restores_review_obligation_even_with_no_open_cards(self):
        self.start(self.research)
        self.enter()
        self.observe()
        self.assertIn("R1", self.refused("review-decisions", "--impact", "Compare both dates"))
        self.ok("review-decisions", "--impact", "Compare both dates", "--area", "R1", "research", "dates")
        self.assertNotIn(["review-decisions", "demo"], self.enter()["obligations"]["items"])
        self.observe()
        self.original("msg-3", "correction", "Use publication dates only")
        self.ok("record", "--kind", "correction", "--principal", "owner", "--source-ref", "msg-3",
                "--authenticated", "--text", "Use publication dates only", "--writer", "lead",
                "--seen", self.ok("next")["token"])
        obligations = self.enter()["obligations"]["items"]
        queue = self.ok("next")["decisionQueue"]
        self.assertTrue(queue["reviewRequired"])
        self.assertEqual(queue["gaps"], ["R1"])
        self.assertIn(["directive", "demo/" + queue["unresolvedDirectives"][0]], obligations)

    def test_old_inventory_cannot_be_reused_on_reentry(self):
        self.start(self.research)
        self.enter()
        self.observe()
        self.enter()
        path = self.root / "inventory.json"
        for rewrite in (False, True):
            if rewrite:
                path.write_text(json.dumps({"observedAt": "2001-01-01T00:00:00+00:00", "workers": []}))
            why = self.refused("observe", "--writer", "lead", "--seen", self.ok("next")["token"],
                               "--source", "host", "--file", path)
            self.assertIn("predates this epoch", why)
        self.assertTrue(self.ok("next")["lifecycle"]["observationGap"])

    def test_closeout_requires_recovery_and_rechecks_worker_before_archive(self):
        self.start(self.research)
        self.enter()
        self.ok("adopt", "--handle-id", "T-old", "--note", "Work retained in the report")
        def write(call, command, *args):
            return call(command, *args, "--writer", "lead", "--seen", self.ok("next")["token"])
        self.permission("msg-1", "archive", "T-old")
        write(self.ok, "grant", "--action", "archive", "--target", "T-old", "--principal", "owner",
              "--authenticated", "--source-channel", "owner-direct", "--source-ref", "msg-1")
        worker = {"handle": "T-old", "state": "idle", "archived": False, "uniqueEvidence": []}
        self.observe(worker)
        self.assertIn("durable checkpoint", self.ok("reconcile")["holds"][0]["why"])
        self.env["ORCHESTRATE_STORE"] = self.briefs.name
        self.enter()
        self.observe(worker)
        op = write(self.ok, "effect", "--intend", "archive", "--target", "T-old")["operation"]["id"]
        self.observe({**worker, "state": "working"})
        self.assertIn("idle", write(self.refused, "effect", "--check", op))
        self.observe(worker)
        self.assertTrue(write(self.ok, "effect", "--check", op)["authorized"])
        self.observe({**worker, "archived": True})
        self.assertIn("already archived", write(self.refused, "effect", "--check", op))
        write(self.ok, "effect", "--settle", op, "--outcome", "done", "--evidence", "host listing")
        self.assertEqual(self.ok("next")["capacity"]["used"], 0)

    def test_seat_and_determination_survive_new_processes(self):
        self.start({**self.research, "seat": "judgment"}, repoUrl=None, baseBranch=None, determination="high")
        self.assertEqual(self.ok("next")["determination"], {"level": "high", "version": 1, "source": "run"})
        self.assertIn("observe", self.refused("reserve", "--task", "dates"))
        self.enter()
        self.observe()
        reserved = self.ok("reserve", "--task", "dates")
        self.assertEqual(reserved["model"], "anthropic/claude-opus-5-5@medium")
        self.assertEqual(reserved["seatReason"], "Two sources disagree")

    def test_usage_limit_routes_future_attempts_without_rewriting_live_work(self):
        config = self.root / ".nthplusio-skills" / "config.json"
        settings = json.loads(config.read_text())
        backup = {"judgment": "other/research@high", "mechanical": "other/copy@medium",
                  "step_up": "other/hard@xhigh", "lead": "other/lead@high"}
        settings["sections"]["orchestrate"] = {"seats": PINNED, "backup_seats": backup}
        config.write_text(json.dumps(settings))
        self.start({**self.research, "seat": "judgment"}, {**self.research, "name": "copy", "seat": "mechanical"},
                   {**self.research, "name": "unmapped", "seat": "standard"}, baseBranch=None, repoUrl=None)
        self.enter()
        self.observe()
        brief = self.root / "dates.md"
        brief.write_text(self.quality("brief", "--task", "dates"))
        primary = self.ok("reserve", "--task", "dates")["model"]
        limited = ("sync", "--model-event", "primary-limited", "--evidence", "host: weekly quota reached")
        self.assertIn("reservation", self.refused(*limited))
        self.send_assignment("dates", "T-dates", "--brief", brief, "--route", "transfer", "--collect", "report")
        healthy = {"handle": "T-dates", "state": "working", "model": primary, "archived": False}
        self.assertIn("observe primary-limited", self.refused(*limited))
        self.assertEqual(self.provider("primary-limited", limited[-1], healthy)["activeSeats"], backup)
        self.assertEqual(self.row("dates")["model"], primary)
        self.assertIn("weekly quota", self.state()["attention"][-1]["message"])
        self.assertIn("does not apply", self.refused(*limited))
        self.enter()
        worker = {"handle": "T-dates", "state": "blocked", "model": primary, "archived": False}
        self.observe(worker)
        self.ok("sync", "--refresh-settings")
        self.assertEqual(self.ok("next")["modelProfile"], "backup")
        self.assertIn("backup_seats.general", self.refused("reserve", "--task", "unmapped"))
        self.assertEqual(self.ok("reserve", "--task", "copy")["model"], "other/copy@medium")
        self.observe(worker)
        self.ok("release", "--task", "copy")
        self.ok("complete", "--task", "dates", "--attempt", "1", "--handle-id", "T-dates", "--result", "error")
        self.assertEqual(self.ok("next")["retry"][0]["suggestedModel"], "other/research@high")
        brief.write_text(self.quality("brief", "--task", "dates"))
        self.assertIn("inactive", self.refused("reserve", "--task", "dates", "--reuse", "T-dates"))
        worker.update(state="idle", routes=["transfer"], collect=["report"])
        self.observe(worker)
        self.assertIn("confirm other/research@high", self.refused("reserve", "--task", "dates", "--reuse", "T-dates"))
        worker.update(model="other/research@high")
        self.observe(worker)
        reserved = self.ok("reserve", "--task", "dates", "--reuse", "T-dates")
        self.assertEqual((reserved["attempt"], reserved["model"]), (2, "other/research@high"))
        self.enter()
        self.assertEqual(self.ok("next")["reserved"][0]["reuse"], "T-dates")
        self.observe(worker)
        self.assertEqual(self.ok("next")["capacity"]["used"], 1)
        self.assertIn("non-delivery", self.refused("release", "--task", "dates"))
        self.ok("release", "--task", "dates", "--evidence", "host rejected brief while provider paused")
        self.assertEqual(self.ok("reserve", "--task", "dates", "--reuse", "T-dates")["attempt"], 2)
        dispatch = ("dispatch", "--task", "dates", "--handle-id", "T-dates", "--brief", brief,
                    "--route", "transfer", "--collect", "report")
        self.observe(worker)
        send = self.ok(*dispatch, "--prepare")["send"]
        for observation in (worker, {**worker, "state": "working"}, {**worker, "state": "working", "model": primary,
                            "delivery": {"id": send["id"], "state": "received"}}):
            self.observe(observation)
            self.assertIn("queued switch", self.refused(*dispatch))
        self.assertEqual(self.row("dates")["attempts"], 1)
        self.observe({**worker, "state": "working", "delivery": {"id": send["id"], "state": "received"}})
        self.assertIn("expected other/research@high", self.refused(*dispatch, "--model", primary))
        self.assertEqual(self.ok(*dispatch)["model"], reserved["model"])
        self.ok("complete", "--task", "dates", "--attempt", "2", "--handle-id", "T-dates", "--result", "error")
        self.assertEqual(self.ok("next")["retry"][0]["suggestedModel"], "other/research@high")
        self.ok("reassess", "--task", "dates", "--evidence", "Worker missed conflicting dates twice",
                "--approach", "Compare primary sources independently", "--capability-failure")
        self.assertEqual(self.ok("next")["retry"][0]["suggestedModel"], "other/hard@xhigh")
        backup["judgment"] = "other/replacement@medium"
        config.write_text(json.dumps(settings))
        self.ok("sync", "--refresh-settings")
        self.assertEqual(self.ok("next")["retry"][0]["suggestedModel"], "other/replacement@medium")
        self.assertIn("predicted reset", self.refused("sync", "--model-event", "primary-restored", "--evidence", "midnight"))
        self.provider("primary-restored", "host: allowance available", worker)
        self.assertEqual(self.ok("next")["retry"][0]["suggestedModel"], primary)
        self.assertEqual([(h["modelProfile"], h["model"]) for h in self.row("dates")["history"]],
                         [("primary", primary), ("backup", "other/research@high")])

    def test_missing_and_exhausted_backups_hold_launches_until_recovery(self):
        self.start(self.research)
        self.enter()
        self.observe()
        self.assertIn("--evidence", self.refused("sync", "--model-event", "primary-limited"))
        self.provider("primary-limited", "host quota exhausted")
        self.assertIn("dates", self.ok("next")["modelHolds"])
        self.assertIn("backup_seats", self.refused("reserve", "--task", "dates"))
        config = self.root / ".nthplusio-skills" / "config.json"
        settings = json.loads(config.read_text())
        for model in ("inherit@max", "other/model", "other/model@high"):
            settings["sections"]["orchestrate"] = {"seats": PINNED, "backup_seats": {"judgment": model}}
            config.write_text(json.dumps(settings))
            if model != "other/model@high":
                self.assertIn("model@effort", self.refused("sync", "--refresh-settings"))
        self.assertFalse(self.ok("sync", "--refresh-settings")["externalHolds"])
        self.provider("backup-limited", "backup quota exhausted")
        self.assertFalse(self.ok("next")["launchable"])
        self.assertIn("Both model profiles", self.refused("reserve", "--task", "dates"))
        self.provider("primary-restored", "host primary recovered")
        self.assertEqual(self.ok("next")["modelLimits"], {"backup": "backup quota exhausted"})
        self.provider("primary-limited", "new quota exhausted")
        self.assertEqual(self.ok("next")["modelProfile"], "blocked")
        self.provider("backup-restored", "host quota restored")
        self.assertEqual(self.ok("reserve", "--task", "dates")["model"], "other/model@high")

    def test_support_is_advisory_and_returns_to_the_lead_after_resume(self):
        support = {**self.research, "support": "decisions", "acceptance": ["Cite conflicts"]}
        for invalid in ({"pathsAllowed": ["docs/**"]}, {"openPR": True}, {"support": "writer"}):
            self.plan({**support, **invalid})
            self.assertIn("support", self.refused("init"))
        self.start(support, baseBranch=None, repoUrl=None)
        self.enter()
        self.observe()
        self.ok("review-decisions", "--area", "R1", "settled", "Use the original sources", "--impact", "No questions")
        brief = self.root / "support.md"
        brief.write_text(self.quality("brief", "--task", "dates"))
        self.assertIn("Do not edit", brief.read_text())
        self.assertIn("prerequisites", brief.read_text())
        seat = self.ok("reserve", "--task", "dates")["model"]
        self.assertIn("support", self.refused("dispatch", "--task", "dates", "--handle-id", "H-dates",
                                             "--handle-kind", "subagent", "--brief", brief))
        self.send_assignment("dates", "T-dates", "--brief", brief, "--route", "transfer", "--collect", "report")
        self.observe({"handle": "T-dates", "model": seat, "state": "idle"})
        handoff = self.root / "proposal.md"
        handoff.write_text("## Status\nsuccess\n## Branch\n(no branch)\n## Verification\nunit-test-verified\nFindings: []\n")
        self.ok("complete", "--task", "dates", "--attempt", "1", "--handle-id", "T-dates",
                "--result", "finished", "--handoff", handoff)
        self.enter()
        queue = self.ok("next")["decisionQueue"]
        self.assertTrue(queue["reviewRequired"])
        self.assertEqual(queue["proposals"], {"dates": "handoffs/dates.1.md"})
        self.ok("review-decisions", "--impact", "Checked the proposal against the original sources")
        self.assertFalse(self.ok("next")["decisionQueue"]["proposals"])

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
            "seats": {**PINNED, "judgment": "provider/selected@medium"}}}}))
        self.assertEqual(self.ok("next")["determination"]["level"], "balanced")
        self.ok("sync", "--refresh-settings")
        self.enter()
        self.observe()
        self.assertEqual(self.ok("reserve", "--task", "dates")["model"], "provider/selected@medium")

    def test_replay_after_reset_requires_the_same_seat_and_evidence(self):
        self.env["ORCHESTRATE_STORE"] = str(self.root / "store")
        verifier = {"name": "review", "type": "verifier", "seat": "verifier", "seatReason": "Check both sources",
                    "scopedGoal": "Review the integrated finding", "dependsOn": ["dates"]}
        self.start(self.research, verifier, repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        self.enter()
        self.observe()
        before = self.ok("next")
        brief = self.root / "brief.md"
        brief.write_text(self.quality("brief", "--task", "dates"))
        self.assertNotIn("Repository:", brief.read_text())
        self.assertIn("Do not invent a date", brief.read_text())
        self.assertIn("before", self.refused("reserve", "--task", "dates", seen=before["token"]))
        self.ok("reserve", "--task", "dates")
        self.send_assignment("dates", "T-dates", "--brief", brief, "--route", "transfer", "--collect", "report")
        worker = {"handle": "T-dates", "model": "anthropic/claude-opus-5-5", "effort": "medium", "state": "idle"}
        self.observe(worker)
        card = self.enter()
        self.assertIn(["attempt-running", "demo/dates"], card["obligations"]["items"])
        self.assertTrue(self.ok("next")["lifecycle"]["observationGap"])
        self.observe({**worker, "effort": "low"})
        handoff = self.root / "result.md"
        handoff.write_text("## Status\nsuccess\n## Branch\n(no branch)\n## Verification\nunit-test-verified\nFindings: []\n")
        self.assertIn("mismatched", self.refused("complete", "--task", "dates", "--result", "finished", "--handoff", handoff, "--attempt", "1", "--handle-id", "T-dates"))
        self.observe(worker)
        self.ok("complete", "--task", "dates", "--result", "finished", "--handoff", handoff, "--attempt", "1", "--handle-id", "T-dates")
        self.assertFalse(self.ok("next")["goalAccepted"])
        brief.write_text(self.quality("brief", "--task", "review"))
        self.ok("reserve", "--task", "review")
        self.send_assignment("review", "T-review", "--brief", brief, "--route", "transfer", "--collect", "report")
        reviewer = {**worker, "handle": "T-review"}
        self.observe(worker, reviewer)
        report = self.root / "review.md"
        report.write_text("## Verification\nunit-test-verified\n## Target\ndates\nFindings: []\n")
        self.ok("complete", "--task", "review", "--result", "finished", "--handoff", report,
                "--attempt", "1", "--handle-id", "T-review")
        with self.assertRaises(subprocess.CalledProcessError):
            self.quality("check", "--criterion", "R1", "--reviewer", "invented", "--outcome", "pass",
                         "--method", "read", "--expected", "no date", "--observed", "none", "--result-file", handoff)
        self.quality("check", "--criterion", "R1", "--reviewer", "T-review", "--outcome", "pass",
                     "--method", "compare sources", "--expected", "no date", "--observed", "inconclusive",
                     "--result-file", handoff)
        current = self.ok("next")
        self.assertTrue(current["storage"]["current"])
        self.assertFalse(current["goalAccepted"])
        self.ok("review-decisions", "--impact", "No outstanding choices for this finding",
                "--area", "R1", "settled", "Neither source provides a reliable date")
        current = self.ok("next")
        self.assertTrue(current["goalAccepted"])
        self.assertFalse(current["closeout"])
        self.assertEqual(current["lifecycle"]["counts"]["finishedStillOpen"], 2)
        self.original("msg-2", "delivery", "Reviewed the date finding")
        receipt = ("--kind", "delivery", "--principal", "owner", "--source-ref", "msg-2", "--authenticated",
                   "--text", "Reviewed the date finding", "--writer", "lead")
        self.ok("record", *receipt, "--seen", current["token"])
        self.assertEqual(self.ok("next")["delivery"], "delivered")
        self.assertEqual(self.enter()["closedGoals"], 1)
        self.observe(worker, reviewer)
        handoff.write_text(handoff.read_text() + "!")
        self.assertFalse(self.ok("next")["goalAccepted"])
        self.assertIn("effect", self.refused("close", "--handle-id", "T-dates", "--owner-agreed"))
        (self.workspace / "quality.json").unlink()
        self.assertIn("recovery fault", self.refused("next"))

    def test_a_lead_cannot_upgrade_its_own_policy_to_retire_a_criterion(self):
        self.start({**self.research, "acceptance": ["Keep the date"]}, repoUrl=None, baseBranch=None)
        ledger = self.root / ".nthplusio-skills" / "decisions.json"
        subprocess.run([sys.executable, "-B", SCRIPT.with_name("decisions.py"), "add", "--ledger", ledger,
                        "--kind", "decided", "--question", "Drop the date", "--why", "Less time", "--level", "high",
                        "--row", "material-one", "--policy-version", "1", "--criterion", "dates.1",
                        "--evidence", "Original retained"], check=True, capture_output=True, env=self.env)
        with self.assertRaises(subprocess.CalledProcessError) as refused:
            self.quality("amend", "--decision", "D1", "--criterion", "dates.1", "--retire")
        self.assertIn("frozen determination", refused.exception.stderr)

    def test_continuation_counts_prior_launches_and_cannot_adopt_a_sibling_worker(self):
        config = self.root / ".nthplusio-skills" / "config.json"
        config.write_text(json.dumps({"schema_version": 1, "sections": {"orchestrate": {"seats": PINNED, "limits": {"dispatches": 1}}}}))
        first = self.start(self.research, repoUrl=None, baseBranch=None)
        self.enter()
        self.observe()
        brief = self.root / "brief.md"
        brief.write_text(self.quality("brief", "--task", "dates"))
        self.ok("reserve", "--task", "dates")
        self.send_assignment("dates", "T-dates", "--brief", brief, "--route", "transfer", "--collect", "report")
        self.workspace = self.workspace.parent / "continuation"
        self.workspace.mkdir()
        self.plan(self.research, rootSlug="continuation", repoUrl=None, baseBranch=None)
        self.ok("init", "--goal", first["goal"])
        self.enter()
        self.observe({"handle": "T-dates", "state": "idle"})
        view = self.ok("next")
        self.assertEqual(view["launches"], {"used": 1})
        self.assertEqual(view["unmatchedWorkers"], [])
        self.ok("reserve", "--task", "dates")
        self.assertIn("another run", self.refused("adopt", "--handle-id", "T-dates", "--note", "found it"))

    def test_transfer_moves_the_pointer_and_fences_the_previous_writer(self):
        self.env["ORCHESTRATE_STORE"] = str(self.root / "store")
        self.start(self.research, repoUrl=None, baseBranch=None)
        self.enter()
        self.permission("msg-1", "transfer", "lead", recipient="new")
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
