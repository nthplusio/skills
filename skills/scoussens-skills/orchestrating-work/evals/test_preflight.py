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
import test_continuation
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
if sys.pycache_prefix:
    from importlib.machinery import SourceFileLoader
    script = sys.argv[0]
    loader = SourceFileLoader('__main__', script)
    exec(loader.get_code('__main__'), dict(__name__='__main__', __file__=script, __loader__=loader))
else:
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

            def restore():
                for source, target in ((original, self.root), (store, self.briefs.name)):
                    shutil.rmtree(target)
                    shutil.copytree(source, target)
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
                    restore()
                # A granted launch effect refuses a new reservation for the same reason, and then records no intent.
                # It can still use a slot already reserved, and repeating an open intent returns the first one.
                if (not (self.workspace / "lifecycle.json").exists() or self.row(name)["reserved"]
                        or options["fresh"] and options["fresh"]["kind"] == "pending-effect"):
                    continue
                with self.subTest(task=name, effect="launch"):
                    self.permission("allow-launch", "launch", name)
                    write = ("--writer", "lead", "--seen")
                    rc, _, error = self.command(at, "grant", self.workspace, "--action", "launch", "--target", name,
                                                "--principal", "owner", "--authenticated", "--source-channel",
                                                "owner-direct", "--source-ref", "allow-launch", *write, out["token"])
                    self.assertEqual((rc, error), (0, ""))
                    token = self.command(at, "next", self.workspace)[1]["token"]
                    before = (self.workspace / "lifecycle.json").read_bytes()
                    rc, result, error = self.command(at, "effect", self.workspace, "--intend", "launch",
                                                     "--target", name, *write, token)
                    if options["fresh"] is None:
                        self.assertEqual((rc, result["operation"]["target"]), (0, name))
                    else:
                        self.assertEqual((rc, result["reason"]), (1, options["fresh"]))
                        self.assertEqual((self.workspace / "lifecycle.json").read_bytes(), before)
                restore()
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
        self.send_assignment("dates", "T-existing", "--brief", brief, "--route", "transfer", "--collect", "report")
        self.assertEqual(self.row("dates")["attempts"], 1)

    def test_uncertain_effect_only_holds_its_target(self):
        self.start(self.research, {**self.research, "name": "other", "seatReason": "Resolve conflicting sources for other"})
        self.enter()
        self.permission("msg-1", "launch", "dates")
        self.ok("grant", "--action", "launch", "--target", "dates", "--principal", "owner", "--authenticated",
                "--source-channel", "owner-direct", "--source-ref", "msg-1", *self.writer())
        self.observe()
        operation = self.ok("effect", "--intend", "launch", "--target", "dates", *self.writer())["operation"]
        self.enter()
        self.observe()
        out = self.parity({"dates": "pending-effect", "other": None}, ["other"])
        self.assertEqual(out["preflight"]["dates"]["fresh"]["operation"], operation["id"])

    def test_a_wait_only_handle_cannot_take_a_reuse_reservation(self):
        self.start(self.research)
        self.enter()
        self.ok("adopt", "--handle-id", "T-old", "--note", "Retain the prior finding")
        worker = {**WORKER, "handle": "T-old", "archived": False, "routes": ["transfer"], "collect": ["wait"]}
        path = self.root / "inventory.json"
        path.write_text(json.dumps([worker]))
        self.ok("observe", "--source", "host", "--file", path, *self.writer())
        self.parity({"dates": None}, ["dates"], reuse={"T-old": {"dates": "worker-fit"}})

    def test_reuse_in_a_full_pool_and_delivery_in_the_reserved_slot(self):
        self.start(self.research)
        self.enter()
        for handle in ("T-old", "T-busy"):
            self.ok("adopt", "--handle-id", handle, "--note", "Retain the prior finding")
        workers = [{**WORKER, "handle": "T-old", "archived": False, "routes": ["transfer"], "collect": ["report"]},
                   {**WORKER, "handle": "T-busy", "state": "working"}]
        path = self.root / "inventory.json"
        path.write_text(json.dumps(workers))
        self.ok("observe", "--source", "host", "--file", path, *self.writer())
        self.parity({"dates": "open-workers"}, [], reuse={"T-old": {"dates": None}, "T-busy": {"dates": "reuse"}})
        brief = self.root / "brief.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        self.ok("reserve", "--task", "dates", "--reuse", "T-old")
        args = ("dispatch", "--task", "dates", "--handle-id", "T-old", "--brief", brief, "--route", "transfer",
                "--collect", "report")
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

    def test_sibling_path_claim_survives_dispatch_and_is_not_hidden_by_the_same_task_name(self):
        self.start(task("write", pathsAllowed=["reports/**"], pathsForbidden=["reports/raw/**"]))
        self.use("second")
        self.start(task("write", pathsAllowed=["reports/dates.md"]), task("raw", pathsAllowed=["reports/raw/**"]),
                   rootSlug="second")
        token = self.ok("next")["token"]
        self.use("demo")
        self.ok("reserve", "--task", "write")
        self.use("second")
        self.assertIn("demo/write", self.refused("reserve", "--task", "write", seen=token))
        self.assertEqual(json.loads(self.last.stdout)["reason"]["kind"], "path-conflict")
        self.use("demo")
        self.dispatch("write", "--route", "shared")
        self.use("second")
        view = self.parity({"write": "path-conflict", "raw": None}, ["raw"])
        self.assertEqual(view["serialized"], {"write": "demo/write"})
        self.refused("dispatch", "--task", "write", "--handle-id", "T-second", "--route", "shared")
        self.assertEqual(json.loads(self.last.stdout)["reason"]["task"], "demo/write")
        self.assertEqual(self.row("write")["attempts"], 0)
        result = self.ok("dispatch", "--task", "write", "--handle-id", "T-second", "--route", "transfer")
        self.assertIn("separate checkouts", result["warnings"][0])

    def test_recording_an_early_shared_start_keeps_the_paths_it_was_given(self):
        run = self.start(task("write", pathsAllowed=["reports/**"]))
        self.ok("reconcile", "--entry", "--writer", "lead")
        self.plan(task("write", pathsAllowed=["notes/**"]))
        self.ok("sync", seen=False)
        listing = self.root / "listing.json"
        listing.write_text(json.dumps([{"handle": "T-write", "title": run["runId"] + " write a1",
                                        "state": "working", "archived": False}]))
        self.ok("observe", "--source", "host", "--file", listing, *self.writer())
        self.ok("reserve", "--task", "write", "--reuse", "T-write")
        self.dispatch("write", "--route", "shared")
        self.use("second")
        self.start(task("report", pathsAllowed=["reports/day.md"]), task("note", pathsAllowed=["notes/day.md"]),
                   rootSlug="second")
        self.parity({"report": "path-conflict", "note": None}, ["note"])

    def test_shared_dispatch_rechecks_its_reserved_paths_after_a_replan(self):
        self.start(task("first", pathsAllowed=["reports/**"]))
        self.dispatch("first", "--route", "shared")
        self.use("second")
        self.start(task("second", pathsAllowed=["notes/**"]), rootSlug="second")
        self.ok("reserve", "--task", "second")
        self.plan(task("second", pathsAllowed=["reports/current.md"]), rootSlug="second")
        self.ok("sync", seen=False)
        self.assertIn("demo/first", self.refused("dispatch", "--task", "second", "--handle-id", "T-second",
                                                 "--route", "shared"))
        self.assertIsNotNone(self.row("second")["reserved"])
        self.use("demo")
        self.finish("first")
        self.use("second")
        self.dispatch("second", "--route", "shared")
        self.assertEqual(self.row("second")["attempts"], 1)

    def test_isolated_sibling_does_not_own_the_shared_checkout(self):
        self.start(task("one", pathsAllowed=["reports/**"]))
        self.dispatch("one", "--route", "transfer")
        self.use("second")
        self.start(task("two", pathsAllowed=["reports/**"]), rootSlug="second")
        self.assertEqual(self.ok("next")["overlaps"], {"two": "demo/one"})
        self.ok("reserve", "--task", "two")
        self.assertIn("separate checkouts", self.dispatch("two", "--route", "shared")["warnings"][0])

    def test_hours_expire_at_the_exact_deadline(self):
        self.start(task("a"))
        deadline = datetime.fromisoformat(self.state()["run"]["startedAt"]) + timedelta(hours=1)
        self.parity({"a": None}, ["a"], deadline - timedelta(milliseconds=1))
        self.parity({"a": "hours"}, [], deadline)

    def test_a_launch_ceiling_counts_reuse_but_not_dispatch_of_a_reserved_attempt(self):
        self.start(self.research, {**self.research, "name": "other", "seatReason": "Resolve conflicting sources for other"})
        self.enter()
        self.ok("adopt", "--handle-id", "T-old", "--note", "Retain the prior finding")
        self.ledger = self.root / ".nthplusio-skills/decisions.json"
        test_continuation.Checkpoint.decide(self, "import", "--kind", "ask", "--question", "Launch ceiling?",
                                            "--where", "owner-1", "--at", "2026-01-01T12:00:00Z", "--ruling", "One start")
        self.link_answer("D1", "budget", ceiling=1)
        self.ok("budget", "--decision", "D1", "--ceiling", 1, *self.writer())
        worker = {**WORKER, "handle": "T-old", "archived": False, "routes": ["transfer"], "collect": ["report"]}
        listing = self.root / "workers.json"
        listing.write_text(json.dumps([worker]))
        self.ok("observe", "--source", "host", "--file", listing, *self.writer())
        self.assertEqual(self.ok("next")["free"], 1)
        brief = self.root / "work.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        title = self.ok("reserve", "--task", "dates")["title"]
        for route in ([], ["--reuse", "T-old"]):
            self.assertIn("ceiling", self.refused("reserve", "--task", "other", *route))
        listing.write_text(json.dumps([worker, {**worker, "handle": "T-new", "title": title}]))
        self.ok("observe", "--source", "host", "--file", listing, *self.writer())
        self.ok("dispatch", "--task", "dates", "--handle-id", "T-new", "--brief", brief, "--route", "transfer",
                "--collect", "report", "--prepare")
