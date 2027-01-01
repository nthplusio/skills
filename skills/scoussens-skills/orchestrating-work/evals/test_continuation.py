"""Run with python3 -B -m unittest discover -s <this directory> -v.

run.py stop-check: whether a lead may end its turn. Every case is a synthetic run in a scratch repository."""

from datetime import datetime, timedelta, timezone
import json
import shutil
import subprocess
import sys
import unittest

import test_run as base
from test_run import AMP_LIKE, OPUS, PASS, kind, task

CLOSES = {"pushBranches": False, "openPullRequest": False, "offLimits": [], "closeWorkers": True}
CRON = dict(delegate=[kind("thread", workspace="selectable", completion="each"),
                      kind("cron", workspace="selectable", completion="pull")],
            helper=[kind("subagent", model=False, completion="together")])
VERIFIED = "## Verification\nunit-test-verified\n"
APPROVAL = {"party": "lab operator", "release": "approves the test window"}


def later(minutes):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


class Checkpoint(base.Workspace):
    harness = "Amp"
    settings = {"limits": {"concurrent": 4, "dispatches": 10}, "retry": {"rounds": 0}}
    kinds = AMP_LIKE

    def setUp(self):
        super().setUp()
        self.discover("Amp", **self.kinds)
        done = subprocess.run(["git", "init", "-q", str(self.root)], capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.ledger = self.root.resolve() / ".nthplusio-skills" / "decisions.json"

    def monitor(self, words):
        target = self.ok("next")["runId"]
        self.original("schedule", "grant", words, action="monitor", target=target, effect="allow")
        self.ok("grant", "--principal", "owner", "--action", "monitor", "--target", target, "--authenticated",
                "--source-channel", "owner-direct", "--source-ref", "schedule", "--writer", "lead",
                "--seen", self.ok("next")["token"])

    def check(self, *args, safe=True):
        """stop-check's JSON. A safe stop exits 0; one that would strand the lead exits 1 and says so."""
        done = self.run_cli("stop-check", *args)
        report = json.loads(done.stdout)
        if safe:
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertNotEqual(report["verdict"], "continue")
        else:
            self.assertEqual(done.returncode, 1, done.stdout)
            self.assertEqual(report["verdict"], "continue")
            self.assertTrue(done.stderr.startswith("error: do not end your turn: "), done.stderr)
        return report

    def kinds_of(self, report):
        return [item["kind"] for item in report["refusals"]]

    def resumed_items(self):
        result = subprocess.run([sys.executable, "-B", base.SCRIPT, "resume", "--root", self.root, "--handle", "lead"],
                                env=self.env, capture_output=True, check=True)
        return json.loads(result.stdout)["obligations"]["items"]

    def launch(self, name, handle="thread", *args):
        self.dispatch(name, "--handle-kind", handle, *args)

    def legacy_wait(self):
        self.launch("a", "thread", "--collect", "report")
        self.edit_state(lambda state: state["tasks"][0]["history"][0].update(collect="wait"))

    def seen(self, *names, state="working", note=None):
        extra = ["--note", note] if note else []
        self.ok("inspect", *[part for name in names for part in ("--task", name)], "--state", state, *extra)

    def decide(self, *args):
        said = []
        for command in base.as_recorded(self.ledger, args):
            done = subprocess.run([sys.executable, "-B", str(base.DECISIONS), *command, "--ledger", str(self.ledger)],
                                  capture_output=True, text=True, env=self.env, cwd=self.root)
            self.assertEqual(done.returncode, 0, done.stderr)
            said.append(done.stdout.strip())
        return said[0]

    def ask(self, *tasks):
        ident = self.decide(*base.asked("Which branch?", blocks=[f"demo/{name}" for name in tasks]))
        return ident.split()[0]

    def show(self, ident):
        if self.ok("next")["decisionQueue"].get("reviewRequired"):
            self.ok("review-decisions", "--impact", "Reviewed branch choice against open tasks")
        self.decide("shown", ident, "--where", "reply 1")


class Watchdog(Checkpoint):
    def wakes(self, writer="lead"):
        result = subprocess.run([sys.executable, "-B", str(base.SCRIPT), "leads", "--root", str(self.root),
                                 "--handle", writer, "--watchdog"], capture_output=True, text=True,
                                check=True, env=self.env)
        return bool(result.stdout.strip())

    def test_report_wait_stall_closure_and_completion(self):
        self.plan(task("a", pathsAllowed=[]), authority=CLOSES)
        self.ok("init", "--watchdog")
        self.assertTrue(self.wakes())
        self.launch("a", "thread", "--collect", "report")
        self.seen("a")
        self.assertFalse(self.wakes())
        self.seen("a", state="idle")
        self.assertTrue(self.wakes())
        self.finish("a")
        self.assertTrue(self.wakes())
        self.ok("close", "--handle-id", "T-a")
        self.assertTrue(self.wakes())
        self.ok("report")
        self.assertFalse(self.ok("next")["watchdog"])
        self.assertFalse(self.wakes())

    def test_failed_final_requires_a_fix_plan_until_a_dependency_carries_it(self):
        (self.root / ".git").rename(self.root / "repo-marker")
        work = task("a", pathsAllowed=[])
        final = task("final", "verifier", dependsOn=["a"], maxAttempts=3)
        self.plan(work, final, authority=CLOSES)
        self.ok("init", "--watchdog")
        self.launch("a", "subagent", "--model", work["model"])
        self.finish("a")
        self.launch("final", "subagent", "--model", final["model"])
        self.finish("final", "## Verification\nverifier-failed\n## Target\na\n")
        self.ok("report")
        self.assertIn(["plan-fix", "demo/final"], self.resumed_items())
        report = self.check(safe=False)
        self.assertFalse(report["canEndTurn"])
        self.assertIn("dependsOn", report["next"]["do"])
        self.assertIn("handoffs/final.1.md", " ".join(self.ok("next")["doNow"]))
        self.assertTrue(self.wakes())

        self.plan(work, {**final, "hold": {"party": "owner", "release": "supplies the rows"}}, authority=CLOSES)
        self.ok("sync")
        self.assertIn(["finding", "demo/final@1:failure"], self.resumed_items())

        def quality(command, *args):
            return subprocess.run([sys.executable, "-B", base.SCRIPT.with_name("quality.py"), command, self.workspace,
                                   "--writer", "lead", *args], capture_output=True, check=True, env=self.env, text=True).stdout

        quality("freeze")
        quality("triage", "--finding", "final@1:failure", "--disposition", "wait", "--dependency", "source rows",
                "--party", "owner", "--trigger", "owner supplies the missing rows")
        self.assertEqual(self.check()["verdict"], "blocked")
        self.assertFalse(self.wakes())
        self.plan(work, task("fix", pathsAllowed=[], acceptance=["Return both rows"]),
                  {**final, "dependsOn": ["a", "fix"]}, authority=CLOSES)
        self.ok("sync")
        quality("freeze")
        quality("triage", "--finding", "final@1:failure", "--disposition", "fix", "--task", "fix")
        brief = self.root / "fix.md"
        brief.write_text(quality("brief", "--task", "fix"))
        self.launch("fix", "thread", "--collect", "report", "--brief", brief)
        self.seen("fix")
        self.assertNotIn(["plan-fix", "demo/final"], self.resumed_items())
        self.ok("review-decisions", "--impact", "Both rows are required by the existing scope")
        self.assertEqual(self.check()["verdict"], "awaiting_event")
        self.assertFalse(self.wakes())
        self.finish("fix")
        self.assertEqual(self.ok("next")["launchable"], ["final"])
        self.assertTrue(self.wakes())

    def test_watchdog_wakes_for_an_unshown_blocker_even_when_publication_is_stale(self):
        self.plan(task("a"), task("b"))
        self.ok("init", "--watchdog")
        ident = self.ask("b")
        self.assertTrue(self.ok("next")["decisions"]["publication"]["ready"])
        url = "https://example.org/decisions"
        self.decide("publish", url)
        out = self.ok("next")
        stale = out["decisions"]["publication"]
        self.assertFalse(stale["ready"])
        self.assertIn(stale["action"], " ".join(out["doNow"]))
        self.assertEqual(out["launchable"], ["a"])
        self.assertTrue(self.wakes())
        self.launch("a", "thread", "--collect", "report")
        self.seen("a")
        self.assertTrue(self.wakes())
        self.assertIn(stale["action"], self.check(safe=False)["next"]["do"])
        self.decide("publish", url, "--revision", self.ok("next")["decisions"]["publication"]["revision"])
        self.assertTrue(self.wakes())
        self.assertIn("review-decisions", self.check(safe=False)["next"]["do"])
        self.ok("review-decisions", "--impact", "Branch blocks b only")
        self.assertIn(f"card {ident}", self.check(safe=False)["next"]["do"])
        self.show(ident)
        self.assertTrue(self.ok("next")["decisions"]["publication"]["ready"])
        self.assertFalse(self.wakes())
        self.assertEqual(self.check()["verdict"], "awaiting_event")
        self.ask("elsewhere")
        self.assertFalse(self.ok("next")["decisions"]["publication"]["ready"])
        self.assertFalse(self.wakes())

    def test_last_answer_wakes_for_publication_without_launchable_work(self):
        self.plan(task("a", hold=APPROVAL))
        self.ok("init", "--watchdog")
        ident = self.ask("a")
        url = "https://example.org/decisions"
        self.decide("publish", url, "--revision", json.loads(self.decide("publication"))["revision"])
        self.show(ident)
        self.assertFalse(self.wakes())
        self.decide("answer", ident, "--source", "owner", "--where", "reply 2", "--ruling", "Use main.")
        self.link_answer(ident, "design")
        self.decide("consequence", ident, "--kind", "none", "--what", "The planned task covers it")
        self.assertEqual(self.ok("next")["launchable"], [])
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["pending-closure"])
        self.assertTrue(self.wakes())
        self.decide("publish", url, "--revision", json.loads(self.decide("publication"))["revision"])
        self.assertTrue(self.wakes())
        self.ok("review-decisions", "--impact", "External approval remains necessary")
        self.assertFalse(self.wakes())
        self.ask("elsewhere")
        self.assertFalse(self.wakes())

    def test_second_ledger_blocks_launches_but_not_worker_recovery(self):
        self.plan(task("a"), task("b"))
        self.ok("init", "--watchdog")
        self.launch("a", "thread", "--collect", "report")
        self.ask("elsewhere")
        other = self.ledger.with_name("decisions-team.json")
        other.write_bytes(self.ledger.read_bytes())
        shutil.copytree(self.ledger.with_suffix(""), other.with_suffix(""))  # with its decisions, one file each
        out = self.ok("next")
        self.assertIn(str(other), out["decisions"]["fault"])
        self.assertEqual(out["launchable"], [])
        self.assertIn(str(other), out["doNow"][0])
        self.assertIn(str(other), self.check(safe=False)["next"]["do"])
        self.ok("status")
        self.assertIn("Decision ledger unavailable", json.loads((self.workspace / "status.json").read_text())["notice"])
        for command in (("reserve",), ("dispatch", "--handle-id", "T-b")):
            self.assertIn(str(other), self.refused(*command, "--task", "b", seen=out["token"]))
        self.assertTrue(self.wakes())  # a still needs inspection
        self.ok("inspect", "--task", "a", "--state", "working", seen=out["token"])
        self.assertFalse(self.wakes())
        other.unlink()
        self.assertEqual(self.ok("next")["launchable"], ["b"])
        self.assertTrue(self.wakes())

    def test_gates_and_takeover(self):
        self.plan(task("a", hold=APPROVAL), task("b"))
        self.ok("init", "--watchdog")
        ident = self.ask("b")
        self.show(ident)
        self.assertFalse(self.wakes())
        self.decide("answer", ident, "--source", "owner", "--where", "owner message", "--ruling", "Use main.")
        self.link_answer(ident, "design")
        self.assertTrue(self.wakes())
        self.ok("takeover", "--from", "lead", writer="new")
        self.assertFalse(self.wakes("new"))

    def test_ending_the_turn_with_a_legacy_wait_needs_recovery(self):
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        self.legacy_wait()
        self.seen("a")
        self.assertTrue(self.wakes())
        self.assertIn("--no-watchdog", self.refused("stop-check", "--wake", "schedule", "--until", later(5),
                                                   "--authorized-by", "check again later"))

    def test_unrelated_decisions_and_bad_ledgers_do_not_wake(self):
        self.plan(task("a", hold=APPROVAL))
        self.ok("init", "--watchdog")
        self.ask("elsewhere")
        self.assertFalse(self.wakes())
        self.plan(task("a"))
        self.assertTrue(self.wakes())  # interrupted between a plan edit and sync
        self.ok("sync", seen=False)
        self.ledger.write_text("broken")
        self.assertFalse(self.wakes())

    def test_a_stalled_worker_still_wakes_the_lead_at_the_legacy_dispatch_limit(self):
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        self.launch("a")
        self.seen("a", state="idle")
        self.edit_state(lambda s: s["run"]["settings"]["limits"].update(dispatches=1))
        self.assertTrue(self.wakes())


