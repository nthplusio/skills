"""Goal-wide acceptance: every run that contributes to one goal must be accepted on current evidence before the
goal is delivered or complete. Unrelated goals and withdrawn runs neither block nor deliver it."""

import json
import re
import subprocess
import sys
from test_run import SCRIPT, Workspace, task

WORKER = {"model": "anthropic/claude-opus-5-5", "effort": "medium", "state": "idle", "uniqueEvidence": []}
HANDOFF = "## Status\nsuccess\n## Branch\n(no branch)\n## Verification\nunit-test-verified\nFindings: []\n"


class GoalRuns(Workspace):
    research = {"name": "dates", "type": "worker", "scopedGoal": "Reconcile the two dates",
                "seat": "judgment", "seatReason": "Two sources disagree"}
    review = {"name": "review", "type": "verifier", "seat": "verifier", "seatReason": "Check both sources",
              "scopedGoal": "Review the integrated finding", "dependsOn": ["dates"]}

    def setUp(self):
        super().setUp()
        self.env["ORCHESTRATE_STORE"] = self.briefs.name  # closing a worker needs a current recovery store
        self.archived = set()

    def use(self, slug):
        self.workspace = self.root / ".orchestrate" / slug
        self.workspace.mkdir(exist_ok=True)

    def begin(self, slug, goal=None):
        """A run named slug, continuing goal when given, with the research task and its final check."""
        self.use(slug)
        self.plan(self.research, self.review, rootSlug=slug, repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        return self.ok("init", *(("--goal", goal) if goal else ()))

    def enter(self):
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), "resume", "--root", self.root, "--handle", "lead"],
                              env=self.env, capture_output=True, check=True)
        self.assertFalse(json.loads(done.stdout)["faults"])

    def writer(self):
        return "--writer", "lead", "--seen", self.ok("next")["token"]

    def handles(self):
        return list(dict.fromkeys(e["agentId"] for r in self.state()["tasks"] for e in r["history"]))

    def observe(self):
        """What the host shows of this run's workers now."""
        path = self.root / "inventory.json"
        path.write_text(json.dumps([{**WORKER, "handle": h, "archived": h in self.archived} for h in self.handles()]))
        return self.ok("observe", "--source", "fake host", "--file", path, *self.writer())

    def quality(self, command, *args):
        return subprocess.run([sys.executable, "-B", SCRIPT.with_name("quality.py"), command, self.workspace,
                               *self.writer(), *args], capture_output=True, env=self.env, text=True)

    def target(self):
        return "dates"

    def attempt(self, name):
        """Brief, launch, observe and complete the next attempt of one task, as the lead would."""
        number = next(r["attempts"] for r in self.state()["tasks"] if r["name"] == name) + 1
        handle = f"T-{self.workspace.name}-{name}-{number}"
        brief = self.root / f"{self.workspace.name}-{name}.md"
        brief.write_text(self.quality("brief", "--task", name).stdout)
        self.ok("reserve", "--task", name)
        self.send_assignment(name, handle, "--brief", brief, "--route", "transfer", "--collect", "report")
        self.observe()
        report = self.root / f"{self.workspace.name}-{name}-handoff.md"
        report.write_text(HANDOFF if self.row(name)["type"] != "verifier" else
                          f"## Verification\nunit-test-verified\n## Target\n{self.target()}\nFindings: []\n")
        self.ok("complete", "--task", name, "--result", "finished", "--handoff", report, "--attempt", number,
                "--handle-id", handle)
        return report

    def accept(self, *result):
        """Carry the current run to local acceptance; result names what its final verifier checked."""
        self.enter()
        self.observe()
        finding = self.attempt("dates")
        self.attempt("review")
        self.check(*(result or ("--result-file", finding)))
        self.ok("review-decisions", "--impact", "No outstanding choices for this finding",
                "--area", "R1", "settled", "Neither source provides a reliable date")
        return self.ok("next")

    def check(self, *result):
        reviewer = self.handles()[-1]
        done = self.quality("check", "--criterion", "R1", "--reviewer", reviewer, "--outcome", "pass",
                            "--method", "compare sources", "--expected", "no date", "--observed", "none invented",
                            *result)
        self.assertEqual(done.returncode, 0, done.stderr)

    def close(self):
        """Archive every finished worker of the current run under the owner's grant, as closeout requires."""
        for handle in self.handles():
            self.permission(f"grant-{handle}", "archive", handle)
            self.ok("grant", "--action", "archive", "--target", handle, "--principal", "owner", "--authenticated",
                    "--source-channel", "owner-direct", "--source-ref", f"grant-{handle}", *self.writer())
        for handle in self.handles():
            self.observe()
            op = self.ok("effect", "--intend", "archive", "--target", handle, *self.writer())["operation"]["id"]
            self.assertTrue(self.ok("effect", "--check", op, *self.writer())["authorized"])
            self.archived.add(handle)
            self.observe()
            self.ok("effect", "--settle", op, "--outcome", "done", "--evidence", "host listing", *self.writer())

    def deliver(self, call):
        self.original("msg-9", "delivery", "Delivered")
        return call("record", "--kind", "delivery", "--principal", "owner", "--source-ref", "msg-9",
                    "--authenticated", "--text", "Delivered", *self.writer())

    def withdraw(self, call, source="msg-5"):
        self.original(source, "withdraw", "Drop this run")
        return call("record", "--kind", "withdraw", "--principal", "owner", "--source-ref", source,
                    "--authenticated", "--text", "Drop this run", *self.writer())

    def wide(self):
        return self.ok("next")["goalWide"]

    def verdict(self):
        """The stop-check verdict, or the refusal that says the lead must keep working."""
        done = self.run_cli("stop-check")
        self.assertIn(done.returncode, (0, 1), done.stderr)
        return json.loads(done.stdout)


