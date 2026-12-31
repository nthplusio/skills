"""With local-only recovery a finished worker whose changes are integrated can be closed; every other effect still
waits for a store. Run with python3 -B -m unittest discover -s <this directory> -v."""

from pathlib import Path
import json
import tempfile

from test_run import SKILL, Workspace
import test_workspace
import run

AUTHORITY = {"pushBranches": False, "openPullRequest": False, "offLimits": []}
OWNER = ("--principal", "owner", "--source-channel", "owner-direct", "--authenticated")


def research(name, **extra):
    return {"name": name, "type": "worker", "scopedGoal": f"Do {name}", "seat": "mechanical",
            "seatReason": f"{name} is a fixed edit", **extra}


def build(name, **extra):
    return research(name, pathsAllowed=[f"packages/{name}/**"], **extra)


def verify(name, target):
    return {"name": name, "type": "verifier", "seat": "verifier", "seatReason": f"{name} checks {target}",
            "scopedGoal": f"Check {target}", "dependsOn": [target]}


# A worker's branch as a handoff names it when nobody outside its environment has it.
UNPUSHED = "`notes-work at 1234567 (not pushed)`"


class Closing(Workspace):
    settings = {"limits": {"concurrent": 4}}
    enter = test_workspace.Assignment.enter
    quality = test_workspace.Assignment.quality

    def setUp(self):
        super().setUp()
        self.workers = {}

    def open(self, *tasks, **authority):
        self.tasks = tasks
        self.start(*tasks, authority={**AUTHORITY, **authority})
        self.enter()
        self.look()

    def write(self, command, *args, call=None):
        return (call or self.ok)(command, *args, "--writer", "lead", "--seen", self.ok("next")["token"])

    def look(self, *handles, **changed):
        """A complete host listing of every worker so far; changed overrides fields of the named handles."""
        for handle in handles:
            self.workers[handle].update(changed)
        test_workspace.Assignment.observe(self, *self.workers.values())

    def work(self, name, result="finished", branch="(no branch)", checks=None):
        """One seated attempt on T-<name>, from reservation to completion."""
        handle = f"T-{name}"
        model = self.write("reserve", "--task", name)["model"]
        brief = self.root / f"{name}.brief.md"
        brief.write_text(self.quality("brief", "--task", name))
        self.send_assignment(name, handle, "--brief", brief, "--route", "transfer", "--collect", "report")
        self.workers[handle] = {"handle": handle, "model": model, "state": "idle", "archived": False,
                                "uniqueEvidence": []}
        self.look()
        args = ["--task", name, "--attempt", "1", "--handle-id", handle, "--result", result]
        if result == "finished":
            path = self.root / "handoff.md"
            head = f"## Target\n{checks}" if checks else "## Status\nsuccess"
            path.write_text(f"{head}\n## Branch\n{branch}\n## Verification\nunit-test-verified\nFindings: []\n")
            args += ["--handoff", path]
        self.write("complete", *args)
        return handle

    def merge(self, name):
        self.write("integrate", "--task", name, "--in-place")

    def safe(self):
        """The one worker with no store to wait for: its task "done" changed files, now integrated."""
        self.work("done")
        self.merge("done")

    def offered(self):
        self.look()
        report = self.ok("reconcile")
        return ({a["handle"] for a in report["actions"] if a["do"] == "archive"},
                {h["handle"]: h["why"] for h in report["holds"] if "handle" in h})

    def intend(self, handle, call=None):
        return self.write("effect", "--intend", "archive", "--target", handle, call=call)

    def grant(self, action, target, **extra):
        source = f"msg {action} {target}"
        self.permission(source, action, target, **extra)
        flags = [part for key, value in extra.items() for part in (f"--{key}", value)]
        self.write("grant", *OWNER, "--action", action, "--target", target, "--source-ref", source, *flags)

    def scratch_resource(self):
        """A disposable resource the host lists, so only the missing store can hold its deletion."""
        item = {"origin": "created", "owner": "lead", "source": "setup", "environment": "box", "identity": "scratch",
                "generation": "1", "location": "scratch-1", "policy": "disposable", "users": [], "evidence": [],
                "bytes": 1, "present": True, "personal": False, "shared": False, "liveInput": False}
        path = self.root / "resources.json"
        path.write_text(json.dumps({"workers": list(self.workers.values()), "resources": [item]}))
        self.write("observe", "--source", "host", "--file", path)
        return f"{self.ok('next')['runId']}|box|scratch|1"