class ReadOnly(Checkpoint):
    def test_it_changes_nothing_in_the_workspace(self):
        self.start(task("a"), task("b", dependsOn=["a"]))
        self.launch("a")
        self.seen("a")
        before = {path.name: path.read_bytes() for path in self.workspace.iterdir() if path.is_file()}
        self.check("--local-command", "npm test", safe=False)
        self.check()
        self.assertEqual({path.name: path.read_bytes() for path in self.workspace.iterdir() if path.is_file()}, before)

    def test_the_old_name_is_refused_with_the_new_one_and_writes_nothing(self):
        self.start(task("a"))
        before = {path.name: path.read_bytes() for path in self.workspace.iterdir() if path.is_file()}
        said = self.refused("continuation-check", "--local-command", "npm test")
        self.assertIn("continuation-check is now stop-check", said)
        self.assertIn(f"run.py stop-check {self.workspace}", said)
        self.assertEqual({path.name: path.read_bytes() for path in self.workspace.iterdir() if path.is_file()}, before)

    def test_a_plan_edited_since_the_last_sync_is_refused_like_next(self):
        self.start(task("a"))
        self.plan(task("a"), task("b"))
        self.assertIn("run sync", self.refused("stop-check"))


class LastWorker(Checkpoint):
    """The lead stops when its last worker reports. A report is a reason to record and integrate, not to stop."""
    settings = {"limits": {"concurrent": 4, "dispatches": 10}, "retry": {"rounds": 0}}

    def test_each_step_after_the_last_report_is_work_until_the_run_is_complete(self):
        git = ["git", "-C", str(self.root)]
        (self.root / ".git/info/exclude").write_text("/handoff.md\n")
        subprocess.run(git + ["-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "base",
                              "--allow-empty"], env=self.env, check=True)
        head = subprocess.check_output(git + ["rev-parse", "HEAD"], env=self.env, text=True).strip()
        self.start(task("a"), task("final", "verifier", dependsOn=["a"]), authority=CLOSES)
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["actionable-work"])  # a can launch
        self.launch("a", "thread", "--collect", "report")
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["uninspected-worker"])  # dispatched is not working
        self.seen("a")
        waiting = self.check()
        self.assertEqual((waiting["verdict"], waiting["return"]["mechanism"], waiting["canEndTurn"]),
                         ("awaiting_event", "report", True))
        self.assertIn("a report from a resumes you", waiting["next"]["do"])
        self.finish("a")  # the last running worker reported
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["pending-integration"])
        self.integrate("a")
        stopped = self.check(safe=False)
        self.assertEqual(self.kinds_of(stopped), ["pending-closure", "actionable-work"])
        self.assertIn("T-a finished and is still open", stopped["refusals"][0]["what"])
        self.assertEqual(stopped["refusals"][1]["what"], "final can launch now")
        self.ok("close", "--handle-id", "T-a")
        brief = self.brief("final", text=base.BRIEF + f"Check {head}.\n")
        self.launch("final", "thread", "--collect", "report", "--brief", str(brief))
        self.seen("final")
        self.assertEqual(self.check()["verdict"], "awaiting_event")
        self.finish("final", VERIFIED + f"\n## Target\nmain at {head}\n")
        self.ok("close", "--handle-id", "T-final")
        self.assertTrue(self.ok("next")["allPassed"])
        closing = self.check(safe=False)  # every check passed, and the owner has not heard it
        self.assertEqual(self.kinds_of(closing), ["pending-closure"])
        self.assertIn("report", closing["refusals"][0]["do"])
        self.ok("report")
        done = self.check()
        self.assertEqual((done["verdict"], done["canEndTurn"], done["return"], done["gates"]), ("complete", True, None, []))
        self.assertIn("worker's success does not make a run complete", " ".join(done["notes"]))

    def test_a_research_handoff_or_a_success_without_the_final_check_is_not_complete(self):
        self.start(task("look", pathsAllowed=[]), task("a"), task("final", "verifier", dependsOn=["a"]), authority=CLOSES)
        self.launch("look")
        self.finish("look")
        self.ok("close", "--handle-id", "T-look")
        report = self.check(safe=False)
        self.assertEqual([item["what"] for item in report["refusals"]], ["a can launch now"])

    def test_the_leads_own_task_is_work_not_a_wait(self):
        self.start(task("own", agent="lead"))
        self.ok("dispatch", "--task", "own", "--handle-id", "lead", "--handle-kind", "lead", "--model", OPUS,
                "--route", "shared")
        report = self.check(safe=False)
        self.assertEqual(self.kinds_of(report), ["actionable-work"])
        self.assertIn("own is recorded as your own work", report["refusals"][0]["what"])


