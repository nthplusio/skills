"""Run with python3 -B -m unittest discover -s <this directory> -v.

When a lead may wait. A lead waits only when nothing useful remains until a named condition clears: owed work on a
finished task, a worker kept open past its reason and a wake nobody set each keep it working. Every case is a
synthetic run in a scratch repository, driven through the CLI as a lead that lost its context would drive it."""

from datetime import datetime, timedelta
import json
import subprocess
import sys
import unittest

import test_acceptance as acceptance
import test_continuation as continuation
import test_preflight as preflight
import test_run as base
from test_continuation import CLOSES, Checkpoint, later
from test_run import task

MONITOR = {"name": "monitor", "type": "worker", "support": "verification", "seat": "mechanical",
           "seatReason": "Read-only status checks", "scopedGoal": "Watch the active assignments"}


def progress(case):
    done = subprocess.run([sys.executable, "-B", str(base.SCRIPT), "leads", "--root", str(case.root), "--handle", "lead",
                           "--watchdog"], capture_output=True, text=True, check=True, env=case.env)
    return json.loads(done.stdout)["progress"] if done.stdout.strip() else None


class FollowUps(Checkpoint):
    """A ruling's work linked to a finished task is the lead's to check, whatever else is running."""

    def ruled(self, *links, kind="work", what="Wire the export"):
        ident = self.ask("a")
        self.show(ident)
        self.decide("answer", ident, "--source", "owner", "--where", f"reply-{ident}", "--ruling", "Export both.")
        self.link_answer(ident, "design")
        extra = ["--party", "Platform team", "--next", "Approve quota"] if kind == "referral" else []
        consequence = self.decide("consequence", ident, "--kind", kind, "--what", what,
                                  *[part for link in links for part in ("--task", link)], *extra)
        self.ok("review-decisions", "--impact", "Export both")
        return ident, consequence.split()[0]

    def test_owed_work_on_a_finished_task_is_work_while_another_worker_runs(self):
        self.plan(task("a", pathsAllowed=[]), task("b"), authority=CLOSES)
        self.ok("init", "--watchdog")
        _, owed = self.ruled("demo/a")
        self.launch("a")
        self.finish("a")
        self.ok("close", "--handle-id", "T-a")
        self.launch("b", "thread", "--collect", "report")
        self.seen("b")
        stop = self.check(safe=False)  # before: awaiting_event, a report from b resumes you, and D1.1 is forgotten
        self.assertEqual(self.kinds_of(stop), ["owed-follow-up"])
        self.assertIn(owed, stop["refusals"][0]["what"])
        self.assertIn("a finished", stop["refusals"][0]["what"])
        self.assertIn(f"implemented {owed}", stop["refusals"][0]["do"])
        self.assertTrue(continuation.Watchdog.wakes(self))
        obligations = self.ok("next")["obligations"]
        self.assertEqual([(o["id"], o["state"]) for o in obligations["followUps"]], [(owed, "actionable")])
        before = progress(self)
        self.decide("implemented", owed, "--evidence", "export route added in commit abc123")
        proof = self.check(safe=False)  # implemented is not verified: the lead still owes the check
        self.assertEqual(self.kinds_of(proof), ["owed-follow-up"])
        self.assertIn("awaiting proof", proof["refusals"][0]["what"])
        after = progress(self)  # the watchdog still wakes, and its count of turns without progress starts again
        self.assertIsNotNone(before)
        self.assertIsNotNone(after)
        self.assertNotEqual(after, before)
        self.decide("verified", owed, "--evidence", "export test passed against the integrated tree")
        waiting = self.check()
        self.assertEqual((waiting["verdict"], waiting["return"]["mechanism"]), ("awaiting_event", "report"))
        self.assertFalse(continuation.Watchdog.wakes(self))
        self.assertEqual(self.ok("next")["obligations"]["followUps"], [])

    def test_a_local_block_carries_a_missing_link_after_close_and_report(self):
        self.plan(task("a", pathsAllowed=[]), authority=CLOSES)
        self.ok("init", "--watchdog")
        ident = self.ask("a")
        self.show(ident)
        self.decide("answer", ident, "--source", "owner", "--where", "reply", "--ruling", "Export both.")
        self.link_answer(ident, "design")
        self.ok("review-decisions", "--impact", "Export both")
        self.launch("a")
        self.finish("a")
        self.ok("close", "--handle-id", "T-a")
        self.ok("report")
        self.assertIn(f"consequence {ident}", self.check(safe=False)["next"]["do"])
        self.assertTrue(continuation.Watchdog.wakes(self))
        owed = self.decide("consequence", ident, "--kind", "work", "--what", "Export both").split()[0]
        self.ok("report")
        follow = self.ok("next")["obligations"]["followUps"]
        self.assertEqual([(o["id"], o["tasks"], o["state"]) for o in follow], [(owed, ["a"], "actionable")])
        self.assertIn(f"update {owed} --task", self.check(safe=False)["next"]["do"])
        before = progress(self)
        self.decide("implemented", owed, "--evidence", "export route added in commit abc123")
        self.assertNotEqual(progress(self), before)
        self.decide("update", owed, "--task", "other/a")
        self.ok("report")
        self.assertEqual(self.check()["verdict"], "complete")

    def test_a_local_task_missing_from_the_plan_needs_action_even_after_resume(self):
        self.plan(task("a", pathsAllowed=[]), authority=CLOSES)
        self.ok("init", "--watchdog")
        _, owed = self.ruled("demo/a", "demo/export", "other/copy")
        self.launch("a", "thread", "--collect", "report")
        self.seen("a")
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["owed-follow-up"])
        self.finish("a")
        self.ok("close", "--handle-id", "T-a")
        self.decide("update", owed, "--task", "demo/export")
        self.ok("report")
        self.assertIn(["follow-up", f"demo/{owed}"], self.resumed_items())
        action = self.check(safe=False)["next"]["do"]
        self.assertIn("export", action)
        self.assertIn("sync", action)
        self.assertTrue(continuation.Watchdog.wakes(self))
        self.decide("update", owed, "--task", "other/export")
        self.ok("report")
        self.assertEqual(self.check()["verdict"], "complete")
        self.assertFalse(continuation.Watchdog.wakes(self))

    def test_unrelated_deferred_referred_and_blocked_work_does_not_keep_the_lead_busy(self):
        self.start(task("a", pathsAllowed=[]), task("b"), task("c", dependsOn=["b"]), authority=CLOSES)
        self.ruled("other/a", what="Check the other export")
        self.ruled("demo/c", what="Build the later phase")
        self.ruled("demo/a", kind="referral", what="Quota approval")
        self.launch("a")
        self.finish("a")
        self.ok("close", "--handle-id", "T-a")
        self.launch("b", "thread", "--collect", "report")
        self.seen("b")
        self.assertEqual(self.check()["verdict"], "awaiting_event")
        states = {o["what"]: o["state"] for o in self.ok("next")["obligations"]["followUps"]}
        self.assertEqual(states, {"Build the later phase": "deferred", "Quota approval": "referred"})
        _, owed = self.ruled("demo/a", what="Rename the export")
        self.show(self.ask("a"))  # the owner reopened a; its owed work waits for that answer, not for the lead
        report = self.check()
        self.assertEqual(report["verdict"], "awaiting_event")
        self.assertEqual({o["id"]: o["state"] for o in self.ok("next")["obligations"]["followUps"]}[owed], "blocked")

    def test_a_settled_run_is_not_complete_while_it_owes_work(self):
        self.start(task("a", pathsAllowed=[]), authority=CLOSES)
        ident, owed = self.ruled("demo/a")
        self.launch("a")
        self.finish("a")
        self.ok("close", "--handle-id", "T-a")
        self.ok("report")
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["owed-follow-up"])
        self.assertIn(["follow-up", f"demo/{owed}"], self.resumed_items())
        self.decide("drop", owed, "--reason", "the owner moved the export to the next release")
        self.decide("consequence", ident, "--kind", "none", "--what", "The next release carries the export")
        self.ok("report")
        self.assertEqual(self.check()["verdict"], "complete")