class SavedFiles(GoalRuns):
    """What a reader of the run's files sees right after each command, with no report or status command run."""

    def saved(self):
        """status.json, once its commands and the report's are checked to carry the token next prints now."""
        status = (self.workspace / "status.json").read_text()
        report = (self.workspace / "report.md").read_text()
        found = self.ok("next")
        self.assertTrue(found["storage"]["current"])
        self.assertEqual(set(re.findall(r"--seen (\w+)", status + report)), {found["token"]})
        self.assertNotIn("Hold external effects until a verified durable checkpoint", status + report)
        status = json.loads(status)
        self.assertEqual([a["id"] for a in status["presentation"]["actions"]], [a["id"] for a in found["actions"]])
        return status

    def work(self, name):
        return next(t["work"]["state"] for t in self.saved()["tasks"] if t["id"] == name)

    def test_every_command_that_writes_leaves_the_files_current(self):
        self.begin("one")
        self.enter()
        self.ok("reconcile", "--entry", "--writer", "lead")
        self.assertEqual(self.work("dates"), "blocked")
        self.observe()
        self.assertEqual(self.work("dates"), "ready")
        self.quality("brief", "--task", "dates")
        self.saved()
        self.attempt("dates")
        closing = lambda: [a["subject"] for a in self.saved()["presentation"]["actions"] if a["type"] == "close-worker"]
        self.assertEqual(closing(), ["T-one-dates-1"])
        self.ok("classify", "--handle-id", "T-one-dates-1", "--as", "retained", "--note", "Keep for the review",
                "--until", "task:review", *self.writer())
        self.assertEqual(closing(), [])


class Paused(GoalRuns):
    def test_a_handoff_collected_during_a_pause_is_not_sent_back(self):
        self.begin("one")
        self.enter()
        self.observe()
        brief = self.root / "dates.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        self.ok("reserve", "--task", "dates")
        self.send_assignment("dates", "T-1", "--brief", brief, "--route", "transfer", "--collect", "report")
        self.original("msg-7", "pause", "Pause until Monday", release="Monday")
        self.ok("record", "--kind", "pause", "--scope", "goal", "--principal", "owner", "--source-ref", "msg-7",
                "--authenticated", "--text", "Pause until Monday", *self.writer())
        report = self.root / "partial.md"
        report.write_text(HANDOFF.replace("success", "partial"))
        advice, = self.ok("complete", "--task", "dates", "--result", "finished", "--handoff", report,
                          "--attempt", 1, "--handle-id", "T-1")["advice"]
        self.assertIn("Launch nothing", advice)
        self.assertIn("retryScope", advice)
        self.assertNotIn("dispatch it again", advice)