class StatusInterruption(Checkpoint):
    """The owner asks for status in the middle of a run. Answering it does not change what the run needs, and
    it must not turn an idle worker into a running one."""

    def test_the_verdict_after_a_status_answer_is_the_one_before_it(self):
        self.start(task("a"), task("b"))
        self.launch("a", "thread", "--collect", "report")
        self.launch("b", "thread", "--collect", "report")
        self.seen("a", "b")
        before = self.check()
        self.ok("report")  # the status answer: the owner reads the report
        after = self.check()
        self.assertEqual((after["verdict"], after["return"], after["next"]), (before["verdict"], before["return"], before["next"]))

    def test_a_worker_found_idle_while_answering_is_stalled_not_running(self):
        self.start(task("a"), task("b"))
        self.launch("a", "thread", "--collect", "report")
        self.launch("b", "thread", "--collect", "report")
        self.seen("a", "b")
        self.seen("b", state="idle", note="said it would carry on, then ended its turn")
        report = self.check(safe=False)
        self.assertEqual(self.kinds_of(report), ["stalled-worker"])
        self.assertIn("b: its thread T-b was idle", report["refusals"][0]["what"])
        self.assertIn("b is stalled, not running", report["refusals"][0]["do"])
        self.assertEqual([w["task"] for w in report["workers"]], ["a"])  # b is not counted as waiting on
        self.seen("b")  # sent it the task again and saw it at work
        self.assertEqual(self.check()["verdict"], "awaiting_event")

    def test_a_worker_launched_since_the_last_look_is_uninspected_and_a_late_look_is_stale(self):
        self.start(task("a"), task("b"))
        self.launch("a", "thread", "--collect", "report")
        self.seen("a")
        self.launch("b", "thread", "--collect", "report")
        report = self.check(safe=False)
        self.assertEqual(self.kinds_of(report), ["uninspected-worker"])
        self.assertIn("b: nobody has seen its thread T-b at work", report["refusals"][0]["what"])
        self.seen("b")
        self.edit_state(lambda s: s["tasks"][0]["inspected"].update(at=base.ago(45)))
        report = self.check(safe=False)
        self.assertEqual(self.kinds_of(report), ["stale-worker"])
        self.assertIn("a: last seen at work 45 minutes ago, past the 30 minute check", report["refusals"][0]["what"])

    def test_a_report_wake_names_when_to_look_again(self):
        self.start(task("a"), task("b"))
        self.launch("a", "thread", "--collect", "report")
        self.launch("b", "thread", "--collect", "report")
        self.seen("a", "b")
        self.edit_state(lambda s: s["tasks"][0]["inspected"].update(at=base.ago(10)))
        report = self.check()
        minutes = (datetime.fromisoformat(report["return"]["deadline"]) - datetime.now(timezone.utc)).total_seconds() / 60
        self.assertTrue(19 <= minutes <= 21, minutes)  # a was seen 10 minutes ago, checks are every 30
        self.assertIn("no clock resumes you", report["return"]["deadlineMeans"])