class SiblingFollowUps(acceptance.GoalRuns):
    decide = Checkpoint.decide

    def test_a_siblings_unplanned_work_blocks_delivery_only_for_its_goal(self):
        goal = self.begin("first")["goal"]
        self.begin("second", goal)
        self.accept()
        self.use("first")
        self.accept()
        self.use("second")
        self.observe()
        self.use("first")
        self.assertTrue(self.wide()["accepted"])
        self.ledger = self.root / ".nthplusio-skills/decisions.json"
        ident = self.decide(*base.asked("Export both dates?")).split()[0]
        self.decide("shown", ident, "--where", "reply 1")
        self.decide("answer", ident, "--source", "owner", "--where", "reply 2", "--ruling", "Export both.")
        owed = self.decide("consequence", ident, "--kind", "work", "--what", "Export both dates",
                           "--task", "second/export").split()[0]
        self.assertFalse(self.wide()["accepted"])
        self.assertIn(f"second: follow-up {owed}", self.deliver(self.refused))
        self.assertEqual(self.ok("next")["delivery"], "open")
        self.decide("update", owed, "--task", "other/export")
        self.assertTrue(self.wide()["accepted"])
        self.deliver(self.ok)


class Retention(Checkpoint):
    """A finished worker kept open names what it waits for; once that clears, the lead looks at it again."""

    def retain(self, *until, review=None):
        args = ["--handle-id", "T-a", "--as", "retained", "--note", "keeps context for fixes to b"]
        args += [part for item in until for part in ("--until", item)]
        args += ["--review", review] if review else []
        return self.run_cli("classify", *args, "--writer", "lead", "--seen", self.ok("next")["token"])

    def test_a_worker_kept_for_a_running_task_waits_with_it_and_is_revisited_when_it_clears(self):
        self.start(task("a", pathsAllowed=[]), task("b", pathsAllowed=[]), authority=CLOSES)
        self.launch("a")
        self.finish("a")
        self.assertEqual(self.retain("task:b").returncode, 0, self.last.stderr)
        self.launch("b", "thread", "--collect", "report")
        self.seen("b")
        waiting = self.check()  # before: pending-closure for T-a, a stop the lead could never reach
        self.assertEqual(waiting["verdict"], "awaiting_event")
        kept = self.ok("next")["obligations"]["retained"]
        self.assertEqual([(r["handle"], r["until"], r["cleared"]) for r in kept], [("T-a", ["task:b"], False)])
        self.assertEqual(self.ok("reconcile")["counts"]["retained"], 1)
        self.finish("b")
        self.ok("close", "--handle-id", "T-b")
        self.assertEqual(self.ok("reconcile")["counts"]["retained"], 0)
        revisit = self.check(safe=False)
        self.assertEqual(self.kinds_of(revisit), ["pending-closure"])
        self.assertIn("T-a was kept until task:b, which has cleared", revisit["refusals"][0]["what"])
        self.ok("close", "--handle-id", "T-a")
        self.ok("report")
        self.assertEqual(self.check()["verdict"], "complete")

    def test_retention_needs_a_condition_the_run_can_see_clear(self):
        self.start(task("a", pathsAllowed=[]), task("b", pathsAllowed=[]), authority=CLOSES)
        self.launch("a")
        self.assertNotEqual(self.retain("task:b").returncode, 0)
        self.finish("a")
        self.assertNotEqual(self.retain("task:a").returncode, 0)
        self.retain()
        self.assertIn("--until", self.last.stderr)
        self.retain("2026-12-25T09:00:00+00:00")  # a review time is advisory; nothing wakes the lead then
        self.assertIn("not a condition", self.last.stderr)
        self.retain("task:nothing")
        self.assertIn("names no task", self.last.stderr)
        self.retain("decision:D9")
        self.assertIn("D9", self.last.stderr)
        self.assertEqual(self.retain("task:b").returncode, 0, self.last.stderr)
        self.assertIn("task:b", self.refused("close", "--handle-id", "T-a"))

    def test_only_a_referral_the_worker_is_kept_for_holds_closure(self):
        self.plan(task("a", pathsAllowed=[]), authority=CLOSES)
        self.ok("init", "--watchdog")
        _, other = FollowUps.ruled(self, "other/a")
        _, referral = FollowUps.ruled(self, "demo/a", kind="referral", what="Quota approval")
        self.launch("a")
        self.finish("a")
        self.assertNotEqual(self.retain(f"follow-up:{other}").returncode, 0)
        self.assertEqual(self.retain(f"follow-up:{referral}").returncode, 0, self.last.stderr)
        self.ok("report")
        waiting = self.check()
        self.assertEqual(waiting["verdict"], "blocked")
        self.assertEqual(waiting["blocked"]["party"], "Platform team")
        self.assertIn(referral, waiting["blocked"]["recovery"])
        self.assertFalse(continuation.Watchdog.wakes(self))
        self.decide("resolve", referral, "--outcome", "Quota granted in https://example.org/requests/42")
        self.assertTrue(continuation.Watchdog.wakes(self))
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["pending-closure"])

    def test_legacy_retention_with_only_a_review_time_is_revisited_not_trusted(self):
        self.start(task("a", pathsAllowed=[]), task("b"), authority=CLOSES)
        self.launch("a")
        self.finish("a")
        data = {"schemaVersion": 1, "epoch": {"id": 0, "startedAt": None, "by": None, "needsEntry": False},
                "ownership": {"revision": 1, "fenced": []}, "grants": [], "quoted": [], "observations": [],
                "operations": [], "classified": {}, "exceptions": [],
                "retained": [{"handle": "T-a", "reason": "might help", "review": "tomorrow", "at": base.ago(5)}]}
        (self.workspace / "lifecycle.json").write_text(json.dumps(data))
        self.launch("b", "thread", "--collect", "report")
        self.seen("b")
        report = self.check(safe=False)
        self.assertEqual(self.kinds_of(report), ["pending-closure"])
        self.assertIn("no condition", report["refusals"][0]["what"])
        self.assertIn("--until", report["refusals"][0]["do"])

    def test_a_worker_kept_for_an_owner_answer_is_a_gate_not_work(self):
        self.start(task("a", pathsAllowed=[]), authority=CLOSES)
        self.launch("a")
        self.finish("a")
        ident = self.ask("elsewhere")
        self.assertEqual(self.retain(f"decision:{ident}").returncode, 0, self.last.stderr)
        self.show(ident)
        report = self.check()
        self.assertEqual(report["verdict"], "awaiting_owner")
        self.decide("answer", ident, "--source", "owner", "--where", "reply", "--ruling", "Use main.")
        self.decide("consequence", ident, "--kind", "none", "--what", "Nothing to do")
        self.assertIn("which has cleared", self.check(safe=False)["refusals"][0]["what"])


