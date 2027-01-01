"""The run's one generated view: report.md and status.json, refreshed by every write.

Run with python3 -B -m unittest discover -s <this directory> -v.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

from test_run import CLOSES, DECISIONS, OPUS, RENDERER, Workspace, ago, asked, keep_version_7, kind, task

SHARED = ("--handle-kind", "thread", "--route", "shared")


class Views(Workspace):
    settings = {"limits": {"concurrent": 3, "dispatches": 10, "task_hours": 1}, "retry": {"rounds": 1}}

    def status(self):
        return json.loads((self.workspace / "status.json").read_text())

    def rows(self):
        return {t["id"]: t for t in self.status()["tasks"]}

    def work(self, name):
        return self.rows()[name]["work"]

    def report(self):
        return (self.workspace / "report.md").read_text()

    def cursor(self):
        return json.loads((self.workspace / "report-cursor.json").read_text())


class Refresh(Views):
    def test_views_count_launches_without_a_remaining_budget(self):
        self.start(task("a", pathsAllowed=[]), task("b", pathsAllowed=[]),
                   task("final", "verifier", dependsOn=["a", "b"]))
        self.dispatch("a")
        self.dispatch("b")
        for view in (self.status()["notice"], self.report()):
            self.assertIn("Launches: 2", view)
            self.assertNotRegex(view, r"(?i)launches left|launches remaining|reserved for final|shortfall|2 of 10")

    def test_every_write_brings_both_views_up_to_date_without_a_command(self):
        self.start(task("a", pathsAllowed=[]), task("b", dependsOn=["a"]))
        self.assertEqual({t["id"]: t["work"]["state"] for t in self.status()["tasks"]},
                         {"a": "ready", "b": "waiting"})
        self.assertIn("2 task(s): 2 waiting or ready.", self.report())
        self.dispatch("a")
        self.ok("inspect", "--task", "a", "--state", "working")
        self.assertEqual(self.work("a")["state"], "working")
        self.assertIn("- a: thread T-a", self.report())
        self.finish("a")
        self.assertEqual(self.work("a")["state"], "delivered")  # it changes no files, so passing is acceptance
        self.assertEqual(self.work("b")["state"], "ready")
        self.assertNotIn("## Running", self.report())

    def test_a_refresh_keeps_the_owners_cursor_and_the_link_prefix(self):
        self.start(task("a"), task("b"), task("c"), authority=CLOSES)
        self.dispatch("a", *SHARED)
        self.finish("a")
        self.integrate("a")
        self.assertIsNone(self.cursor()["reportedAt"])  # report.md exists, but no report was given to the owner
        self.assertEqual([i["event"] for i in self.ok("next")["sinceReport"]], ["a was integrated"])
        self.ok("report")
        given = self.cursor()["reportedAt"]
        self.assertIsNotNone(given)
        self.assertEqual(self.ok("next")["sinceReport"], [])
        self.ok("status", "--link-prefix", "https://example.org/threads")
        self.dispatch("b", *SHARED)
        self.finish("b")
        self.integrate("b")
        self.dispatch("c", *SHARED)  # more writes, each refreshing the views
        self.assertEqual(self.cursor(), {"reportedAt": given, "linkPrefix": "https://example.org/threads"})
        self.assertEqual(self.rows()["c"]["worker"]["href"], "https://example.org/threads/T-c")
        self.assertEqual([i["event"] for i in self.ok("next")["sinceReport"]], ["b was integrated"])
        self.assertIn("- c: thread T-c", self.report())

    def test_a_workspace_from_before_the_cursor_file_keeps_its_report_time(self):
        self.start(task("a"), authority=CLOSES)
        self.dispatch("a", *SHARED)
        self.finish("a")
        self.integrate("a")
        (self.workspace / "report-cursor.json").unlink()
        os.utime(self.workspace / "report.md", (1, 1))  # the owner was last given a report long ago
        events = lambda: {i["event"] for i in self.ok("next")["sinceReport"]}
        self.assertEqual(events(), {"a was integrated", "the run settled"})
        self.ok("note", "--message", "x")
        self.assertEqual(self.cursor()["reportedAt"][:4], "1970")  # kept, not moved to now by the refresh
        self.assertEqual(events(), {"a was integrated", "the run settled"})

    def test_a_view_that_cannot_be_written_warns_and_keeps_the_write(self):
        self.start(task("a"))
        (self.workspace / "report.md").unlink()
        (self.workspace / "report.md").mkdir()  # something other than a file where the report goes
        self.dispatch("a")
        self.assertEqual(self.row("a")["status"], "running")
        self.assertIn("were not refreshed", self.last.stderr)

    def test_status_out_writes_the_named_file(self):
        self.start(task("a"))
        elsewhere = self.root / "elsewhere.json"
        done = self.ok("status", "--out", str(elsewhere))
        self.assertEqual((done["status"], json.loads(elsewhere.read_text())["tasks"][0]["id"]), (str(elsewhere), "a"))


class Counts(Views):
    def test_a_fresh_dispatch_is_unconfirmed_until_inspection(self):
        self.start(task("a"), task("b"))
        self.dispatch("a")
        found = self.ok("next")
        self.assertEqual((found["workers"]["running"], found["agentStates"]),
                         (1, {"working": 0, "unknown": 1, "stalled": 0}))
        self.assertEqual(self.work("a")["state"], "unknown")
        self.assertIn("1 dispatched (0 working, 1 unconfirmed, 0 stalled)", self.report())

    def test_nothing_running_is_all_zero(self):
        self.start(task("a"))
        self.assertEqual(self.ok("next")["agentStates"], {"working": 0, "unknown": 0, "stalled": 0})
        self.assertIn("Open now: 0 dispatched (0 working, 0 unconfirmed, 0 stalled)", self.report())

    def test_an_agent_nothing_has_shown_at_work_is_unknown_until_the_lead_looks(self):
        self.start(task("a"), task("b"))
        self.dispatch("a")
        self.dispatch("b")
        self.ok("inspect", "--task", "b", "--state", "working")
        self.edit_state(lambda s: s["tasks"][0].update(startedAt=ago(45)))
        self.ok("report")
        a = self.rows()["a"]
        self.assertEqual((a["work"]["state"], a["worker"]["state"], self.work("b")["state"]),
                         ("unknown", "unreachable", "working"))
        self.assertIn("past limits.check_minutes", a["work"]["reason"])
        self.assertIn("inspects its agent", a["next_action"])
        self.assertEqual(a["blocker"], a["work"]["reason"])
        text = self.report()
        self.assertIn("2 task(s): 1 running, 1 not seen lately.", text)
        self.assertIn("1 working, 1 unconfirmed, 0 stalled", text)
        self.assertIn("- Inspect: a.", text)
        self.ok("inspect", "--task", "a", "--state", "working")
        self.assertEqual(self.work("a")["state"], "working")
        self.assertEqual(self.rows()["a"]["worker"]["last_checked_at"], self.row("a")["inspected"]["at"])

    def test_a_helper_is_never_unknown_because_the_lead_does_not_inspect_it(self):
        self.harness = "Amp"
        self.discover("Amp", delegate=[kind("thread", workspace="selectable", completion="each")],
                      helper=[kind("subagent", model=False, completion="together")])
        self.start(task("a", agent="helper"))
        self.dispatch("a", "--handle-kind", "subagent", "--model", f"{OPUS}@high")
        self.edit_state(lambda s: s["tasks"][0].update(startedAt=ago(300)))
        self.assertEqual(self.ok("next")["agentStates"], {"working": 1, "unknown": 0, "stalled": 0})


class Overdue(Views):
    def test_a_task_past_its_hours_still_works_but_is_flagged_for_a_check(self):
        self.start(task("a"))
        self.dispatch("a")
        self.ok("inspect", "--task", "a", "--state", "working")
        self.edit_state(lambda s: s["tasks"][0].update(startedAt=ago(150)))
        self.ok("report")
        work = self.work("a")
        self.assertEqual(work["state"], "working")
        self.assertIn("past its planned 1 h", work["summary"])
        self.assertIn("overdue", self.rows()["a"]["next_action"])
        self.assertIn("overdue, running 2.5 h", self.report())
        self.assertIn("- a is overdue: running 2.5 h", self.report())

    def test_a_task_inside_its_hours_is_not_flagged(self):
        self.start(task("a"))
        self.dispatch("a")
        self.ok("inspect", "--task", "a", "--state", "working")
        self.assertNotIn("overdue", self.report())
        self.assertNotIn("next_action", self.rows()["a"])


class Idle(Views):
    def test_an_idle_agent_is_stalled_and_working_again_only_once_seen_at_work(self):
        self.start(task("a"), task("b"))
        self.dispatch("a")
        self.dispatch("b")
        self.ok("inspect", "--task", "b", "--state", "working")
        self.ok("inspect", "--task", "a", "--state", "idle", "--note", "ended its turn")
        found = self.ok("next")
        self.assertEqual((found["agentStates"], found["workers"]["running"]),
                         ({"working": 1, "unknown": 0, "stalled": 1}, 2))
        a = self.rows()["a"]
        self.assertEqual((a["work"]["state"], a["worker"]["state"]), ("blocked", "waiting"))
        self.assertIn("has not been restarted", a["work"]["summary"])
        self.assertIn("ended its turn", a["blocker"])
        self.assertIn("restarts it or replaces it", a["next_action"])
        text = self.report()
        self.assertIn("2 task(s): 1 running, 1 stalled.", text)
        self.assertIn("- Restart or replace: a.", text)
        self.assertIn("a: the agent was idle when inspected (ended its turn)", text)  # under recent changes
        self.ok("inspect", "--task", "a", "--state", "working")
        self.assertEqual(self.work("a")["state"], "working")
        self.assertNotIn("- Restart or replace", self.report())

    def test_a_restarted_attempt_is_told_apart_from_a_stalled_one(self):
        self.start(task("a"))
        self.dispatch("a")
        self.finish("a", "## Status\npartial\n")
        self.dispatch("a")
        self.ok("inspect", "--task", "a", "--state", "working")
        work = self.work("a")
        self.assertEqual((work["state"], work["summary"]), ("working", "Restarted: attempt 2 is in progress."))
        self.assertNotIn("next_action", self.rows()["a"])


class Partial(Views):
    def test_a_partial_handoff_with_attempts_left_is_a_retry_for_the_lead(self):
        self.start(task("a"))
        self.dispatch("a")
        self.finish("a", "## Status\npartial\n")
        a = self.rows()["a"]
        self.assertEqual((a["work"]["state"], a["worker"]["state"]), ("waiting", "complete"))
        self.assertIn("attempt 2 of 2 is next", a["work"]["reason"])
        self.assertEqual(a["next_action"], "The lead dispatches it again.")
        self.assertNotIn("blocker", a)
        text = self.report()
        self.assertIn("1 to retry", text)
        self.assertIn("- Retry: a (attempt 2 of 2).", text)
        self.assertIn("Handed off attempt 1", a["worker"]["activity"])
        self.assertIn("not accepted yet", a["worker"]["activity"])

    def test_a_partial_handoff_with_no_attempts_left_requires_replanning(self):
        self.start(task("a"))
        for _ in range(2):
            self.dispatch("a")
            self.finish("a", "## Status\npartial\n")
        a = self.rows()["a"]
        self.assertEqual(a["work"]["state"], "blocked")
        self.assertIn("approach needs review", a["work"]["summary"])
        self.assertEqual(a["blocker"], a["work"]["reason"])
        self.assertIn("reassesses the evidence", a["next_action"])
        self.assertNotIn("- Retry", self.report())

    def test_a_blocked_handoff_is_blocked_and_an_error_is_a_retry(self):
        self.start(task("a"), task("b"))
        self.dispatch("a")
        self.finish("a", "## Status\nblocked\n")
        self.dispatch("b")
        self.ok("complete", "--task", "b", "--result", "error")
        rows = self.rows()
        self.assertEqual((rows["a"]["work"]["state"], rows["b"]["work"]["state"]), ("blocked", "waiting"))
        self.assertEqual(rows["b"]["work"]["summary"], "The agent stopped; the lead is sending the task back.")


class Asked(Views):
    """An open ask in the repository's ledger holds a task: the owner's decision, not a retry."""

    def setUp(self):
        super().setUp()
        done = subprocess.run(["git", "init", "-q", str(self.root)], capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.ledger = self.root.resolve() / ".nthplusio-skills" / "decisions.json"

    def ask(self, name):
        keep_version_7(("submit",), self.ledger)
        done = subprocess.run([sys.executable, "-B", str(DECISIONS), *asked("Which branch?", blocks=[f"demo/{name}"]),
                               "--ledger", str(self.ledger)],
                              capture_output=True, text=True, env=self.env, cwd=tempfile.gettempdir())
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_held_task_needs_the_owner_and_a_free_one_is_ready(self):
        self.start(task("a"), task("b"))
        self.ask("b")
        self.ok("status")
        self.assertEqual((self.work("b")["state"], self.work("a")["state"]), ("needs_decision", "ready"))
        self.assertIn("The owner rules in the decisions ledger", self.rows()["b"]["next_action"])


class Acceptance(Views):
    def test_finished_is_not_accepted_until_the_check_passes_and_the_work_is_integrated(self):
        self.start(task("build"), task("check", "verifier", verifies="build"), authority=CLOSES)
        self.dispatch("build", *SHARED)
        self.finish("build")
        build = self.rows()["build"]
        self.assertEqual((build["worker"]["state"], build["work"]["state"]), ("complete", "awaiting_acceptance"))
        self.assertIn("independent check", build["work"]["summary"])
        self.assertIn("not accepted yet", build["worker"]["activity"])
        self.dispatch("check", *SHARED)
        self.finish("check")
        build = self.rows()["build"]
        self.assertEqual(build["work"]["state"], "awaiting_acceptance")  # checked, but not yet in the result
        self.assertIn("merges it", build["next_action"])
        self.assertNotIn("not accepted", build["worker"]["activity"])
        self.integrate("build")
        self.assertEqual(self.work("build")["state"], "delivered")

    def test_a_failed_check_sends_the_work_back_whatever_the_worker_claimed(self):
        self.start(task("build"), task("check", "verifier", verifies="build"))
        self.dispatch("build")
        self.finish("build")
        self.dispatch("check")
        self.finish("check", "## Verification\nverifier-failed\n")
        work = self.work("build")
        self.assertEqual(work["state"], "waiting")
        self.assertIn("independent check found", work["summary"])
        self.assertIn("attempt 2 of 2 is next", work["reason"])


class Schema(Views):
    settings = {"limits": {"concurrent": 10, "dispatches": 20, "task_hours": 1}, "retry": {"rounds": 1}}

    @unittest.skipUnless(RENDERER.exists(), "the dashboard skill is not installed beside this one")
    def test_every_state_still_renders_with_the_dashboard_skill(self):
        self.start(task("fresh"), task("old"), task("idle"), task("part"), task("done"),
                   task("late", dependsOn=["fresh"]), task("check", "verifier", verifies="done"),
                   summary="Demo run", authority=CLOSES)
        for name in ("fresh", "old", "idle"):
            self.dispatch(name)
        self.edit_state(lambda s: [r.update(startedAt=ago(45)) for r in s["tasks"] if r["name"] == "old"])
        self.ok("inspect", "--task", "idle", "--state", "blocked", "--note", "waits on a dialog")
        self.dispatch("part")
        self.finish("part", "## Status\npartial\n")
        self.dispatch("done")
        self.finish("done")
        self.ok("status", "--link-prefix", "https://example.org/threads")
        record = self.status()
        self.assertEqual(sorted(record),
                         ["goal", "history", "notice", "presentation", "run_id", "schema_version", "tasks", "title", "updated_at"])
        self.assertIn("Result: not-accepted", record["notice"])
        page = self.root / "page.html"
        done = subprocess.run([sys.executable, "-B", str(RENDERER), str(self.workspace / "status.json"), str(page)],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("Demo run", page.read_text())


if __name__ == "__main__":
    unittest.main()