class LegitimateWait(Checkpoint):
    kinds = CRON

    def test_a_result_collected_by_an_explicit_wait_does_not_wake_a_lead_that_ends_its_turn(self):
        self.start(task("a"))
        self.legacy_wait()
        self.seen("a")
        report = self.check(safe=False)
        self.assertEqual(self.kinds_of(report), ["unverified-wake"])
        self.assertIn("explicit wait, which holds your turn open", report["refusals"][0]["what"])
        waiting = self.check("--wake", "wait", "--until", later(10), safe=False)
        self.assertEqual(self.kinds_of(waiting), ["unverified-wake"])
        self.assertIn("--collect report", waiting["next"]["do"])

    def test_a_local_timeout_does_not_cover_worker_inspection_or_a_stall(self):
        self.start(task("a"), task("b"))
        self.launch("a", "thread", "--collect", "report")
        self.launch("b", "thread", "--collect", "report")
        report = self.check("--wake", "wait", "--until", later(5), safe=False)
        self.assertEqual(self.kinds_of(report), ["uninspected-worker"] * 2)
        self.seen("a")
        self.seen("b", state="blocked", note="waits on an approval dialog")
        report = self.check("--wake", "wait", "--until", later(5), safe=False)
        self.assertEqual(self.kinds_of(report), ["stalled-worker"])

    def test_a_kind_that_reports_nothing_needs_an_authorized_schedule(self):
        self.start(task("a"))
        self.launch("a", "cron", "--collect", "check")
        self.seen("a")
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["unverified-wake"])
        self.assertIn("--collect check", self.check(safe=False)["refusals"][0]["what"])
        self.assertIn("needs --until", self.refused("stop-check", "--wake", "wait"))
        self.assertIn("needs --authorized-by", self.refused("stop-check", "--wake", "schedule", "--until", later(30)))
        self.assertIn("has passed", self.refused("stop-check", "--wake", "wait", "--until", later(-1)))
        self.assertIn("goes with --wake", self.refused("stop-check", "--until", later(5)))
        self.assertIn("goes with --wake schedule", self.refused("stop-check", "--wake", "wait", "--until", later(5),
                                                               "--authorized-by", "the owner"))
        until = later(30)
        self.assertIn("monitor grant", self.refused("stop-check", "--wake", "schedule", "--until", until,
                                                   "--authorized-by", "the owner asked me to monitor"))
        self.monitor("the owner asked me to monitor")
        scheduled = self.check("--wake", "schedule", "--until", until, "--authorized-by", "the owner asked me to monitor")
        self.assertEqual((scheduled["verdict"], scheduled["canEndTurn"], scheduled["return"]["mechanism"],
                          scheduled["return"]["deadline"], scheduled["return"]["authorizedBy"]),
                         ("awaiting_event", True, "schedule", until, "the owner asked me to monitor"))

    def test_a_schedule_does_not_excuse_an_uninspected_worker(self):
        self.start(task("a"))
        self.launch("a", "cron", "--collect", "check")
        self.monitor("owner")
        report = self.check("--wake", "schedule", "--until", later(30), "--authorized-by", "owner", safe=False)
        self.assertEqual(self.kinds_of(report), ["uninspected-worker"])

    def test_a_wait_with_nothing_running_is_ignored_not_trusted(self):
        self.start(task("a", pathsAllowed=[]))
        self.launch("a")
        self.finish("a")
        report = self.check("--wake", "wait", "--until", later(5), safe=False)
        self.assertEqual(self.kinds_of(report), ["pending-closure"])
        self.assertIn("--wake and --until were ignored", " ".join(report["notes"]))