class Safe(Closing):
    def test_an_integrated_worker_closes_with_no_store(self):
        self.open(build("done"))
        self.safe()
        view = self.ok("next")
        self.assertEqual([(i["agentId"], "storeHold" in i) for i in view["toClose"]], [("T-done", False)])
        self.assertIn("use effect --intend archive", " ".join(view["doNow"]))
        self.assertEqual(self.offered(), ({"T-done"}, {}))
        op = self.intend("T-done")["operation"]["id"]
        self.assertTrue(self.write("effect", "--check", op)["authorized"])
        self.look("T-done", archived=True)
        done = self.write("effect", "--settle", op, "--outcome", "done", "--evidence", "listing")
        self.assertTrue(done["recordedClose"])
        view = self.ok("next")
        self.assertEqual((view["toClose"], view["storage"]["class"]), ([], "local-only"))

    def test_the_stated_reason_holds_on_a_host_that_stops_listing_a_closed_worker(self):
        reference = (SKILL / "references" / "lifecycle.md").read_text(encoding="utf-8")
        exception = next(line for line in reference.splitlines() if line.startswith("**New effects:**"))
        self.assertIn("since the repository keeps that result", exception)
        reason = run.store_hold.__doc__
        self.assertIn("stays in the repository", " ".join(reason.split()))
        self.assertNotIn("host", reason)

    def test_closing_one_worker_leaves_other_effects_waiting_for_a_store(self):
        self.open(build("done"))
        self.safe()
        self.look()
        self.intend("T-done")
        for action, target, extra in (("push", "origin/work", {}), ("open-pr", "work", {}),
                                      ("transfer", "lead", {"recipient": "lead-2"}),
                                      ("delete", self.scratch_resource(), {})):
            self.grant(action, target, **extra)
            why = self.write("effect", "--intend", action, "--target", target, call=self.refused)
            self.assertIn("Hold external effects until a verified durable checkpoint exists", why)
        self.assertEqual(len(self.ok("next")["pendingEffects"]), 1)

    def test_the_advice_to_archive_names_only_the_workers_that_may_close(self):
        self.open(build("done"), research("read"))
        self.safe()
        self.work("read")
        steps = [step for step in self.ok("next")["doNow"] if "effect --intend archive" in step]
        self.assertTrue(steps)
        for step in steps:
            self.assertIn("Retain the evidence of T-done, then", step)
            self.assertIn("Waiting for a store: T-read.", step)


