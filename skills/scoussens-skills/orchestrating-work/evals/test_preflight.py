"""Replay the launch boundary in fresh processes on copies of one set of records.

Baseline 3a5537a, one slot, watchdog off. next exited 0; acceptance was not-accepted. A seated
dates task with an empty inventory was reservable at +1 and +15 minutes, refused at +15 min 1 ms
or with a partial page. A single adopted idle worker permitted reuse only. Unseated a needed no
inventory. All returned continue (exit 1, canEndTurn false), no wake. Seated resume owed evidence
and review, plus closure and approval for the adopted worker. Unseated resume owed neither.

Three false positives in launchable change deliberately: matching attempt title, unseated drift
and an unseated sibling's reservation. In all three reserve already refused. Review and wake
projections can now point at the repair instead of the impossible launch.
"""

from datetime import datetime, timedelta
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from test_acceptance import GoalRuns, WORKER
from test_lifecycle import lc
from test_run import SCRIPT, task


CLOCK = """
import datetime, runpy, sys
instant = datetime.datetime.fromisoformat(sys.argv.pop(1))
class Clock(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return instant.astimezone(tz)
datetime.datetime = Clock
sys.argv.pop(0)
runpy.run_path(sys.argv[0], run_name='__main__')
"""


class Preflight(GoalRuns):
    settings = {"limits": {"concurrent": 2, "hours": 1}}

    def command(self, at, *args):
        done = subprocess.run([sys.executable, "-B", "-c", CLOCK, at.isoformat(), SCRIPT, *args],
                              env=self.env, capture_output=True, text=True)
        self.assertIn(done.returncode, (0, 1), done.stderr)
        self.assertTrue(done.stdout, done.stderr)
        return done.returncode, json.loads(done.stdout), done.stderr

    def parity(self, expected, launches, at=None, reuse=None):
        """Take each alternative alone, restoring the original absolute paths and token each time."""
        at = at or datetime.fromisoformat(self.state()["run"]["startedAt"]) + timedelta(minutes=1)
        code, out, err = self.command(at, "next", self.workspace)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out["launchable"], launches)
        self.assertEqual(out["acceptance"]["state"], "not-accepted")
        self.assertEqual(set(out["preflight"]), set(expected))
        with tempfile.TemporaryDirectory() as tmp:
            original = shutil.copytree(self.root, Path(tmp) / "snapshot")
            store = shutil.copytree(self.briefs.name, Path(tmp) / "store")
            for name, options in out["preflight"].items():
                self.assertEqual(set(options["reuse"]), set(reuse or {}))
                for handle, reason in [(None, options["fresh"]), *options["reuse"].items()]:
                    with self.subTest(task=name, handle=handle):
                        kind = expected[name] if handle is None else reuse[handle][name]
                        self.assertEqual(reason and reason["kind"], kind)
                        rc, result, error = self.command(at, "reserve", self.workspace, "--writer", "lead",
                                                         "--seen", out["token"], "--task", name,
                                                         *(["--reuse", handle] if handle else []))
                        if kind is None:
                            self.assertEqual((rc, result["ok"], result["task"]), (0, True, name))
                            self.assertEqual(self.row(name)["reserved"]["title"], result["title"])
                        else:
                            self.assertEqual((rc, result["reason"]), (1, reason))
                            self.assertEqual(error.strip(), "error: " + reason["message"])
                            self.assertEqual((self.workspace / "state.json").read_bytes(),
                                             (original / ".orchestrate" / self.workspace.name / "state.json").read_bytes())
                    for source, target in ((original, self.root), (store, self.briefs.name)):
                        shutil.rmtree(target)
                        shutil.copytree(source, target)
        return out

    def test_inventory_and_attempt_title_at_the_freshness_boundary(self):
        self.start(self.research)
        self.enter()
        self.parity({"dates": "inventory"}, [])
        page = self.root / "page.json"
        page.write_text("[]")
        self.ok("observe", "--source", "host", "--file", page, "--partial", *self.writer())
        self.parity({"dates": "inventory"}, [])
        title = self.state()["run"]["runId"] + " dates a1"
        self.observe_title(title)
        self.parity({"dates": "matching-title"}, [])
        observed = self.observe_title(title + "0")
        boundary = datetime.fromisoformat(observed["at"]) + timedelta(minutes=15)
        self.parity({"dates": None}, ["dates"], boundary)
        self.parity({"dates": "inventory"}, [], boundary + timedelta(milliseconds=1))

    def observe_title(self, title):
        path = self.root / "listing.json"
        path.write_text(json.dumps([{**WORKER, "handle": "T-existing", "title": title}]))
        return self.ok("observe", "--source", "host", "--file", path, *self.writer())["observation"]

    def test_a_matching_title_after_reservation_does_not_block_dispatch(self):
        self.start(self.research)
        self.enter()
        self.observe()
        brief = self.root / "brief.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        title = self.ok("reserve", "--task", "dates")["title"]
        self.observe_title(title)
        self.parity({"dates": "reserved"}, [])
        self.send_assignment("dates", "T-existing", "--brief", brief, "--route", "transfer", "--collect", "wait")
        self.assertEqual(self.row("dates")["attempts"], 1)

    def test_uncertain_effect_only_holds_its_target(self):
        self.start(self.research, {**self.research, "name": "other"})
        self.enter()
        self.permission("msg-1", "launch", "dates")
        self.ok("grant", "--action", "launch", "--target", "dates", "--principal", "owner", "--authenticated",
                "--source-channel", "owner-direct", "--source-ref", "msg-1", *self.writer())
        operation = self.ok("effect", "--intend", "launch", "--target", "dates", *self.writer())["operation"]
        self.enter()
        self.observe()
        out = self.parity({"dates": "pending-effect", "other": None}, ["other"])
        self.assertEqual(out["preflight"]["dates"]["fresh"]["operation"], operation["id"])

    def test_reuse_in_a_full_pool_and_delivery_in_the_reserved_slot(self):
        self.start(self.research)
        self.enter()
        for handle in ("T-old", "T-busy"):
            self.ok("adopt", "--handle-id", handle, "--note", "Retain the prior finding")
        workers = [{**WORKER, "handle": "T-old", "archived": False, "routes": ["transfer"], "collect": ["wait"]},
                   {**WORKER, "handle": "T-busy", "state": "working"}]
        path = self.root / "inventory.json"
        path.write_text(json.dumps(workers))
        self.ok("observe", "--source", "host", "--file", path, *self.writer())
        self.parity({"dates": "open-workers"}, [], reuse={"T-old": {"dates": None}, "T-busy": {"dates": "reuse"}})
        brief = self.root / "brief.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        self.ok("reserve", "--task", "dates", "--reuse", "T-old")
        args = ("dispatch", "--task", "dates", "--handle-id", "T-old", "--brief", brief, "--route", "transfer",
                "--collect", "wait")
        self.refused(*args)
        self.assertEqual(json.loads(self.last.stdout)["reason"]["kind"], "delivery")
        path.write_text(json.dumps(workers))
        self.ok("observe", "--source", "host", "--file", path, *self.writer())
        send = self.ok(*args, "--prepare")["send"]
        workers[0].update(state="working", delivery={"id": send["id"], "state": "received"})
        path.write_text(json.dumps(workers))
        self.ok("observe", "--source", "host", "--file", path, *self.writer())
        self.ok(*args)
        self.assertEqual(self.ok("next")["capacity"]["used"], 2)

    def test_unseated_drift_with_and_without_an_independent_hold(self):
        self.start(task("a"), task("b"))
        self.quality("freeze").check_returncode()
        for extra in ([], [task("device", acceptance=["Boots"], hold="operator needs hardware")]):
            self.plan(task("a"), task("b"), task("new", acceptance=["Loads"]), *extra)
            self.ok("sync")
            names = ["a", "b", "new"] + [t["name"] for t in extra]
            out = self.parity(dict.fromkeys(names, "quality-drift"), [])
            self.assertEqual(out["ready"], ["a", "b", "new"])
        self.quality("freeze").check_returncode()
        self.parity({"a": None, "b": None, "new": None, "device": "plan-hold"}, ["a", "b"])

    def test_batch_paths_are_not_claims_and_reserved_paths_are(self):
        self.start(task("a"), task("b", pathsAllowed=["packages/a/sub/**"]), task("c"), task("d", dependsOn=["a"]))
        out = self.parity({"a": None, "b": None, "c": None, "d": "dependency"}, ["a", "c"])
        self.assertEqual(out["serialized"], {"b": "a"})
        self.ok("reserve", "--task", "a")
        self.parity({"a": "reserved", "b": "path-conflict", "c": None, "d": "dependency"}, ["c"])
        self.ok("reserve", "--task", "c")
        self.dispatch("a")
        self.dispatch("c")
        self.assertEqual(self.ok("next")["free"], 0)

    def test_sibling_capacity_changes_after_advice_and_before_reserving(self):
        self.start(task("a"), task("b"))
        self.use("sibling")
        self.start(task("s"), rootSlug="sibling")
        self.use("demo")
        self.ok("reserve", "--task", "a")
        token = self.parity({"a": "reserved", "b": None}, ["b"])["token"]
        self.use("sibling")
        self.ok("reserve", "--task", "s")
        self.use("demo")
        self.refused("reserve", "--task", "b", seen=token)
        self.assertEqual(json.loads(self.last.stdout)["reason"]["kind"], "shared-capacity")
        self.parity({"a": "reserved", "b": "shared-capacity"}, [])
        self.dispatch("a")

    def test_hours_expire_at_the_exact_deadline(self):
        self.start(task("a"))
        deadline = datetime.fromisoformat(self.state()["run"]["startedAt"]) + timedelta(hours=1)
        self.parity({"a": None}, ["a"], deadline - timedelta(milliseconds=1))
        self.parity({"a": "hours"}, [], deadline)

    def test_a_launch_ceiling_counts_reuse_but_not_dispatch_of_a_reserved_attempt(self):
        snapshot = {"limits": {"concurrent": 4}, "busy": 1, "holding": ["old"], "elsewhere": 0, "hoursLeft": 1,
                    "pool": {"unreadable": []}, "inventory": None, "launchBudget": {"remaining": 1, "reason": None}}
        self.assertEqual(lc.launch_slots(snapshot), (1, None))
        snapshot["launchBudget"] = {"remaining": 0, "reason": "Owner allowed one start"}
        for handle in (None, "old"):
            self.assertEqual(lc.launch_slots(snapshot, handle),
                             (0, {"kind": "launch-budget", "message": "Owner allowed one start"}))
        self.assertIsNone(lc.launch_slots(snapshot, "new", {"reserved": {"title": "demo a a1"}})[1])