class Unreported(Checkpoint):
    def test_a_finished_but_unrecorded_local_command_keeps_the_lead_working(self):
        self.start(task("a"))
        self.launch("a", "thread", "--collect", "report")
        self.seen("a")
        self.assertEqual(self.check()["verdict"], "awaiting_event")
        report = self.check("--local-command", "npm run verify  (pid 41)", "--local-command", "pytest -q", safe=False)
        self.assertEqual([i["kind"] for i in report["refusals"]], ["uncollected-command"] * 2)
        self.assertEqual(report["refusals"][0]["what"], "npm run verify (pid 41)")
        self.assertIn("nothing wakes you when a local command ends", report["next"]["do"])

    def test_a_complete_run_still_has_to_collect_its_commands(self):
        self.start(task("a", pathsAllowed=[]))
        self.launch("a")
        self.finish("a")
        self.ok("close", "--handle-id", "T-a", "--owner-agreed")
        self.ok("report")
        self.assertEqual(self.check()["verdict"], "complete")
        self.assertEqual(self.kinds_of(self.check("--local-command", "make", safe=False)), ["uncollected-command"])


class Gates(Checkpoint):
    """Owner asks and external holds are genuine gates; neither is a reason to stop work that can go on."""

    def test_missing_local_page_holds_completion_until_rendered(self):
        self.start(task("a", pathsAllowed=[]), authority=CLOSES)
        self.launch("a")
        self.finish("a")
        self.ok("close", "--handle-id", "T-a")
        self.show(self.ask())
        self.ok("report")
        self.ledger.with_suffix(".md").unlink()
        self.assertIn("render", self.check(safe=False)["next"]["do"])
        self.decide("render")
        self.assertEqual(self.check()["verdict"], "complete")

    def test_completion_waits_only_for_this_runs_outstanding_follow_ups(self):
        self.start(task("a", pathsAllowed=[]), authority=CLOSES)
        ident = self.ask("a")
        self.show(ident)
        self.decide("answer", ident, "--source", "owner", "--where", "owner message", "--ruling", "Check both exports.")
        self.link_answer(ident, "design")
        for slug in ("demo", "other"):
            self.decide("consequence", ident, "--kind", "work", "--what", f"Check {slug} export",
                        "--task", f"{slug}/a")
        self.ok("review-decisions", "--impact", "Check both exports")
        self.launch("a")
        self.finish("a")
        self.ok("close", "--handle-id", "T-a")
        self.ok("report")
        owed = self.check(safe=False)  # a finished task left this run's work unsettled; the other run's is not ours
        self.assertEqual(self.kinds_of(owed), ["owed-follow-up"])
        self.assertIn("Check demo export", owed["refusals"][0]["what"])
        self.assertNotIn("Check other export", str(owed))
        cid = owed["refusals"][0]["what"].split()[0]
        self.decide("implemented", cid, "--evidence", "demo export route added")
        self.decide("verified", cid, "--evidence", "demo export test passed")
        self.ok("report")
        result = self.check()
        self.assertEqual(result["verdict"], "complete")
        self.assertNotIn("Check other export", str(result))

    def test_an_open_ask_holds_only_its_task_while_other_work_is_ready(self):
        self.start(task("a"), task("b"))
        self.show(self.ask("a"))
        report = self.check(safe=False)
        self.assertEqual([item["what"] for item in report["refusals"]], ["b can launch now"])

    def test_stale_decisions_prevent_waiting_on_owner_until_receipted(self):
        self.start(task("a"))
        self.show(self.ask("a"))
        url = "https://example.org/decisions"
        self.decide("publish", url)
        stale = json.loads(self.decide("publication"))
        self.assertIn(stale["action"], self.check(safe=False)["next"]["do"])
        self.ok("status")
        self.assertIn(stale["action"], json.loads((self.workspace / "status.json").read_text())["notice"])
        self.decide("publish", url, "--revision", stale["revision"])
        self.assertEqual(self.check()["verdict"], "awaiting_owner")

    def test_an_ask_the_owner_has_not_seen_is_work_and_a_shown_one_is_a_gate(self):
        self.start(task("a"))
        ident = self.ask("a")
        self.ok("review-decisions", "--impact", "One independent branch choice")
        report = self.check(safe=False)
        self.assertEqual(self.kinds_of(report), ["actionable-work"])
        self.assertIn(f"the owner has not seen {ident}", report["refusals"][0]["what"])
        self.show(ident)
        waiting = self.check()
        self.assertEqual((waiting["verdict"], waiting["return"]["mechanism"], waiting["canEndTurn"]),
                         ("awaiting_owner", "owner", True))
        self.assertEqual(waiting["gates"], [{"kind": "owner", "what": "a waits on the owner's answer", "asks": [ident]}])
        self.assertIn("end your turn", waiting["next"]["do"])
        for command in ("reply-card", "link-ruling"):  # either records an answer so that it is held
            self.assertIn(command, waiting["next"]["do"])
        self.decide("answer", ident, "--source", "owner", "--where", "owner message", "--ruling", "Target main.")
        self.link_answer(ident, "design")
        self.decide("consequence", ident, "--kind", "none", "--what", "The planned task covers it")
        self.assertIn("review-decisions", self.check(safe=False)["next"]["do"])
        self.ok("review-decisions", "--impact", "Use main")
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["actionable-work"])  # a can launch now

    def test_running_workers_and_both_kinds_of_gate_at_once(self):
        self.start(task("a"), task("b", hold=APPROVAL), task("look", pathsAllowed=[]), authority=CLOSES)
        self.show(self.ask("a"))
        self.launch("look", "thread", "--collect", "report")
        self.seen("look")
        mixed = self.check()
        self.assertEqual(mixed["verdict"], "awaiting_event")  # look still runs, and its report resumes the lead
        self.assertEqual([gate["kind"] for gate in mixed["gates"]], ["owner", "external"])
        self.assertEqual(mixed["return"]["also"], "owner")
        self.finish("look")
        self.ok("close", "--handle-id", "T-look")
        both = self.check()
        self.assertEqual((both["verdict"], both["return"]["mechanism"]), ("awaiting_owner", "owner"))
        self.assertEqual([gate["kind"] for gate in both["gates"]], ["owner", "external"])
        self.assertEqual(both["refusals"], [])

    def test_parking_work_requires_a_lead_action_until_an_outside_gate_is_named(self):
        self.start(task("a"))
        for hold in ("Schedule implementation", {}, {"party": "vendor"}, {"release": "available"},
                     {"party": "lead", "release": "schedule implementation"}, {"party": "vendor", "release": " "}):
            with self.subTest(hold=hold):
                self.plan(task("a", hold=hold))
                synced = self.ok("sync", seen=False)
                out = self.ok("next")
                self.assertEqual((synced["externalHolds"], out["externalHolds"], out["launchable"]), ({}, {}, []))
                self.assertFalse(out["settled"])
                action, = self.check(safe=False)["refusals"]
                self.assertEqual((action["type"], action["subject"]), ("diagnose", "a"))
                self.assertIn("Schedule a", action["do"])
                self.assertIn("hold.release", action["do"])
                self.assertIn("on hold", self.refused("reserve", "--task", "a"))
                self.assertIn("on hold", self.refused("dispatch", "--task", "a", "--handle-id", "T-a"))
        self.plan(task("a", hold=APPROVAL))
        self.assertIn("a", self.ok("sync", seen=False)["externalHolds"])
        self.assertEqual(self.check()["verdict"], "blocked")
        self.assertIn("on hold", self.refused("reserve", "--task", "a"))
        self.plan(task("a"))
        self.ok("sync", seen=False)
        self.assertEqual(self.ok("next")["launchable"], ["a"])

    def test_an_external_hold_alone_blocks_with_the_condition_the_party_and_the_way_out(self):
        self.start(task("a", hold=APPROVAL))
        report = self.check()
        self.assertEqual(report["verdict"], "blocked")
        self.assertEqual(report["blocked"], {"condition": "a is held: lab operator: approves the test window",
                                             "party": "lab operator",
                                             "recovery": "Once confirmed, remove the hold on a in plan.json and run sync."})
        self.assertEqual(report["refusals"], [])
        self.assertIn("Then end your turn", report["next"]["do"])
        until = later(60)
        self.monitor("the owner asked for monitoring")
        scheduled = self.check("--wake", "schedule", "--until", until, "--authorized-by", "the owner asked for monitoring")
        self.assertEqual((scheduled["verdict"], scheduled["return"]["mechanism"], scheduled["return"]["deadline"]),
                         ("awaiting_event", "schedule", until))

    def test_a_hold_on_a_passed_or_unknown_task_gates_nothing(self):
        self.start(task("a", pathsAllowed=[]))
        self.launch("a")
        self.finish("a")
        self.ok("close", "--handle-id", "T-a", "--owner-agreed")
        self.ok("report")
        self.plan(task("a", pathsAllowed=[], hold="stale"))
        self.ok("sync", seen=False)
        report = self.check()
        self.assertEqual((report["verdict"], report["gates"]), ("complete", []))

    def test_an_exhausted_task_is_work_until_an_ask_names_it(self):
        self.start(task("a"))
        self.launch("a")
        self.finish("a", "## Status\nblocked\n")
        report = self.check(safe=False)
        self.assertEqual([item["what"] for item in report["refusals"]], ["a needs review after 1 attempt(s)"])
        self.assertIn("demo/a", report["refusals"][0]["do"])
        self.plan(task("a", hold=APPROVAL))
        self.ok("sync", seen=False)
        self.assertEqual(self.check()["verdict"], "blocked")
        self.plan(task("a"))
        self.ok("sync", seen=False)
        self.assertEqual(self.check(safe=False)["verdict"], "continue")
        ident = self.ask("a")
        self.show(ident)
        waiting = self.check()
        self.assertEqual((waiting["verdict"], waiting["gates"]),
                         ("awaiting_owner", [{"kind": "owner", "what": "a waits on the owner's answer", "asks": [ident]}]))

    def test_closing_a_worker_the_owner_must_agree_to_is_work_until_asked_then_a_gate(self):
        self.plan(task("look", pathsAllowed=[]))
        self.ok("init", "--watchdog")
        self.launch("look")
        self.finish("look")
        report = self.check(safe=False)
        self.assertEqual(self.kinds_of(report), ["pending-closure"])
        self.assertIn("takes the owner's leave", report["refusals"][0]["what"])
        other = self.decide(*base.asked("Which tone?", blocks=["other/copy"])).split()[0]
        self.show(other)
        self.assertIn(["close-worker", "demo/T-look"], self.resumed_items())
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["pending-closure"])
        self.assertTrue(Watchdog.wakes(self))
        block = self.ok("next")["toClose"][0]["closureBlock"]
        ident = self.decide(*base.asked("Close the research worker?", blocks=[block])).split()[0]
        self.check(safe=False)  # the owner has not seen the question yet
        self.show(ident)
        wait = self.check()
        self.assertEqual(wait["verdict"], "awaiting_owner")
        self.assertEqual(wait["gates"], [{"kind": "owner", "what": "leave to close T-look", "asks": [ident]}])
        self.assertFalse(Watchdog.wakes(self))
        self.ok("adopt", "--handle-id", "T-old", "--note", "Earlier research")
        self.assertEqual([item["what"] for item in self.check(safe=False)["refusals"]],
                         ["closing T-old takes the owner's leave"])
        self.assertTrue(Watchdog.wakes(self))