class Wakes(Checkpoint):
    """A report wakes the lead. Only a confirmed monitor covers a worker that never sends one."""

    write, observe = continuation.SeatedGoal.write, continuation.SeatedGoal.observe
    worker = {"handle": "T-a", "model": base.SONNET, "effort": "high", "state": "working", "archived": False}

    def resume(self):
        subprocess.run([sys.executable, "-B", base.SCRIPT, "resume", "--root", self.root, "--handle", "lead"],
                       env=self.env, capture_output=True, check=True)

    def seated(self, *tasks, monitored=False):
        self.env["ORCHESTRATE_STORE"] = str(self.root / "store")
        seated = [{**{k: v for k, v in t.items() if k != "model"}, "seat": "general", "seatReason": "bounded"} for t in tasks]
        if monitored:
            seated.append(MONITOR)
        self.plan(*seated, authority=CLOSES)
        self.ok("init", "--watchdog")
        self.resume()
        self.observe()
        self.ok("review-decisions", "--impact", "Nothing open to decide", "--area", "R1", "settled", "The plan fixes every choice this check needs")

    def start_worker(self, *collect, name="a", report=None):
        brief = self.root / f"{name}.brief.md"
        route = ["--report", report] if report else []
        brief.write_text(subprocess.run([sys.executable, "-B", base.SCRIPT.with_name("quality.py"), "brief",
                                         self.workspace, "--writer", "lead", "--seen", self.ok("next")["token"],
                                         "--task", name, *route], capture_output=True, check=True, env=self.env, text=True).stdout)
        self.ok("reserve", "--task", name)
        self.send_assignment(name, f"T-{name}", "--handle-kind", "thread", "--route", "transfer", "--brief", brief, *collect)
        self.observe_running()
        self.seen(name)
        return brief.read_text()

    def observe_running(self, **states):
        path = self.root / "inventory.json"
        path.write_text(json.dumps([{"handle": r["agentId"], "model": r["model"], "archived": False,
                                     "state": states.get(r["name"], "working")}
                                    for r in self.state()["tasks"] if r["status"] == "running"]))
        self.write("observe", "--source", "host", "--file", path, "--fresh-minutes", "60")

    def test_prepare_requires_report_instead_of_falling_back_to_wait(self):
        self.seated(task("a"))
        brief = self.root / "a.md"
        brief.write_text(continuation.SeatedRun.quality(self, "brief", "--task", "a"))
        title = self.ok("reserve", "--task", "a")["title"]
        worker = {**self.worker, "title": title, "state": "idle", "routes": ["transfer"], "collect": ["wait"]}
        self.observe(worker)
        call = ("dispatch", "--task", "a", "--handle-id", "T-a", "--brief", brief, "--route", "transfer")
        self.assertIn("collection routes", self.refused(*call, "--prepare"))
        self.assertIn("collection routes", " ".join(self.ok("next")["doNow"]))
        self.observe({**worker, "collect": ["wait", "report"]})
        self.assertIn("--collect report", self.refused(*call, "--prepare", "--collect", "wait"))
        self.assertNotIn("send", self.row("a")["reserved"])
        send = self.ok(*call, "--prepare")["send"]
        self.assertEqual(send["collect"], "report")
        # A pre-upgrade send is evidence to record, not permission to send another brief.
        self.edit_state(lambda state: state["tasks"][0]["reserved"]["send"].update(collect="wait"))
        self.observe({**worker, "state": "working", "delivery": {"id": send["id"], "state": "received"}})
        self.ok(*call)
        self.assertEqual(self.row("a")["history"][0]["collect"], "wait")

    def test_transfer_reports_and_a_live_monitor_covers_only_the_confirmed_list(self):
        self.seated(task("a"), monitored=True)
        launch = self.ok("next")["actions"][0]
        self.assertEqual((launch["type"], launch["subject"]), ("launch", "monitor"))
        self.assertIn("--collect report", launch["do"])
        brief = self.start_worker("--collect", "report", name="monitor", report="Use the alert channel.")
        self.assertIn("Use the alert channel.", brief)
        self.assertIn("Send no routine updates", brief)
        self.assertNotIn("then send the handoff", brief)
        empty = self.ok("next")["collection"]["watch"]
        worker = self.start_worker()
        self.assertEqual(self.row("a")["history"][0]["collect"], "report")
        self.assertIn("Save the exact handoff before notifying `lead`", worker)
        self.assertIn("/a@1", worker)
        self.seen("monitor", note=empty["receipt"])
        self.assertIn("unverified-wake", self.kinds_of(self.check(safe=False)))
        watch = self.ok("next")["collection"]["watch"]
        self.assertEqual([child["handle"] for child in watch["children"]], ["T-a"])
        self.seen("monitor", note=watch["receipt"])
        report = self.check("--wake", "report")
        self.assertTrue(report["canEndTurn"])
        self.assertEqual(report["return"]["monitors"], ["T-monitor"])
        self.assertIn(report["next"]["do"], self.ok("next")["doNow"])
        self.assertEqual([w["task"] for w in report["workers"]], ["a"])
        self.assertFalse(continuation.Watchdog.wakes(self))
        self.assertIn("uncollected-command", self.kinds_of(self.check("--local-command", "build", safe=False)))
        self.resume()
        self.observe_running()
        self.seen("monitor", note=watch["receipt"])
        self.assertIn("unverified-wake", self.kinds_of(self.check(safe=False)))
        refreshed = self.ok("next")["collection"]["watch"]
        self.assertEqual(refreshed["children"], watch["children"])
        self.assertNotEqual(refreshed["receipt"], watch["receipt"])
        self.seen("monitor", note=refreshed["receipt"])
        self.assertTrue(self.check()["canEndTurn"])
        self.seen("a", note="Worker confirmed progress after the monitor receipt")
        expires = datetime.fromisoformat(self.row("monitor")["inspected"]["at"]) + timedelta(minutes=30)
        _, stale, _ = preflight.Preflight.command(self, expires, "stop-check", self.workspace)
        self.assertEqual(self.kinds_of(stale), ["unverified-wake"])
        self.assertFalse(stale["canEndTurn"])
        self.seen("monitor", state="idle", note=refreshed["receipt"])
        self.assertIn("stalled-worker", self.kinds_of(self.check(safe=False)))
        self.assertTrue(continuation.Watchdog.wakes(self))

    def test_a_monitor_asleep_until_its_next_check_covers_the_workers_until_its_receipt_expires(self):
        self.seated(task("a"), monitored=True)
        self.start_worker("--collect", "report", name="monitor")
        self.start_worker("--collect", "report")
        receipt = self.ok("next")["collection"]["watch"]["receipt"]
        self.assertIn("standing monitor", self.refused("inspect", "--task", "a", "--state", "scheduled", "--note", receipt))
        self.assertIn("watch receipt", self.refused("inspect", "--task", "monitor", "--state", "scheduled"))
        self.seen("monitor", state="scheduled", note="watch:old")
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["unverified-wake"])
        self.seen("monitor", state="scheduled", note=receipt)
        report = self.check("--wake", "report")
        self.assertTrue(report["canEndTurn"])
        self.assertEqual(report["return"]["monitors"], ["T-monitor"])
        # The host lists a sleeping monitor as idle. A worker listed as idle is still stalled.
        self.observe_running(monitor="idle")
        self.assertTrue(self.check()["canEndTurn"])
        expires = datetime.fromisoformat(self.row("monitor")["inspected"]["at"]) + timedelta(minutes=30)
        self.seen("a")
        _, stale, _ = preflight.Preflight.command(self, expires, "stop-check", self.workspace)
        self.assertEqual(self.kinds_of(stale), ["unverified-wake"])
        self.observe_running(monitor="idle", a="idle")
        self.assertIn("stalled-worker", self.kinds_of(self.check(safe=False)))

    def test_silent_completion_stall_and_error_alert_once_but_normal_delivery_never_alerts(self):
        self.seated(task("a"), monitored=True)
        self.start_worker("--collect", "report", name="monitor")
        self.start_worker("--collect", "report")
        watch = self.ok("next")["collection"]["watch"]
        child, = watch["children"]
        claims = self.root / "claims"

        def sweep(state, report="absent", delivered=(), **extra):
            observations = {child["id"]: {"handle": child["handle"], "state": state, "report": report, **extra}}
            data = {"watch": watch, "observations": observations, "delivered": delivered}
            command = [sys.executable, "-B", base.SCRIPT.with_name("coordination.py"), "--claims", claims]
            return json.loads(subprocess.run(command, input=json.dumps(data), text=True, capture_output=True,
                                             check=True, env=self.env).stdout)

        quiet = {"send": [], "reconcile": []}
        self.assertEqual(sweep("idle", "delivered"), quiet)
        self.assertEqual(sweep("idle", "unknown"), quiet)
        self.assertEqual(sweep("idle", handle="T-old"), quiet)
        self.assertEqual(sweep("working", minutesWithoutProgress=29), quiet)
        for state, reason in (("idle", "finished without reporting"), ("working", "stalled"), ("blocked", "stalled"),
                              ("error", "error")):
            with self.subTest(state=state):
                claims = self.root / state
                alerts = sweep(state, minutesWithoutProgress=30)
                self.assertEqual(alerts["send"], [{**child, "lead": "lead", "reason": reason}])
                self.assertEqual(sweep("idle"), {"send": [], "reconcile": [child["id"]]})
                self.assertEqual(sweep("idle", delivered=[child["id"]]), quiet)
        claims = self.root / "replacement"
        self.assertEqual(sweep("idle", delivered=[child["id"]]), quiet)

    def test_after_resume_only_a_current_working_reporter_can_wake_the_lead(self):
        self.seated(task("a"))
        self.start_worker("--collect", "report")
        self.resume()
        self.check(safe=False)
        for change in ({"state": "idle"}, None, {"model": base.OPUS}, {"model": None}, {"archived": True}):
            with self.subTest(change=change):
                self.observe(*([] if change is None else [{**self.worker, **change}]))
                self.assertFalse(self.check(safe=False)["canEndTurn"])
                self.assertTrue(continuation.Watchdog.wakes(self))
        self.observe(self.worker)
        self.assertIn("no live monitor", self.check(safe=False)["refusals"][0]["what"])
        self.assertTrue(continuation.Watchdog.wakes(self))
        self.observe({**self.worker, "model": base.OPUS})
        self.seen("a")
        self.assertIn("unverified-worker", self.kinds_of(self.check("--wake", "wait", "--until", later(5), safe=False)))
        self.write("except", "--task", "a", "--reason", "The owner accepted a different seat for this attempt")
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["unverified-wake"])

    def test_a_late_listing_cannot_overrule_a_newer_scoped_observation(self):
        self.seated(task("a"))
        self.start_worker("--collect", "report")
        path = self.root / "inventory.json"
        previous = self.root / "previous.json"
        previous.write_text(path.read_text())
        self.seen("a")
        path.write_text(json.dumps([{**self.worker, "state": "idle"}]))
        self.write("observe", "--source", "worker detail", "--file", path, "--scope", "handle:T-a")
        self.write("observe", "--source", "slow inventory", "--file", previous)
        self.assertEqual(self.ok("next")["agentStates"]["stalled"], 1)
        self.assertIn("stalled-worker", self.kinds_of(self.check(safe=False)))
        self.seen("a")
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["unverified-wake"])

    def test_a_seated_worker_with_no_declared_collection_is_not_a_report_wake(self):
        self.seated(task("a"))
        self.start_worker("--collect", "report")
        # Old dispatch records could lack this field. New sends require a confirmed route.
        self.edit_state(lambda state: state["tasks"][0]["history"][0].update(collect=None))
        stop = self.check(safe=False)  # before: awaiting_event on a report nobody asked the worker to send
        self.assertEqual(self.kinds_of(stop), ["unverified-wake"], stop["refusals"])
        self.assertIn("no collection on record", stop["refusals"][0]["what"])
        self.assertTrue(continuation.Watchdog.wakes(self))
        self.permission("msg-1", "monitor", "T-a")
        self.write("grant", "--principal", "owner", "--action", "monitor", "--target", "T-a",
                   "--source-channel", "owner-direct", "--source-ref", "msg-1", "--authenticated")
        self.assertEqual([w["handle"] for w in self.ok("reconcile")["wake"]], ["T-a"])
        waiting = self.check("--wake", "wait", "--until", later(10), safe=False)
        self.assertEqual(self.kinds_of(waiting), ["unverified-wake"])

    def test_an_undeclared_collection_still_reports_in_an_unseated_run(self):
        self.start(task("a"))
        self.launch("a", "thread")
        self.edit_state(lambda state: state["tasks"][0]["history"][0].update(collect=None))
        self.seen("a")
        self.assertEqual(self.check()["return"]["mechanism"], "report")

    def test_a_wait_longer_than_the_check_window_is_not_bounded(self):
        self.start(task("a"))
        self.legacy_wait()
        self.seen("a")
        self.assertIn("30 minute", self.refused("stop-check", "--wake", "wait", "--until", later(45)))
        self.assertEqual(self.kinds_of(self.check("--wake", "wait", "--until", later(25), safe=False)), ["unverified-wake"])

    def test_an_advisory_deadline_is_never_a_wake(self):
        self.start(task("a"))
        self.launch("a", "thread", "--collect", "report")
        self.seen("a")
        report = self.check()
        self.assertEqual(report["return"]["mechanism"], "report")
        self.assertIn("no clock resumes you", report["return"]["deadlineMeans"])
        self.edit_state(lambda s: s["tasks"][0]["inspected"].update(at=base.ago(40)))
        self.assertEqual(self.kinds_of(self.check(safe=False)), ["stale-worker"])  # the deadline passed; nothing woke