class Contributing(GoalRuns):
    def test_model_only_sibling_needs_independent_verification_even_after_freeze(self):
        goal = self.begin("first")["goal"]
        self.use("legacy")
        self.plan(task("old", pathsAllowed=[]), rootSlug="legacy", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("init", "--goal", goal)
        self.dispatch("old", "--route", "transfer")
        self.finish("old", HANDOFF)
        self.use("first")
        self.accept()
        self.assertIn("legacy", self.deliver(self.refused))
        self.use("legacy")
        self.assertEqual(self.quality("freeze").returncode, 0)
        recorded = self.check_as("never-dispatched", self.root / "handoff.md")
        self.assertEqual(recorded.returncode, 0, recorded.stderr)  # legacy local checks still work
        self.assertTrue(self.ok("next")["allPassed"])
        self.use("first")
        self.assertIn("legacy: model-only", self.deliver(self.refused))

    def test_a_genuine_external_hold_in_both_runs_does_not_invent_work(self):
        self.research = {**self.research, "hold": {"party": "archivist", "release": "provides the source"}}
        goal = self.begin("first")["goal"]
        self.begin("second", goal)
        self.enter()
        for slug in ("first", "second"):
            self.use(slug)
            self.observe()
            self.ok("review-decisions", "--impact", "Wait for sources", "--area", "R1", "research", "dates")
        report = self.verdict()
        self.assertEqual(report["verdict"], "blocked", report)
        self.assertEqual(report["blocked"]["party"], "archivist")
        self.assertIn("provides the source", report["blocked"]["condition"])

    def check_as(self, reviewer, path):
        return self.quality("check", "--criterion", "R1", "--reviewer", reviewer, "--outcome", "pass",
                            "--method", "compare", "--expected", "no date", "--observed", "none", "--result-file", path)

    def test_every_in_place_file_is_bound_before_the_first_check(self):
        self.research = {**self.research, "pathsAllowed": ["files/date.txt", "files/source.txt"]}
        self.begin("one")
        self.enter()
        self.observe()
        folder = self.root / "files"
        folder.mkdir()
        date, source = folder / "date.txt", folder / "source.txt"
        date.write_text("Date unknown")
        source.write_text("No date given")
        self.attempt("dates")
        self.integrate("dates")
        self.attempt("review")
        self.ok("review-decisions", "--impact", "Both sources agree", "--area", "R1", "settled", "No date given")

        source.write_text("Invented date: 2199-01-01")
        self.enter()
        self.observe()
        self.assertEqual(self.check_as("T-one-review-1", folder).returncode, 1)
        self.assertEqual(self.quality("brief", "--task", "review").returncode, 0)
        self.assertEqual(self.check_as("T-one-review-1", date).returncode, 1)
        self.deliver(self.refused)

        source.write_text("No date given")
        (folder / "notes.txt").write_text("Unrelated")
        self.check("--result-file", source)
        self.assertTrue(self.wide()["accepted"])
        date.unlink()
        self.assertIn("stale", self.ok("next")["quality"]["gaps"]["R1"])
        self.deliver(self.refused)
        date.write_text("Date unknown")
        self.deliver(self.ok)

    def test_changed_bytes_need_a_new_verifier_attempt(self):
        self.begin("first")
        self.accept()
        self.close()
        path = self.root / "first-dates-handoff.md"
        path.write_text("a different finding")
        self.assertIn("stale", self.ok("next")["quality"]["gaps"]["R1"])
        self.assertIn("verifier", self.check_as("T-first-review-1", path).stderr)
        self.deliver(self.refused)
        self.attempt("review")
        self.check("--result-file", path)
        self.deliver(self.ok)

    def test_reviewing_decisions_cannot_reverify_a_corrected_goal(self):
        self.begin("first")
        self.accept()
        self.original("msg-3", "correction", "Check the third source too")
        self.ok("record", "--kind", "correction", "--principal", "owner", "--source-ref", "msg-3",
                "--authenticated", "--text", "Check the third source too", *self.writer())
        self.assertIn("resolve-directive", self.refused("review-decisions", "--impact", "Check again",
                                                       "--area", "R1", "settled", "Use all three"))
        self.assertIn("stale", self.ok("next")["quality"]["gaps"]["R1"])
        self.deliver(self.refused)
        self.assertEqual(self.quality("brief", "--task", "review").returncode, 0)
        self.assertIn("verifier", self.check_as("T-first-review-1", self.root / "first-dates-handoff.md").stderr)
        self.attempt("review")
        self.check("--result-file", self.root / "first-dates-handoff.md")
        self.deliver(self.refused)

    def test_withdrawals_share_a_source_but_preserve_worker_cleanup(self):
        goal = self.begin("first")["goal"]
        self.begin("spare", goal)
        self.withdraw(self.ok)
        self.begin("other", goal)
        self.enter()
        self.observe()
        self.attempt("dates")
        self.withdraw(self.ok)
        self.assertTrue(self.withdraw(self.ok)["unchanged"])
        self.assertFalse(self.ok("next")["closeout"])
        self.use("first")
        self.accept()
        self.close()
        self.deliver(self.ok)
        self.ok("report")
        self.assertEqual(self.verdict()["verdict"], "continue")
        self.use("other")
        self.close()
        self.assertTrue(self.ok("next")["closeout"])
        self.use("first")
        self.original("msg-10", "release-lead", "Done")
        self.ok("record", "--kind", "release-lead", "--principal", "owner", "--source-ref", "msg-10",
                "--authenticated", "--text", "Done", *self.writer())

    def test_one_runs_evidence_cannot_deliver_an_unfinished_sibling(self):
        goal = self.begin("first")["goal"]
        self.begin("second", goal)  # independent later-phase work, not started yet
        self.use("first")
        local = self.accept()
        self.close()
        self.assertTrue(local["goalAccepted"])
        wide = self.wide()
        self.assertFalse(wide["accepted"])
        self.assertEqual({r["run"]: r["state"] for r in wide["runs"]}, {"first": "accepted", "second": "open"})
        self.assertTrue(any(b.startswith("second: dates has not passed") for b in wide["blockers"]), wide)
        self.assertIn("second", self.deliver(self.refused))
        self.assertEqual(self.ok("next")["delivery"], "open")
        self.use("second")
        self.observe()
        self.assertIn("dates", self.ok("next")["launchable"])
        self.use("first")
        report = self.verdict()
        self.assertEqual(report["verdict"], "continue", report)
        self.assertFalse(report["canEndTurn"])
        self.assertIn("second", report["next"]["do"])

        self.use("second")
        self.accept()
        self.close()
        self.use("first")
        self.observe()  # entering second began a new epoch
        self.assertTrue(self.wide()["accepted"])
        self.ok("report")
        report = self.verdict()
        self.assertEqual(report["verdict"], "complete", report)
        self.deliver(self.ok)
        goal_record = json.loads((self.root / ".orchestrate" / "goals" / f"{goal}.json").read_text())
        self.assertEqual(goal_record["status"], "delivered")
        self.assertEqual(sorted((e["run"], e["state"]) for e in goal_record["evidence"]),
                         [("first", "pass"), ("second", "pass")])
        self.assertEqual(goal_record["runs"], [{"run": "first", "state": "accepted"},
                                               {"run": "second", "state": "accepted"}])

    def test_a_sibling_that_cannot_be_checked_blocks_instead_of_being_skipped(self):
        goal = self.begin("first")["goal"]
        self.begin("second", goal)
        sibling = self.workspace
        self.use("first")
        self.accept()
        link = sibling / "parent.json"
        saved = link.read_bytes()
        writer = self.writer()
        link.unlink()
        self.assertIn("second/parent.json", self.refused("next"))
        self.original("msg-9", "delivery", "Delivered")
        self.refused("record", "--kind", "delivery", "--principal", "owner", "--source-ref", "msg-9",
                     "--authenticated", "--text", "Delivered", *writer)
        link.write_bytes(saved)
        plan = json.loads((sibling / "plan.json").read_text())
        (sibling / "plan.json").write_text(json.dumps({**plan, "goal": "Something else"}))  # edited, never synced
        wide = self.wide()
        self.assertEqual([r["state"] for r in wide["runs"] if r["run"] == "second"], ["unchecked"])
        self.assertIn("second", self.deliver(self.refused))
        (sibling / "state.json").write_text("{not json")
        self.assertIn("second/state.json", self.refused("next"))  # a damaged sibling stops the lead outright

    def test_unrelated_goals_and_withdrawn_runs_do_not_block_delivery(self):
        goal = self.begin("first")["goal"]
        self.begin("unrelated")  # a goal of its own, never started
        self.begin("spare", goal)
        self.withdraw(self.ok)
        self.assertIn("ended", self.refused("reserve", "--task", "dates"))
        self.use("first")
        self.accept()
        wide = self.wide()
        self.assertTrue(wide["accepted"], wide)
        self.assertEqual({r["run"]: r["state"] for r in wide["runs"]}, {"first": "accepted", "spare": "withdrawn"})
        self.deliver(self.ok)
        unrelated = json.loads((self.root / ".orchestrate" / "unrelated" / "parent.json").read_text())["goal"]
        other = json.loads((self.root / ".orchestrate" / "goals" / f"{unrelated}.json").read_text())
        self.assertEqual(other["status"], "open")
        self.use("spare")
        self.assertIn("delivered", self.withdraw(self.refused, "msg-6"))

    def test_withdrawal_refuses_work_in_flight(self):
        goal = self.begin("first")["goal"]
        self.begin("second", goal)
        self.enter()
        self.observe()
        brief = self.root / "brief.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        self.ok("reserve", "--task", "dates")
        self.assertIn("dates", self.withdraw(self.refused))
        self.send_assignment("dates", "T-second-dates", "--brief", brief, "--route", "transfer", "--collect", "report")
        self.observe()
        self.assertIn("in flight", self.withdraw(self.refused))
        self.use("first")
        self.assertEqual([r["state"] for r in self.wide()["runs"]], ["open", "open"])

    def test_a_single_run_goal_keeps_its_own_verdict(self):
        self.begin("only")
        out = self.accept()
        self.assertEqual(out["goalWide"]["accepted"], out["goalAccepted"])
        self.assertEqual(out["goalWide"]["runs"], [{"run": "only", "workspace": str(self.workspace.resolve()),
                                                    "state": "accepted", "blockers": []}])
        self.deliver(self.ok)
        self.assertEqual(self.ok("next")["delivery"], "delivered")

    def test_a_cancelled_goal_cannot_be_delivered(self):
        self.begin("only")
        self.accept()
        self.original("msg-1", "cancel", "Stop")
        self.ok("record", "--kind", "cancel", "--principal", "owner", "--source-ref", "msg-1", "--authenticated",
                "--text", "Stop", *self.writer())
        self.assertIn("cancelled", self.deliver(self.refused))


class AfterIntegration(GoalRuns):
    def git(self, *args):
        return subprocess.run(["git", "-C", self.root, *args], capture_output=True, text=True, check=True,
                              env={**self.env, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                                   "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}).stdout.strip()

    def commit(self, name):
        (self.root / name).write_text(name)
        self.git("add", name)
        self.git("commit", "-qm", name)
        return self.git("rev-parse", "HEAD")

    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")
        (self.root / ".gitignore").write_text(".orchestrate/\n*.md\ninventory.json\n.nthplusio-skills/\n")
        self.commit("base")

    def target(self):
        return f"`main` at `{self.git('rev-parse', 'HEAD')}`"

    def reviewed(self):
        (self.root / ".git/info/exclude").write_text("/delivery.json\n")
        self.research = {**self.research, "pathsAllowed": ["base"]}
        self.begin("first")
        self.enter()
        self.observe()
        (self.root / "base").write_text("Date unknown\n")
        self.attempt("dates")
        self.integrate("dates")
        self.git("commit", "-qm", "result", "--", "base")
        self.attempt("review")
        self.ok("review-decisions", "--impact", "No open decisions", "--area", "R1", "settled", "Neither source gives a date")
        self.archived.update(self.handles())
        self.ok("record-close", "--evidence", self.observe()["observation"]["id"], *self.writer())
        return self.git("rev-parse", "HEAD")

    def closing_records(self):
        record = self.ok("plan-record", *self.writer())["repositoryPlan"]
        plan = self.root / record["path"]
        self.git("add", "-f", *record["files"])
        self.git("commit", "-qm", "required records", "--", *record["files"])
        return plan

    def outcome(self, plan):
        plan.write_text("<!-- orchestration-result: first -->\n## Result\nDates reconciled.\n"
                        "## Criteria and evidence\nR1: no invented date.\n## Delivery\nRecorded locally.\n"
                        "## Follow-ups\nNone.\n## Decisions\n- None recorded.\n")
        checker = SCRIPT.parents[2] / "consolidating-orchestration/scripts/check.py"
        subprocess.run([sys.executable, "-B", checker, plan.relative_to(self.root)], cwd=self.root, env=self.env,
                       capture_output=True, check=True)
        self.git("commit", "-qm", "outcome", "--", plan)
        before = self.ok("next")
        self.enter()
        self.observe()  # Resume requires a new host inventory, even when every worker was archived.
        after = self.ok("next")
        for key in ("delivery", "goalAccepted", "closeout", "acceptance"):
            self.assertEqual(before[key], after[key], key)
        return after

    def test_acceptance_survives_only_the_closing_history_without_extending_release(self):
        revision = self.reviewed()
        self.check("--result-revision", revision, "--of", "run")
        self.assertTrue(self.ok("next")["acceptance"]["release"])
        plan = self.closing_records()
        active = self.ok("next")
        self.assertTrue(active["repositoryPlan"]["readyToConsolidate"], active["goalWide"])
        self.assertFalse(active["acceptance"]["release"])
        tip = self.git("rev-parse", "HEAD")
        out = self.outcome(plan)
        self.assertEqual(out["delivery"], "open")
        self.assertTrue(out["goalAccepted"] and out["goalWide"]["accepted"] and out["goalWide"]["closeout"])
        self.assertEqual(out["acceptance"]["candidate"]["commit"], revision)
        self.assertFalse(out["acceptance"]["release"])
        self.assertTrue(out["repositoryPlan"]["committed"])
        self.assertFalse(out["repositoryPlan"]["readyToConsolidate"])
        self.assertFalse(out["retry"])
        self.ok("report")
        self.assertIn("Release acceptance: not-accepted", (self.workspace / "report.md").read_text())
        result = self.quality("check", "--criterion", "R1", "--reviewer", self.handles()[-1], "--outcome", "pass",
                              "--method", "compare", "--expected", "none", "--observed", "none",
                              "--result-revision", self.git("rev-parse", "HEAD"), "--of", "run")
        self.assertIn("current final verifier", result.stderr)

        for name in ("base", "other.txt", "docs/plans/first.md"):
            with self.subTest(name=name):
                self.git("switch", "--detach", tip)
                path = self.root / name
                path.write_text((path.read_text() if path.exists() else "") + "manual edit\n")
                self.git("add", name)
                self.git("commit", "-qm", "intervening edit", "--", name)
                self.assert_stale(self.ok("next"))
                self.git("revert", "--no-edit", "HEAD")
                self.assert_stale(self.outcome(plan))
        self.git("switch", "--detach", tip)
        merge = self.git("commit-tree", "HEAD^{tree}", "-p", tip, "-p", revision, "-m", "same tree merge")
        self.git("switch", "--detach", merge)
        self.assert_stale(self.outcome(plan))

    def test_a_check_removed_from_the_plan_does_not_undo_acceptance_at_closeout(self):
        (self.root / ".git/info/exclude").write_text("/delivery.json\n")
        dates = {**self.research, "pathsAllowed": ["base"]}
        more = {**self.research, "name": "more", "scopedGoal": "Note the source", "pathsAllowed": [],
                "seatReason": "The source is ambiguous about its origin"}
        early = {**self.review, "name": "early", "seatReason": "Early look at the reconciled dates"}
        review = {**self.review, "dependsOn": ["dates", "more"]}
        top = {"rootSlug": "first", "repoUrl": None, "baseBranch": None, "acceptanceCriteria": ["Do not invent a date"]}
        self.use("first")
        self.plan(dates, more, early, review, **top)
        self.ok("init")
        self.enter()
        self.observe()
        (self.root / "base").write_text("Date unknown\n")
        self.attempt("dates")
        self.integrate("dates")
        self.git("commit", "-qm", "result", "--", "base")
        self.attempt("early")
        self.attempt("more")
        self.plan(dates, more, review, **top)
        self.ok("sync", seen=False)
        self.attempt("review")
        self.ok("review-decisions", "--impact", "No open decisions", "--area", "R1", "settled", "Neither source gives a date")
        self.archived.update(self.handles())
        self.ok("record-close", "--evidence", self.observe()["observation"]["id"], *self.writer())
        self.check("--result-revision", self.git("rev-parse", "HEAD"), "--of", "run")
        self.assertTrue(self.ok("next")["goalAccepted"])
        self.closing_records()
        out = self.ok("next")
        self.assertTrue(out["goalAccepted"] and out["repositoryPlan"]["readyToConsolidate"], out["goalWide"])
        self.assertEqual(out["retry"], [])

    def assert_stale(self, out):
        self.assertFalse(out["goalAccepted"] or out["goalWide"]["accepted"] or out["acceptance"]["release"])
        self.assertIn("stale", out["quality"]["gaps"]["R1"])

    def test_a_missing_check_then_a_failed_check_cannot_become_acceptance(self):
        revision = self.reviewed()
        plan = self.closing_records()
        out = self.outcome(plan)
        self.assertFalse(out["goalAccepted"] or out["goalWide"]["accepted"])
        self.assertIn("missing", out["quality"]["gaps"]["R1"])
        self.git("switch", "--detach", revision)
        self.check("--result-revision", revision, "--of", "run")
        self.quality("check", "--criterion", "R1", "--reviewer", self.handles()[-1], "--outcome", "fail",
                     "--method", "compare", "--expected", "none", "--observed", "invented date",
                     "--result-revision", revision, "--of", "run").check_returncode()
        out = self.outcome(self.closing_records())
        self.assertFalse(out["goalAccepted"] or out["goalWide"]["accepted"] or out["acceptance"]["release"])
        self.assertIn("R1", out["quality"]["gaps"])
        self.assertTrue(out["quality"]["findingBlockers"])

    def test_delivered_goal_checked_at_the_committed_plan_survives_the_outcome_alone(self):
        self.reviewed()
        plan = self.closing_records()
        self.observe()
        self.attempt("review")
        self.check("--result-revision", self.git("rev-parse", "HEAD"), "--of", "run")
        self.archived.update(self.handles())
        self.ok("record-close", "--evidence", self.observe()["observation"]["id"], *self.writer())
        self.deliver(self.ok)
        self.assertTrue(self.ok("next")["repositoryPlan"]["readyToConsolidate"])
        out = self.outcome(plan)
        self.assertEqual(out["delivery"], "delivered")
        self.assertTrue(out["goalAccepted"] and out["goalWide"]["accepted"] and out["goalWide"]["closeout"])
        self.assertFalse(out["acceptance"]["release"])
        plan.write_text(plan.read_text() + "Further edit.\n")
        self.git("commit", "-qm", "rewrite outcome", "--", plan)
        self.assert_stale(self.ok("next"))
        self.git("revert", "--no-edit", "HEAD")
        self.assert_stale(self.ok("next"))

    def test_a_later_integration_reopens_an_earlier_runs_checks(self):
        goal = self.begin("first")["goal"]
        self.begin("second", goal)
        self.use("first")
        self.accept("--result-revision", self.git("rev-parse", "HEAD"), "--of", "run")
        head = self.commit("second-result")  # the second run's work lands after the first run was checked
        self.use("second")
        self.accept("--result-revision", head, "--of", "run")
        wide = self.wide()
        self.assertFalse(wide["accepted"])
        first = next(r for r in wide["runs"] if r["run"] == "first")
        self.assertEqual(first["state"], "open")
        self.assertIn("criterion R1 is stale", " ".join(first["blockers"]))
        self.assertIn("first", self.deliver(self.refused))
        self.assertNotEqual(self.ok("next")["repositoryPlan"].get("readyToConsolidate"), True)

        self.use("first")
        self.observe()
        self.attempt("review")  # a fresh final check of the new head; the earlier pass no longer covers it
        self.check("--result-revision", head, "--of", "run")
        self.use("second")
        self.observe()
        self.assertTrue(self.wide()["accepted"])
        self.deliver(self.ok)
        self.commit("after-delivery")
        out = self.ok("next")
        self.assertFalse(out["goalWide"]["accepted"])
        self.assertTrue(any("no longer current" in n for n in out["notices"]), out["notices"])