class Budget(Checkpoint):
    settings = {"limits": {"concurrent": 4, "dispatches": 1, "hours": 1}, "retry": {"rounds": 0}}

    def test_spent_hours_stop_automatic_recovery_on_an_open_goal(self):
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        self.assertTrue(Watchdog.wakes(self))
        self.edit_state(lambda s: s["run"].update(startedAt=base.ago(65)))
        self.assertFalse(self.ok("next")["watchdog"])
        self.assertFalse(Watchdog.wakes(self))

    def test_only_the_hour_limit_blocks_on_the_owner(self):
        self.start(task("a", pathsAllowed=[]), task("b", pathsAllowed=[]), authority=CLOSES)
        self.launch("a")
        self.finish("a")
        self.ok("close", "--handle-id", "T-a")
        self.assertEqual(self.check(safe=False)["refusals"][0]["what"], "b can launch now")
        self.edit_state(lambda s: s["run"].update(startedAt=base.ago(65)))
        report = self.check()
        self.assertEqual(report["verdict"], "blocked")
        self.assertEqual(report["blocked"]["party"], "the owner")
        self.assertIn("b cannot start", report["blocked"]["condition"])
        self.assertIn("time budget", report["blocked"]["condition"])
        self.assertIn("limits.hours", report["blocked"]["recovery"])
        self.assertNotIn("limits.dispatches", report["blocked"]["recovery"])