class MonitorDismissal(continuation.SeatedRun):
    observe_running = Wakes.observe_running

    def test_dismissing_the_monitor_preserves_the_passed_final_check_and_adds_no_proposal(self):
        self.env["ORCHESTRATE_STORE"] = str(self.root / "store")
        self.plan(acceptance.GoalRuns.research, acceptance.GoalRuns.review, MONITOR, repoUrl=None, baseBranch=None)
        self.ok("init")
        Wakes.resume(self)
        self.observe()
        Wakes.start_worker(self, name="monitor")
        monitor = {"handle": "T-monitor", "model": self.row("monitor")["model"], "state": "working", "archived": False}
        self.run_task("dates", "T-dates", [monitor, self.worker],
                      "## Status\nsuccess\n## Branch\n(no branch)\n## Verification\nunit-test-verified")
        review = {**self.worker, "handle": "T-review", "model": self.row("review")["model"]}
        self.run_task("review", "T-review", [monitor, self.worker, review],
                      "## Verification\nunit-test-verified\n## Target\ndates")
        self.ok("review-decisions", "--impact", "Reviewed dates and independent check",
                "--area", "R1", "settled", "Dates and review agree")
        before = self.ok("next")
        self.assertNotIn("review", before["launchable"])
        self.assertFalse(before["decisionQueue"]["reviewRequired"])
        handoff = self.root / "monitor.md"
        handoff.write_text(acceptance.HANDOFF)
        self.ok("complete", "--task", "monitor", "--result", "finished", "--handoff", handoff, "--attempt", "1",
                "--handle-id", "T-monitor")
        view = self.ok("next")
        self.assertTrue(view["allPassed"])
        self.assertNotIn("review", view["launchable"])
        self.assertEqual(view["decisionQueue"]["changes"], [])
        self.assertFalse(view["decisionQueue"]["reviewRequired"])
        self.assertNotIn("review-decisions", [action["type"] for action in view["actions"]])


