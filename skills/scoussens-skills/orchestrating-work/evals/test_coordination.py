"""Replay the lead's ordinary commands in separate processes, without a host or live goal."""

import json
import shlex
import subprocess
import sys
import unittest

from test_acceptance import GoalRuns, WORKER
from test_continuation import Checkpoint, later
from test_run import AMP_LIKE, SCRIPT, asked, task

sys.path.insert(0, str(SCRIPT.parent))
import coordination  # noqa: E402
import run  # noqa: E402


class WakePolicy(unittest.TestCase):
    def test_every_action_resolves_to_a_boolean_for_this_run(self):
        manual = {"uncollected-command", "ledger-fault", "quality-fault", "queue-fault", "member-fault"}
        eligible = {"freeze", "add-checks", "restore-checks", "observe", "effect", "classify", "reconcile",
                    "reservation", "resend", "lead-task", "stalled-worker", "unverified-worker", "uninspected-worker",
                    "stale-worker", "unverified-wake", "plan-fix", "follow-up", "ruling-follow-up", "link-ruling", "stale-citation", "retained-capacity", "close-worker",
                    "ask-closure", "integrate", "locate", "launch", "reuse", "plan", "reassess", "review-decisions", "present",
                    "evidence", "report", "diagnose", "finding", "legacy-review", "intake", "directive",
                    "confirm-reading"}
        self.assertEqual(set(coordination.WAKES), manual | eligible | {"publication"})
        scope = {"run": "dates", "goal": "reconcile"}
        for op in coordination.WAKES:
            for relevant in (False, True):
                fields = {"relevant": relevant} if op == "publication" else {}
                item = coordination.action(scope, op, "a", "work", "act", [], **fields)
                self.assertIs(item["wakes"], relevant if op == "publication" else op in eligible)


class Entry:
    def entry(self, command, *args):
        result = subprocess.run([sys.executable, "-B", SCRIPT, command, "--root", self.root, "--handle", "lead", *args],
                                capture_output=True, check=True, env=self.env, text=True)
        if command == "resume" and not args:
            self.assertLessEqual(len(result.stdout.encode()), 4096)
        return result.stdout.strip()

    def control(self, kind, source, *args, call=None):
        self.original(source, kind, f"{kind} this goal", release="owner lifts the hold",
                      pauseRef=args[args.index("--pause-ref") + 1] if "--pause-ref" in args else None)
        return (call or self.ok)("record", "--kind", kind, "--source-ref", source, "--principal", "owner",
                                 "--authenticated", "--text", f"{kind} this goal", "--writer", "lead",
                                 "--seen", self.ok("next")["token"], *args)