class Held(Closing):
    """Each test closes the safe worker "done" beside the one that fails a condition."""

    def assertHeld(self, handle, reason, safe="T-done"):
        offered, holds = self.offered()
        self.assertEqual(offered, {safe})
        self.assertIn(reason, holds.get(handle) or self.intend(handle, call=self.refused))
        self.assertIn(reason, self.intend(handle, call=self.refused))

    def test_an_attempt_that_did_not_finish(self):
        self.open(build("done"), research("broke"))
        self.safe()
        self.work("broke", result="error")
        self.assertHeld("T-broke", "broke attempt 1 did not finish")
        held = next(i for i in self.ok("next")["toClose"] if i["agentId"] == "T-broke")
        self.assertIn("--store outside the workspace", held["storeHold"])

    def test_a_handoff_that_is_gone(self):
        self.open(build("done"), research("lost"))
        self.safe()
        self.work("lost")
        (self.workspace / self.row("lost")["handoffPath"]).unlink()
        self.assertHeld("T-lost", "recover the missing handoff")

    def test_unique_evidence(self):
        self.open(build("done"), build("notes"))
        self.safe()
        self.work("notes")
        self.merge("notes")
        self.look("T-notes", uniqueEvidence=["draft"])
        self.assertHeld("T-notes", "preserve unique evidence")

    def test_work_that_is_not_integrated(self):
        self.open(build("done"), build("open"))
        self.safe()
        self.work("open")
        self.assertHeld("T-open", "not recorded as integrated")

    def test_unintegrated_work_of_a_task_that_was_replaced_or_removed(self):
        for how in ("replaced", "removed"):
            with self.subTest(how):
                self.setUp()
                self.open(build("done"), build("old"), build("new"))
                self.safe()
                self.work("old")
                kept = [t for t in self.tasks if t["name"] != "old"]
                old = [{**self.tasks[1], "supersededBy": ["new"]}] if how == "replaced" else []
                self.plan(*kept, *old, authority=AUTHORITY)
                self.ok("sync", seen=False)
                self.assertHeld("T-old", "old attempt 1 changed files and is not recorded as integrated")

    def test_a_retained_worker(self):
        self.open(build("done"), build("kept"), research("later"))
        self.safe()
        self.work("kept")
        self.merge("kept")
        self.write("classify", "--handle-id", "T-kept", "--as", "retained", "--note", "questions",
                   "--until", "task:later")
        self.assertHeld("T-kept", "retained until task:later")

    def test_close_workers_false_without_the_owner_agreeing(self):
        self.open(build("done"), build("other"), closeWorkers=False)
        self.safe()
        self.work("other")
        self.merge("other")
        self.grant("archive", "T-done")
        offered, _ = self.offered()
        self.assertEqual(offered, {"T-done"})
        self.assertIn("no authenticated grant allows archive", self.intend("T-other", call=self.refused))

    def test_a_handoff_that_is_a_workers_whole_result(self):
        for who, branch in (("reader", "(no branch)"), ("reader", UNPUSHED),
                            ("verifier", "(no branch)"), ("verifier", UNPUSHED)):
            with self.subTest(who=who, branch=branch):
                self.setUp()
                name = "read" if who == "reader" else "check"
                self.open(build("done"), research(name) if who == "reader" else verify(name, "done"))
                self.safe()
                self.work(name, branch=branch, checks=None if who == "reader" else "done")
                self.assertHeld(f"T-{name}", f"{name} attempt 1 changed no files, so its handoff is its only result")

    def test_a_store_the_environment_names_but_the_lead_has_not_resumed_with(self):
        self.open(build("done"))
        self.safe()
        store = tempfile.TemporaryDirectory()
        self.addCleanup(store.cleanup)
        self.env["ORCHESTRATE_STORE"] = store.name
        offered, holds = self.offered()
        self.assertEqual(offered, set())
        for why in (holds["T-done"], self.intend("T-done", call=self.refused)):
            self.assertIn("ORCHESTRATE_STORE names a store this run does not use yet; run resume", why)
            self.assertIn("Hold external effects until a verified durable checkpoint exists", why)
        self.assertEqual(list(Path(store.name).iterdir()), [])

    def test_an_adopted_worker_even_with_the_owner_agreeing(self):
        self.open(build("done"))
        self.safe()
        self.write("adopt", "--handle-id", "T-old", "--note", "Work retained in the report")
        self.workers["T-old"] = {"handle": "T-old", "state": "idle", "archived": False, "uniqueEvidence": []}
        self.grant("archive", "T-old")
        self.assertHeld("T-old", "no task of this run was dispatched to it")

    def test_a_store_that_is_not_current_holds_a_safe_worker_too(self):
        self.open(build("done"))
        self.safe()
        self.assertEqual(self.offered(), ({"T-done"}, {}))
        store = tempfile.TemporaryDirectory()
        self.addCleanup(store.cleanup)
        self.env["ORCHESTRATE_STORE"] = store.name
        self.enter()
        for checkpoint in Path(store.name).glob("checkpoints/*/*.json"):
            checkpoint.write_text("{")
        offered, holds = self.offered()
        self.assertEqual(offered, set())
        self.assertIn("Hold external effects", holds["T-done"])