class SeatedAcceptance(Checkpoint):
    """Owed work on a finished task holds the goal open: the overview names it, so any acceptance can read it.
    The run sits in a repository, so it reads the ledger."""
    worker = continuation.SeatedGoal.worker
    write, observe = continuation.SeatedGoal.write, continuation.SeatedGoal.observe
    run_task = continuation.SeatedGoal.run_task

    def quality(self, command, *args):
        done = subprocess.run([sys.executable, "-B", base.SCRIPT.with_name("quality.py"), command, self.workspace,
                               "--writer", "lead", "--seen", self.ok("next")["token"], *args],
                              capture_output=True, env=self.env, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_owed_work_holds_goal_acceptance_until_settled(self):
        self.env["ORCHESTRATE_STORE"] = str(self.root / "store")
        dates = {"name": "dates", "type": "worker", "scopedGoal": "Reconcile the two dates", "seat": "judgment",
                 "seatReason": "Two sources disagree", "pathsAllowed": []}
        review = {"name": "review", "type": "verifier", "seat": "verifier", "seatReason": "Check both sources",
                  "scopedGoal": "Review the finding", "dependsOn": ["dates"]}
        git = ["git", "-C", str(self.root)]
        (self.root / ".git/info/exclude").write_text("*.md\n*.json\nstore/\n.orchestrate/\n.nthplusio-skills/\n")
        subprocess.run(git + ["-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "base",
                              "--allow-empty"], env=self.env, check=True)
        head = subprocess.check_output(git + ["rev-parse", "HEAD"], env=self.env, text=True).strip()
        self.plan(dates, review, repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"],
                  outcomes=[{"outcome": "Reconcile the source dates", "criteria": ["R1"], "tasks": ["dates"]}])
        self.ok("init", "--watchdog")
        subprocess.run([sys.executable, "-B", base.SCRIPT, "resume", "--root", self.root, "--handle", "lead"],
                       env=self.env, capture_output=True, check=True)
        self.observe()
        ident = self.ask("dates")
        self.ok("review-decisions", "--impact", "One choice on dates", "--area", "R1", "decision", ident)
        self.decide("shown", ident, "--where", "reply 1")
        self.decide("answer", ident, "--source", "owner", "--where", "owner message", "--ruling", "Note both dates.")
        self.link_answer(ident, "design")
        owed = self.decide("consequence", ident, "--kind", "work", "--what", "Note both dates",
                           "--task", "demo/dates").split()[0]
        self.ok("review-decisions", "--impact", "Both dates are noted", "--area", "R1", "settled",
                "The ruling fixes how both dates are treated")
        result = self.run_task("dates", "T-dates", [self.worker], "## Status\nsuccess\n## Branch\n(no branch)\n"
                               "## Verification\nunit-test-verified\n")
        self.run_task("review", "T-review", [self.worker, {**self.worker, "handle": "T-review"}],
                      f"## Verification\nunit-test-verified\n## Target\nmain at {head}\n")
        self.ok("review-decisions", "--impact", "Review compared the sources", "--area", "R1", "settled",
                "Both dates have sources; record verification against the ruling")
        self.quality("check", "--criterion", "R1", "--reviewer", "T-review", "--outcome", "pass",
                     "--method", "compare sources", "--expected", "no date", "--observed", "none",
                     "--result-file", result)
        self.decide("update", owed, "--no-tasks")
        out = self.ok("next")
        self.assertEqual([(o["id"], o["state"], o["gatesGoal"]) for o in out["obligations"]["followUps"]],
                         [(owed, "actionable", True)])
        self.assertFalse(out["goalAccepted"])
        self.assertIn("owed-follow-up", self.kinds_of(self.check(safe=False)))
        self.decide("update", owed, "--task", "demo/dates")
        self.assertFalse(self.ok("next")["goalAccepted"])
        self.decide("implemented", owed, "--evidence", "handoff records both dates")
        self.decide("verified", owed, "--evidence", "review compared both sources")
        out = self.ok("next")
        self.assertEqual(out["obligations"]["followUps"], [])
        self.assertTrue(out["goalAccepted"], out.get("quality"))


if __name__ == "__main__":
    unittest.main()