class WatchdogOwnership(Checkpoint):
    """The hook resumes a writer with no owner present, so it stops wherever ownership, the budget or the goal ends."""

    def wakes(self, writer="lead"):
        return Watchdog.wakes(self, writer)

    def write(self, command, *args, writer="lead"):
        return self.ok(command, *args, "--writer", writer, "--seen", self.ok("next")["token"])

    def test_a_cancelled_goal_ends_it(self):
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        self.assertTrue(self.wakes())
        self.original("msg-1", "cancel", "Stop this goal")
        self.write("record", "--kind", "cancel", "--principal", "owner", "--source-ref", "msg-1", "--authenticated",
                   "--text", "Stop this goal")
        self.assertEqual((self.ok("next")["watchdog"], self.wakes()), (False, False))
        self.ok("sync", "--watchdog")  # opting in again does not revive a goal the owner ended
        self.assertFalse(self.wakes())
        self.assertFalse(self.ok("next")["watchdog"])

    def test_a_transfer_leaves_it_off_for_both_writers(self):
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        run_id = self.ok("next")["runId"]
        self.permission("msg-1", "transfer", run_id, recipient="new")
        grant = self.write("grant", "--principal", "owner", "--action", "transfer", "--target", run_id, "--recipient", "new",
                           "--source-channel", "owner-direct", "--source-ref", "msg-1", "--authenticated")
        digest = self.ok("reconcile")["checkpoint"]
        self.write("transfer", "--from", "lead", "--grant", grant["grant"]["id"], "--checkpoint", digest,
                   writer="new")
        self.assertEqual((self.wakes("lead"), self.wakes("new"), self.ok("next")["watchdog"]), (False, False, False))