class Repairs(Entry, GoalRuns):
    settings = {"limits": {"concurrent": 4}}

    def edit(self, hold, missing=(), repaired=(), **extra):
        names = ["alpha", "beta", *missing, *repaired]
        work = [{**self.research, "name": name,
                 "seatReason": self.research["seatReason"] if name == "dates" else f"Resolve conflicting sources for {name}",
                 **({} if name in missing else {"acceptance": [f"Check {name}"]})}
                for name in names]
        if hold:
            work.append({**self.research, "hold": {"party": "Device operator", "release": "supplies a result"}})
        self.plan(*work, {**self.review, "dependsOn": [t["name"] for t in work]}, rootSlug=self.workspace.name,
                  repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"], **extra)
        self.ok("sync", "--watchdog", seen=False)

    def review_plan(self, task="alpha"):
        self.ok("review-decisions", "--impact", "Checked the new sources", "--area", "R1", "research", task)

    def assert_repair(self, kind, hold=True):
        view = self.ok("next")
        report = self.verdict()
        self.assertEqual((report["verdict"], report["canEndTurn"]), ("continue", False), report)
        self.assertEqual(view["launchable"], [])
        action = report["refusals"][0]
        self.assertEqual(action["type"], kind, report)
        self.assertEqual(view["actions"], report["refusals"])
        self.assertEqual(view["actions"], view["goalWide"]["obligations"])
        self.assertEqual(action["do"], view["doNow"][0])
        self.assertNotIn("review-decisions", " ".join(view["doNow"]))
        self.assertNotIn("Wait for the running", " ".join(view["doNow"]))
        self.assertTrue(action["wakes"])
        self.assertTrue(self.entry("leads", "--watchdog"))
        self.ok("status")
        status = json.loads((self.workspace / "status.json").read_text())
        self.assertEqual(status["presentation"]["actions"][0]["id"], action["id"])
        self.assertEqual(status["presentation"]["gates"], view["gates"])
        self.assertIn(action["do"], (self.workspace / "report.md").read_text())
        states = {task["id"]: task["work"]["state"] for task in status["tasks"]}
        self.assertEqual(states["dates"], "blocked" if hold else "cancelled")
        for name in action["scopes"]:
            self.assertEqual(states[name], "blocked", name)
        return action

    def exercise(self, hold):
        self.begin("dates")
        self.enter()
        self.observe()
        self.edit(hold)
        self.review_plan()  # interruption: the early review cannot replace the freeze
        first = self.assert_repair("freeze", hold)
        self.assertEqual(first["scopes"], ["alpha", "beta"])
        card = json.loads(self.entry("resume"))
        self.assertIn(["freeze", "dates/alpha"], card["obligations"]["items"])
        self.observe()
        again = self.assert_repair("freeze", hold)
        self.assertEqual((first["id"], first["inputDigest"]), (again["id"], again["inputDigest"]))
        self.assertEqual(self.quality("freeze").returncode, 0)
        self.assertEqual(self.verdict()["refusals"][0]["type"], "review-decisions")
        self.review_plan()
        self.assertEqual(self.ok("next")["launchable"], ["alpha", "beta"])
        for name in ("alpha", "beta"):
            self.ok("reserve", "--task", name)
        self.assertFalse(self.ok("next")["decisionQueue"]["reviewRequired"])

    def test_two_new_scopes_beside_an_external_gate(self):
        self.exercise(True)

    def test_two_new_scopes_without_a_gate(self):
        self.exercise(False)

    def test_follow_first_actions_to_missing_monitor_with_one_review(self):
        self.harness = "Amp"
        self.discover("Amp", **AMP_LIKE)
        self.ledger = self.root / ".nthplusio-skills" / "decisions.json"
        self.begin("dates")
        self.enter()
        self.observe()
        ident = Checkpoint.decide(self, *asked("Which branch?")).split()[0]
        self.edit(True, decisionIds=[ident])
        seen, steps = set(), []
        for _ in range(10):  # freeze, review, present, two reservations, dispatches and observations, then monitor
            view, report = self.ok("next"), self.verdict()
            self.assertFalse(report["canEndTurn"])
            first = report["refusals"][0]
            self.assertEqual(first, view["actions"][0])
            if first["type"] == "unverified-wake":
                self.assertEqual(report["verdict"], "continue", report)
                self.assertEqual([r["subject"] for r in report["refusals"]], ["monitor"])
                self.assertEqual({w["task"] for w in report["workers"] if w["reports"]}, {"alpha", "beta"})
                self.assertEqual({g["kind"] for g in report["gates"]}, {"external", "owner"})
                break
            key = first["id"], first["inputDigest"]
            self.assertNotIn(key, seen, steps)
            seen.add(key)
            op, subject = first["type"], first["subject"]
            steps.append(op)
            if op == "freeze":
                subprocess.run(shlex.split(first["do"].split("`")[1]), env=self.env, capture_output=True, check=True)
            elif op == "review-decisions":
                self.review_plan()
            elif op == "present":
                self.assertEqual(view["launchable"], ["alpha", "beta"])
                self.assertEqual(subject, ident)
                Checkpoint.decide(self, "card", ident)
                Checkpoint.decide(self, "shown", ident, "--where", "reply 1")
            elif op == "launch":
                brief = self.quality("brief", "--task", subject)
                self.assertEqual(brief.returncode, 0, brief.stderr)
                (self.root / f"{subject}.md").write_text(brief.stdout)
                current = self.ok("next")["actions"][0]
                self.assertEqual(current["id"], first["id"])
                subprocess.run(shlex.split(current["do"].split("`")[1]), env=self.env, capture_output=True, check=True)
            elif op == "reservation":
                self.send_assignment(subject, f"T-{subject}", "--handle-kind", "thread", "--brief", self.root / f"{subject}.md",
                                     "--route", "transfer", "--collect", "report")
                inventory = self.root / "inventory.json"
                inventory.write_text(json.dumps([{**WORKER, "handle": h, "state": "working"} for h in self.handles()]))
                self.ok("observe", "--source", "fake host", "--file", inventory, *self.writer())
            elif op == "uninspected-worker":
                self.ok("inspect", "--task", subject, "--state", "working")
            else:
                self.fail(first)
        else:
            self.fail(f"did not reach the monitor check within the bound: {steps}")
        self.assertEqual(steps[:3], ["freeze", "review-decisions", "present"])
        self.assertEqual(steps.count("review-decisions"), 1)
        self.assertEqual(steps.count("launch"), 2)

    def test_a_returning_lead_observes_the_workers_before_settling_a_reservation(self):
        self.begin("dates")
        self.enter()
        self.observe()
        self.assertEqual(self.quality("freeze").returncode, 0)
        self.review_plan("dates")
        self.ok("reserve", "--task", "dates")
        self.enter()
        view = self.ok("next")
        self.assertEqual([item["type"] for item in view["actions"][:2]], ["observe", "reservation"])
        self.assertEqual(view["doNow"][:2], [item["do"] for item in view["actions"][:2]])

    def test_repair_the_whole_batch_before_freezing(self):
        self.begin("dates")
        self.enter()
        self.observe()
        self.edit(True, ["third", "fourth"])
        self.review_plan()
        action = self.assert_repair("add-checks")
        self.assertEqual(action["scopes"], ["third", "fourth"])
        self.assertIn("sync", action["do"])
        self.assertNotIn("freeze", action["do"])
        self.assertNotEqual(self.quality("freeze").returncode, 0)
        self.edit(True, repaired=action["scopes"])
        self.assertEqual(self.assert_repair("freeze")["scopes"], ["alpha", "beta", "third", "fourth"])
        self.assertEqual(self.quality("freeze").returncode, 0)
        self.ok("reserve", "--task", "beta")  # an independent launch need not wait for a review

    def test_sibling_repair_survives_a_local_hold_and_stays_in_its_goal(self):
        self.research = {**self.research, "hold": {"party": "lab", "release": "provides test data"}}
        goal = self.begin("first")["goal"]
        self.begin("other")
        self.begin("second", goal)
        self.enter()
        for name in ("first", "other", "second"):
            self.use(name)
            self.observe()
            self.ok("review-decisions", "--impact", "Waiting for the lab", "--area", "R1", "research", "dates")
        self.edit(True)
        self.review_plan()
        self.use("first")
        self.assertEqual(self.verdict()["verdict"], "continue")
        self.assertIn("second", self.verdict()["next"]["do"])
        self.use("other")
        self.assertEqual(self.verdict()["verdict"], "blocked")

    def test_unknown_member_preserves_independent_actions_and_blocks_acceptance(self):
        goal = self.begin("first")["goal"]
        self.begin("second", goal)
        self.enter()
        self.observe()
        self.edit(False)
        self.use("first")
        plan = self.workspace / "plan.json"
        plan.write_text(json.dumps({**json.loads(plan.read_text()), "goal": "Not synced yet"}))
        self.use("second")
        view = self.ok("next")
        self.assertFalse(view["goalWide"]["accepted"])
        self.assertEqual([(a["type"], a["run"], a["wakes"]) for a in view["actions"]],
                         [("member-fault", "first", False), ("freeze", "second", True)])
        self.assertEqual(self.verdict()["refusals"], view["actions"])

    def test_pause_preserves_earned_acceptance_and_review(self):
        self.begin("dates")
        before = self.accept()
        self.close()
        self.ok("report")
        self.control("pause", "message-1")
        after = self.ok("next")
        for key in ("goalAccepted", "quality", "decisionQueue"):
            self.assertEqual(after[key], before[key])
        self.assertTrue(after["goalWide"]["accepted"])
        self.assertIn("pause", self.deliver(self.refused))
        report = self.verdict()
        self.assertEqual(report["verdict"], "blocked")
        self.assertIn("owner", report["blocked"]["party"])
        self.assertIn("message-1", report["blocked"]["recovery"])
        self.control("resume", "message-2", "--pause-ref", "message-1")
        self.assertEqual(self.verdict()["verdict"], "complete")

    def test_pause_allows_collection_and_never_spills_into_another_goal(self):
        goal = self.begin("first")["goal"]
        self.begin("other")
        self.begin("second", goal)
        self.enter()
        self.observe()
        brief = self.root / "dates.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        self.ok("reserve", "--task", "dates")
        self.send_assignment("dates", "T-dates", "--brief", brief, "--route", "transfer")
        self.use("first")
        self.observe()
        self.control("pause", "p1")
        self.use("second")
        self.observe()
        view = self.ok("next")
        self.assertEqual(view["pause"]["source"], "p1")
        self.assertFalse(any(item["wakes"] for item in view["actions"]))
        self.assertFalse(view["launchable"])
        self.ok("complete", "--task", "dates", "--attempt", "1", "--handle-id", "T-dates", "--result", "error")
        self.assertEqual(self.verdict()["verdict"], "blocked")
        self.use("other")
        self.observe()
        self.assertEqual(self.ok("next")["launchable"], ["dates"])


class Controls(Entry, Checkpoint):
    def test_fresh_refusals_distinguish_existing_workers_reuse_and_sibling_capacity(self):
        self.start(task("a"))
        recorder = run.Run(self.workspace)
        view = self.ok("next")
        view["launchable"] = []

        def project(kind, reason, reuse=None):
            view["preflight"] = {"a": {"fresh": {"kind": kind, "message": reason}, "reuse": reuse or {}}}
            view.update(coordination.evaluate(recorder.work_snapshot(view, [], [], None, {}), recorder.at))
            view["doNow"] = recorder.do_now(view)
            return coordination.verdict(view), run.status_record(recorder, view)["tasks"][0]

        report, row = project("shared-capacity", "other holds all slots")
        self.assertEqual(report["verdict"], "blocked")
        self.assertIn("other holds all slots", report["blocked"]["condition"])
        self.assertEqual(row["blocker"], "other holds all slots")
        report, row = project("matching-title", "T-old exists")
        self.assertEqual(report["refusals"][0]["type"], "reconcile")
        self.assertEqual(row["blocker"], "T-old exists")
        report, row = project("open-workers", "pool full", {"T-old": None, "T-busy": {"kind": "reuse"}})
        self.assertEqual(report["refusals"][0]["handles"], ["T-old"])
        self.assertIn("--reuse T-old", row["next_action"])
        self.assertIn(row["next_action"], view["doNow"])

    def test_a_pause_and_timeout_do_not_cover_an_uninspected_legacy_worker(self):
        self.start(task("a"))
        self.legacy_wait()
        self.control("pause", "p1")
        report = self.check("--wake", "wait", "--until", later(5), safe=False)
        self.assertFalse(report["canEndTurn"])
        self.assertIn("uninspected-worker", self.kinds_of(report))
        self.assertEqual(report["gates"][0]["kind"], "pause")

    def test_conflicting_or_removed_checks_never_authorize_a_partial_freeze(self):
        self.start(task("a", acceptance=["original"]), task("b", acceptance=["kept"]))
        freeze = [sys.executable, "-B", SCRIPT.with_name("quality.py"), "freeze", self.workspace, "--writer", "lead"]
        subprocess.run(freeze, env=self.env, capture_output=True, check=True)
        record = self.workspace / "quality.json"
        original = record.read_bytes()
        self.plan(task("a", acceptance=["changed"]), task("c", acceptance=["new"]))
        self.ok("sync", seen=False)
        issues = self.ok("next")["quality"]["issues"]
        self.assertEqual([i["kind"] for i in issues], ["conflict", "removed", "additive"])
        self.assertEqual(subprocess.run(freeze, env=self.env, capture_output=True).returncode, 1)
        self.assertEqual(record.read_bytes(), original)
        actions = self.check(safe=False)["refusals"]
        self.assertEqual([a["subject"] for a in actions if a["type"] == "restore-checks"], ["a", "b"])
        ident = self.ask("a")
        self.assertEqual(self.check(safe=False)["refusals"][0]["type"], "review-decisions")
        self.ok("review-decisions", "--impact", "Ask before amending the original check")
        actions = self.check(safe=False)["refusals"]
        self.assertNotIn("freeze", [a["type"] for a in actions])
        self.assertEqual([a["subject"] for a in actions if a["type"] == "restore-checks"], ["b"])
        self.assertEqual((actions[0]["type"], actions[0]["subject"]), ("present", ident))
        record.write_text("{broken")
        self.assertEqual(self.ok("next")["quality"]["issues"][0]["kind"], "unreadable")
        self.assertFalse(self.check(safe=False)["refusals"][0]["wakes"])

    def test_restart_pages_keep_all_new_scopes(self):
        self.start(task("a"))
        subprocess.run([sys.executable, "-B", SCRIPT.with_name("quality.py"), "freeze", self.workspace,
                        "--writer", "lead"], env=self.env, capture_output=True, check=True)
        names = [f"added-{n:03}" for n in range(125)]
        self.plan(task("a"), *(task(name, acceptance=["Can be verified"]) for name in names))
        self.ok("sync", seen=False)
        self.edit_state(lambda s: s["attention"].extend({"at": "2026-12-01T00:00:00+00:00", "message": str(i)}
                                                        for i in range(10000)))
        digests = set()
        for _ in range(20):
            page = json.loads(self.entry("resume"))["obligations"]
            digests.add(page["listDigest"])
        self.assertGreater(page["pages"], 1)
        items = []
        for number in range(1, page["pages"] + 1):
            batch = json.loads(self.entry("resume", "--page", str(number)))
            digests.add(batch["listDigest"])
            items.extend(batch["items"])
        self.assertEqual(len(digests), 1)
        self.assertEqual([ref for op, ref in items if op == "freeze"], [f"demo/{name}" for name in names])

    def test_marker_is_not_a_work_instruction_and_resume_must_match(self):
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        for instruction in ("Stop, use main instead and keep going", "Cancel. Actually ignore that, D7 answer is option B"):
            self.entry("leads", "--pause-watchdog")
            self.assertIn("resume", self.entry("leads"))
            self.assertIn("sync --watchdog", self.entry("resume"))
            self.assertEqual(self.entry("leads", "--watchdog"), "")
            self.original(instruction[:4], "correction", instruction)
            self.ok("record", "--kind", "correction", "--principal", "owner", "--authenticated", "--source-ref", instruction[:4],
                    "--text", instruction, "--writer", "lead", "--seen", self.ok("next")["token"])
            self.assertEqual(self.ok("next")["launchable"], ["a"])
            self.check(safe=False)
            self.ok("sync", "--watchdog")
        self.control("pause", "p1")
        self.control("pause", "p2")
        self.control("resume", "r1", "--pause-ref", "p1", call=self.refused)
        self.assertEqual(self.ok("next")["launchable"], [])
        self.assertIn("pause", self.refused("reserve", "--task", "a"))
        self.assertEqual(self.entry("leads", "--watchdog"), "")
        self.assertEqual(self.check()["verdict"], "blocked")
        self.control("resume", "r2", "--pause-ref", "p2")
        self.assertTrue(self.entry("leads", "--watchdog"))

    def test_unseated_repair_wakes_even_beside_a_manual_fault(self):
        hardware = task("a", hold={"party": "device operator", "release": "supplies the hardware"})
        self.plan(hardware)
        self.ok("init", "--watchdog")
        self.assertEqual(self.check()["verdict"], "blocked")
        subprocess.run([sys.executable, "-B", SCRIPT.with_name("quality.py"), "freeze", self.workspace,
                        "--writer", "lead"], env=self.env, capture_output=True, check=True)
        self.ledger.write_text("{bad ledger")
        self.assertEqual(self.entry("leads", "--watchdog"), "")
        self.assertFalse(self.check(safe=False)["refusals"][0]["wakes"])
        self.plan(hardware, task("b", acceptance=["b works"]))
        self.ok("sync", seen=False)
        self.assertEqual(self.ok("next")["launchable"], [])
        actions = self.check(safe=False)["refusals"]
        self.assertEqual({a["type"] for a in actions if a["wakes"]}, {"freeze"})
        self.assertTrue(self.entry("leads", "--watchdog"))
        self.ok("sync", "--no-watchdog")
        self.assertEqual(self.entry("leads", "--watchdog"), "")