class SeatedRun(Checkpoint):
    worker = {"handle": "T-dates", "model": "anthropic/claude-opus-5-5", "effort": "medium", "state": "idle",
              "archived": False, "uniqueEvidence": []}

    def setUp(self):  # work with no repository: its final check has no candidate commit to bind
        base.Workspace.setUp(self)
        self.discover("Amp", **self.kinds)

    def write(self, command, *args):
        return self.ok(command, *args, "--writer", "lead", "--seen", self.ok("next")["token"])

    def observe(self, *workers):
        path = self.root / "inventory.json"
        path.write_text(json.dumps(workers))
        self.write("observe", "--source", "fake host", "--file", path)

    def quality(self, command, *args):
        return subprocess.run([sys.executable, "-B", base.SCRIPT.with_name("quality.py"), command, self.workspace,
                               "--writer", "lead", "--seen", self.ok("next")["token"], *args],
                              capture_output=True, check=True, env=self.env, text=True).stdout

    def run_task(self, name, handle, workers, text):
        brief = self.root / f"{name}.brief.md"
        brief.write_text(self.quality("brief", "--task", name))
        self.ok("reserve", "--task", name)
        self.send_assignment(name, handle, "--brief", brief, "--route", "transfer", "--collect", "report")
        self.observe(*workers)
        handoff = self.root / f"{name}.md"
        handoff.write_text(text + "\nFindings: []\n")
        self.ok("complete", "--task", name, "--result", "finished", "--handoff", handoff, "--attempt", "1",
                "--handle-id", handle)
        return handoff

    def finish_dates(self):
        self.env["ORCHESTRATE_STORE"] = str(self.root / "store")
        dates = {"name": "dates", "type": "worker", "scopedGoal": "Reconcile the two dates", "seat": "judgment",
                 "seatReason": "Two sources disagree"}
        review = {"name": "review", "type": "verifier", "seat": "verifier", "seatReason": "Check both sources",
                  "scopedGoal": "Review the finding", "dependsOn": ["dates"]}
        self.plan(dates, review, repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        self.ok("init", "--watchdog")
        subprocess.run([sys.executable, "-B", base.SCRIPT, "resume", "--root", self.root, "--handle", "lead"],
                       env=self.env, capture_output=True, check=True)
        self.observe()
        return self.run_task("dates", "T-dates", [self.worker], "## Status\nsuccess\n## Branch\n(no branch)\n"
                             "## Verification\nunit-test-verified\n")


class SeatedGoal(SeatedRun):
    """A run under a seat plan is complete only once its goal is accepted, so the watchdog cannot retire early."""

    def test_a_retained_worker_cannot_be_archived_even_with_a_grant(self):
        self.finish_dates()
        self.observe(self.worker)
        keep = ("classify", "--handle-id", "T-dates", "--as", "retained", "--note", "Keep source context",
                "--until", "task:review")
        self.write(*keep)
        self.assertEqual(self.ok("reconcile")["pendingApprovals"], [])
        self.permission("msg-1", "archive", "T-*")
        self.write("grant", "--principal", "owner", "--action", "archive", "--target", "T-*",
                   "--source-channel", "owner-direct", "--source-ref", "msg-1", "--authenticated")
        self.assertNotIn("archive", [a["do"] for a in self.ok("reconcile")["actions"]])
        archive = ("effect", "--intend", "archive", "--target", "T-dates")
        self.assertIn("task:review", self.refused(*archive, "--writer", "lead", "--seen", self.ok("next")["token"]))
        self.write("classify", "--handle-id", "T-dates", "--as", "related", "--note", "Evidence saved")
        op = self.write(*archive)["operation"]["id"]
        self.write(*keep)
        self.assertIn("task:review", self.refused("effect", "--check", op, "--writer", "lead", "--seen",
                                                 self.ok("next")["token"]))

    def test_the_lead_records_available_evidence_before_stopping(self):
        result = self.finish_dates()
        reviewer = {**self.worker, "handle": "T-review"}
        self.run_task("review", "T-review", [self.worker, reviewer], "## Verification\nunit-test-verified\n"
                      "## Target\ndates\n")
        self.permission("msg-1", "archive", "T-*")
        self.write("grant", "--principal", "owner", "--action", "archive", "--target", "T-*",
                   "--source-channel", "owner-direct", "--source-ref", "msg-1", "--authenticated")
        workers = [self.worker.copy(), reviewer]
        for worker in workers:
            handle = worker["handle"]
            self.observe(*workers)
            op = self.write("effect", "--intend", "archive", "--target", handle)["operation"]["id"]
            self.write("effect", "--check", op)
            worker["archived"] = True
            self.observe(*workers)
            self.write("effect", "--settle", op, "--outcome", "done", "--evidence", "host list")
        self.ok("review-decisions", "--impact", "Both dates reviewed", "--area", "R1", "settled", "No conflicting date remains")
        out = self.ok("next")
        self.assertEqual((out["settled"], out["allPassed"], out["goalAccepted"]), (True, True, False))
        report = self.check(safe=False)
        self.assertIn("R1", report["next"]["do"])
        self.assertTrue(Watchdog.wakes(self))
        self.ok("report")
        self.assertTrue(self.ok("next")["watchdog"])  # a report of an unaccepted goal does not retire the hook
        self.quality("check", "--criterion", "R1", "--reviewer", "T-review", "--outcome", "pass",
                     "--method", "compare sources", "--expected", "no date", "--observed", "none",
                     "--result-file", result)
        self.assertTrue(self.ok("next")["goalAccepted"])
        self.assertEqual(self.check()["verdict"], "complete")


class OneSlot(SeatedRun):
    settings = {"limits": {"concurrent": 1}}

    def test_a_worker_kept_until_review_cannot_take_the_only_review_slot_forever(self):
        self.finish_dates()
        self.observe(self.worker)
        self.ok("review-decisions", "--impact", "Dates ready", "--area", "R1", "settled", "Review both sources")
        self.write("classify", "--handle-id", "T-dates", "--as", "retained", "--note", "Keep source context",
                   "--until", "task:review")
        out = self.ok("next")
        self.assertEqual((out["ready"], out["free"], out["toClose"]), (["review"], 0, []))
        self.assertIn("--as related", self.check(safe=False)["next"]["do"])
        self.assertTrue(Watchdog.wakes(self))
        self.write("classify", "--handle-id", "T-dates", "--as", "related", "--note", "Keep evidence in handoff")
        self.assertEqual([w["handle"] for w in self.ok("reconcile")["pendingApprovals"]], ["T-dates"])


if __name__ == "__main__":
    unittest.main()
