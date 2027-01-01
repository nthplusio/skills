"""Run with python3 -B -m unittest discover -s <this directory> -v."""

from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

SKILL = Path(__file__).resolve().parent.parent
SCRIPT = SKILL / "scripts" / "run.py"
sys.path.append(str(SKILL / "scripts"))
import decisions  # noqa: E402
import goal as goal_file  # noqa: E402
# These commands do not consult the workspace until they parse sys.argv.
FORK_COMMANDS = ("run.py", "quality.py", "decisions.py", "recover.py", "intake.py")
CURRENT_SCHEMA = 11
RENDERER = SKILL.parent / "dashboard" / "scripts" / "render_dashboard.py"
SONNET, OPUS = "anthropic/claude-sonnet-5-5", "anthropic/claude-opus-5-5"
# Seats pinned to one version each, so a test can name the model it expects. test_models.py covers families.
PINNED = {"lead": f"{OPUS}@high", "lead_hard": "anthropic/claude-fable-5-2@high", "general": f"{SONNET}@high",
          "judgment": f"{OPUS}@medium", "mechanical": "anthropic/claude-haiku-5-5@medium", "verifier": f"{OPUS}@medium",
          "sublead": f"{OPUS}@high", "step_up": f"{OPUS}@high"}
# The same pins under the seat names an older recorder reads, for a run it started.
OLD_NAMES = {"worker": PINNED["general"], "worker_judgment": PINNED["judgment"], "worker_mechanical": PINNED["mechanical"]}
PASS = "## Status\nsuccess\n## Branch\n`feature/actual`\n## Verification\nunit-test-verified\nFindings: []\n"
DEFECT = {"id": "failure", "claim": "result is incomplete", "evidence": "expected two rows, saw one",
          "role": "worker", "criteria": ["R1"], "severity": "defect",
          "result": {"kind": "revision", "of": "run", "ref": "a" * 40}}



def pinned(seats):
    """The seats a test names, and a pinned version for each one it leaves out under its new and old name."""
    old = {"general": "worker", "judgment": "worker_judgment", "mechanical": "worker_mechanical"}
    return {**{seat: model for seat, model in PINNED.items() if old.get(seat) not in seats}, **seats}


def token(workspace):
    """The token next prints for a workspace as it is now. The Guard tests check it against next itself."""
    digest = hashlib.sha256()
    for name in ("state.json", "plan.json"):
        path = Path(workspace) / name
        digest.update(path.read_bytes() if path.exists() else b"")
        digest.update(b"\0")
    for name in ("lifecycle.json", "quality.json"):
        path = Path(workspace) / name
        if path.exists():
            digest.update(path.read_bytes() + b"\0")
    # The repository's decision ledger counts once there is one. The scratch root is the run's root; a workspace
    # decisions.json is not read, so it never counts.
    root = Path(workspace).parent.parent
    ledger = root / ".nthplusio-skills" / "decisions.json"
    if (root / ".git").exists() and ledger.exists():
        for file in decisions.ledger_files(ledger):
            digest.update((b"" if file == ledger else file.name.encode() + b"\0") + file.read_bytes() + b"\0")
    return digest.hexdigest()[:10]


def ago(minutes):
    """A moment that many minutes before now, as the recorder writes one."""
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="milliseconds")


def task(name, kind="worker", **extra):
    base = {"name": name, "type": kind, "scopedGoal": f"Do {name}", "model": f"{SONNET}@high"}
    if kind == "worker":
        base["pathsAllowed"] = [f"packages/{name}/**"]
    return {**base, **extra}


WRITES = ("init", "sync", "dispatch", "complete", "integrate", "note", "reserve", "release", "takeover", "close",
          "inspect", "adopt", "review-decisions", "reassess")
# What every brief of a task holds for the recorder to take it: the handoff headings it reads, then the task and the lead.
BRIEF = "## Status\n## Branch\n## Verification\n## Target\nYou are a worker in this run. Your task is {task}. The lead is {writer}.\n"


def review_flags(queue, impact):
    flags = []
    for item in queue.get("changes", []):
        flags.extend(("--change", item["id"], item["digest"], "revise", f"{item['id']} basis: {impact}"))
    for key in queue.get("reconsider", []):
        flags.extend(("--reconsider", key, "retain", f"{key} remains valid: {impact}"))
    return flags


def approve(folder, plan):
    """Write the approved goal file that a new run of this plan needs."""
    owner = {"title": "Ship it", "kind": "delivery", "request": {"text": plan.get("goal"), "where": "message 1"},
             "story": "Someone uses it.", "finish": "Merged", "excludes": [], "inputs": [], "stopRules": ["Two approaches failed"],
             "criteria": [{"text": text, "proof": "Try it", "evidence": "tested", "basis": "assumed"} for text in plan.get("acceptanceCriteria") or []],
             "open": [{"topic": topic, "harmless": "No check depends on it"} for topic in plan.get("decisionAreas") or []],
             "schemaVersion": 1}
    owner["shown"] = {"code": goal_file.code(owner), "at": ago(1)}
    owner["approval"] = {"words": goal_file.approval_line(owner), "where": "message 2", "at": ago(0)}
    (Path(folder) / "goal.json").write_text(json.dumps(owner))


class Workspace(unittest.TestCase):
    """A scratch repository root with its own settings, and a run workspace inside it."""

    settings = {}
    harness = None
    reads_approval = False
    cwd = None  # where commands run; None runs them where the suite runs

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.briefs = tempfile.TemporaryDirectory()
        self.addCleanup(self.briefs.cleanup)
        self.workspace = self.root / ".orchestrate" / "demo"
        self.workspace.mkdir(parents=True)
        config = self.root / ".nthplusio-skills" / "config.json"
        config.parent.mkdir()
        config.write_text(json.dumps({"schema_version": 1, "sections": {
            "orchestrate": {**self.settings, "seats": pinned(self.settings.get("seats", {}))}, "decisions": {"publication": "file"}}}))
        # A personal settings file on this machine must not change the result.
        # Nor must the Git variables of a hook this suite runs under: they would point at another repository.
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
                    "NTHPLUSIO_SKILLS_CONFIG": str(self.root / "no-personal.json")}
        self.host_file = Path(self.briefs.name) / "host.json"
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)

    def original(self, source, kind, words, *, conversation="lead", author="owner", part="1",
                 at="2026-01-01T10:00:00+00:00", observed_at=None, scope="goal", revision="v1", **permission):
        goal = json.loads((self.workspace / "parent.json").read_text())["goal"]
        lead = json.loads((self.workspace.parent / "leads/lead.json").read_text())
        host = json.loads(self.host_file.read_text()) if self.host_file.exists() else {
            "host": "fixture", "lead": "lead", "lineage": lead["lineage"], "ownershipRevision": 1,
            "owners": {}, "messages": []}
        host["owners"][goal] = ["owner"]
        message = next((m for m in host["messages"] if (m["id"], m["conversation"]) == (source, conversation)), None)
        if not message:
            message = {"conversation": conversation, "id": source, "parts": {}}
            host["messages"].append(message)
        message.update(author=author, text=words, at=at, observedAt=observed_at or ago(0), revision=revision)
        message["parts"][part] = {"kind": kind, "goal": goal, "scope": scope, **permission}
        self.host_file.write_text(json.dumps(host))
        return host

    def permission(self, source, action, target, effect="allow", **extra):
        self.original(source, "grant", f"{effect} {action} on {target}", action=action, target=target,
                      effect=effect, **extra)

    def delivery(self, claim, state="delivered", **extra):
        host = json.loads(self.host_file.read_text()) if self.host_file.exists() else self.original("hello", "status", "Hi")
        deliveries = host.setdefault("deliveries", [])
        receipt = {"id": f"receipt-{len(deliveries)}", "claim": claim["id"], "card": claim["card"],
                   "to": claim["destination"], "where": "reply 3", "at": ago(0), "state": state, **extra}
        deliveries.append(receipt)
        self.host_file.write_text(json.dumps(host))
        return receipt["id"]

    def link_answer(self, decision, purpose="amend", **permission):
        ledger = decisions.load(self.root / ".nthplusio-skills/decisions.json")
        ruling = next(e["ruling"] for e in ledger["entries"] if e["id"] == decision)
        self.original(ruling["where"], "ruling", ruling["text"], at=ruling["at"], purpose=purpose, **permission)
        self.ok("link-ruling", "--decision", decision, "--purpose", purpose, "--principal", "owner",
                "--source-ref", ruling["where"], "--writer", "lead", "--seen", self.ok("next")["token"])

    def plan(self, *tasks, **top):
        plan = {"goal": "Ship it", "rootSlug": "demo", "baseBranch": "main",
                "repoUrl": "https://github.com/example/repo", "acceptanceCriteria": ["it works"],
                "authority": {"pushBranches": False, "openPullRequest": False, "offLimits": [], "closeWorkers": False},
                "tasks": list(tasks), **top}
        # authority=None writes a plan with no authority at all.
        (self.workspace / "plan.json").write_text(json.dumps({k: v for k, v in plan.items() if v is not None}))
        approve(self.workspace, plan)

    def run_cli(self, command, *args, writer="lead", seen=True, brief=True):
        """seen=True passes the current token to a writing command, as a lead that just ran next would;
        seen=False leaves it out, and a string passes that string."""
        argv = [sys.executable, "-B", str(SCRIPT), command, str(self.workspace), *map(str, args)]
        if command == "dispatch" and brief and "--brief" not in args and "--task" in args:
            # As a lead that sent a full brief would: most tests are about something else.
            argv += ["--brief", str(self.brief(args[args.index("--task") + 1], writer))]
        if seen is True and command in WRITES and command != "init" and (
                (self.workspace / "lifecycle.json").exists() or self.host_file.exists()):
            seen = self.ok("next")["token"]
        if command in WRITES:
            argv += ["--writer", writer]
            if seen is not False and command != "init":
                argv += ["--seen", token(self.workspace) if seen is True else seen]
        if command in ("init", "check", "sync"):
            argv += ["--root", str(self.root)]
        if command == "init" and self.harness:
            argv += ["--harness", self.harness]
        env = self.env
        if command == "init" and not self.reads_approval:  # test_goal_gate.py covers reading the owner's own reply
            env = {k: v for k, v in env.items() if k not in ("AMP_CURRENT_THREAD_ID", "CLAUDE_CODE_SESSION_ID")}
        self.last = subprocess.run(argv, capture_output=True, text=True, env=env, cwd=self.cwd)
        return self.last

    def brief(self, name, writer="lead", text=BRIEF):
        """A file holding a brief for the task, outside the repository, where no receipt sees it."""
        path = Path(self.briefs.name) / f"{name}.md"
        path.write_text(text.format(task=name, writer=writer))
        return path

    def ok(self, command, *args, **kwargs):
        if command == "review-decisions" and "--change" not in args:
            view = self.ok("next")
            args = (*args, *review_flags(view["decisionQueue"], args[args.index("--impact") + 1]))
            kwargs.setdefault("seen", view["token"])
        done = self.run_cli(command, *args, **kwargs)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def refused(self, command, *args, **kwargs):
        done = self.run_cli(command, *args, **kwargs)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertTrue(done.stderr.startswith("error: "), done.stderr)
        return done.stderr

    def start(self, *tasks, **top):
        self.plan(*tasks, **top)
        return self.ok("init")

    def dispatch(self, name, *args):
        return self.ok("dispatch", "--task", name, "--handle-id", f"T-{name}", *args)

    def send_assignment(self, name, handle, *args):
        """Fake the two host observations either side of a seated assignment."""
        row = self.row(name)
        model = row["reserved"]["assignment"]["model"]
        worker = {"handle": handle, "title": row["reserved"]["title"], "state": "idle", "archived": False,
                  "model": model, "routes": ["transfer"], "collect": ["wait", "report"]}
        others = [{"handle": r["agentId"], "model": r["model"], "state": "idle", "archived": False}
                  for r in self.state()["tasks"] if r["agentId"] and r["agentId"] != handle]
        path = self.root / "delivery.json"
        def observe():
            path.write_text(json.dumps([worker, *others]))
            self.ok("observe", "--source", "host", "--file", path, "--writer", "lead", "--seen", self.ok("next")["token"])
        observe()
        call = ("dispatch", "--task", name, "--handle-id", handle, *args)
        send = self.ok(*call, "--prepare")["send"]
        worker.update(state="working", delivery={"id": send["id"], "state": "received"})
        observe()
        return self.ok(*call)

    def finish(self, name, body=PASS, result="finished"):
        handoff = self.root / "handoff.md"
        if "Findings:" not in body:
            reports = [DEFECT] if "\nverifier-failed\n" in body else []
            body += f"\nFindings: {json.dumps(reports)}\n"
        handoff.write_text(body)
        return self.ok("complete", "--task", name, "--result", result, "--handoff", handoff)

    def row(self, name):
        return next(r for r in self.state()["tasks"] if r["name"] == name)

    def state(self):
        return json.loads((self.workspace / "state.json").read_text())

    def edit_state(self, change):
        """Stand in for a hand edit or a file cut short: change state.json behind the script's back."""
        state = self.state()
        change(state)
        (self.workspace / "state.json").write_text(json.dumps(state))

    def integrate(self, name, *how):
        return self.ok("integrate", "--task", name, *(how or ("--in-place",)))

    def discover(self, harness, delegate=(), helper=()):
        """Save agent kinds the way harness-discovery does, in the repository's own state."""
        saved = {"schema_version": 2, "harnesses": {harness: {"terms": {"delegate": list(delegate), "helper": list(helper)}}}}
        (self.root / ".nthplusio-skills" / "discovery.json").write_text(json.dumps(saved))


class FlagsAreNotValues(unittest.TestCase):
    def test_an_option_of_several_values_never_takes_the_flag_that_follows(self):
        """Some Python versions hand such an option the flag after its earlier values, which would then be saved."""
        for script, command, option, values in (
                ("run.py", "review-decisions", "--area", ("D1", "affects", "--defer=D2")),
                ("run.py", "review-decisions", "--change", ("D1", "abc", "retain", "--defer=D2")),
                ("run.py", "review-decisions", "--reconsider", ("D1", "retain", "-h")),
                ("run.py", "observe", "--inbox", ("T-1", "--scope=workers")),
                ("quality.py", "check", "--control", ("a refusal", "--method=ran it"))):
            with self.subTest(option=option):
                done = subprocess.run([sys.executable, "-B", str(SCRIPT.with_name(script)), command, "nowhere",
                                       "--writer", "lead", option, *values], capture_output=True, text=True)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                count = len(values)  # an older argparse stops at the flag itself and says so in its own words
                self.assertRegex(done.stderr, f"{option}(: expected {count} arguments| takes {count} values)")


class PlanRules(Workspace):
    def test_a_seat_that_names_no_model_stops_the_run(self):
        for model in ("inherit", "Default", "", None):
            with self.subTest(model=model):
                self.plan(task("build", model=model))
                self.assertIn("build: model", self.refused("init"))
                self.assertFalse((self.workspace / "state.json").exists())

    def test_a_second_level_lead_is_allowed_once(self):
        self.plan(task("slice", "subplanner"))
        self.assertEqual(self.ok("check")["warnings"], [])
        self.assertIn("depth 2 of 2", self.refused("check", "--depth", 2))

    def test_a_verifier_checks_work_not_another_check(self):
        self.plan(task("build"), task("check", "verifier", verifies="build"),
                  task("recheck", "verifier", verifies="check"))
        self.assertIn("recheck: verifies names another verifier", self.refused("init"))

    def test_a_dependency_loop_is_named(self):
        self.plan(task("a", dependsOn=["b"]), task("b", dependsOn=["a"]))
        self.assertIn("a -> b -> a", self.refused("init"))


class Dispatch(Workspace):
    settings = {"limits": {"concurrent": 2, "dispatches": 3}, "retry": {"rounds": 1}}

    def test_only_the_recorded_writer_changes_the_run(self):
        self.start(task("build"))
        self.assertIn("only writer is lead", self.refused("note", "--message", "hello", writer="worker-7"))

    def test_the_concurrency_limit_refuses_the_extra_launch(self):
        self.start(task("a"), task("b"), task("c"))
        self.assertEqual(self.ok("next")["launchable"], ["a", "b"])
        self.dispatch("a")
        self.dispatch("b")
        self.assertIn("2 tasks are already running", self.refused("dispatch", "--task", "c", "--handle-id", "T-c"))
        self.assertEqual(self.row("c")["status"], "pending")

    def test_retries_count_as_launches_but_the_legacy_dispatch_limit_is_ignored(self):
        self.start(task("a"), task("b"), task("c"))
        self.dispatch("a")
        self.finish("a", "## Status\nblocked\n")
        self.dispatch("a")
        self.finish("a")
        self.dispatch("b")
        self.finish("b")
        found = self.ok("next")
        self.assertEqual(found["launches"], {"used": 3})
        self.assertEqual(found["launchable"], ["c"])
        self.assertNotIn("dispatchesLeft", self.dispatch("c"))
        self.assertEqual(self.ok("next")["launches"], {"used": 4})

    def test_workers_with_overlapping_paths_run_one_at_a_time(self):
        self.start(task("ui"), task("ui-settings", pathsAllowed=["packages/ui/settings/**"]))
        self.dispatch("ui")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["serialized"]), ([], {"ui-settings": "ui"}))
        self.assertIn("also owns", self.refused("dispatch", "--task", "ui-settings", "--handle-id", "T-2"))

    def test_reassessment_changes_the_approach_without_resetting_history(self):
        self.start(task("a"))
        for _ in range(2):
            self.dispatch("a")
            advice = self.finish("a", "## Status\npartial\n")["advice"]
        self.assertIn("reassess", advice[0])
        self.assertEqual(self.ok("next")["exhausted"][0]["task"], "a")
        self.assertIn("used its 2 attempts", self.refused("dispatch", "--task", "a", "--handle-id", "T-a"))
        review = ("reassess", "--task", "a", "--evidence", "Both imports fail on missing dates", "--approach")
        self.assertIn("evidence", self.refused(*review, "retry"))
        change = "Separate records without dates before importing"
        self.ok(*review, change)
        self.assertEqual(self.ok("next")["launchable"], ["a"])
        self.assertEqual(self.dispatch("a")["attempt"], 3)
        self.finish("a", "## Status\npartial\n")
        self.assertIn("already tried", self.refused(*review, change.upper()))
        self.dispatch("a")
        self.finish("a", "## Status\npartial\n")
        self.assertIn("reassess", self.refused("reserve", "--task", "a"))
        self.assertEqual(self.row("a")["history"][1]["reassessment"]["approach"], change)

    def test_verifying_reworked_input_does_not_spend_the_unchanged_retry_window(self):
        self.start(task("a"), task("check", "verifier", verifies="a", maxAttempts=1))
        for verdict in ("verifier-failed", "verifier-blocked"):
            self.dispatch("a")
            self.finish("a")
            self.assertIn("check", self.ok("next")["launchable"])
            self.dispatch("check")
            self.finish("check", f"## Verification\n{verdict}\n## Target\na\n")
        self.assertEqual([item["task"] for item in self.ok("next")["exhausted"]], ["check"])

    def test_a_passed_task_is_not_run_again(self):
        self.start(task("a"))
        self.dispatch("a")
        self.finish("a")
        self.assertIn("finished and passed", self.refused("dispatch", "--task", "a", "--handle-id", "T-a"))

    def test_the_model_that_ran_is_recorded(self):
        self.start(task("a"), task("b"))
        self.dispatch("a", "--model", f"{OPUS}@high", "--handle-kind", "subagent")
        history = self.row("a")["history"]
        reservation = history[0].pop("reservation")
        self.assertEqual(reservation["title"], f"{self.state()['run']['runId']} a a1")
        self.assertLessEqual(reservation["at"], history[0]["startedAt"])
        self.assertEqual(reservation["brief"], hashlib.sha256(self.brief("a").read_bytes().rstrip()).hexdigest())
        self.assertEqual(history,
                         [{"attempt": 1, "agentId": "T-a", "handleKind": "subagent", "term": "helper",
                           "model": f"{OPUS}@high", "startedAt": self.row("a")["startedAt"], "where": None,
                           "route": None, "collect": "report", "onLeadModel": False, "closed": None,
                           "briefPath": "briefs/a.1.md"}])
        self.assertIn("names no model", self.refused("dispatch", "--task", "b", "--handle-id", "x", "--model", "inherit"))
        self.assertEqual(self.row("b")["status"], "pending")


class Verification(Workspace):
    def tasks(self):
        return (task("build", model=f"{SONNET}@medium"), task("check", "verifier", verifies="build"),
                task("docs", dependsOn=["build"]))

    def test_dependent_work_waits_for_the_verifier_not_the_self_report(self):
        self.start(*self.tasks())
        self.dispatch("build")
        self.finish("build")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["waiting"], found["toIntegrate"]),
                         (["check"], {"docs": ["build"]}, []))
        self.assertIn("docs waits on build", self.refused("dispatch", "--task", "docs", "--handle-id", "T-d"))

    def test_a_failed_check_steps_up_only_after_a_capability_diagnosis_then_checks_again(self):
        self.start(*self.tasks())
        self.dispatch("build")
        self.finish("build")
        self.dispatch("check")
        advice = self.finish("check", "## Verification\nverifier-failed\n")["advice"]
        self.assertIn(f"dispatch it again on {SONNET}@medium", advice[0])
        self.assertEqual(self.ok("next")["retry"][0]["suggestedModel"], f"{SONNET}@medium")
        self.ok("reassess", "--task", "build", "--capability-failure", "--evidence", "Worker missed nested conflicts",
                "--approach", "Trace the nested cases independently")
        retry = self.ok("next")["retry"]
        self.assertEqual([(r["task"], r["suggestedModel"]) for r in retry], [("build", f"{SONNET}@high")])

        self.dispatch("build", "--model", f"{SONNET}@high")
        self.finish("build")
        # The earlier verdict was for attempt 1; attempt 2 has not been checked.
        found = self.ok("next")
        self.assertEqual(found["waiting"], {"docs": ["build"]})
        self.assertEqual([(r["task"], r["suggestedModel"]) for r in found["retry"]], [("check", f"{SONNET}@high")])
        self.dispatch("check")
        self.finish("check", "## Verification\nlive-ui-verified\n")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["toIntegrate"]), (["docs"], ["build"]))

    def test_after_the_effort_ceiling_a_retry_moves_to_the_step_up_seat(self):
        self.start(task("a"))
        self.dispatch("a")
        self.finish("a", "## Status\nblocked\n")
        diagnose = ("reassess", "--task", "a", "--capability-failure", "--evidence", "Worker missed nested conflicts", "--approach")
        self.ok(*diagnose, "Construct cases from a truth table")
        self.assertEqual(self.ok("next")["retry"][0]["suggestedModel"], f"{OPUS}@high")
        self.dispatch("a", "--model", f"{OPUS}@high")
        self.finish("a", "## Status\nblocked\n")
        self.assertEqual(self.ok("next")["retry"][0]["suggestedModel"], f"{SONNET}@high")
        self.ok(*diagnose, "Derive a recursive test generator")
        self.assertIsNone(self.ok("next")["retry"][0]["suggestedModel"])

    def test_a_reserved_retry_is_dispatched_on_the_suggested_seat(self):
        self.start(task("a"))
        self.dispatch("a")
        self.finish("a", "## Status\nblocked\n")
        self.ok("reassess", "--task", "a", "--evidence", "The test database was unavailable",
                "--approach", "Use a local fixture instead")
        self.ok("reserve", "--task", "a")
        found = self.ok("next")
        dispatch = re.findall(r"`([^`]+)`", found["doNow"][0])[1]
        self.assertIn(f"--seen {found['token']}", dispatch)
        self.assertIn(f"--model {SONNET}@high", dispatch)
        dispatch = dispatch.replace("<the file holding the brief you sent it>", str(self.brief("a")))
        done = subprocess.run(dispatch.replace("<its handle>", "T-a2").replace("<kind>", "thread"), shell=True,
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.row("a")["model"], f"{SONNET}@high")

    def test_the_final_check_covers_the_whole_run_and_runs_again_after_its_fixes(self):
        self.start(task("a"), task("b"), task("final", "verifier", dependsOn=["a", "b"]))
        for name in ("a", "b"):
            self.dispatch(name)
            self.finish(name)
            self.integrate(name)
        self.assertEqual(self.ok("next")["launchable"], ["final"])
        self.dispatch("final")
        done = self.finish("final", "## Verification\nverifier-failed\n")
        self.assertIn("add a fix task", done["advice"][0])
        # A failed final check sends no single task back: both stay passed and integrated.
        found = self.ok("next")
        self.assertEqual((found["toIntegrate"], sorted(found["integrated"]), found["settled"], found["allPassed"]),
                         ([], ["a", "b"], False, False))

        self.plan(task("a"), task("b"), task("fix-a", pathsAllowed=["packages/a/**"]),
                  task("final", "verifier", dependsOn=["a", "b", "fix-a"]))
        self.ok("sync")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["waiting"]), (["fix-a"], {"final": ["fix-a"]}))
        self.dispatch("fix-a")
        self.finish("fix-a")
        self.integrate("fix-a")
        self.dispatch("final")
        self.finish("final", "## Verification\nlive-ui-verified\n")
        found = self.ok("next")
        self.assertEqual((found["settled"], found["allPassed"]), (True, False))
        self.assertEqual(found["quality"]["findingBlockers"], ["final@1:failure"])

    def test_a_verifier_must_say_what_it_checks(self):
        self.plan(task("a"), task("final", "verifier"))
        self.assertIn("lists every task it waits on", self.refused("init"))

    def test_a_verdict_without_its_heading_is_not_a_pass(self):
        self.start(*self.tasks())
        self.dispatch("build")
        self.finish("build")
        self.dispatch("check")
        done = self.finish("check", "Verification: unit-test-verified\n")
        self.assertIsNone(done["resultStatus"])
        self.assertEqual(self.ok("next")["toIntegrate"], [])

    def test_an_inline_status_is_not_a_success(self):
        self.start(task("a"))
        self.dispatch("a")
        done = self.finish("a", "Status: success\n")
        self.assertIsNone(done["resultStatus"])
        self.assertIn("no ## Status line", done["advice"][0])


class Records(Workspace):
    def test_a_result_is_recorded_once_and_kept_as_sent(self):
        self.start(task("a"))
        self.dispatch("a")
        self.finish("a")
        self.assertEqual((self.workspace / "handoffs" / "a.1.md").read_text(), PASS)
        self.assertTrue(self.finish("a")["unchanged"])
        handoff = self.root / "other.md"
        handoff.write_text("## Status\nblocked\n")
        self.assertIn("not running", self.refused("complete", "--task", "a", "--result", "finished", "--handoff", handoff))
        self.assertEqual(self.row("a")["resultStatus"], "success")

    def test_sync_adds_new_tasks_drops_unstarted_ones_and_keeps_running_ones(self):
        self.start(task("a"), task("b"), task("c"))
        self.dispatch("a")
        self.dispatch("c")
        self.finish("c")
        self.plan(task("d"))
        found = self.ok("sync")
        self.assertEqual((found["added"], sorted(found["pruned"]), found["stillRunning"]), (["d"], ["b", "c"], ["a"]))
        self.assertEqual(self.row("a")["status"], "running")
        self.assertEqual(self.row("c")["status"], "pruned")

    def test_a_finished_run_reports_settled_and_passed(self):
        self.start(task("a"), task("check", "verifier", verifies="a"))
        self.assertFalse(self.ok("next")["settled"])
        self.dispatch("a")
        self.finish("a")
        self.dispatch("check")
        self.finish("check", "## Verification\nunit-test-verified\n")
        found = self.ok("next")
        self.assertEqual((found["settled"], found["allPassed"]), (True, True))

    @unittest.skipUnless(RENDERER.exists(), "the dashboard skill is not installed beside this one")
    def test_the_status_file_renders_with_the_dashboard_skill(self):
        self.start(task("build"), task("check", "verifier", verifies="build"), task("docs", dependsOn=["build"]),
                   summary="Demo run")
        self.dispatch("build")
        self.finish("build")
        self.ok("status", "--link-prefix", "https://example.org/threads")
        record = json.loads((self.workspace / "status.json").read_text())
        states = {t["id"]: (t["worker"]["state"], t["work"]["state"]) for t in record["tasks"]}
        self.assertEqual(states, {"build": ("complete", "awaiting_acceptance"), "check": ("waiting", "ready"),
                                  "docs": ("waiting", "waiting")})
        self.assertEqual(record["tasks"][0]["worker"]["href"], "https://example.org/threads/T-build")
        page = self.root / "page.html"
        done = subprocess.run([sys.executable, "-B", str(RENDERER), str(self.workspace / "status.json"), str(page)],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("Demo run", page.read_text())


def agent(native, model=True, workspace="shared"):
    return {"native": native, "tool": f"launch_{native}", "model": model, "effort": model, "workspace": workspace}


class TrustedState(Workspace):
    def duplicate(state):
        state["tasks"].append(dict(state["tasks"][0]))

    # One wrong field each, with the field the refusal must name.
    spoiled = [
        ("tasks[0].status", lambda s: s["tasks"][0].update(status="done")),
        ("tasks[0].verification", lambda s: s["tasks"][0].update(verification="passed")),
        ("tasks[0].resultStatus", lambda s: s["tasks"][0].update(resultStatus="ok")),
        ("tasks[0].attempts", lambda s: s["tasks"][0].update(attempts=1)),
        ("tasks[0].history", lambda s: s["tasks"][0].update(history=None)),
        ("tasks[0].colour", lambda s: s["tasks"][0].update(colour="red")),
        ("tasks[1].name", duplicate),
        ("tasks[0].releases[0].syncs[0]",
         lambda s: s["tasks"][0].update(releases=[{"assignment": {"attempt": 1}, "syncs": ["yesterday"]}])),
        ("tasks[0].releases[0].assignment", lambda s: s["tasks"][0].update(releases=[{"syncs": ["yesterday abc"]}])),
        ("attention", lambda s: s.pop("attention")),
        ("run.writer", lambda s: s["run"].pop("writer")),
        ("run.startedAt", lambda s: s["run"].update(startedAt="yesterday")),
        ("run.settings.limits.concurrent", lambda s: s["run"]["settings"]["limits"].update(concurrent="5")),
        ("run.schemaVersion", lambda s: s["run"].update(schemaVersion=CURRENT_SCHEMA + 1)),
        ("run.schemaVersion", lambda s: s["run"].update(schemaVersion="2")),
        ("rootSlug", lambda s: s.clear()),
    ]

    def refused_in_one_line(self, command, *args, **kwargs):
        said = self.refused(command, *args, **kwargs)
        self.assertEqual(len(said.strip().splitlines()), 1, said)
        self.assertNotIn("Traceback", said)
        return said

    def test_a_state_file_with_one_wrong_field_is_refused_by_name(self):
        self.start(task("a"))
        good = (self.workspace / "state.json").read_text()
        self.ok("next")
        for field, change in self.spoiled:
            with self.subTest(field=field):
                (self.workspace / "state.json").write_text(good)
                self.edit_state(change)
                self.assertIn(f"state.json {field} ", self.refused_in_one_line("next"))

    def test_every_command_refuses_a_state_file_it_did_not_write(self):
        self.start(task("a"))
        self.edit_state(lambda s: s["tasks"][0].update(status="done"))
        handoff = self.root / "handoff.md"
        handoff.write_text(PASS)
        for command in (("next",), ("check",), ("status",), ("sync",), ("note", "--message", "x"),
                        ("dispatch", "--task", "a", "--handle-id", "T-a"), ("receipt", "--task", "a", "--in-place"),
                        ("complete", "--task", "a", "--result", "finished", "--handoff", handoff),
                        ("integrate", "--task", "a", "--in-place")):
            with self.subTest(command=command[0]):
                self.assertIn("tasks[0].status must be one of pending, running", self.refused_in_one_line(*command))

    def test_a_file_cut_short_is_refused_without_a_traceback(self):
        self.start(task("a"))
        path = self.workspace / "state.json"
        whole = path.read_text()
        path.write_text(whole[:200])
        self.assertIn("not valid JSON", self.refused_in_one_line("next"))
        path.write_text("[]")
        self.assertIn("state.json the file must be an object", self.refused_in_one_line("next"))
        path.write_text(whole)
        self.ok("next")

    def test_attempts_must_match_the_dispatches_on_record(self):
        self.start(task("a"))
        self.dispatch("a")
        self.ok("next")
        self.edit_state(lambda s: s["tasks"][0].update(attempts=2))
        self.assertIn("tasks[0].attempts is 2, but history holds 1", self.refused_in_one_line("next"))

    def test_nothing_is_saved_that_would_be_refused_on_the_way_back(self):
        self.plan(task("a"))
        self.assertIn("run.writer must not be empty", self.refused_in_one_line("init", writer=""))
        self.assertFalse((self.workspace / "state.json").exists())

    def test_the_schema_file_is_the_one_definition_the_script_checks_against(self):
        """Change the shipped schema, not the script, and what the script accepts changes with it."""
        self.start(task("a"))
        self.edit_state(lambda s: s["tasks"][0].update(resultStatus="paused"))
        self.assertIn("tasks[0].resultStatus", self.refused("next"))
        copy = self.root / "skill"
        shutil.copytree(SKILL, copy, ignore=shutil.ignore_patterns("__pycache__"))
        path = copy / "assets" / "state.schema.json"
        rules = json.loads(path.read_text())
        rules["$defs"]["row"]["properties"]["resultStatus"]["enum"].append("paused")
        path.write_text(json.dumps(rules))
        other = self.root / "other"
        self.workspace = other / ".orchestrate" / "demo"
        self.workspace.mkdir(parents=True)
        self.plan(task("a"))
        cli = [sys.executable, "-B", copy / "scripts" / "run.py"]
        subprocess.run([*cli, "init", self.workspace, "--root", other, "--writer", "lead"],
                       capture_output=True, check=True, env=self.env)
        self.edit_state(lambda s: s["tasks"][0].update(resultStatus="paused"))
        done = subprocess.run([*cli, "next", self.workspace], capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_state_schema_takes_authority_from_the_plan_schema(self):
        rules = json.loads((SKILL / "assets" / "state.schema.json").read_text())
        self.assertIn({"$ref": "plan.schema.json#/$defs/authority"}, rules["$defs"]["run"]["properties"]["authority"]["anyOf"])
        self.start(task("a"))
        self.edit_state(lambda s: s["run"]["authority"].update(pushBranches="yes"))
        self.assertIn("run.authority.pushBranches must be true or false", self.refused("next"))


class Upgrade(Workspace):
    def as_version_1(self, state):
        """What the script wrote before authority, integration, agent kinds and baselines existed."""
        for key in ("root", "authority", "agents", "baseline", "planDigest", "closing"):
            del state["run"][key]
        state["run"]["schemaVersion"] = 1
        for row in state["tasks"]:
            for key in ("startCommit", "handleTerm", "integration", "reserved", "paths", "whereabouts"):
                del row[key]
            for entry in row["history"]:
                for key in ("term", "where", "route", "collect", "onLeadModel", "closed"):
                    del entry[key]
                if entry["handleKind"] == "lead":
                    row["handleKind"] = entry["handleKind"] = "thread"

    def begin_at_version_1(self):
        self.start(task("a"), task("b"), task("own", agent="lead"))
        self.dispatch("a")
        self.finish("a")
        self.dispatch("b", "--handle-kind", "subagent")
        self.ok("dispatch", "--task", "own", "--handle-id", "lead", "--handle-kind", "lead", "--model", f"{OPUS}@high")
        self.edit_state(self.as_version_1)
        self.plan(task("a"), task("b"), task("own"), authority=None)

    def test_a_run_begun_at_version_1_still_answers_next(self):
        self.begin_at_version_1()
        found = self.ok("next")
        self.assertEqual((found["toIntegrate"], [r["task"] for r in found["running"]], found["authority"]),
                         (["a"], ["b", "own"], None))
        self.assertIn("run sync", found["notices"][0])
        self.assertEqual(self.state()["run"]["schemaVersion"], 1)  # reading does not rewrite the file

    def test_sync_brings_it_to_the_new_shape_and_other_writers_wait_for_that(self):
        self.begin_at_version_1()
        self.assertIn("run sync --writer lead", self.refused("note", "--message", "x"))
        self.assertIn('add "authority": {"pushBranches": true|false', self.refused("sync"))
        self.assertEqual(self.state()["run"]["schemaVersion"], 1)
        self.plan(task("a"), task("b"), task("own"))
        self.assertEqual(self.ok("sync")["upgradedFrom"], 1)
        state = self.state()
        self.assertEqual((state["run"]["schemaVersion"], state["run"]["root"], state["run"]["authority"]["pushBranches"]),
                         (CURRENT_SCHEMA, str(self.root.resolve()), False))
        self.assertEqual([(r["handleKind"], r["handleTerm"], [h["term"] for h in r["history"]]) for r in state["tasks"]],
                         [("thread", "delegate", ["delegate"]), ("subagent", "helper", ["helper"]), ("lead", "lead", ["lead"])])
        self.ok("note", "--message", "x")
        self.assertFalse([n for n in self.ok("next")["notices"] if "schemaVersion" in n])
        self.assertIsNone(self.ok("sync")["upgradedFrom"])


    def test_both_recorders_that_wrote_version_6_are_read_and_synced_to_current(self):
        """Lead records and seat settings came from one recorder, the watchdog and ownerWait from the other."""
        def records(state):
            state["run"].pop("delegateWait", None)
            state["run"]["settings"]["limits"].pop("watchdog_wakes", None)

        def continuity(state):
            for key in ("policy", "ledgerRequired", "seatPlan", "determinationSource"):
                state["run"]["settings"].pop(key, None)
            state["run"].pop("delegateWait", None)
            state["run"].update(watchdog=True, ownerWait=None)

        for variant, watchdog in ((records, False), (continuity, True)):
            with self.subTest(variant=variant.__name__):
                self.start(task("a"))
                self.edit_state(lambda state: (variant(state), state["run"].update(schemaVersion=6)))
                found = self.ok("next")
                self.assertIn("written at schemaVersion 6", found["notices"][0])
                self.assertIn("run sync --writer lead", self.refused("note", "--message", "x"))
                self.assertEqual(self.ok("sync")["upgradedFrom"], 6)
                self.assertEqual(self.state()["run"]["schemaVersion"], CURRENT_SCHEMA)
                self.assertEqual(self.ok("next")["watchdog"], watchdog)
                self.ok("note", "--message", "x")
                shutil.rmtree(self.root / ".orchestrate")
                self.workspace.mkdir(parents=True)

    def test_a_version_8_run_that_called_delegates_owner_is_synced_to_delegate(self):
        self.harness = "Amp"
        self.discover("Amp", delegate=[kind("thread")], helper=[kind("subagent")])
        self.start(task("a"), task("b"))
        self.dispatch("a", "--handle-kind", "thread")
        self.dispatch("b", "--handle-kind", "subagent")

        def version_8(state):
            state["run"]["schemaVersion"] = 8
            for agent in state["run"]["agents"]["kinds"]:
                agent["term"] = {"delegate": "owner"}.get(agent["term"], agent["term"])
            for row in state["tasks"]:
                row["handleTerm"] = {"delegate": "owner"}.get(row["handleTerm"], row["handleTerm"])
                for entry in row["history"]:
                    entry["term"] = {"delegate": "owner"}.get(entry["term"], entry["term"])
            state["run"]["ownerWait"] = state["run"].pop("delegateWait", None)
        self.edit_state(version_8)

        self.assertEqual(self.ok("sync")["upgradedFrom"], 8)
        state = self.state()
        self.assertEqual(state["run"]["schemaVersion"], CURRENT_SCHEMA)
        self.assertEqual(sorted((k["native"], k["term"]) for k in state["run"]["agents"]["kinds"]),
                         [("subagent", "helper"), ("thread", "delegate")])
        self.assertEqual([(r["handleTerm"], [h["term"] for h in r["history"]]) for r in state["tasks"]],
                         [("delegate", ["delegate"]), ("helper", ["helper"])])
        self.assertNotIn("ownerWait", state["run"])
        self.assertIn("delegateWait", state["run"])

    def test_a_version_9_run_with_the_old_seat_keys_is_synced_to_the_new_ones_without_a_policy_change(self):
        sys.path.insert(0, str(SKILL / "scripts"))
        import binding
        self.start(task("a"))
        before = self.state()["run"]
        old = {"general": "worker", "judgment": "worker_judgment", "mechanical": "worker_mechanical"}

        def version_9(state):
            meta = state["run"]
            meta["schemaVersion"] = 9
            meta["settings"]["seats"] = {old.get(k, k): v for k, v in meta["settings"]["seats"].items()}
            meta["settings"]["backup_seats"] = {"worker": "other/general@high"}
            meta["settings"]["limits"]["watchdog_continuations"] = meta["settings"]["limits"].pop("watchdog_wakes")
            meta["policyRevision"] = binding.policy_revision(meta)
        self.edit_state(version_9)

        self.assertEqual(self.ok("sync")["upgradedFrom"], 9)
        meta = self.state()["run"]
        self.assertEqual(meta["settings"]["seats"], before["settings"]["seats"])
        self.assertEqual(meta["settings"]["backup_seats"], {"general": "other/general@high"})
        self.assertEqual(meta["settings"]["limits"], before["settings"]["limits"])
        self.assertEqual(meta["policyRevision"], binding.policy_revision(meta))
        self.assertEqual(meta.get("policyHistory", []), before.get("policyHistory", []))

    def test_a_schema_1_discovery_is_refused_with_the_migrate_command(self):
        self.harness = "Amp"
        self.discover("Amp", delegate=[kind("thread")])
        path = self.root / ".nthplusio-skills" / "discovery.json"
        saved = json.loads(path.read_text())
        saved["schema_version"] = 1
        saved["harnesses"]["Amp"]["terms"] = {"owner": saved["harnesses"]["Amp"]["terms"]["delegate"], "helper": []}
        path.write_text(json.dumps(saved))
        self.plan(task("a"))
        said = self.refused("init")
        self.assertIn("discovery schema 1", said)
        self.assertIn("state.py migrate", said)


class Authority(Workspace):
    def test_a_plan_without_authority_does_not_start_a_run(self):
        self.plan(task("a"), authority=None)
        said = self.refused("init")
        self.assertIn('plan.authority is required; add "authority": {"pushBranches": true|false, '
                      '"openPullRequest": true|false, "offLimits": ["<system>", ...]}', said)
        self.assertFalse((self.workspace / "state.json").exists())

    def test_each_part_of_authority_is_required_and_typed(self):
        full = {"pushBranches": True, "openPullRequest": False, "offLimits": ["production database"]}
        self.plan(task("a"), authority=full)
        self.ok("check")
        for field, value in (("pushBranches", "yes"), ("openPullRequest", 1), ("offLimits", "none"),
                             ("offLimits[0]", ""), ("mergeToMain", True)):
            with self.subTest(field=field):
                key = field.split("[")[0]
                self.plan(task("a"), authority={**full, key: [value] if "[" in field else value})
                self.assertIn(f"plan.authority.{field} ", self.refused("check"))
        for key in full:
            with self.subTest(missing=key):
                self.plan(task("a"), authority={k: v for k, v in full.items() if k != key})
                self.assertIn(f"plan.authority.{key} is required", self.refused("init"))

    def test_sync_refuses_a_plan_that_lost_its_authority_and_records_a_change(self):
        self.start(task("a"))
        self.plan(task("a"), authority=None)
        self.assertIn("plan.authority is required; add", self.refused("sync"))
        wider = {"pushBranches": True, "openPullRequest": True, "offLimits": ["billing"]}
        self.plan(task("a"), authority=wider)
        self.assertIn("plan.json has changed since the last sync", self.refused("next"))  # the run holds what sync last read
        self.ok("sync")
        found = self.ok("next")
        # What the owner's kickoff answers did not allow is reported and left out; the rest is taken.
        self.assertEqual(found["authority"], {**wider, "pushBranches": False, "openPullRequest": False})
        changed, left_out = (note["message"] for note in found["attention"][-2:])
        self.assertIn('authority changed from {"pushBranches": false', changed)
        self.assertIn("pushBranches, openPullRequest not taken", left_out)


class Resume(Workspace):
    harness = "Amp"

    def test_next_alone_says_who_leads_under_what_authority_and_what_was_noted(self):
        self.start(task("a"), authority={"pushBranches": False, "openPullRequest": True, "offLimits": ["billing"]})
        self.ok("note", "--message", "worker a was told to skip the migration")
        found = self.ok("next")
        self.assertEqual((found["writer"], found["harness"], found["root"]), ("lead", "Amp", str(self.root.resolve())))
        self.assertEqual(found["authority"], {"pushBranches": False, "openPullRequest": True, "offLimits": ["billing"]})
        self.assertEqual([n["message"] for n in found["attention"]], ["worker a was told to skip the migration"])
        self.assertEqual([k["native"] for k in found["agents"]["kinds"]], ["thread", "subagent"])


class Integration(Workspace):
    def passed(self, *names):
        for name in names:
            self.dispatch(name)
            self.finish(name)

    def test_a_recorded_integration_takes_the_task_off_the_list(self):
        self.start(task("a"), task("b"))
        self.passed("a", "b")
        self.assertEqual(self.ok("next")["toIntegrate"], ["a", "b"])
        self.assertEqual(self.integrate("a")["toIntegrate"], ["b"])
        found = self.ok("next")
        self.assertEqual((found["toIntegrate"], found["integrated"]), (["b"], {"a": "in-place"}))
        self.assertEqual(self.row("a")["integration"]["mode"], "in-place")

    def test_only_a_passed_task_is_recorded_as_integrated(self):
        self.start(task("a"), task("check", "verifier", verifies="a"), task("b"))
        self.assertIn("a has not passed", self.refused("integrate", "--task", "a", "--in-place"))
        self.dispatch("a")
        self.finish("a")
        # Its own handoff says success, but its verifier has not run.
        self.assertIn("a has not passed", self.refused("integrate", "--task", "a", "--in-place"))
        self.dispatch("check")
        self.finish("check", "## Verification\nunit-test-verified\n")
        self.integrate("a")
        self.dispatch("b")
        self.finish("b", "## Status\npartial\n")
        self.assertIn("b has not passed", self.refused("integrate", "--task", "b", "--in-place"))
        self.assertIsNone(self.row("b")["integration"])

    def test_a_task_that_changes_no_files_has_nothing_to_integrate(self):
        self.start(task("research", pathsAllowed=[]), task("a"), task("final", "verifier", dependsOn=["research", "a"]))
        self.passed("research", "a")
        found = self.ok("next")
        self.assertEqual((found["toIntegrate"], found["needsIntegration"]), (["a"], {"final": ["a"]}))
        self.assertIn("has no pathsAllowed, so it changes no files", self.refused("integrate", "--task", "research", "--in-place"))
        self.integrate("a")
        self.assertEqual(self.ok("next")["launchable"], ["final"])
        self.assertIn("is a verifier", self.refused("integrate", "--task", "final", "--in-place"))

    def test_the_final_check_waits_until_every_file_changing_task_is_integrated(self):
        self.start(task("a"), task("b"), task("final", "verifier", dependsOn=["a", "b"]))
        self.passed("a", "b")
        self.integrate("a")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["waiting"], found["needsIntegration"], found["settled"]),
                         ([], {"final": ["b"]}, {"final": ["b"]}, False))
        self.assertIn("b passed but is not recorded as integrated",
                      self.refused("dispatch", "--task", "final", "--handle-id", "T-final"))
        self.assertEqual(self.row("final")["status"], "pending")
        self.integrate("b")
        self.assertEqual(self.ok("next")["launchable"], ["final"])
        self.dispatch("final")

    def test_a_verifier_of_one_task_does_not_wait_for_integration(self):
        self.start(task("a"), task("check", "verifier", verifies="a", dependsOn=["b"]), task("b"))
        self.passed("a", "b")
        self.assertEqual(self.ok("next")["launchable"], ["check"])
        self.dispatch("check")

    def test_rework_clears_the_integration(self):
        self.start(task("a"))
        self.passed("a")
        self.integrate("a")
        # However a check of the integrated task comes to fail, a new attempt is new work to integrate.
        self.edit_state(lambda s: s["tasks"][0].update(verification="verifier-failed"))
        self.dispatch("a")
        self.assertIsNone(self.row("a")["integration"])
        self.finish("a")
        found = self.ok("next")
        self.assertEqual((found["toIntegrate"], found["integrated"]), (["a"], {}))

    def test_an_integration_recorded_for_an_earlier_attempt_does_not_count(self):
        self.start(task("a"), task("final", "verifier", dependsOn=["a"]))
        self.passed("a")
        self.integrate("a")
        self.assertEqual(self.ok("next")["launchable"], ["final"])

        def another_attempt(state):
            row = state["tasks"][0]
            row["attempts"] = 2
            row["history"].append(dict(row["history"][0], attempt=2))
        self.edit_state(another_attempt)
        found = self.ok("next")
        self.assertEqual((found["toIntegrate"], found["launchable"]), (["a"], []))

    def test_outside_a_repository_the_missing_receipt_is_put_on_record(self):
        self.start(task("a"))
        self.passed("a")
        self.assertIn("no receipt can be taken for a", self.refused("receipt", "--task", "a", "--in-place"))
        done = self.integrate("a")
        self.assertEqual((done["receipt"]["taken"], done["integration"]["changed"]), (False, None))
        self.assertIn("a: recorded as integrated with no receipt", self.ok("next")["attention"][-1]["message"])


class AgentKinds(Workspace):
    harness = "claude-code"
    pushing = {"pushBranches": True, "openPullRequest": False, "offLimits": []}

    def test_without_saved_discovery_the_two_default_kinds_are_accepted_with_a_warning(self):
        self.discover("Cursor", delegate=[agent("background-agent")])  # saved, but for another harness
        warnings = self.start(task("a"), task("b"), task("c"))["warnings"]
        self.assertTrue(any("harness-discovery has not been run for claude-code" in w for w in warnings), warnings)
        self.dispatch("a", "--handle-kind", "thread")
        self.dispatch("b", "--handle-kind", "subagent")
        self.assertEqual([(self.row(n)["handleKind"], self.row(n)["handleTerm"]) for n in "ab"],
                         [("thread", "delegate"), ("subagent", "helper")])
        self.assertIn("--handle-kind background-agent is not an agent kind on record for claude-code; "
                      "use one of thread, subagent, lead", self.refused("dispatch", "--task", "c", "--handle-id", "x",
                                                                         "--handle-kind", "background-agent"))

    def test_the_harness_is_matched_by_slug_and_its_native_names_replace_the_defaults(self):
        self.discover("Claude Code", delegate=[agent("background-agent")], helper=[agent("task")])
        started = self.start(task("a"), task("b"), task("c"))
        self.assertEqual((started["handleKinds"], [w for w in started["warnings"] if "harness-discovery" in w]),
                         (["background-agent", "task", "lead"], []))
        self.dispatch("a")  # the one delegate kind is the default
        self.dispatch("b", "--handle-kind", "task")
        self.assertEqual([(self.row(n)["handleKind"], self.row(n)["history"][0]["term"]) for n in "ab"],
                         [("background-agent", "delegate"), ("task", "helper")])
        self.assertIn("--handle-kind thread is not an agent kind on record",
                      self.refused("dispatch", "--task", "c", "--handle-id", "x", "--handle-kind", "thread"))
        self.assertEqual(self.row("c")["status"], "pending")

    def test_a_harness_is_also_found_by_an_alias_of_its_entry(self):
        saved = {"schema_version": 2, "harnesses": {"Cursor": {"aliases": ["Grok Build"], "terms": {
            "delegate": [agent("background-agent")], "helper": [agent("task")]}}}}
        (self.root / ".nthplusio-skills" / "discovery.json").write_text(json.dumps(saved))
        for name in ("Grok Build", "grok-build", "Cursor"):
            with self.subTest(harness=name):
                self.setUp()
                (self.root / ".nthplusio-skills" / "discovery.json").write_text(json.dumps(saved))
                self.harness = name
                started = self.start(task("a"))
                self.assertEqual(started["handleKinds"], ["background-agent", "task", "lead"])
        self.setUp()
        (self.root / ".nthplusio-skills" / "discovery.json").write_text(json.dumps(saved))
        self.harness = None
        self.plan(task("a"))  # part of an alias is another harness, which discovery has no record of
        self.assertIn("no harness named 'Grok'", self.refused("init", "--harness", "Grok"))

    def test_with_two_delegate_kinds_the_dispatch_must_name_one(self):
        self.discover("Claude Code", delegate=[agent("background-agent"), agent("teammate")])
        self.start(task("a"))
        self.assertIn("pass --handle-kind", self.refused("dispatch", "--task", "a", "--handle-id", "x"))
        self.dispatch("a", "--handle-kind", "teammate")

    def test_an_agent_that_cannot_be_given_a_model_records_the_model_it_runs_on(self):
        self.discover("Claude Code", delegate=[agent("background-agent")], helper=[agent("task", model=False)])
        self.start(task("a", agent="helper"), task("b"))
        said = self.refused("dispatch", "--task", "a", "--handle-id", "x", "--handle-kind", "task")
        self.assertIn(f"a task cannot be given a model on claude-code, so it does not run on a's seat {SONNET}@high; "
                      "pass --model", said)
        self.assertEqual(self.row("a")["status"], "pending")
        self.dispatch("a", "--handle-kind", "task", "--model", f"{OPUS}@high")
        self.assertEqual(self.row("a")["model"], f"{OPUS}@high")
        self.dispatch("b", "--handle-kind", "background-agent")  # can be given the seat, so it needs no --model
        self.assertEqual(self.row("b")["model"], f"{SONNET}@high")

    def test_an_isolated_agent_needs_push_authority(self):
        kinds = dict(delegate=[agent("cloud", workspace="isolated"), agent("worktree", workspace="selectable"),
                               agent("mystery", workspace="unknown")], helper=[agent("task", workspace="shared")])
        self.discover("Claude Code", **kinds)
        self.start(task("a"), task("b"), task("c"), task("d"), authority=self.pushing)
        self.plan(task("a"), task("b"), task("c"), task("d"))
        self.ok("sync")
        said = self.refused("dispatch", "--task", "a", "--handle-id", "x", "--handle-kind", "cloud")
        self.assertIn("cannot see unpushed commits, and this run's authority does not allow pushing branches", said)
        self.assertEqual(self.row("a")["status"], "pending")
        # Where the lead still has a choice to make, the recorder does not make it.
        for name, kind in (("b", "worktree"), ("c", "mystery"), ("d", "task")):
            self.dispatch(name, "--handle-kind", kind)
        self.plan(task("a"), task("b"), task("c"), task("d"), authority=self.pushing)
        self.ok("sync")
        self.dispatch("a", "--handle-kind", "cloud")

    def test_sync_picks_up_discovery_saved_after_the_run_began(self):
        self.start(task("a"))
        self.assertEqual(self.ok("next")["agents"]["source"], "default")
        self.discover("Claude Code", delegate=[agent("background-agent")])
        self.ok("sync")
        found = self.ok("next")["agents"]
        self.assertEqual((found["source"], [k["native"] for k in found["kinds"]]), ("discovery", ["background-agent"]))
        (self.root / ".nthplusio-skills" / "discovery.json").unlink()
        self.assertTrue(any("keeps the kinds" in w for w in self.ok("sync")["warnings"]))
        self.assertEqual(self.ok("next")["agents"]["source"], "discovery")

    def test_a_saved_kind_the_run_cannot_use_is_refused_at_init(self):
        self.plan(task("a"))
        for wrong, said in (({"workspace": "elsewhere"}, "terms.delegate[0].workspace must be one of shared, isolated"),
                            ({"native": "lead"}, "terms.delegate[0].native is lead"),
                            ({"model": "yes"}, "terms.delegate[0].model must be true or false or null")):
            with self.subTest(wrong=wrong):
                self.discover("Claude Code", delegate=[{**agent("cloud"), **wrong}])
                self.assertIn(said, self.refused("init"))
                self.assertFalse((self.workspace / "state.json").exists())


class LeadsOwnWork(Workspace):
    def take(self, name, *args, handle="lead"):
        return self.run_cli("dispatch", "--task", name, "--handle-id", handle, "--handle-kind", "lead", *args)

    def test_the_lead_records_a_task_it_does_itself(self):
        self.start(task("a", agent="lead"))
        self.assertIn("the lead runs on its own model", self.refused("dispatch", "--task", "a", "--handle-id", "lead",
                                                                    "--handle-kind", "lead"))
        self.take("a", "--model", f"{OPUS}@high", handle="T-someone-else")
        self.assertIn("--handle-id must be the run's writer, lead", self.last.stderr)
        self.assertEqual(self.row("a")["status"], "pending")
        self.assertEqual(self.take("a", "--model", f"{OPUS}@high").returncode, 0, self.last.stderr)
        row = self.row("a")
        self.assertEqual((row["status"], row["agentId"], row["handleKind"], row["handleTerm"], row["model"]),
                         ("running", "lead", "lead", "lead", f"{OPUS}@high"))
        self.finish("a")
        self.assertEqual(self.ok("next")["toIntegrate"], ["a"])

    def test_its_paths_are_guarded_against_running_workers(self):
        self.start(task("ui", agent="lead"), task("ui-settings", pathsAllowed=["packages/ui/settings/**"]),
                   task("api", agent="lead"))
        self.dispatch("ui-settings")
        self.take("ui", "--model", f"{OPUS}@high")
        self.assertIn("which running task ui-settings also owns", self.last.stderr)
        self.assertEqual(self.take("api", "--model", f"{OPUS}@high").returncode, 0, self.last.stderr)
        self.finish("ui-settings")
        self.assertEqual(self.take("ui", "--model", f"{OPUS}@high").returncode, 0, self.last.stderr)

    def test_a_worker_is_held_back_from_paths_the_lead_is_working_in(self):
        self.start(task("ui", agent="lead"), task("ui-settings", pathsAllowed=["packages/ui/settings/**"]))
        self.assertEqual(self.take("ui", "--model", f"{OPUS}@high").returncode, 0, self.last.stderr)
        self.assertEqual(self.ok("next")["serialized"], {"ui-settings": "ui"})
        self.assertIn("also owns", self.refused("dispatch", "--task", "ui-settings", "--handle-id", "T-2"))


class Repository(Workspace):
    """The scratch root as a Git repository, with a commit before the run and a second one after it."""

    def setUp(self):
        super().setUp()
        self.git("init", "-q", "-b", "main")
        # Files Git ignores are nobody's change. The handoff the helper writes stands in for them.
        (self.root / ".git" / "info" / "exclude").write_text("handoff.md\n")
        self.write("README.md", "read me\n")
        self.write("packages/a/keep.py")
        self.first = self.commit("first")
        self.write("packages/b/keep.py")
        self.second = self.commit("second")

    def git(self, *args):
        done = subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Test", "-c", "user.email=test@example.org",
                               "-c", "commit.gpgsign=false", "--literal-pathspecs", *args],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def write(self, path, text="content\n"):
        full = self.root / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text)

    def commit(self, message, *paths):
        """Commit the named paths, or everything outside the run's own folders."""
        self.git("add", "--", *(paths or ["README.md", "packages"]))
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def branch(self, name, start, *paths):
        """A branch from `start` that adds each path in one commit; main is checked out again after."""
        self.git("checkout", "-q", "-b", name, start)
        for path in paths:
            self.write(path)
        self.git("add", "--", *paths)
        self.git("commit", "-q", "-m", name)
        tip = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        return tip

    def report(self):
        return json.loads(self.last.stdout)

    def passed(self, *names):
        """Each task worked in this checkout, the shared tree, and passed."""
        for name in names:
            self.dispatch(name, "--route", "shared")
            self.finish(name, "## Status\nsuccess\n")


class BranchReceipt(Repository):
    def passed(self, *names):
        """Each task pushed the branch the run assigned it, and passed."""
        for name in names:
            self.dispatch(name)
            self.finish(name, f"## Status\nsuccess\n## Branch\norch/demo/{name}\n")

    changed = ["docs/a.md", "docs/guide/a.md", "packages/a/src/deep.py", "packages/a/tests/test_b.py",
               "packages/a/top.py", "packages/ab/other.py", "test_root.py", "tests/test_a.py"]

    def allowed_by(self, *globs):
        self.plan(task("a", pathsAllowed=list(globs)))
        self.ok("sync")
        self.run_cli("receipt", "--task", "a", "--ref", "work")
        found = self.report()
        self.assertEqual(found["changed"], self.changed)
        self.assertEqual(self.last.returncode, 1 if found["outside"] else 0)
        return [path for path in found["changed"] if path not in found["outside"]]

    def test_one_star_stays_in_a_directory_and_two_cross_them(self):
        self.start(task("a"))
        self.branch("work", "main", *self.changed)
        self.assertEqual(self.allowed_by("packages/a/*"), ["packages/a/top.py"])
        self.assertEqual(self.allowed_by("packages/a/**"),
                         ["packages/a/src/deep.py", "packages/a/tests/test_b.py", "packages/a/top.py"])
        self.assertEqual(self.allowed_by("packages/a/*/*.py"), ["packages/a/src/deep.py", "packages/a/tests/test_b.py"])
        self.assertEqual(self.allowed_by("docs/*.md"), ["docs/a.md"])
        self.assertEqual(self.allowed_by("docs/**/*.md"), ["docs/a.md", "docs/guide/a.md"])
        self.assertEqual(self.allowed_by("**/test_*.py"), ["packages/a/tests/test_b.py", "test_root.py", "tests/test_a.py"])
        self.assertEqual(self.allowed_by("*.py"), ["test_root.py"])
        self.assertEqual(self.allowed_by("packages/a?/*"), ["packages/ab/other.py"])
        self.assertEqual(self.allowed_by("packages/a?top.py"), [])  # one character, but never the slash
        self.assertEqual(self.allowed_by("docs/a.md", "tests/**"), ["docs/a.md", "tests/test_a.py"])
        self.assertEqual(self.allowed_by("**"), self.changed)

    def test_a_dot_or_bracket_in_a_glob_stands_for_itself(self):
        self.start(task("a", pathsAllowed=["app/[id]/page.tsx", "docs/a.md"]))
        self.branch("work", "main", "app/[id]/page.tsx", "app/i/page.tsx", "docs/a.md", "docs/aXmd")
        self.refused("receipt", "--task", "a", "--ref", "work")
        self.assertEqual(self.report()["outside"], ["app/i/page.tsx", "docs/aXmd"])

    def test_a_branch_inside_its_paths_passes_and_names_what_it_changed(self):
        self.start(task("a"))
        started = self.dispatch("a")
        self.assertEqual((started["startCommit"], self.row("a")["startCommit"]), (self.second, self.second))
        tip = self.branch("orch/demo/a", "main", "packages/a/new.py", "packages/a/src/deep.py")
        found = self.ok("receipt", "--task", "a")  # the task's own branch is the default ref
        self.assertEqual((found["ok"], found["tip"], found["descends"], found["changed"], found["outside"]),
                         (True, tip, True, ["packages/a/new.py", "packages/a/src/deep.py"], []))

    def test_a_change_outside_the_allowed_paths_fails_the_receipt(self):
        self.start(task("a"))
        self.dispatch("a")
        self.branch("orch/demo/a", "main", "packages/a/new.py", "packages/b/sneaky.py")
        said = self.refused("receipt", "--task", "a")
        self.assertIn("1 changed path(s) outside its pathsAllowed (packages/b/sneaky.py)", said)
        self.assertEqual((self.report()["ok"], self.report()["outside"]), (False, ["packages/b/sneaky.py"]))

    def test_a_forbidden_path_fails_even_inside_the_allowed_ones(self):
        self.start(task("a", pathsForbidden=["packages/a/generated/**"]))
        self.dispatch("a")
        self.branch("orch/demo/a", "main", "packages/a/new.py", "packages/a/generated/out.py")
        said = self.refused("receipt", "--task", "a")
        self.assertIn("1 changed path(s) in its pathsForbidden (packages/a/generated/out.py)", said)
        self.assertEqual((self.report()["outside"], self.report()["forbidden"]), ([], ["packages/a/generated/out.py"]))

    def test_a_branch_must_descend_from_the_commit_the_task_started_from(self):
        self.start(task("a"), task("b"))
        self.dispatch("a")  # starts from main, which is the second commit
        self.branch("stale", self.first, "packages/a/new.py")
        self.branch("fresh", self.second, "packages/a/new.py")
        said = self.refused("receipt", "--task", "a", "--ref", "stale")
        self.assertIn(f"stale does not descend from its starting commit {self.second[:12]}", said)
        self.assertEqual((self.report()["descends"], self.report()["ok"]), (False, False))
        self.assertTrue(self.ok("receipt", "--task", "a", "--ref", "fresh")["descends"])
        # A task told to start elsewhere is held to that commit instead.
        self.dispatch("b", "--start-commit", self.first)
        self.branch("b-work", self.first, "packages/b/new.py")
        self.assertEqual(self.ok("receipt", "--task", "b", "--ref", "b-work")["startCommit"], self.first)
        self.assertIn("is not a commit in", self.refused("receipt", "--task", "b", "--ref", "never-fetched"))

    def test_a_start_commit_must_exist(self):
        self.start(task("a"))
        self.assertIn("--start-commit 0123abc is not a commit", self.refused(
            "dispatch", "--task", "a", "--handle-id", "x", "--start-commit", "0123abc"))
        self.assertEqual(self.row("a")["status"], "pending")

    def test_an_integration_is_not_recorded_when_the_receipt_fails(self):
        self.start(task("a"))
        self.passed("a")
        self.branch("orch/demo/a", "main", "packages/a/new.py", "packages/b/sneaky.py")
        said = self.refused("integrate", "--task", "a", "--commit", "orch/demo/a")
        self.assertIn("the receipt for a failed", said)
        self.assertEqual(self.report()["outside"], ["packages/b/sneaky.py"])
        self.assertIsNone(self.row("a")["integration"])
        self.assertEqual(self.ok("next")["toIntegrate"], ["a"])

    def test_the_integration_commit_must_contain_the_tasks_work(self):
        self.start(task("a"))
        self.passed("a")
        tip = self.branch("orch/demo/a", "main", "packages/a/new.py")
        self.assertIn(f"does not contain orch/demo/a ({tip[:12]})", self.refused("integrate", "--task", "a", "--commit", "main"))
        self.assertIn("--commit nowhere is not a commit", self.refused("integrate", "--task", "a", "--commit", "nowhere"))
        self.assertIsNone(self.row("a")["integration"])
        self.git("checkout", "-q", "-b", "orch/demo/integration", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge a", "orch/demo/a")
        merged = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        done = self.integrate("a", "--commit", "orch/demo/integration")
        self.assertEqual((done["integration"]["mode"], done["integration"]["commit"], done["integration"]["tip"],
                          done["integration"]["changed"], done["toIntegrate"]), ("commit", merged, tip, 1, []))
        self.assertEqual(self.ok("next")["integrated"], {"a": merged})


class MergedPullRequest(Repository):
    """Work a pull request landed on the base branch as its own commit: no commit there contains the branch."""

    def passed(self, *names):
        for name in names:
            self.dispatch(name)
            self.finish(name, f"## Status\nsuccess\n## Branch\norch/demo/{name}\n")

    def squash(self, branch):
        """Land a branch on main as one new commit, as a squash merge does."""
        self.git("merge", "-q", "--squash", branch)
        self.git("commit", "-q", "-m", f"{branch} (squashed)")
        return self.git("rev-parse", "HEAD")

    def test_a_squash_merge_is_recorded_where_no_commit_contains_the_branch(self):
        self.start(task("a"), task("final", "verifier", dependsOn=["a"]))
        self.passed("a")
        tip = self.branch("orch/demo/a", "main", "packages/a/new.py")
        landed = self.squash("orch/demo/a")
        self.assertIn(f"does not contain orch/demo/a ({tip[:12]})", self.refused("integrate", "--task", "a", "--commit", "main"))
        found = self.ok("receipt", "--task", "a", "--merged", landed)
        self.assertEqual((found["mode"], found["commit"], found["after"], found["on"], found["changed"], found["ok"]),
                         ("merged", landed, self.second, "main", ["packages/a/new.py"], True))
        done = self.integrate("a", "--merged", "main")
        self.assertEqual([done["integration"][key] for key in ("mode", "commit", "ref", "tip", "changed")],
                         ["merged", landed, None, None, 1])
        found = self.ok("next")
        self.assertEqual((found["integrated"], found["toIntegrate"], found["launchable"]), ({"a": landed}, [], ["final"]))

    def test_the_commit_must_be_new_on_the_base_and_inside_the_tasks_paths(self):
        self.start(task("a"), task("b"))
        self.passed("a", "b")
        self.branch("orch/demo/a", "main", "packages/a/new.py")
        self.branch("orch/demo/b", "main", "packages/b/new.py")
        self.assertIn(f"commit {self.second[:12]} was already in the commit a started from",
                      self.refused("integrate", "--task", "a", "--merged", self.second))
        self.assertIn("is on neither main nor origin/main", self.refused("integrate", "--task", "a", "--merged", "orch/demo/a"))
        self.assertIn("--merged nowhere is not a commit", self.refused("integrate", "--task", "a", "--merged", "nowhere"))
        other = self.squash("orch/demo/b")  # another task's pull request
        said = self.refused("integrate", "--task", "a", "--merged", other)
        self.assertIn("1 changed path(s) outside its pathsAllowed (packages/b/new.py)", said)
        self.assertIn("pass the right --merged and --after", said)
        self.assertIsNone(self.row("a")["integration"])
        self.assertIn("--after goes with --merged", self.refused("integrate", "--task", "a", "--in-place", "--after", other))
        self.assertIn("--ref names the task's branch and goes with --commit",
                      self.refused("integrate", "--task", "a", "--merged", other, "--ref", "orch/demo/a"))
        self.assertEqual(self.integrate("b", "--merged", other)["integration"]["commit"], other)

    def test_after_widens_the_receipt_to_every_commit_a_rebase_merge_landed(self):
        self.start(task("a"))
        self.passed("a")
        # Two commits land on main, as a rebase merge leaves them, and the first strays outside the task's paths.
        self.write("packages/b/sneaky.py")
        self.commit("one of two")
        self.write("packages/a/new.py")
        last = self.commit("two of two")
        self.assertEqual(self.ok("receipt", "--task", "a", "--merged", last)["changed"], ["packages/a/new.py"])
        said = self.refused("receipt", "--task", "a", "--merged", last, "--after", self.second)
        self.assertIn("1 changed path(s) outside its pathsAllowed (packages/b/sneaky.py)", said)
        self.assertEqual((self.report()["after"], self.report()["changed"]),
                         (self.second, ["packages/a/new.py", "packages/b/sneaky.py"]))
        self.assertIn("does not come before --merged", self.refused("receipt", "--task", "a", "--merged", last, "--after", last))
        self.assertIn("--after goes with --merged", self.refused("receipt", "--task", "a", "--after", last))


class SharedTreeReceipt(Repository):
    def begin(self):
        """Two files already differ from HEAD before the run begins: they are the baseline, not anyone's work."""
        self.write("README.md", "edited before the run\n")
        self.write("notes.txt", "untracked before the run\n")
        started = self.start(task("a", pathsForbidden=["packages/b/**", "secrets/**", "packages/a/generated/**"]),
                             task("b"))
        self.assertEqual(started["baseline"], self.second)
        self.assertEqual(sorted(self.state()["run"]["baseline"]["files"]),
                         [".nthplusio-skills/config.json", "README.md", "notes.txt"])
        self.passed("a", "b")

    def receipt(self, name):
        self.run_cli("receipt", "--task", name, "--in-place")
        return self.report()

    def test_what_the_tree_held_before_the_run_is_nobodys_change(self):
        self.begin()
        found = self.ok("receipt", "--task", "a", "--in-place")
        self.assertEqual((found["ok"], found["changed"], found["unowned"], found["baseline"]), (True, [], [], self.second))
        self.write("README.md", "edited again during the run\n")
        self.assertEqual(self.receipt("a")["unowned"], ["README.md"])
        self.write("README.md", "edited before the run\n")
        self.assertEqual(self.receipt("a")["unowned"], [])
        (self.root / "notes.txt").unlink()  # removing what was there is a change too
        self.assertEqual(self.receipt("a")["unowned"], ["notes.txt"])

    def test_a_path_a_sibling_allows_is_the_siblings_and_a_path_no_task_allows_is_unowned(self):
        self.begin()
        self.write("packages/a/new.py")
        self.write("packages/b/new.py")  # a forbids it, b allows it: in a shared tree it is b's
        found = self.ok("receipt", "--task", "a", "--in-place")
        self.assertEqual((found["changed"], found["forbidden"], found["unowned"]), (["packages/a/new.py"], [], []))
        self.assertEqual(self.ok("receipt", "--task", "b", "--in-place")["changed"], ["packages/b/new.py"])
        self.write("stray.txt")
        self.write("secrets/key")  # a forbids it and nobody allows it
        said = self.refused("receipt", "--task", "a", "--in-place")
        self.assertIn("2 changed path(s) that no task in plan.json allows (secrets/key, stray.txt)", said)
        found = self.report()
        self.assertEqual((found["ok"], found["changed"], found["forbidden"], found["unowned"]),
                         (False, ["packages/a/new.py"], ["secrets/key"], ["secrets/key", "stray.txt"]))
        self.assertEqual(self.receipt("b")["forbidden"], [])  # b forbids nothing, so nothing is held against it

    def test_a_forbidden_path_inside_the_tasks_own_paths_fails_its_receipt_alone(self):
        self.begin()
        self.write("packages/a/generated/out.py")  # a allows packages/a/** and forbids this part of it
        said = self.refused("receipt", "--task", "a", "--in-place")
        self.assertIn("1 changed path(s) in its pathsForbidden (packages/a/generated/out.py)", said)
        self.assertEqual((self.report()["forbidden"], self.report()["unowned"]), (["packages/a/generated/out.py"], []))
        self.assertTrue(self.ok("receipt", "--task", "b", "--in-place")["ok"])

    def test_a_change_committed_since_the_baseline_still_counts(self):
        self.begin()
        self.write("packages/a/new.py")
        self.write("stray.txt")
        self.commit("during the run", "packages/a/new.py", "stray.txt")
        found = self.receipt("a")
        self.assertEqual((found["changed"], found["unowned"]), (["packages/a/new.py"], ["stray.txt"]))

    def test_the_runs_own_records_are_not_a_change(self):
        self.begin()
        self.ok("note", "--message", "state.json and handoffs/ changed just now")
        self.assertEqual(self.receipt("a")["unowned"], [])

    def test_an_integration_in_place_needs_a_passing_receipt(self):
        self.begin()
        self.write("packages/a/new.py")
        self.write("stray.txt")
        self.assertIn("the receipt for a failed", self.refused("integrate", "--task", "a", "--in-place"))
        self.assertIsNone(self.row("a")["integration"])
        (self.root / "stray.txt").unlink()
        done = self.integrate("a")
        self.assertEqual((done["integration"]["mode"], done["integration"]["commit"], done["integration"]["changed"],
                          done["receipt"]["ok"]), ("in-place", None, 1, True))
        self.assertEqual(self.ok("next")["attention"], [])
        self.assertIn("--ref names the task's branch", self.refused("integrate", "--task", "b", "--in-place", "--ref", "x"))


def kind(native, model=True, workspace="shared", completion=None, **extra):
    return {**agent(native, model, workspace), "completion": completion, "follow_up": True, "launch": "tool", **extra}


AMP_LIKE = dict(delegate=[kind("thread", workspace="selectable", completion="each")],
                helper=[kind("subagent", model=False, completion="together")])


class LeadModel(Workspace):
    harness = "Amp"

    def test_file_changing_work_on_the_leads_model_needs_the_plans_say_so(self):
        self.discover("Amp", **AMP_LIKE)
        self.start(task("a"), task("look", pathsAllowed=[]), task("slice", "subplanner"), task("b", agent="helper"))
        said = self.refused("dispatch", "--task", "a", "--handle-id", "S-a", "--handle-kind", "subagent",
                            "--model", f"{OPUS}@high")
        self.assertIn("a changes files, and a subagent would run it on the lead's own model", said)
        self.assertIn('launch a kind that can be given its seat', said)
        self.assertIn('set "agent": "helper" on a in plan.json and run sync', said)
        self.assertEqual(self.row("a")["status"], "pending")
        self.assertIn("slice is a second-level lead", self.refused(
            "dispatch", "--task", "slice", "--handle-id", "S-s", "--handle-kind", "subagent", "--model", f"{OPUS}@high"))
        # Read-only work may run on the lead's model; it is counted, not refused.
        self.dispatch("look", "--handle-kind", "subagent", "--model", f"{OPUS}@high")
        # agent must match the seat: helper does not cover the lead doing it itself.
        said = self.refused("dispatch", "--task", "b", "--handle-id", "lead", "--handle-kind", "lead", "--model", OPUS)
        self.assertIn('set "agent": "lead" on b', said)
        self.dispatch("b", "--handle-kind", "subagent", "--model", f"{OPUS}@high")
        self.dispatch("a", "--handle-kind", "thread")  # a delegate given the seat needs no say-so
        self.plan(task("a"), task("look", pathsAllowed=[]), task("slice", "subplanner"), task("b", agent="helper"),
                  task("c", agent="helper"))
        self.ok("sync")
        self.dispatch("c", "--handle-kind", "subagent", "--model", f"{OPUS}@high")
        found = self.ok("next")["leadModel"]
        self.assertEqual(found, {"tasks": ["look", "b", "c"], "dispatches": 3, "of": 4})

    def test_check_init_and_sync_warn_for_each_file_changing_task_the_plan_puts_on_the_leads_model(self):
        self.discover("Amp", **AMP_LIKE)
        tasks = (task("a", agent="lead"), task("b", agent="helper"), task("c", agent="delegate"),
                 task("look", pathsAllowed=[], agent="lead"), task("final", "verifier", dependsOn=["a", "b", "c"]))
        for command in ("check", "init", "sync"):
            with self.subTest(command=command):
                self.plan(*tasks)
                warned = [w.split(":")[0] for w in self.ok(command)["warnings"] if "lead's own model" in w]
                self.assertEqual(warned, ["a", "b"])

    def test_a_delegate_kind_that_cannot_be_given_a_model_is_allowed_by_agent_helper(self):
        self.discover("Amp", delegate=[kind("cli", model=False)], helper=[])
        self.start(task("a"), task("b", agent="helper"))
        self.assertIn('set "agent": "helper" on a', self.refused("dispatch", "--task", "a", "--handle-id", "x",
                                                               "--model", OPUS))
        self.dispatch("b", "--model", OPUS)
        self.assertEqual(self.ok("next")["leadModel"]["tasks"], ["b"])

    def test_a_helper_that_can_be_given_a_model_is_not_the_leads_model(self):
        self.discover("Amp", delegate=[kind("thread")], helper=[kind("task", model=True)])
        warnings = self.start(task("b", agent="helper"))["warnings"]
        self.assertFalse([w for w in warnings if "lead's own model" in w], warnings)
        self.dispatch("b", "--handle-kind", "task")
        self.assertEqual(self.ok("next")["leadModel"], {"tasks": [], "dispatches": 0, "of": 1})


class Completion(Workspace):
    harness = "Amp"

    def test_next_says_how_each_running_task_will_report(self):
        self.discover("Amp", delegate=[kind("thread", completion="each"), kind("cron", completion="pull"),
                                       kind("mystery")], helper=[kind("subagent", model=False, completion="together")])
        reading = dict(pathsAllowed=[])
        self.start(*(task(n, **reading) for n in ("a", "b", "c", "d", "e")))
        found = self.ok("next")["agents"]["kinds"]
        self.assertEqual([(k["native"], k["completion"], k["follow_up"], k["launch"]) for k in found],
                         [("thread", "each", True, "tool"), ("cron", "pull", True, "tool"), ("mystery", None, True, "tool"),
                          ("subagent", "together", True, "tool")])
        self.dispatch("a", "--handle-kind", "subagent", "--model", OPUS)
        self.assertEqual(self.ok("next")["notices"], [])  # one together agent waits on nobody
        self.dispatch("b", "--handle-kind", "subagent", "--model", OPUS)
        self.dispatch("c", "--handle-kind", "thread")
        self.dispatch("d", "--handle-kind", "cron")
        self.dispatch("e", "--handle-kind", "mystery")
        notices = self.ok("next")["notices"]
        self.assertEqual(len(notices), 3, notices)
        self.assertIn("a, b run as subagents, whose results arrive together", notices[2])
        self.assertTrue(notices[0].startswith("d runs as a cron, which reports nothing"), notices)
        self.assertTrue(notices[1].startswith("e runs as a mystery, which has no completion on record"), notices)
        self.assertEqual([r["completion"] for r in self.ok("next")["running"]], ["together", "together", "each", "pull", None])


class StrictHandoff(Workspace):
    def tasks(self):
        return task("a"), task("check", "verifier", verifies="a")

    def test_a_value_counts_only_when_the_whole_line_is_one_allowed_value(self):
        template = "## Status\nsuccess | partial | blocked\n## Branch\n`<the branch you pushed>` or (no branch)\n"
        quoted = "You asked for:\n\n## Status\nsuccess | partial | blocked\n\nMine:\n\n## Status\nblocked\n"
        repeated = "## Status\nsuccess\n\n## Status\nblocked\n"
        for body, said in ((template, "template line"), (quoted, "template line"),
                           (repeated, "appears 2 times with different values"),
                           ("## Status\nsuccess (tests fail, see notes)\n", "not one of success, partial, blocked"),
                           ("## Status\n**success**\n## Branch\n`main` (pushed straight to main)\n", "not a branch name"),
                           ("## Status\nsuccess\n## Branch\n`fix` at the latest commit (not pushed)\n", "not a branch name"),
                           ("## Status\nsuccess\n## Branch\n`fix` (local, see notes)\n", "(not pushed)` or (no branch)"),
                           ("## Status\nsuccess\n## Verification\nunit-test-verified | not-verified\n", "template line")):
            with self.subTest(body=body):
                self.setUp()
                self.start(task("a"))
                self.dispatch("a")
                done = self.finish("a", body)
                self.assertIsNone(done["resultStatus"])
                self.assertIn(said, done["advice"][0])
                self.assertIn("Ask the agent to resend it", done["advice"][0])
                self.assertEqual(self.ok("next")["toIntegrate"], [])
        self.setUp()
        self.start(task("a"))
        self.dispatch("a")
        self.assertEqual(self.finish("a", "## Status\n`success`\n## Branch\n**orch/demo/a**\n")["resultStatus"], "success")

    def test_branch_prose_needs_a_resend_not_a_new_attempt(self):
        self.start(task("a"))
        self.dispatch("a")
        malformed = PASS.replace("`feature/actual`", "`feature/actual` (not pushed; see notes for the bundle)")
        for unchanged in (False, True):
            done = self.finish("a", malformed)
            self.assertTrue(done["ok"])
            self.assertFalse(done["handoffAccepted"])
            self.assertEqual(done["handoffStatus"], "needs-resend")
            self.assertEqual(done.get("unchanged", False), unchanged)
        found = self.ok("next")
        self.assertEqual(found["awaitingResend"][0]["attempt"], 1)
        self.assertEqual(found["awaitingResend"][0]["handoff"], "handoffs/a.1.md")
        self.assertFalse(found["settled"])
        for key in ("launchable", "retry", "exhausted", "toIntegrate", "toClose"):
            self.assertEqual(found[key], [])
        self.assertIn("resend", found["doNow"][0])
        self.assertIn("complete", found["doNow"][0])
        self.assertIn("resend", self.refused("reserve", "--task", "a"))
        self.assertIn("resend", self.refused("dispatch", "--task", "a", "--handle-id", "T-new"))
        done = self.finish("a", "## Status\npartial\n")
        self.assertTrue(done["handoffAccepted"])
        self.assertEqual(done["resultStatus"], "partial")
        found = self.ok("next")
        self.assertEqual(found["awaitingResend"], [])
        self.assertEqual(found["launches"]["used"], 1)
        self.assertEqual(found["retry"][0]["suggestedModel"], f"{SONNET}@high")

    def test_a_resent_handoff_is_recorded_beside_the_one_it_replaces(self):
        self.start(task("a", maxAttempts=1))
        self.dispatch("a")
        branch = self.row("a")["branch"]
        self.finish("a", "## Status\nsuccess | blocked\n## Branch\nwrong at abcdef1 (not pushed)\n")
        self.assertEqual((self.row("a")["branch"], self.row("a")["headCommit"]), (branch, None))
        found = self.ok("next")
        self.assertEqual((found["exhausted"], found["settled"]), ([], False))
        self.assertEqual(self.finish("a")["resultStatus"], "success")
        self.assertTrue(self.finish("a")["handoffAccepted"])
        self.assertEqual(self.row("a")["handoffPath"], "handoffs/a.1.2.md")
        self.assertTrue((self.workspace / "handoffs" / "a.1.md").exists())
        self.assertIn("not running", self.refused("complete", "--task", "a", "--result", "finished", "--handoff",
                                                  self.workspace / "handoffs" / "a.1.md"))

    def test_a_verifier_that_echoes_its_template_or_names_another_task_does_not_pass(self):
        self.start(*self.tasks())
        self.dispatch("a")
        self.finish("a")
        self.dispatch("check")
        echo = "## Verification\nlive-ui-verified | unit-test-verified | verifier-failed\n"
        self.assertIsNone(self.finish("check", echo)["resultStatus"])
        wrong = "## Verification\nlive-ui-verified\n\n## Target\n`other` at `orch/demo/other`\n"
        done = self.finish("check", wrong)
        self.assertIsNone(done["resultStatus"])
        self.assertIn("## Target names `other`, but this verifier checks a", done["advice"][0])
        found = self.ok("next")
        self.assertEqual(found["awaitingResend"][0]["task"], "check")
        self.assertEqual((found["retry"], found["toIntegrate"], found["toClose"]), ([], [], []))
        self.assertIn("resend", self.refused("reserve", "--task", "check"))
        right = "## Verification\nlive-ui-verified\n\n## Target\n`a` at `orch/demo/a`\n"
        self.assertEqual(self.finish("check", right)["resultStatus"], "success")
        self.assertEqual(self.ok("next")["toIntegrate"], ["a"])

    def test_a_verifier_that_could_not_check_is_blocked_and_the_worker_is_not_sent_back(self):
        for verdict in ("not-verified", "verifier-blocked"):
            with self.subTest(verdict=verdict):
                self.setUp()
                self.start(*self.tasks())
                self.dispatch("a")
                self.finish("a")
                self.dispatch("check")
                done = self.finish("check", f"## Verification\n{verdict}\n")
                self.assertEqual(done["resultStatus"], "blocked")
                self.assertIn("could not run its checks", done["advice"][0])
                self.assertIn("do not send a back", done["advice"][0])
                found = self.ok("next")
                self.assertEqual(([r["task"] for r in found["retry"]], found["toIntegrate"]), (["check"], []))
                self.assertIn("a finished and passed", self.refused("dispatch", "--task", "a", "--handle-id", "T-a2"))
                self.dispatch("check")


class PlanEdits(Workspace):
    def test_a_plan_edited_since_the_last_sync_is_noticed(self):
        self.start(task("build"), task("check", "verifier", verifies="build"), task("docs"))
        self.dispatch("build")
        self.plan(task("build"), task("docs", dependsOn=["build"]), task("extra"))
        handoff = self.root / "h.md"
        handoff.write_text(PASS)
        for command in (("next",), ("status",), ("dispatch", "--task", "docs", "--handle-id", "T-d"),
                        ("reserve", "--task", "docs"), ("receipt", "--task", "build", "--in-place"),
                        ("complete", "--task", "build", "--result", "finished", "--handoff", handoff),
                        ("integrate", "--task", "build", "--in-place"), ("note", "--message", "editing the plan"),
                        ("release", "--task", "docs")):
            with self.subTest(command=command[0]):
                self.assertIn("plan.json has changed since the last sync", self.refused(*command))
        self.ok("check")
        self.assertEqual(self.row("build")["status"], "running")
        self.ok("sync", seen=False)  # next refuses an edited plan, so sync needs no token
        self.ok("note", "--message", "edited the plan")
        self.finish("build")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["toIntegrate"]), (["docs", "extra"], ["build"]))


class Reservations(Workspace):
    settings = {"limits": {"concurrent": 2}}

    def test_a_task_is_on_record_before_its_launch(self):
        self.start(task("a"), task("b"), task("c", pathsAllowed=["packages/a/sub/**"]), task("d"))
        reserved = self.ok("reserve", "--task", "a")
        self.assertEqual(reserved["title"], f"{self.state()['run']['runId']} a a1")
        found = self.ok("next")
        self.assertEqual((found["launchable"], [r["task"] for r in found["reserved"]], found["serialized"]),
                         (["b"], ["a"], {"c": "a"}))
        self.assertIn(f"titled `{reserved['title']}`", found["notices"][0])
        self.assertIn("a was reserved at", self.refused("reserve", "--task", "a"))
        self.ok("reserve", "--task", "b")
        self.assertIn("2 tasks are already running or reserved", self.refused("reserve", "--task", "d"))
        self.dispatch("a")
        self.assertIsNone(self.row("a")["reserved"])
        self.ok("release", "--task", "b")
        self.assertEqual(self.ok("next")["launchable"], ["b"])
        self.assertIn("is not reserved", self.refused("release", "--task", "b"))
        said = self.refused("dispatch", "--task", "b", "--handle-id", "T-a")
        self.assertIn("T-a is already recorded for running task a", said)
        self.assertEqual(self.row("b")["status"], "pending")


class FinalCheck(Workspace):
    def test_check_warns_when_no_final_check_covers_every_file_changing_task(self):
        self.plan(task("a"), task("b"), task("look", pathsAllowed=[]))
        self.assertTrue(any(w.startswith("no final check: add a verifier with no verifies whose dependsOn lists a, b")
                            for w in self.ok("check")["warnings"]))
        self.plan(task("a"), task("b"), task("final", "verifier", dependsOn=["a"]))
        self.assertIn("no final check covers b: add them to final's dependsOn", self.ok("check")["warnings"])
        self.plan(task("a"), task("b"), task("final", "verifier", dependsOn=["a", "b"]))
        self.assertFalse([w for w in self.ok("init")["warnings"] if "final check" in w])

    def run_to_final(self):
        self.start(task("a"), task("final", "verifier", dependsOn=["a"]))
        self.dispatch("a")
        self.finish("a")
        self.integrate("a")
        self.dispatch("final")

    def test_a_passed_final_check_goes_stale_when_later_work_finishes(self):
        self.run_to_final()
        self.finish("final", "## Verification\nunit-test-verified\n")
        self.assertTrue(self.ok("next")["allPassed"])
        self.plan(task("a"), task("follow-up", pathsAllowed=["packages/a/**"]), task("final", "verifier", dependsOn=["a"]))
        self.ok("sync")
        self.dispatch("follow-up")
        self.finish("follow-up")
        found = self.ok("next")
        self.assertEqual((found["allPassed"], found["settled"]), (False, False))
        self.assertIn("follow-up finished after this check started", found["retry"][0]["reason"])

    def test_a_failed_final_check_waits_for_a_fix_that_passed_after_it(self):
        self.run_to_final()
        self.finish("final", "## Verification\nverifier-failed\n")
        found = self.ok("next")
        self.assertEqual((found["launchable"], list(found["held"]), found["settled"]), ([], ["final"], False))
        self.assertIn("no task it waits on has passed since", self.refused("dispatch", "--task", "final", "--handle-id", "T-f"))
        self.plan(task("a"), task("fix", pathsAllowed=["packages/a/**"]), task("final", "verifier", dependsOn=["a", "fix"]))
        self.ok("sync")
        self.dispatch("fix")
        self.finish("fix")
        self.integrate("fix")
        self.assertEqual(self.ok("next")["launchable"], ["final"])


class Replanning(Workspace):
    def test_a_pruned_task_put_back_runs_again_and_keeps_its_attempts(self):
        self.start(task("a"), task("c"))
        self.dispatch("c")
        self.finish("c", "## Status\nblocked\n")
        self.plan(task("a"))
        self.assertEqual(self.ok("sync")["pruned"], ["c"])
        self.plan(task("a"), task("c"))
        self.assertEqual(self.ok("sync")["restored"], ["c"])
        self.assertEqual(self.ok("next")["launchable"], ["a", "c"])
        self.assertEqual(self.dispatch("c")["attempt"], 2)
        self.dispatch("a")
        self.finish("a")
        self.assertFalse(self.ok("next")["allPassed"])
        self.assertEqual(len(self.row("c")["history"]), 2)

    def test_a_restored_task_that_used_its_attempts_stays_exhausted(self):
        self.start(task("c", maxAttempts=1))
        self.dispatch("c")
        self.finish("c", "## Status\nblocked\n")
        self.plan(task("c", maxAttempts=1), task("z"))
        self.ok("sync")
        self.plan(task("z"))
        self.ok("sync")
        self.plan(task("c", maxAttempts=1), task("z"))
        self.ok("sync")
        self.assertEqual(self.ok("next")["exhausted"][0]["task"], "c")
        # Restored and pending, it leaves the plan once more: it is pruned again, not forgotten.
        self.plan(task("z"))
        self.assertEqual(self.ok("sync")["pruned"], ["c"])
        self.plan(task("c", maxAttempts=1), task("z"))
        self.ok("sync")
        self.assertEqual(self.ok("next")["exhausted"][0]["task"], "c")
        self.assertIn("used its 1 attempts", self.refused("dispatch", "--task", "c", "--handle-id", "x"))


    def test_a_finished_task_that_a_plan_only_left_out_keeps_its_record(self):
        def sync(*tasks):
            self.plan(*tasks)
            return self.ok("sync")

        def record():
            fields = ("status", "resultStatus", "verification", "integration", "handoffPath")
            return {name: {key: self.row(name)[key] for key in fields} for name in ("a", "check")}

        a, check, b = task("a"), task("check", "verifier", verifies="a"), task("b")
        self.start(a, check, b)
        self.dispatch("a")
        self.finish("a")
        self.dispatch("check")
        self.finish("check", "## Verification\nunit-test-verified\n")
        self.integrate("a")
        finished = record()
        self.assertIsNotNone(finished["a"]["integration"])
        self.assertEqual(finished["a"]["verification"], "unit-test-verified")
        self.assertEqual(sorted(sync(b)["pruned"]), ["a", "check"])
        self.assertEqual(sorted(sync(a, check, b)["restored"]), ["a", "check"])
        self.assertEqual(record(), finished)
        sync(b)
        sync({**a, "scopedGoal": "Do a another way"}, check, b)
        self.assertEqual(record(), {"a": {"status": "pending", "resultStatus": None, "verification": None,
                                          "integration": None, "handoffPath": None}, "check": finished["check"]})


class Settings(Workspace):
    settings = {"limits": {"concurrent": 3}}

    def test_a_refresh_prints_the_old_and_new_limits_and_reads_the_runs_own_root(self):
        self.start(task("a"))
        config = self.root / ".nthplusio-skills" / "config.json"
        config.write_text(json.dumps({"schema_version": 1, "sections": {"orchestrate": {"seats": PINNED, "limits": {"concurrent": 7}}}}))
        # From another directory and with no --root: the run's recorded root still applies.
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), "sync", str(self.workspace), "--writer", "lead",
                               "--refresh-settings", "--seen", token(self.workspace)], capture_output=True, text=True, env=self.env, cwd=tempfile.gettempdir())
        self.assertEqual(done.returncode, 0, done.stderr)
        limits = json.loads(done.stdout)["limits"]
        self.assertEqual((limits["before"]["concurrent"], limits["after"]["concurrent"]), (3, 7))
        found = self.ok("next")
        self.assertIn("limits changed from", found["attention"][-1]["message"])
        self.assertEqual(found["free"], 7)


class RenamedSettings(Workspace):
    settings = {"seats": {"worker": f"{SONNET}@low", "worker_judgment": f"{OPUS}@low"},
                "backup_seats": {"worker_mechanical": "other/copy@medium"}, "limits": {"watchdog_continuations": 1}}

    def test_settings_saved_under_the_old_names_are_used_and_each_is_named_for_renaming(self):
        # Catches: an old key failing as unknown, being dropped for the default, or renamed without telling the owner.
        warnings = self.start(task("a"))["warnings"]
        for old, new in (("seats.worker", "seats.general"), ("seats.worker_judgment", "seats.judgment"),
                         ("backup_seats.worker_mechanical", "backup_seats.mechanical"),
                         ("limits.watchdog_continuations", "limits.watchdog_wakes")):
            self.assertIn(f"orchestrate.{old}; rename it to orchestrate.{new}", "\n".join(warnings))
        frozen = self.state()["run"]["settings"]
        self.assertEqual((frozen["seats"]["general"], frozen["seats"]["judgment"], frozen["backup_seats"],
                          frozen["limits"]["watchdog_wakes"]),
                         (f"{SONNET}@low", f"{OPUS}@low", {"mechanical": "other/copy@medium"}, 1))
        self.assertFalse({"worker", "worker_judgment"} & frozen["seats"].keys())

    def test_a_plan_task_on_an_old_seat_key_still_runs_and_is_named_for_renaming(self):
        self.plan(task("a", seat="worker_judgment", seatReason="two sources disagree", model=f"{OPUS}@low"))
        warnings = self.ok("check")["warnings"]
        self.assertIn("a: seat worker_judgment is now judgment; rename it in plan.json", warnings)
        self.assertEqual(self.start(task("a", seat="worker_judgment", seatReason="two sources disagree",
                                        model=f"{OPUS}@low"))["tasks"], 1)


class Timing(Workspace):
    settings = {"limits": {"hours": 1, "task_hours": 2}}

    def test_overdue_work_is_listed_and_the_hours_budget_stops_launches(self):
        self.start(task("a"), task("b"), task("c"))
        self.dispatch("a")
        self.dispatch("b")
        self.assertEqual(self.ok("next")["overdue"], [])
        self.edit_state(lambda s: s["tasks"][0].update(startedAt="2026-01-01T00:00:00+00:00"))
        found = self.ok("next")
        self.assertEqual(([o["task"] for o in found["overdue"]], found["launchable"]), (["a"], ["c"]))
        self.edit_state(lambda s: s["run"].update(startedAt="2026-01-01T00:00:00+00:00"))
        self.assertEqual(self.ok("next")["launchable"], [])
        self.assertIn("used its 1-hour budget", self.refused("dispatch", "--task", "c", "--handle-id", "T-c"))

    def test_no_time_limit_is_set_by_default(self):
        defaults = json.loads((SKILL / "config" / "orchestrate.section.json").read_text())["properties"]["limits"]
        self.assertEqual((defaults["properties"]["hours"]["default"], defaults["properties"]["task_hours"]["default"]), (0, 0))


class Defaults(Workspace):
    def test_with_no_time_settings_nothing_is_overdue_or_out_of_hours(self):
        self.start(task("a"), task("b"))
        self.dispatch("a")
        self.edit_state(lambda s: (s["run"].update(startedAt="2026-01-01T00:00:00+00:00"),
                                   s["tasks"][0].update(startedAt="2026-01-01T00:00:00+00:00")))
        found = self.ok("next")
        self.assertEqual((found["overdue"], found["launchable"], found["taskHours"]), ([], ["b"], None))
        self.dispatch("b")


class LaunchRecord(Workspace):
    harness = "claude-code"

    def test_only_local_lead_work_can_use_wait(self):
        self.discover("Claude Code", delegate=[agent("cloud")], helper=[agent("task")])
        self.start(task("a", pathsAllowed=[]))
        for handle in ("cloud", "task"):
            error = self.refused("dispatch", "--task", "a", "--handle-id", "T-a", "--handle-kind", handle,
                                 "--collect", "wait")
            self.assertIn("--collect report", error)
            self.assertEqual(self.row("a")["history"], [])
        self.ok("dispatch", "--task", "a", "--handle-id", "lead", "--handle-kind", "lead", "--model", OPUS,
                "--collect", "wait", brief=False)
        self.assertEqual(self.row("a")["history"][0]["collect"], "wait")

    def test_where_the_agent_works_and_how_it_reports_are_kept_per_attempt(self):
        self.start(task("a"), task("b"))
        self.dispatch("a", "--where", "../wt-a", "--route", "shared")
        entry = self.row("a")["history"][0]
        self.assertEqual((entry["where"], entry["route"], entry["collect"]), ("../wt-a", "shared", "report"))
        self.edit_state(lambda state: state["tasks"][0]["history"][0].update(collect="wait"))
        self.ok("complete", "--task", "a", "--result", "error")
        self.assertEqual((self.row("a")["status"], self.row("a")["handoffPath"]), ("error", None))
        self.dispatch("a")
        self.assertEqual([h["collect"] for h in self.row("a")["history"]], ["wait", "report"])
        self.assertIn("--handoff is required with --result finished",
                      self.refused("complete", "--task", "a", "--result", "finished"))

    def test_an_isolated_agent_takes_unpushed_work_by_file_transfer(self):
        self.discover("Claude Code", delegate=[agent("cloud", workspace="isolated")], helper=[agent("task")])
        self.start(task("a"), task("b"))
        said = self.refused("dispatch", "--task", "a", "--handle-id", "x", "--handle-kind", "cloud")
        self.assertIn("record the launch with --route transfer", said)
        self.assertIn("does not allow pushing branches", self.refused(
            "dispatch", "--task", "a", "--handle-id", "x", "--handle-kind", "cloud", "--route", "push"))
        self.assertEqual(self.row("a")["status"], "pending")
        # Any kind: a pushed branch needs leave to push.
        self.assertIn("--route push says the agent's starting work reached it on a pushed branch", self.refused(
            "dispatch", "--task", "b", "--handle-id", "y", "--handle-kind", "task", "--route", "push"))
        self.assertEqual(self.row("b")["status"], "pending")
        self.dispatch("a", "--handle-kind", "cloud", "--route", "transfer", "--where", "its own cloud session")
        entry = self.row("a")["history"][0]
        self.assertEqual((entry["route"], entry["collect"]), ("transfer", "report"))


class PathGuard(Workspace):
    def test_every_task_type_and_a_running_task_removed_from_the_plan_are_guarded(self):
        self.start(task("a", pathsAllowed=["packages/ui/**"]), task("slice", "subplanner", pathsAllowed=["packages/ui/**"]))
        self.dispatch("a")
        self.assertIn("also owns", self.refused("dispatch", "--task", "slice", "--handle-id", "T-s"))
        self.plan(task("slice", "subplanner", pathsAllowed=["packages/x/**"]), task("a2", pathsAllowed=["packages/ui/**"]))
        self.assertEqual(self.ok("sync")["stillRunning"], ["a"])
        self.assertEqual(self.ok("next")["serialized"], {"a2": "a"})
        self.assertIn("running task a also owns", self.refused("dispatch", "--task", "a2", "--handle-id", "T-a2"))

    def test_agents_in_separate_checkouts_get_a_warning_not_a_refusal(self):
        self.discover("Claude Code", delegate=[agent("cloud", workspace="isolated"), agent("bg", workspace="selectable")])
        self.harness = "claude-code"
        pushing = {"pushBranches": True, "openPullRequest": False, "offLimits": []}
        self.start(task("one", pathsAllowed=["src/**"]), task("two", pathsAllowed=["src/**"]),
                   task("three", pathsAllowed=["src/**"]), authority=pushing)
        self.dispatch("one", "--handle-kind", "cloud")
        # next cannot know where an offered task will work, so it offers one of two overlapping tasks at a time.
        self.assertEqual((self.ok("next")["serialized"], self.ok("next")["overlaps"]), ({"three": "two"}, {"two": "one"}))
        done = self.dispatch("two", "--handle-kind", "bg", "--route", "push")
        self.assertIn("they work in separate checkouts", done["warnings"][0])
        # A selectable kind with no route on record may be in the shared checkout: two is not, so three only warns.
        self.assertEqual(self.dispatch("three", "--handle-kind", "bg")["warnings"][0][:22], "three may write src/**")


class Whereabouts(Workspace):
    def test_success_with_no_branch_outside_the_checkout_is_held_until_found(self):
        self.start(task("a"), task("b"), task("look", pathsAllowed=[]))
        self.dispatch("a")
        done = self.finish("a", "## Status\nsuccess\n## Branch\n(no branch)\n")
        self.assertEqual(done["whereabouts"], "unknown")
        self.assertIn("nobody knows where its work is", done["advice"][0])
        self.dispatch("b", "--route", "shared")
        self.assertEqual(self.finish("b", "## Status\nsuccess\n")["whereabouts"], "in-place")
        self.dispatch("look")
        self.assertIsNone(self.finish("look", "## Status\nsuccess\n")["whereabouts"])
        found = self.ok("next")
        self.assertEqual((found["toIntegrate"], found["unlocated"]), (["b"], ["a"]))
        self.integrate("a")  # the lead found it and brought it in
        self.assertEqual(self.ok("next")["unlocated"], [])

    def test_a_branch_its_agent_did_not_push_is_brought_over_by_file_transfer(self):
        self.start(task("a"), task("b"), task("c"))
        self.dispatch("a", "--route", "transfer")
        done = self.finish("a", "## Status\nsuccess\n## Branch\n`usage-at-price` at `c1567cbe262f2fe0c4329e5dd4575f1541284dad` "
                                "(local only, not pushed)\n## Verification\nunit-test-verified\n")
        self.assertEqual((done["whereabouts"], done["advice"]), ("local-branch", []))
        row = self.row("a")
        self.assertEqual((row["branch"], row["headCommit"]), ("usage-at-price", "c1567cbe262f2fe0c4329e5dd4575f1541284dad"))
        found = self.ok("next")
        self.assertEqual((found["toIntegrate"], found["unlocated"]), (["a"], []))
        step = next(step for step in found["doNow"] if step.startswith("Integrate a:"))
        for part in ("usage-at-price at c1567cbe262f2fe0c4329e5dd4575f1541284dad is not pushed and is not in your checkout",
                     "file transfer", "receipt", "--task a --in-place"):
            self.assertIn(part, step)
        self.assertNotIn("--ref", step)
        # In a checkout it shares with the lead, the branch is there to merge: nothing to bring over.
        self.dispatch("b", "--route", "shared")
        self.assertEqual(self.finish("b", "## Status\nsuccess\n## Branch\nfix-b (not pushed)\n")["whereabouts"], "branch")
        # A commit named after a pushed branch is kept, and the branch is where the work is.
        self.dispatch("c", "--route", "transfer")
        self.assertEqual(self.finish("c", "## Status\nsuccess\n## Branch\n`fix-c` at 3f2a9c1\n")["whereabouts"], "branch")
        self.assertEqual((self.row("c")["branch"], self.row("c")["headCommit"], self.row("b")["headCommit"]),
                         ("fix-c", "3f2a9c1", None))


class Recovery(Workspace):
    def test_a_lock_left_by_a_process_that_is_gone_is_cleared(self):
        self.start(task("a"))
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        (self.workspace / ".run.lock").write_text(str(gone.pid))
        self.ok("note", "--message", "after a crash")
        (self.workspace / ".run.lock").write_text(str(os.getpid()))
        self.assertIn("another recorder command holds", self.refused("note", "--message", "x"))

    def test_init_does_not_start_over_on_top_of_saved_handoffs(self):
        self.start(task("a"))
        self.dispatch("a")
        self.finish("a")
        (self.workspace / "state.json").unlink()
        said = self.refused("init")
        self.assertIn("handoffs already holds 1 handoff(s) (a.1.md)", said)
        self.assertIn("restore state.json from state.json.bak", said)

    def test_each_save_keeps_the_one_before(self):
        self.start(task("a"))
        self.dispatch("a")
        before = self.state()
        self.ok("note", "--message", "x")
        backup = json.loads((self.workspace / "state.json.bak").read_text())
        self.assertEqual((backup, self.state()["run"]["revision"]), (before, before["run"]["revision"] + 1))

    def test_a_restarted_lead_takes_the_run_over_on_record(self):
        self.start(task("a"))
        self.assertIn("takeover --writer lead-2 --from lead", self.refused("note", "--message", "x", writer="lead-2"))
        self.assertIn("--from must name the run's current writer, lead",
                      self.refused("takeover", "--from", "someone", writer="lead-2"))
        self.assertEqual(self.ok("takeover", "--from", "lead", writer="lead-2")["from"], "lead")
        self.ok("note", "--message", "x", writer="lead-2")
        self.assertIn("only writer is lead-2", self.refused("note", "--message", "x"))
        self.assertIn("takeover: lead-2 took the run over from lead", self.ok("next")["attention"][0]["message"])


class StatusIntegration(Workspace):
    def test_the_status_file_says_whether_a_passed_task_is_integrated(self):
        self.start(task("a"), task("b"))
        for name in "ab":
            self.dispatch(name)
            self.finish(name)
        self.integrate("a")
        self.ok("status")
        work = {t["id"]: t["work"] for t in json.loads((self.workspace / "status.json").read_text())["tasks"]}
        self.assertEqual((work["a"]["state"], work["b"]["state"]), ("delivered", "awaiting_acceptance"))
        self.assertIn("integrated", work["a"]["reason"])
        self.assertEqual(work["b"]["summary"], "Passed; not yet brought into the result.")


class VersionTwoRun(Workspace):
    """A workspace the script wrote at schemaVersion 2, before this version: kept as evals/fixtures/v2-run."""
    harness = "Amp"

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.workspace)
        shutil.copytree(Path(__file__).parent / "fixtures" / "v2-run", self.workspace)
        self.discover("Amp", **AMP_LIKE)

    def test_it_is_read_and_sync_brings_it_to_the_new_shape(self):
        self.assertEqual(self.state()["run"]["schemaVersion"], 2)
        found = self.ok("next")
        self.assertIn("written at schemaVersion 2. Run sync --writer T-lead", found["notices"][0])
        self.assertEqual(([r["task"] for r in found["running"]], found["leadModel"]),
                         (["b", "own"], {"tasks": ["b", "own"], "dispatches": 2, "of": 5}))
        self.assertIn("run sync --writer T-lead once", self.refused("note", "--message", "x", writer="T-lead"))
        self.assertEqual(self.ok("sync", writer="T-lead")["upgradedFrom"], 2)
        state = self.state()
        self.assertEqual((state["run"]["schemaVersion"], state["run"]["planDigest"] is not None), (CURRENT_SCHEMA, True))
        self.assertEqual([k["completion"] for k in state["run"]["agents"]["kinds"]], ["each", "together"])
        rows = {r["name"]: r for r in state["tasks"]}
        self.assertEqual((rows["b"]["paths"], rows["c"]["status"], rows["a"]["integration"]["mode"]),
                         ({"allowed": ["packages/b/**"], "forbidden": []}, "pruned", "in-place"))
        self.ok("note", "--message", "x", writer="T-lead")
        self.assertFalse([n for n in self.ok("next")["notices"] if "schemaVersion" in n])


CLOSES = {"pushBranches": False, "openPullRequest": False, "offLimits": [], "closeWorkers": True}


class Closing(Workspace):
    harness = "Amp"

    def setUp(self):
        super().setUp()
        self.discover("Amp", **AMP_LIKE)

    def to_close(self):
        return sorted(item["agentId"] for item in self.ok("next")["toClose"])

    def test_the_lead_closes_on_its_own_when_authority_does_not_say_to_ask(self):
        self.plan(task("a", pathsAllowed=[]), authority={"pushBranches": False, "openPullRequest": False, "offLimits": []})
        self.assertFalse([w for w in self.ok("check")["warnings"] if "closeWorkers" in w])
        self.ok("init")
        self.dispatch("a", "--handle-kind", "thread")
        self.finish("a")
        found = self.ok("next")
        self.assertEqual((found["closing"]["closeWorkers"], [(i["agentId"], i["askOwner"]) for i in found["toClose"]]),
                         (True, [("T-a", False)]))
        self.assertIn("close finished workers yourself", " ".join(found["rules"]))
        self.assertFalse(self.ok("close", "--handle-id", "T-a")["closed"]["ownerAgreed"])

    def test_only_a_delegate_nothing_more_is_needed_from_is_listed(self):
        self.start(task("a"), task("check", "verifier", verifies="a"), task("r"),
                   task("h", pathsAllowed=[]), task("look", pathsAllowed=[]), authority=CLOSES)
        self.dispatch("a", "--handle-kind", "thread")
        self.finish("a")
        self.assertEqual(self.to_close(), [])
        self.assertIn("its check has not passed yet", self.refused("close", "--handle-id", "T-a"))
        self.dispatch("check", "--handle-kind", "thread")
        self.finish("check", "## Verification\nunit-test-verified\n")
        self.assertEqual(self.to_close(), ["T-check"])
        self.assertIn("not recorded as integrated yet", self.refused("close", "--handle-id", "T-a"))
        self.integrate("a")
        self.assertEqual(self.to_close(), ["T-a", "T-check"])
        # A retry may go back to the same agent; once a new agent takes it, the old one is free.
        self.ok("dispatch", "--task", "r", "--handle-id", "T-r1", "--handle-kind", "thread")
        self.assertIn("it is still running", self.refused("close", "--handle-id", "T-r1"))
        self.finish("r", "## Status\nblocked\n")
        self.assertIn("a retry is still possible", self.refused("close", "--handle-id", "T-r1"))
        self.ok("dispatch", "--task", "r", "--handle-id", "T-r2", "--handle-kind", "thread")
        self.assertEqual(self.to_close(), ["T-a", "T-check", "T-r1"])
        # A helper ends by itself, and the lead is the lead.
        self.dispatch("h", "--handle-kind", "subagent", "--model", OPUS)
        self.finish("h")
        self.ok("dispatch", "--task", "look", "--handle-id", "lead", "--handle-kind", "lead", "--model", OPUS)
        self.finish("look")
        self.assertEqual(self.to_close(), ["T-a", "T-check", "T-r1"])
        self.assertIn("is a helper, which ends by itself", self.refused("close", "--handle-id", "T-h"))
        self.assertIn("it is you, the lead", self.refused("close", "--handle-id", "lead"))
        self.assertIn("not a handle any dispatch recorded", self.refused("close", "--handle-id", "T-zzz"))

    def test_a_cancelled_or_pruned_task_frees_its_agent(self):
        self.start(task("c"), task("p"), authority=CLOSES)
        self.dispatch("c", "--handle-kind", "thread")
        self.ok("complete", "--task", "c", "--result", "cancelled")
        self.dispatch("p", "--handle-kind", "thread")
        self.finish("p", "## Status\nblocked\n")
        self.assertEqual(self.to_close(), ["T-c"])
        self.plan(task("c"), authority=CLOSES)
        self.ok("sync")
        self.assertEqual(self.to_close(), ["T-c", "T-p"])

    def test_closing_is_recorded_and_needs_the_owners_leave_unless_authority_gives_it(self):
        self.start(task("a", pathsAllowed=[]), task("b"))
        self.dispatch("a", "--handle-kind", "thread")
        self.finish("a")
        said = self.refused("close", "--handle-id", "T-a")
        self.assertIn("this run's authority says to ask before you close a worker. Ask the owner through "
                      "decision-needed", said)
        ask, *rest = self.ok("next")["doNow"]  # asking comes first, once, and the close waits for the answer
        close = next(step for step in rest if "T-a" in step)
        self.assertTrue(ask.startswith("Ask the owner, in one decision-needed card, whether you may close T-a: "
                                       "authority says to ask"), ask)
        self.assertTrue(close.startswith("Once the owner has agreed, close T-a (a)") and "--owner-agreed" in close, close)
        done = self.ok("close", "--handle-id", "T-a", "--owner-agreed")
        self.assertEqual((done["closed"]["ownerAgreed"], done["toClose"]), (True, []))
        self.assertTrue(self.ok("close", "--handle-id", "T-a")["unchanged"])
        self.assertIn("T-a is recorded as closed", self.refused("dispatch", "--task", "b", "--handle-id", "T-a",
                                                                "--handle-kind", "thread"))
        self.ok("status")
        owners = {t["id"]: t["worker"] for t in json.loads((self.workspace / "status.json").read_text())["tasks"]}
        self.assertEqual((owners["a"]["state"], owners["b"]["state"]), ("closed", "waiting"))
        self.plan(task("a", pathsAllowed=[]), task("b"), authority=CLOSES)
        self.ok("sync")
        self.dispatch("b", "--handle-kind", "thread")
        self.finish("b")
        self.integrate("b")
        self.assertFalse(self.ok("close", "--handle-id", "T-b")["closed"]["ownerAgreed"])

    def test_an_agent_the_run_did_not_dispatch_is_adopted_and_closed_only_with_the_owners_leave(self):
        self.start(task("a", pathsAllowed=[]), authority=CLOSES)
        self.assertIn("record an agent this run did not dispatch with adopt first", self.refused("close", "--handle-id", "T-old"))
        self.assertIn("--note is empty", self.refused("adopt", "--handle-id", "T-old", "--note", " "))
        self.assertIn("is you, the lead", self.refused("adopt", "--handle-id", "lead", "--note", "x"))
        self.assertIn("it ends by itself", self.refused("adopt", "--handle-id", "S-1", "--handle-kind", "subagent",
                                                        "--note", "x"))
        note = ("--note", "UI audit from before the run;  its report is in docs/audit.md")
        done = self.ok("adopt", "--handle-id", "T-old", *note)
        self.assertEqual((done["adopted"]["handleKind"], done["adopted"]["note"], done["adopted"]["closed"]),
                         ("thread", "UI audit from before the run; its report is in docs/audit.md", None))
        self.assertTrue(self.ok("adopt", "--handle-id", "T-old", *note)["unchanged"])
        found = self.ok("next")
        # Authority covers the workers the run dispatched. This one holds no slot, and the owner is asked.
        self.assertEqual(([(i["agentId"], i["task"], i["askOwner"]) for i in found["toClose"]],
                          found["workers"]["finishedStillOpen"]), ([("T-old", None, True)], 0))
        self.assertTrue(found["doNow"][0].startswith("Ask the owner, in one decision-needed card, whether you may "
                                                     "close T-old: the run did not dispatch an adopted agent"))
        self.assertIn("this run did not dispatch it", self.refused("close", "--handle-id", "T-old"))
        self.dispatch("a", "--handle-kind", "thread")
        self.finish("a")
        self.assertIn("T-a already ran a in this run", self.refused("adopt", "--handle-id", "T-a", "--note", "x"))
        self.ok("report")
        self.assertIn("- T-old (thread, adopted: UI audit from before the run; its report is in docs/audit.md)",
                      (self.workspace / "report.md").read_text())
        done = self.ok("close", "--handle-id", "T-old", "--owner-agreed")
        self.assertEqual((done["closed"]["ownerAgreed"], [i["agentId"] for i in done["toClose"]]), (True, ["T-a"]))
        self.assertTrue(self.state()["adopted"][0]["closed"]["ownerAgreed"])
        self.ok("report")
        self.assertNotIn("T-old", (self.workspace / "report.md").read_text())

    def test_an_adopted_agent_given_a_task_waits_for_that_task_like_any_worker(self):
        self.start(task("a", pathsAllowed=[]), task("b", pathsAllowed=[]), authority=CLOSES)
        self.ok("adopt", "--handle-id", "T-old", "--note", "Started before the run; it knows the billing code.")
        self.ok("dispatch", "--task", "a", "--handle-id", "T-old", "--handle-kind", "thread")
        self.assertEqual(self.to_close(), [])
        self.assertIn("a: it is still running", self.refused("close", "--handle-id", "T-old", "--owner-agreed"))
        self.finish("a")
        # The run gave it work, so it is one of the run's workers now: closed on the lead's own authority.
        found = self.ok("next")
        self.assertEqual([(i["agentId"], i["task"], i["askOwner"]) for i in found["toClose"]], [("T-old", "a", False)])
        self.ok("close", "--handle-id", "T-old")
        self.assertIn("T-old is recorded as closed", self.refused("dispatch", "--task", "b", "--handle-id", "T-old",
                                                                  "--handle-kind", "thread"))
        self.assertIsNotNone(self.state()["adopted"][0]["closed"])

    def test_how_to_close_and_what_to_keep_come_from_discovery(self):
        saved = {"schema_version": 2, "harnesses": {"Amp": {
            "terms": {"delegate": [kind("thread")], "helper": []},
            "delegates": {"close": "archive the thread"}, "evidence": {"retain_before_close": "push its branch"}}}}
        (self.root / ".nthplusio-skills" / "discovery.json").write_text(json.dumps(saved))
        self.start(task("a"))
        self.assertEqual(self.ok("next")["closing"], {"how": "archive the thread", "retain": "push its branch",
                                                      "closeWorkers": False})


class Slots(Workspace):
    """A finished worker the lead may close holds a worker slot until it is closed."""
    settings = {"limits": {"concurrent": 2}}
    harness = "Amp"

    def setUp(self):
        super().setUp()
        self.discover("Amp", **AMP_LIKE)

    def one_finished_one_running(self, **top):
        self.start(*(task(name, pathsAllowed=[]) for name in "abcd"), **top)
        self.dispatch("a", "--handle-kind", "thread")
        self.dispatch("b", "--handle-kind", "thread")
        self.finish("a")

    def test_a_finished_worker_left_open_holds_a_slot_until_it_is_closed(self):
        self.one_finished_one_running(authority=CLOSES)
        found = self.ok("next")
        self.assertEqual((found["workers"], found["free"], found["launchable"]),
                         ({"atOnce": 2, "running": 1, "reserved": 0, "finishedStillOpen": 1}, 0, []))
        self.assertIn("(T-a) and hold 1 of the run's 2 worker slots", " ".join(found["notices"]))
        self.assertTrue(found["doNow"][0].startswith("Inspect b:"), found["doNow"])
        self.assertTrue(any(step.startswith("Close T-a") for step in found["doNow"]), found["doNow"])
        self.assertIn("T-a finished and is still open, which holds a slot", self.refused("reserve", "--task", "c"))
        said = self.refused("dispatch", "--task", "c", "--handle-id", "T-c", "--handle-kind", "thread")
        self.assertIn("stop the agent you launched and close each agent next lists under toClose", said)
        self.assertEqual(self.row("c")["status"], "pending")
        self.ok("close", "--handle-id", "T-a")
        found = self.ok("next")
        self.assertEqual((found["workers"]["finishedStillOpen"], found["launchable"]), (0, ["c"]))
        self.ok("reserve", "--task", "c")

    def test_a_task_given_to_the_finished_agent_takes_the_slot_it_holds(self):
        self.one_finished_one_running(authority=CLOSES)
        self.refused("reserve", "--task", "c")
        self.ok("reserve", "--task", "c", "--reuse", "T-a")
        self.assertIn("reserved for T-a", self.refused("dispatch", "--task", "c", "--handle-id", "T-new",
                                                       "--handle-kind", "thread"))
        self.ok("dispatch", "--task", "c", "--handle-id", "T-a", "--handle-kind", "thread")
        found = self.ok("next")
        self.assertEqual((found["workers"], found["toClose"]),
                         ({"atOnce": 2, "running": 2, "reserved": 0, "finishedStillOpen": 0}, []))

    def test_an_agent_the_owner_must_agree_to_close_holds_no_slot(self):
        self.one_finished_one_running()  # this plan's authority says closeWorkers false
        found = self.ok("next")
        self.assertEqual((found["workers"]["finishedStillOpen"], found["launchable"],
                          [(i["agentId"], i["askOwner"]) for i in found["toClose"]]), (0, ["c"], [("T-a", True)]))
        self.ok("reserve", "--task", "c")


class LaunchCount(Workspace):
    settings = {"limits": {"concurrent": 3}}

    def test_worker_slots_recycle_past_twenty_launches_and_the_final_check_is_still_required(self):
        names = [f"review-{i:02}" for i in range(21)]
        self.start(*(task(name, pathsAllowed=[]) for name in names),
                   task("final", "verifier", dependsOn=names), authority=CLOSES)
        for start in range(0, len(names), 3):
            batch = names[start:start + 3]
            found = self.ok("next")
            self.assertEqual((found["free"], found["launchable"]), (3, batch))
            self.assertEqual(found["launches"], {"used": start})
            self.assertNotIn("launchNeeds", found)
            self.assertNotIn("launches are left", " ".join(found["notices"]))
            for name in batch:
                self.dispatch(name, "--handle-kind", "thread")
            self.assertEqual(self.ok("next")["free"], 0)
            for name in batch:
                self.finish(name)
                self.ok("close", "--handle-id", f"T-{name}")
        found = self.ok("next")
        self.assertEqual((found["settled"], found["launchable"]), (False, ["final"]))
        self.dispatch("final")
        self.finish("final", "## Verification\nunit-test-verified\n")
        found = self.ok("next")
        self.assertEqual(found["launches"], {"used": 22})
        self.assertTrue(found["settled"] and found["allPassed"])


class Reports(Workspace):
    settings = {"retry": {"rounds": 0}}
    harness = "Amp"

    def setUp(self):
        super().setUp()
        self.discover("Amp", **AMP_LIKE)

    def report(self):
        done = self.ok("report")
        self.assertEqual(done["report"], str(self.workspace / "report.md"))
        return (self.workspace / "report.md").read_text()

    def test_mid_run_the_report_says_where_the_run_stands(self):
        self.start(task("build"), task("docs", dependsOn=["build"]), task("flaky", agent="helper"), task("a"),
                   task("final", "verifier", dependsOn=["build", "docs", "flaky", "a"]), authority=CLOSES)
        self.dispatch("build", "--handle-kind", "thread")
        self.dispatch("flaky", "--handle-kind", "subagent", "--model", f"{OPUS}@high")
        self.finish("flaky", "## Status\nblocked\n")
        self.dispatch("a", "--handle-kind", "thread", "--route", "shared")
        self.finish("a")
        before = self.state()
        text = self.report()
        self.assertEqual(self.state(), before)  # reading the run changes nothing
        for line in ("# Progress: ", "Goal: Ship it",
                     "5 task(s): 1 passed, not integrated, 1 not seen lately, 2 waiting or ready, 1 in trouble.",
                     f"- build: thread T-build on {SONNET}@high, attempt 1, dispatched 0.0 h ago; its agent has not been inspected since "
                     "dispatch",
                     "- docs waits on build", "- flaky: needs review after attempt 1",
                     "- Launches: 3, retries included.", "- Workers at once: at most 5.",
                     "- On the lead's model: 1 of 3 dispatch(es) (flaky).", "- Integrate: a.",
                     "## What the recorder cannot know", "- What is pushed or published"):
            self.assertIn(line, text)
        self.assertLess(len(text.splitlines()), 45)

    def test_settled_the_report_is_the_base_of_the_final_report(self):
        self.start(task("a", maxAttempts=2), task("check", "verifier", verifies="a"), task("gone"),
                   task("final", "verifier", dependsOn=["a"]), authority=CLOSES)
        self.dispatch("a", "--handle-kind", "thread", "--route", "shared")
        self.finish("a", "## Status\nblocked\n")
        self.dispatch("a", "--handle-kind", "thread", "--route", "shared", "--model", f"{OPUS}@high")
        self.finish("a", "## Status\nsuccess\n## Verification\ntype-check-only\nSee https://example.org/pull/42\n")
        self.dispatch("check", "--handle-kind", "thread")
        self.finish("check", "## Verification\nunit-test-verified\n")
        self.integrate("a")
        self.dispatch("final", "--handle-kind", "thread")
        self.finish("final", "## Verification\nlive-ui-verified\n")
        self.plan(task("a", maxAttempts=2), task("check", "verifier", verifies="a"),
                  task("final", "verifier", dependsOn=["a"]), authority=CLOSES)
        self.ok("sync")
        self.ok("close", "--handle-id", "T-check")
        text = self.report()
        for line in ("# Final report: ",
                     f"| a | worker | {SONNET}@high then {OPUS}@high | 2 | unit-test-verified (verifier check) | in place | #42 |",
                     "- final: live-ui-verified, handoffs/final.1.md", "## Failed or removed",
                     "- T-a (thread, a)", "- T-final (thread, final)",
                     "Authority: push branches no; open a pull request no; off limits: none named; close finished "
                     "workers yourself."):
            self.assertIn(line, text)
        self.assertNotIn("- T-check (thread", text)

    def test_next_says_what_happened_since_the_last_report(self):
        self.start(task("a"), task("b"), authority=CLOSES)
        self.dispatch("a", "--handle-kind", "thread", "--route", "shared")
        self.finish("a")
        self.integrate("a")
        found = self.ok("next")
        self.assertEqual([item["event"] for item in found["sinceReport"]], ["a was integrated"])
        self.assertIn("Since the last report (none written yet): a was integrated", found["notices"][-1])
        self.edit_state(lambda s: s["tasks"][0]["integration"].update(at="2026-01-01T00:00:00+00:00"))
        self.report()
        self.assertEqual(self.ok("next")["sinceReport"], [])
        self.dispatch("b", "--handle-kind", "thread")
        self.finish("b", "## Status\nblocked\n")
        found = self.ok("next")
        self.assertFalse(found["settled"])
        self.assertEqual([item["event"] for item in found["sinceReport"]], ["b needs review after attempt 1"])


RULES_WORDS = 150  # every command prints the rules, so they stay short


def words(rules):
    return sum(len(rule.split()) for rule in rules)


class StandingRules(Workspace):
    def test_every_command_ends_its_output_with_the_standing_rules(self):
        self.plan(task("a"), task("b"), task("c", pathsAllowed=[]), authority=CLOSES)
        handoff = self.root / "h.md"
        handoff.write_text(PASS)
        commands = [("check",), ("init",), ("sync",), ("next",), ("reserve", "--task", "a"), ("release", "--task", "a"),
                    ("dispatch", "--task", "a", "--handle-id", "T-a", "--route", "shared"),
                    ("complete", "--task", "a", "--result", "finished", "--handoff", handoff),
                    ("integrate", "--task", "a", "--in-place"), ("note", "--message", "x"), ("status",), ("report",),
                    ("dispatch", "--task", "c", "--handle-id", "T-c"),
                    ("complete", "--task", "c", "--result", "finished", "--handoff", handoff),
                    ("close", "--handle-id", "T-c"), ("adopt", "--handle-id", "T-old", "--note", "x"),
                    ("takeover", "--from", "lead")]
        for command in commands:
            with self.subTest(command=command[0]):
                out = self.ok(*command, writer="lead-2" if command[0] == "takeover" else "lead")
                self.assertEqual(list(out)[-1], "rules")
        self.run_cli("receipt", "--task", "a", "--in-place")  # refused outside Git, with its report
        self.assertEqual(list(json.loads(self.last.stdout))[-1], "rules")
        rules = self.ok("next")["rules"]
        self.assertLessEqual(words(rules), RULES_WORDS)
        text = " ".join(rules)
        for part in ("Only you, the lead lead-2, record", "dispatch --prepare before sending",
                     "Confirm delivery, then dispatch", "unedited",
                     "decision-needed", "close finished workers yourself", str(SKILL / "SKILL.md")):
            self.assertIn(part, text)

    def test_the_rules_follow_the_runs_authority_and_exist_before_init(self):
        asks = {"pushBranches": True, "openPullRequest": False, "offLimits": ["billing"], "closeWorkers": False}
        self.plan(task("a"), authority=asks)
        rules = " ".join(self.ok("check")["rules"])
        self.assertIn("push branches yes; open a pull request no; off limits: billing; close finished workers only "
                      "after the owner agrees", rules)
        self.plan(task("a"), authority={key: value for key, value in asks.items() if key != "closeWorkers"})
        self.assertIn("off limits: billing; close finished workers yourself", " ".join(self.ok("check")["rules"]))
        self.assertIn("Only you, the lead, record", rules)


class DoNow(Workspace):
    def test_workers_nobody_inspected_come_first_in_both_lists(self):
        self.start(task("a"), task("b"), task("c"))
        self.dispatch("a")
        self.dispatch("b")
        found = self.ok("next")
        self.assertEqual([(item["type"], item["subject"]) for item in found["actions"]],
                         [("uninspected-worker", "a"), ("uninspected-worker", "b"), ("unverified-wake", "a"),
                          ("unverified-wake", "b"), ("launch", "c")])
        self.assertEqual(found["toInspect"], [])  # neither is overdue, so no other list names them
        for name, handle, step in zip("ab", ("T-a", "T-b"), found["doNow"]):
            self.assertTrue(step.startswith(f"Inspect {name}: nothing has shown its thread {handle} at work yet"), step)
        self.assertTrue(found["doNow"][4].startswith("Launch c:"), found["doNow"])

    def test_stop_check_gives_the_command_next_gives_and_it_works(self):
        self.start(task("a"), task("b"))
        for start in ("Launch a:", "Find the agent titled"):
            stop = json.loads(self.run_cli("stop-check").stdout)
            found = self.ok("next")
            self.assertTrue(stop["next"]["do"].startswith(start), stop["next"])
            self.assertEqual([item["do"] for item in stop["refusals"]], found["doNow"][:len(stop["refusals"])])
            if start == "Launch a:":
                command = re.findall(r"`([^`]+)`", stop["next"]["do"])[0]
                done = subprocess.run(command, shell=True, capture_output=True, text=True, env=self.env)
                self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIsNotNone(self.row("a")["reserved"])

    def test_reminders_come_after_the_steps(self):
        self.plan(task("a"), task("b"))
        self.ok("init", "--watchdog")
        self.ok("reserve", "--task", "a")
        self.assertEqual([" ".join(step.split()[:2]) for step in self.ok("next")["doNow"]],
                         ["Find the", "Launch b:", "Request --collect", "Then run"])

    def test_next_spells_out_the_commands_in_order_and_they_work(self):
        self.start(task("a"), task("b", dependsOn=["a"]), task("look", pathsAllowed=[]), authority=CLOSES)
        self.dispatch("a", "--route", "shared")
        self.finish("a", "## Status\nsuccess\n")
        self.dispatch("look", "--handle-kind", "thread")
        self.finish("look")
        found = self.ok("next")
        steps = found["doNow"]
        for step in steps:  # every write a step prints carries the current token, and a step holds one write
            writes = [c for c in re.findall(r"`([^`]+)`", step) if "--writer" in c]
            self.assertLessEqual(len(writes), 1, step)
            for command in writes:
                self.assertIn(f"--seen {found['token']}", command)
        # Closing a finished agent and integrating a come before any launch. b depends on a, which has passed, so it
        # may launch while a is being integrated.
        self.assertEqual([" ".join(step.split()[:2]) for step in steps], ["Close T-look", "Integrate a:", "Launch b:",
                                                                          "Then run"])
        integrate = re.findall(r"`([^`]+)`", steps[1])
        self.assertEqual(integrate[1].split()[3:], ["integrate", str(self.workspace.resolve()), "--writer", "lead",
                                                    "--seen", token(self.workspace), "--task", "a", "--in-place"])
        for command in integrate[1:]:
            done = subprocess.run(command, shell=True, capture_output=True, text=True, env=self.env)
            self.assertEqual(done.returncode, 0, done.stderr)
        steps = self.ok("next")["doNow"]
        # Integrated now, a's agent may be closed as well.
        self.assertEqual([" ".join(step.split()[:2]) for step in steps[:3]], ["Close T-a", "Close T-look", "Launch b:"])
        reserve = re.findall(r"`([^`]+)`", steps[2])[0]
        done = subprocess.run(reserve, shell=True, capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        step = self.ok("next")["doNow"][0]
        self.assertTrue(step.startswith("Find the agent titled `"))
        dispatch = re.findall(r"`([^`]+)`", step)[1].replace("<its handle>", "T-b").replace("<kind>", "thread")
        dispatch = dispatch.replace("<the file holding the brief you sent it>", str(self.brief("b")))
        done = subprocess.run(dispatch, shell=True, capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.row("b")["status"], "running")


class Guard(Workspace):
    def test_next_prints_the_token_of_the_run_as_it_is_now(self):
        self.start(task("a"))
        self.assertEqual(self.ok("next")["token"], token(self.workspace))
        self.plan(task("a"), task("b"))
        self.ok("sync", seen=False)
        self.assertEqual(self.ok("next")["token"], token(self.workspace))

    def test_every_write_is_refused_without_the_token_next_printed(self):
        self.start(task("a"), task("b"), authority=CLOSES)
        self.dispatch("a")
        handoff = self.root / "h.md"
        handoff.write_text(PASS)
        commands = (("sync",), ("reserve", "--task", "b"), ("release", "--task", "b"),
                    ("dispatch", "--task", "b", "--handle-id", "T-b"),
                    ("complete", "--task", "a", "--result", "finished", "--handoff", handoff),
                    ("integrate", "--task", "a", "--in-place"), ("note", "--message", "hello"),
                    ("close", "--handle-id", "T-a"), ("takeover", "--from", "lead"))
        before = (self.workspace / "state.json").read_bytes()
        for command in commands:
            with self.subTest(command=command[0]):
                writer = "lead-2" if command[0] == "takeover" else "lead"
                said = self.refused(*command, seen=False, writer=writer)
                self.assertIn("needs proof that you read the run as it is now", said)
                self.assertIn(f"next {self.workspace.resolve()}", said)
                self.assertIn("from before the run last changed", self.refused(*command, seen="0123456789", writer=writer))
        self.assertEqual((self.workspace / "state.json").read_bytes(), before)

    def test_a_token_holds_for_one_write_only(self):
        self.start(task("a"), task("b"))
        seen = self.ok("next")["token"]
        self.ok("note", "--message", "first", seen=seen)
        self.assertIn("from before the run last changed", self.refused("note", "--message", "second", seen=seen))
        seen = self.ok("next")["token"]
        self.ok("note", "--message", "second", seen=seen)

    def test_an_edit_to_the_plan_makes_the_token_stale_and_sync_and_takeover_need_none(self):
        self.start(task("a"))
        seen = self.ok("next")["token"]
        self.plan(task("a"), task("b"))
        # The edit is named first, so the lead is told to sync rather than to run next, which refuses.
        self.assertIn("plan.json has changed since the last sync", self.refused("note", "--message", "x", seen=seen))
        self.assertIn("plan.json has changed since the last sync", self.refused("next"))
        self.assertEqual(self.ok("takeover", "--from", "lead", writer="lead-2", seen=False)["writer"], "lead-2")
        self.ok("sync", writer="lead-2", seen=False)
        self.assertIn("needs proof", self.refused("sync", writer="lead-2", seen=False))
        self.assertIn("needs proof", self.refused("takeover", "--from", "lead-2", writer="lead-3", seen=False))

    def test_the_rules_say_to_run_next_before_each_write(self):
        self.start(task("a"))
        self.assertIn("Every write needs --seen with the token from a next run after the last change",
                      " ".join(self.ok("next")["rules"]))


class Leads(Workspace):
    def second_run(self, slug, writer, settle=False):
        other = self.root / ".orchestrate" / slug
        other.mkdir()
        plan = json.loads((self.workspace / "plan.json").read_text())
        (other / "plan.json").write_text(json.dumps({**plan, "rootSlug": slug}))
        approve(other, plan)
        argv = [sys.executable, "-B", str(SCRIPT)]
        subprocess.run(argv + ["init", str(other), "--writer", writer, "--root", str(self.root)], env=self.env,
                       capture_output=True, check=True)
        if settle:
            (other / "plan.json").write_text(json.dumps({**plan, "rootSlug": slug, "tasks": [task("x", pathsAllowed=[])]}))
            subprocess.run(argv + ["sync", str(other), "--writer", writer], env=self.env, capture_output=True, check=True)
            subprocess.run(argv + ["dispatch", str(other), "--writer", writer, "--task", "x", "--handle-id", "T-x",
                                   "--brief", str(self.brief("x", writer)), "--seen", token(other)], env=self.env, capture_output=True, check=True)
            handoff = self.root / "x.md"
            handoff.write_text("## Status\nsuccess\nFindings: []\n")
            subprocess.run(argv + ["complete", str(other), "--writer", writer, "--task", "x", "--result", "finished",
                                   "--handoff", str(handoff), "--seen", token(other)], env=self.env, capture_output=True,
                           check=True)
        return other

    def leads(self, *args):
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), "leads", "--root", str(self.root), *args],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def test_one_pointer_per_lead_and_one_per_run_no_lead_record_covers(self):
        self.assertEqual(self.leads("--handle", "lead"), "")  # no .orchestrate/ yet... beyond an empty folder
        shutil.rmtree(self.root / ".orchestrate")
        self.assertEqual(self.leads(), "")
        self.workspace.mkdir(parents=True)
        self.start(task("a"))
        self.second_run("theirs", "someone-else")
        self.second_run("done", "lead", settle=True)
        legacy = self.second_run("legacy", "old-lead")  # a run from before lead records: no lead, goal or link
        (legacy / "parent.json").unlink()
        (self.root / ".orchestrate" / "leads" / "old-lead.json").unlink()
        (self.root / ".orchestrate" / "broken").mkdir()
        (self.root / ".orchestrate" / "broken" / "state.json").write_text("{not json")
        snapshot = {p: p.read_bytes() for p in (self.root / ".orchestrate").rglob("*") if p.is_file()}
        said = self.leads("--handle", "lead", "--hook", "Claude Code")
        self.assertEqual(said.count("You lead orchestrated work as lead"), 1)
        self.assertIn(f"resume --root {self.root.resolve()} --handle lead --hook 'Claude Code'`", said)
        self.assertLessEqual(len(said.split()), 60)
        records = self.root / ".orchestrate" / "leads"
        self.assertEqual(self.leads("--handle", "lead", "--paths").strip(), str(records))
        everyone = self.leads()
        self.assertEqual((everyone.count("You lead orchestrated work"), everyone.count("You lead orchestrated run")),
                         (2, 1))
        self.assertIn(f"next {legacy.resolve()}`", self.leads("--handle", "old-lead"))
        self.assertEqual(self.leads("--handle", "nobody"), "")
        self.assertEqual({p: p.read_bytes() for p in (self.root / ".orchestrate").rglob("*") if p.is_file()}, snapshot)

    def test_an_idle_lead_still_gets_its_pointer(self):
        self.start(task("a", pathsAllowed=[]))
        self.dispatch("a")
        self.finish("a")
        self.assertTrue(self.ok("next")["settled"])
        self.assertIn("You lead orchestrated work as lead", self.leads("--handle", "lead"))


class Hooks(Workspace):
    """The hook files in assets/hooks call leads and pass its output on, as each harness reads it."""

    def hook(self, path, payload, *args, env=None):
        done = subprocess.run([sys.executable, "-B", str(SKILL / "assets" / "hooks" / path), *args],
                              input=json.dumps(payload), capture_output=True, text=True, env=env or self.env)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def test_claude_code_adds_the_pointer_after_a_compaction(self):
        self.start(task("a"))
        said = self.hook("claude-code/orchestrate-resume.py", {"session_id": "lead", "cwd": str(self.root),
                                                                "source": "compact"})
        self.assertIn("You lead orchestrated work", said)
        self.assertIn("--hook 'Claude Code'", said)
        self.assertEqual(self.hook("claude-code/orchestrate-resume.py", {"session_id": "other", "cwd": str(self.root)}), "")

    def test_stop_hooks_bound_only_their_own_recoveries(self):
        stop = {"hook_event_name": "Stop", "session_id": "lead", "stop_hook_active": False}
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        for client in ("claude", "codex"):
            with self.subTest(client=client):
                active = {**stop, "stop_hook_active": True}
                self.assertEqual(self.hook("stop.py", active, client, str(self.root)), "")
                result = json.loads(self.hook("stop.py", stop, client, str(self.root)))
                if client == "claude":
                    context = result["hookSpecificOutput"]
                    self.assertEqual(context["hookEventName"], "Stop")
                    self.assertIn(str(self.workspace), context["additionalContext"])
                else:
                    self.assertEqual(result["decision"], "block")
                    self.assertIn(str(self.workspace), result["reason"])
                for _ in range(2):
                    self.assertTrue(self.hook("stop.py", active, client, str(self.root)))
                self.assertEqual(self.hook("stop.py", active, client, str(self.root)), "")
                for change in ({"permission_mode": "plan"}, {"agent_id": "child"}, {"session_id": "other"},
                               {"session_id": None}, {"hook_event_name": "StopFailure"}, {"stop_hook_active": None}):
                    self.assertEqual(self.hook("stop.py", {**stop, **change}, client, str(self.root)), "")
                for event in ({"hook_event_name": "Interrupt"},
                              {"hook_event_name": "UserPromptSubmit", "prompt": "Pause the run."}):
                    before = token(self.workspace)
                    self.assertEqual(self.hook("stop.py", {**stop, **event}, client, str(self.root)), "")
                    self.assertEqual(token(self.workspace), before)
                    self.assertEqual(self.hook("stop.py", stop, client, str(self.root)), "")
                    self.ok("sync", "--watchdog")
        self.ok("sync", "--no-watchdog")
        self.assertEqual(self.hook("stop.py", stop, "codex", str(self.root)), "")

    def test_cursor_passes_the_pointer_on_once_after_a_compaction(self):
        self.start(task("a"))
        event = {"conversation_id": "lead", "workspace_roots": [str(self.root)]}
        self.assertEqual(json.loads(self.hook("cursor/orchestrate-resume.py", event, "post-tool-use")), {})
        self.assertEqual(json.loads(self.hook("cursor/orchestrate-resume.py", event, "pre-compact")), {})
        marker = self.root / ".orchestrate" / "leads" / ".compacted-lead"
        self.assertTrue(marker.exists())
        said = json.loads(self.hook("cursor/orchestrate-resume.py", event, "post-tool-use"))
        self.assertIn("You lead orchestrated work", said["additional_context"])
        self.assertIn("--hook Cursor", said["additional_context"])
        self.assertFalse(marker.exists())
        self.assertEqual(json.loads(self.hook("cursor/orchestrate-resume.py", event, "post-tool-use")), {})

    def test_a_hook_that_cannot_run_the_recorder_says_so(self):
        self.start(task("a"))
        broken = {**self.env, "ORCHESTRATE_RUN_PY": str(self.root / "gone" / "run.py")}
        said = self.hook("claude-code/orchestrate-resume.py", {"session_id": "lead", "cwd": str(self.root)}, env=broken)
        self.assertIn("recovery fault: the resume hook could not run", said)
        event = {"conversation_id": "lead", "workspace_roots": [str(self.root)]}
        self.hook("cursor/orchestrate-resume.py", event, "pre-compact", env=broken)
        said = json.loads(self.hook("cursor/orchestrate-resume.py", event, "post-tool-use", env=broken))
        self.assertIn("recovery fault: the resume hook could not run", said["additional_context"])

    @unittest.skipUnless(shutil.which("bun"), "bun is not installed to load the Amp plugin")
    def test_the_amp_plugin_appends_the_pointer_to_a_turn(self):
        self.start(task("a"))
        self.assertEqual(self.amp_event("other"), {})
        result = self.amp_event("lead")
        self.assertEqual(result["message"]["display"], False)
        self.assertIn("You lead orchestrated work", result["message"]["content"])
        self.assertIn("--hook Amp", result["message"]["content"])

    def test_watchdog_keeps_report_back_even_when_wait_guidance_changes(self):
        self.harness = "alternate"
        path = self.root / ".nthplusio-skills" / "discovery.json"
        wait = "Wait up to 5s"
        path.write_text(json.dumps({"schema_version": 2, "harnesses": {
            "Example": {"aliases": [self.harness], "monitoring": {"wait": wait}}}}))
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        view = self.ok("next")
        self.assertEqual(view["monitoring"]["wait"], wait)
        advice = view["doNow"][1]  # after the launch it is about
        self.assertIn("--collect report", advice)
        self.assertIn("--route transfer", advice)
        self.assertNotIn("--collect wait", advice)
        saved = json.loads(path.read_text())
        saved["harnesses"]["Other"] = {"aliases": [self.harness], "monitoring": {"wait": "Wait up to 5s"}}
        path.write_text(json.dumps(saved))
        self.ok("sync")
        view = self.ok("next")
        self.assertIsNone(view["monitoring"]["wait"])
        self.assertEqual(view["doNow"][1], advice)

    @unittest.skipUnless(shutil.which("bun"), "bun is not installed to load the Amp plugin")
    def test_watchdog_limit_is_pinned_until_refresh_and_zero_disables_all_hooks(self):
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        self.edit_state(lambda s: s["run"]["settings"]["limits"].pop("watchdog_wakes"))
        config = self.root / ".nthplusio-skills" / "config.json"
        for old, limit in ((3, 2), (2, 0)):
            config.write_text(json.dumps({"schema_version": 1, "sections": {"orchestrate": {
                "limits": {"watchdog_wakes": limit}}}}))
            self.assertEqual(self.amp_event("lead", "done")["maxContinuations"], old)
            self.ok("sync", "--refresh-settings")
        self.assertFalse(self.ok("next")["watchdog"])
        self.assertIsNone(self.amp_event("lead", "done"))
        stop = {"hook_event_name": "Stop", "session_id": "lead", "stop_hook_active": False}
        for client in ("claude", "codex"):
            self.assertEqual(self.hook("stop.py", stop, client, str(self.root)), "")

    @unittest.skipUnless(shutil.which("bun"), "bun is not installed to load the Amp plugin")
    def test_watchdog_counts_notes_and_reservations_as_stagnant_recoveries(self):
        self.start(task("a"))
        self.assertIsNone(self.amp_event("lead", "done"))
        self.ok("sync", "--watchdog")
        self.assertIsNone(self.amp_event("lead", "error"))
        for status, message in (("cancelled", "hello"), ("done", "Pause the run, I will be back tomorrow.")):
            self.assertIsNone(self.amp_event("lead", status, message))
            self.assertIsNone(self.amp_event("lead", "done", "What is the status?"))
            self.ok("sync", "--watchdog")
        self.assertIsNone(self.amp_event("other", "done"))
        result = self.amp_event("lead", "done")
        self.assertEqual(result["action"], "continue")
        self.assertEqual(result["maxContinuations"], 3)
        self.assertIn(str(self.workspace.resolve()), result["userMessage"])
        self.ok("note", "--message", "No change in work")
        second = self.amp_event("lead", "done", result["userMessage"])
        self.ok("reserve", "--task", "a")
        third = self.amp_event("lead", "done", second["userMessage"])
        self.assertEqual(third["maxContinuations"], 3)
        self.assertIsNone(self.amp_event("lead", "done", third["userMessage"]))
        self.ok("sync", "--no-watchdog")
        self.assertIsNone(self.amp_event("lead", "done"))

    @unittest.skipUnless(shutil.which("bun"), "bun is not installed to load the Amp plugin")
    def test_productive_recoveries_outlive_the_stall_threshold(self):
        self.plan(*(task(name, pathsAllowed=[]) for name in "abcde"))
        self.ok("init", "--watchdog")
        message = "continue"
        for index, name in enumerate("abcd"):
            result = self.amp_event("lead", "done", message)
            self.assertEqual(result["maxContinuations"], 3 + index)
            message = result["userMessage"]
            self.dispatch(name)
            self.finish(name)

    def amp_event(self, thread, *args):
        plugin = self.root / "plugin.ts"
        source = (SKILL / "assets" / "hooks" / "amp" / "orchestrate-resume.ts").read_text()
        plugin.write_text(source.replace("'skills/scoussens-skills/orchestrating-work/scripts/run.py'", repr(str(SCRIPT))))
        driver = self.root / "driver.mjs"
        driver.write_text(AMP_DRIVER)
        done = subprocess.run(["bun", str(driver), str(plugin), str(self.root), thread, *args], capture_output=True,
                              text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)


# Loads the plugin with a stand-in for Amp's plugin API: agent.start, ctx.$ and the workspace root.
AMP_DRIVER = """
const [plugin, root, thread, status, message = 'hello'] = process.argv.slice(2)
const handlers = {}
;(await import(plugin)).default({ on: (name, handler) => { handlers[name] = handler },
  helpers: { filePathFromURI: (uri) => uri.replace('file://', '') } })
const $ = (strings, ...values) => {
  const argv = []
  strings.forEach((part, i) => { argv.push(...part.split(/\\s+/).filter(Boolean)); if (i < values.length) argv.push(String(values[i])) })
  const done = Bun.spawnSync(argv)
  return Promise.resolve({ exitCode: done.exitCode, stdout: done.stdout.toString(), stderr: done.stderr.toString() })
}
const result = await handlers[status ? 'agent.end' : 'agent.start']({ thread: { id: thread }, status, message },
  { $, system: { workspaceRoot: 'file://' + root } })
console.log(JSON.stringify(result ?? null))
"""


class VersionThreeRun(Workspace):
    """A workspace the script wrote at schemaVersion 3, before closing existed: evals/fixtures/v3-run."""
    harness = "Amp"

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.workspace)
        shutil.copytree(Path(__file__).parent / "fixtures" / "v3-run", self.workspace)
        self.discover("Amp", **AMP_LIKE)

    def test_it_is_read_and_sync_brings_it_to_the_new_shape(self):
        found = self.ok("next")
        self.assertIn("written at schemaVersion 3", found["notices"][0])
        # Its plan's authority does not name closeWorkers, so the lead closes finished workers on its own.
        self.assertEqual((found["closing"]["closeWorkers"], [i["agentId"] for i in found["toClose"]]),
                         (True, ["T-a", "T-check"]))
        self.assertFalse([w for w in self.ok("sync", writer="T-lead")["warnings"] if "closeWorkers" in w])
        state = self.state()
        self.assertEqual((state["run"]["schemaVersion"], state["run"]["closing"]), (CURRENT_SCHEMA, {"how": None, "retain": None}))
        self.assertFalse(self.ok("close", "--handle-id", "T-a", writer="T-lead")["closed"]["ownerAgreed"])


DECISIONS = SKILL / "scripts" / "decisions.py"


def keep_version_7(ledger):
    """Give the repository the empty version 7 ledger an earlier release left, for a test about one. Without it the
    first save creates version 8, as it does for a new user."""
    Path(ledger).parent.mkdir(parents=True, exist_ok=True)
    Path(ledger).write_text(json.dumps({"schemaVersion": 7, "published": None, "notesPublished": None, "links": [],
                                        "nextId": 1, "entries": []}))


def ledger_bytes(ledger):
    """Every byte the ledger holds, by file, so that "nothing was saved" looks at each decision at either version."""
    return {Path(file).name: Path(file).read_bytes() for file in decisions.ledger_files(ledger)}


def as_recorded(ledger, args):
    """The commands that record what args asks. On a version 8 ledger an answer whose words pick no option is the
    owner's own: the same words are given as what holds and then shown to the owner, so the ruling is in force, as
    the answer alone puts it in force on a version 7 ledger."""
    args = [str(arg) for arg in args]
    flag = next((flag for flag in ("--ruling", "--ruling-file") if flag in args), None)
    if args[0] != "answer" or flag is None or "--choice" in args or not decisions.in_records(Path(ledger)):
        return [args]
    entry = next((e for e in decisions.load(Path(ledger))["entries"] if e["id"] == args[1]), None)
    words = args[args.index(flag) + 1]
    if flag == "--ruling-file":
        words = Path(words).read_text(encoding="utf-8")
    if entry is None or not entry["options"] or decisions.words_pick(entry, words) is not None:
        return [args]
    return [[*args, "--choice", "other", "--holds", words], ["shown", args[1], "--where", f"sentence-{args[1]}"]]


# What the forms below say for an ask, besides its question.
BECAUSE = "The work ships with the next release."
WHY, NOW = "The plan names no branch, and the lead found two in use.", "Nothing is merged yet."
OPTIONS = ("Target main: it ships with the next release.",
           "Target a release branch: it ships when that branch does.")
FORMS = tempfile.TemporaryDirectory()  # the filled forms the tests submit


def filed(form):
    """The path of a new file that holds a filled form."""
    handle, path = tempfile.mkstemp(suffix=".json", dir=FORMS.name)
    with open(handle, "w", encoding="utf-8") as file:
        json.dump(form, file)
    return path


def choices(options, because, recommend=0):
    """The options of a form, one of them recommended."""
    return [{"text": text, **({"recommended": {"because": because}} if index == recommend else {})}
            for index, text in enumerate(options)]


def asked(question, options=OPTIONS, *, because=BECAUSE, recommend=0, why=WHY, now=NOW, blocks=(), after=()):
    """The arguments that save an ask: submit and its form. Two options, or any of one sentence, go on the approval
    form, which keeps each as given. More go on the choice form, with the last sentence of each option as its then."""
    template, listed = "approval", choices(options, because, recommend)
    if len(listed) > 2 and all(". " in option["text"] for option in listed):
        template = "choice"
        for option in listed:
            option["text"], option["then"] = option["text"].rsplit(". ", 1)
    return ("submit", filed({"template": template, "question": question, "why": why, "now": now, "options": listed,
                             "blocks": list(blocks), "after": list(after)}))


def action(question, *steps, because, why, now, if_wait="The work stays where it is.", blocks=()):
    """The arguments that save an ask for steps only the owner can take."""
    return ("submit", filed({"template": "action", "question": question, "why": why, "now": now, "steps": list(steps),
                             "if_wait": if_wait, "recommended": {"because": because}, "blocks": list(blocks)}))


def decided(choice, why):
    """The arguments that save a choice made without asking."""
    return ("submit", filed({"template": "decided", "decided": choice, "by": "the lead", "why": why,
                             "undo": "Reverse it."}))


def imported(question, words, *, where, at, option=None):
    """The arguments that import an ask the owner had already answered: its form, whose first option is the words
    they answered with, or option when the words name it by letter, so those words pick it."""
    return ("import", filed({"template": "approval", "question": question, "why": WHY, "now": NOW,
                             "options": choices((option or words, "Leave it as it is."), BECAUSE),
                             "blocks": [], "after": []}),
            "--ruling", words, "--where", where, "--at", at)


def revised(run, verb, ident, *flags, **fields):
    """Run edit or replace with the form that holds the decision's card, the named fields changed; a field set to
    None is left out. run runs decisions.py and returns what it printed."""
    form = {**json.loads(run("new", "--from", ident)), **fields}
    return run(verb, ident, filed({name: value for name, value in form.items() if value is not None}), *flags)


class Decisions(Workspace):
    """The repository's ledger of owner decisions, .nthplusio-skills/decisions.json at the root of the Git
    repository the run belongs to. The tests write it as a lead does, by running this skill's copy of decisions.py
    as a command, from a directory outside the repository and with no program on PATH but python3. A block names
    a task of this run as demo/<task>, demo being the plan's rootSlug."""

    def setUp(self):
        super().setUp()
        done = subprocess.run(["git", "init", "-q", str(self.root)], capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.ledger = self.root.resolve() / ".nthplusio-skills" / "decisions.json"
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        self.cwd = Path(outside.name)
        programs = self.root / "programs"
        programs.mkdir()
        (programs / "python3").symlink_to(sys.executable)  # the doNow commands start with python3
        self.env["PATH"] = str(programs)

    def decide(self, *args, cwd=None, ledger=True):
        where = ["--ledger", str(self.ledger)] if ledger else []
        said = []
        for command in as_recorded(self.ledger, args):
            done = subprocess.run([sys.executable, "-B", str(DECISIONS), *command, *where],
                                  capture_output=True, text=True, env=self.env, cwd=cwd or self.cwd)
            self.assertEqual(done.returncode, 0, done.stderr)
            said.append(done.stdout.strip())
        return said[0]

    def ask(self, *tasks, question="Which branch?", blocks=()):
        """An ask that holds each of this run's tasks named, plus each raw block given exactly."""
        names = [f"demo/{name}" for name in tasks] + list(blocks)
        return self.decide(*asked(question, blocks=names))

    def answer(self, ident, words):
        """The owner saw the card, then ruled."""
        self.decide("shown", ident, "--where", "reply 1")
        self.decide("answer", ident, "--source", "owner", "--where", f"owner message {ident}", "--ruling", words)
        self.link_answer(ident, "design")

    def shell(self, command):
        done = subprocess.run(command, shell=True, capture_output=True, text=True, env=self.env, cwd=self.cwd)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done

    def report(self):
        self.ok("report")
        return (self.workspace / "report.md").read_text()

    def legacy_token(self):
        legacy = hashlib.sha256()
        for name in ("state.json", "plan.json"):
            legacy.update((self.workspace / name).read_bytes() + b"\0")
        return legacy.hexdigest()[:10]

    def weights(self):
        return json.loads((self.workspace / "decision-weights.json").read_text())["tasks"]

    def test_the_trial_grader_reads_the_same_asks_from_a_version_7_and_a_version_8_ledger(self):
        import midrun  # here, because midrun imports this module
        for version in (7, 8):
            with self.subTest(version=version):
                repo = self.root / f"v{version}" / "project"  # the grader reads the host's records beside the project
                run = repo / ".orchestrate/demo"
                run.mkdir(parents=True)
                (run / "plan.json").write_text('{"tasks": []}')
                (run / "state.json").write_text('{"tasks": []}')
                (repo.parent / "host").mkdir()
                (repo.parent / "host/workers.json").write_text('{"log": []}')
                subprocess.run(["git", "init", "-q", str(repo)], check=True)
                (repo / ".nthplusio-skills").mkdir()
                (repo / ".nthplusio-skills/config.json").write_text(midrun.CONFIG)
                ledger = repo / ".nthplusio-skills/decisions.json"
                if version == 7:
                    keep_version_7(ledger)
                for args in (asked("Which branch?", blocks=["demo/ship"]), asked("Which port?", blocks=["other/ship"])):
                    subprocess.run([sys.executable, "-B", str(DECISIONS), *args], check=True, capture_output=True,
                                   env=self.env, cwd=repo)
                self.assertEqual(json.loads(ledger.read_text())["schemaVersion"], version)
                self.assertEqual([(e["id"], e["question"], e["blocks"]) for e in midrun.After(repo).asked],
                                 [("D1", "Which branch?", ["demo/ship"])])

    def test_every_save_writes_what_each_unfinished_task_weighs_for_a_decision(self):
        self.start(task("a"), task("b", dependsOn=["a"]), task("c", dependsOn=["b"]), task("d"), task("e", pathsAllowed=[]),
                   task("check", "verifier", verifies="d"), task("final", "verifier", dependsOn=["a", "b", "c", "d"]))
        saved = json.loads((self.workspace / "decision-weights.json").read_text())
        self.assertEqual((saved["schemaVersion"], saved["rootSlug"]), (1, "demo"))
        self.assertEqual(self.weights(), {
            "a": {"ready": True, "behind": ["b", "c", "final"]}, "b": {"ready": False, "behind": ["c", "final"]},
            "c": {"ready": False, "behind": ["final"]}, "d": {"ready": True, "behind": ["check", "final"]},
            "e": {"ready": True, "behind": []}, "check": {"ready": False, "behind": []},
            "final": {"ready": False, "behind": []}})
        before = (self.workspace / "decision-weights.json").read_bytes()
        self.ok("next")
        self.ok("report")
        self.assertEqual((self.workspace / "decision-weights.json").read_bytes(), before)  # reading writes nothing
        self.dispatch("a", "--route", "shared")
        self.assertNotIn("a", self.weights())  # running: no answer starts it
        self.finish("a", "## Status\nsuccess\n")
        found = self.weights()
        # a is done, so b could start; a passed work still to integrate keeps the final check from being ready.
        self.assertEqual((found["b"], "a" in found, found["final"]["ready"]),
                         ({"ready": True, "behind": ["c", "final"]}, False, False))
        self.dispatch("e")
        self.finish("e", "## Status\nblocked\n")
        self.assertEqual(self.weights()["e"], {"ready": True, "behind": []})  # a retry is work still to do
        self.plan(task("a"), task("b", dependsOn=["a"]), task("d"))
        self.ok("sync")
        self.assertEqual(sorted(self.weights()), ["b", "d"])

    def test_open_asks_are_listed_by_the_work_each_holds_in_this_run(self):
        self.start(task("x"), task("y"), task("a"), task("b", dependsOn=["a"]), task("c", dependsOn=["b"]),
                   task("final", "verifier", dependsOn=["x", "y", "a", "b", "c"]))
        self.ask("x", "y", question="Older, and holds two tasks?")  # D1
        self.ask("a", question="Holds one task with three behind it?")  # D2
        self.ask(question="Holds nothing?")  # D3
        found = self.ok("next")
        self.assertEqual((found["decisions"]["priority"], found["launchable"]), (["D2", "D1", "D3"], []))
        self.assertIn("(D2 blocks demo/a, D1 blocks demo/x, D1 blocks demo/y)", found["decisions"]["summary"])
        step = next(step for step in found["doNow"] if step.startswith("Nothing else can start"))
        self.assertIn("in priority order: D2 holds a; D1 holds x, y.", step)
        text = self.report()
        at = [text.index(f"- {ident}: ") for ident in ("D2", "D1", "D3")]
        self.assertEqual(at, sorted(at))
        card = self.decide("card", "D2")
        self.assertIn("- **Priority:** 1 of 3. 1 task can start once you answer, and 3 more wait behind.", card)
        self.answer("D2", "Yes.")
        self.assertEqual(self.ok("next")["decisions"]["priority"], ["D1", "D3"])
        self.assertTrue(decisions.in_records(self.ledger))  # version 8

    def test_a_run_in_a_repository_without_a_ledger_is_as_before(self):
        self.start(task("a"), task("b"))
        found = self.ok("next")
        self.assertEqual((found["decisions"], found["awaitingDecision"], found["launchable"]), (None, {}, ["a", "b"]))
        self.assertEqual(found["token"], self.legacy_token())  # a token from before the upgrade still holds
        self.assertFalse(any("decisions.json" in notice for notice in found["notices"]))
        text = self.report()
        self.assertNotIn("## Decisions", text)
        self.assertIn("- What you decided without asking the owner.\n- What the owner still has to decide.", text)

    def test_the_recorder_reads_the_ledger_decision_needed_writes_with_no_ledger_flag(self):
        self.start(task("a"), task("b"))
        inside = self.root / "packages" / "deep"
        inside.mkdir(parents=True)
        self.decide(*asked("Which branch?", blocks=["demo/b"]), cwd=inside, ledger=False)
        self.assertTrue(self.ledger.exists())
        found = self.ok("next")
        self.assertEqual(found["decisions"]["ledger"], str(self.ledger))
        self.assertEqual(found["awaitingDecision"], {"b": ["D1"]})
        self.assertNotEqual(found["token"], self.legacy_token())

    def test_a_block_holds_a_task_only_when_it_names_this_run(self):
        self.start(task("a"), task("b"), task("final-check", "verifier", dependsOn=["a", "b"]))
        self.ask(blocks=["other/a", "a", "final-check"], question="Another run's question?")  # D1 holds nothing here
        self.ask(blocks=["other/final-check"], question="Another run's final check?")  # D2 holds nothing here
        self.ask("b", "final-check")  # D3
        self.ask(blocks=["demo/finalcheck"], question="A typo?")  # D4: this run's prefix, no such task
        found = self.ok("next")
        self.assertEqual(found["awaitingDecision"], {"b": ["D3"], "final-check": ["D3"]})
        self.assertEqual(found["launchable"], ["a"])
        self.assertEqual(found["decisions"]["outsidePlan"], {"demo/finalcheck": ["D4"]})
        self.assertEqual(found["decisions"]["holdingThisRun"], ["D3"])
        notice = next(n for n in found["notices"] if "demo/finalcheck" in n)
        for part in ("D4", "names no task", "mistake", f"edit D4", f"--ledger {self.ledger}"):
            self.assertIn(part, notice)
        self.ok("reserve", "--task", "a")
        self.assertIn("D3", self.refused("dispatch", "--task", "b", "--handle-id", "T-b"))

    def test_the_counts_are_the_repositorys_and_awaiting_decision_lists_only_this_run(self):
        self.start(task("a"), task("b"))
        self.ask(blocks=["other/a"], question="Another run's ask?")  # D1
        self.ask("b")  # D2
        self.decide(*decided("Picked a name.", "Chosen."))  # D3
        found = self.ok("next")
        ledger = found["decisions"]
        self.assertEqual(ledger["summary"], self.decide("summary"))  # the whole ledger's line, unchanged
        self.assertEqual({k: ledger["counts"][k] for k in ("open", "blocking", "decided")},
                         {"open": 2, "blocking": 2, "decided": 1})
        self.assertEqual(found["awaitingDecision"], {"b": ["D2"]})
        text = self.report()
        self.assertIn(self.decide("summary"), text)
        lines = {line.split(":")[0]: line for line in text.splitlines() if line.startswith("- D")}
        self.assertIn("other/a", lines["- D1"])
        self.assertNotIn("Holds this run's", lines["- D1"])
        self.assertIn("Holds this run's b.", lines["- D2"])

    def test_every_command_next_prints_names_the_repositorys_ledger(self):
        self.start(task("a"), task("b"))
        self.ask("a")
        self.ask("b", question="Ship the docs?")
        self.ok("review-decisions", "--impact", "Both questions need the owner")
        found = self.ok("next")
        commands = [c for step in found["doNow"] for c in re.findall(r"`([^`]+)`", step) if str(DECISIONS) in c]
        rule = next(rule for rule in found["rules"] if "summary line" in rule)
        commands += re.findall(r"`([^`]+)`", rule)
        self.assertGreaterEqual(len(commands), 2)
        self.assertTrue(any(" card " in c for c in commands))
        self.assertFalse(any(" shown " in c or " answer " in c for c in commands))
        for command in commands:
            self.assertIn(f"--ledger {self.ledger}", command)
            self.assertNotIn(str(self.workspace), command)

    def test_a_leftover_workspace_ledger_is_not_read_and_next_says_to_move_it(self):
        self.start(task("a"))
        old = self.workspace / "decisions.json"
        old.write_text(json.dumps({"schemaVersion": 1, "published": None, "nextId": 2, "entries": [
            {"id": "D1", "kind": "ask", "question": "Q?", "recommendation": "", "options": [], "card": "c",
             "blocks": ["a"], "status": "open", "ruling": None, "withdrawn": None, "shown": None,
             "added": "2026-12-14T00:00:00+00:00"}]}))
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["awaitingDecision"], found["decisions"]), (["a"], {}, None))
        self.assertEqual(found["token"], self.legacy_token())
        notice = next(n for n in found["notices"] if str(old.resolve()) in n)
        for part in ("not read", "repository's", str(self.ledger), "by hand"):
            self.assertIn(part, notice)
        old.write_text("{")  # a broken leftover holds nothing either
        self.assertEqual(self.ok("next")["launchable"], ["a"])

    def test_next_counts_the_decisions_and_lists_the_tasks_open_asks_hold(self):
        self.start(task("a"), task("b"), task("c"))
        self.assertEqual(self.ask("b", blocks=["the push to a remote"]), "D1")
        self.ask(question="Name the owner in the report?")
        self.decide(*decided("Name the file decisions.json.", "Chosen."))
        self.ask("c", question="Keep the old names?")
        self.answer("D4", "Keep them.")
        self.ask("b", question="Which remote?")
        found = self.ok("next")
        ledger = found["decisions"]
        self.assertEqual(ledger["summary"], self.decide("summary"))  # the line decisions.py prints, unchanged
        self.assertEqual({k: ledger["counts"][k] for k in ("open", "blocking", "decided")},
                         {"open": 3, "blocking": 2, "decided": 1})
        self.assertEqual((ledger["ledger"], ledger["details"], ledger["fault"]),
                         (str(self.ledger), str(self.ledger.with_suffix(".md")), None))
        self.assertEqual(found["awaitingDecision"], {"b": ["D1", "D5"]})
        self.assertEqual(ledger["outsidePlan"], {})  # "the push to a remote" is not this run's: it holds nothing
        self.assertEqual(found["launchable"], ["a", "c"])  # c's ask is answered
        self.assertFalse(found["settled"])

    def test_a_held_task_is_not_offered_and_reserve_and_dispatch_refuse_it_until_the_owner_answers(self):
        self.start(task("a"), task("b"), task("c"))
        self.ask("b")
        self.ask("c", question="Use the staging database?")
        found = self.ok("next")
        self.assertEqual(found["launchable"], ["a"])
        self.assertFalse(any(step.startswith(("Launch b", "Launch c")) for step in found["doNow"]))
        before = (self.workspace / "state.json").read_bytes()
        for command in (("reserve", "--task", "b"), ("dispatch", "--task", "b", "--handle-id", "T-b")):
            with self.subTest(command=command[0]):
                said = self.refused(*command)
                for part in ("D1", "Which branch?", "the owner has to answer first", f"{DECISIONS} list",
                             f"--ledger {self.ledger}"):
                    self.assertIn(part, said)
        self.assertEqual((self.workspace / "state.json").read_bytes(), before)
        self.dispatch("a")  # a task no ask names starts as before
        self.answer("D1", "Target main.")
        self.decide("withdraw", "D2", "--reason", "No database is needed.")
        self.assertEqual(self.ok("next")["launchable"], ["b", "c"])
        self.ok("reserve", "--task", "b")
        self.dispatch("b")
        self.dispatch("c")

    def test_a_retry_and_the_final_check_are_held_as_well(self):
        self.start(task("a", maxAttempts=2), task("final", "verifier", dependsOn=["a"]))
        self.dispatch("a")
        self.finish("a", "## Status\nblocked\n")
        self.ask("a")
        found = self.ok("next")
        self.assertEqual((found["retry"], found["launchable"], found["awaitingDecision"]), ([], [], {"a": ["D1"]}))
        self.assertIn("D1", self.refused("dispatch", "--task", "a", "--handle-id", "T-a2"))
        self.answer("D1", "Go on.")
        self.assertEqual(self.ok("next")["launchable"], ["a"])
        self.dispatch("a")
        self.finish("a")
        self.integrate("a")
        self.ask("final", question="Run the browser checks?")
        self.assertEqual(self.ok("next")["awaitingDecision"], {"final": ["D2"]})
        self.assertIn("D2", self.refused("reserve", "--task", "final"))
        self.assertIn("D2", self.refused("dispatch", "--task", "final", "--handle-id", "T-final"))
        self.answer("D2", "Yes.")
        self.dispatch("final")

    def test_a_decision_holds_only_launches_and_a_running_task_runs_on(self):
        self.start(task("a"), task("b"), authority=CLOSES)
        self.dispatch("a")
        self.ask("a", "b")
        found = self.ok("next")
        self.assertEqual([r["task"] for r in found["running"]], ["a"])
        self.assertEqual(found["awaitingDecision"], {"b": ["D1"]})
        notice = next(n for n in found["notices"] if n.startswith("a is running"))
        self.assertIn("D1", notice)
        self.assertIn("your call", notice)
        self.finish("a")
        self.integrate("a")
        said = self.refused("receipt", "--task", "a", "--in-place")  # no commit to take a baseline from
        self.assertNotIn("D1", said)
        self.ok("close", "--handle-id", "T-a")
        self.ok("note", "--message", "a finished while D1 was open")
        self.ok("report")
        self.ok("status")

    def test_deferred_reply_still_blocks_its_task_and_children(self):
        self.start(task("a"), task("b"))
        self.ask("a")
        self.ask("b", question="Independent?")
        self.decide(*asked("Child?", after=["D1"], blocks=["demo/a"]))
        self.decide("shown", "D1", "--where", "reply 1")
        self.assertIn("already shown", self.refused("review-decisions", "--impact", "Later", "--defer", "D2"))
        self.assertIn("reply-card", self.refused("review-decisions", "--impact", "Later", "--defer", "D1"))
        view = self.ok("next")
        self.original("later", "defer", "Come back to this", decision="D1", at=ago(0),
                      card=view["decisionQueue"]["cardDigests"]["D1"])
        self.ok("reply-card", "--source-ref", "later", "--principal", "owner", "--text", "Come back to this",
                "--writer", "lead", "--seen", view["token"])
        self.ok("review-decisions", "--impact", "Owner deferred the branch", "--defer", "D1")
        state = self.ok("next")
        self.assertEqual(state["decisionQueue"]["askNext"], "D2")
        self.assertEqual(state["decisionQueue"]["waitingOn"], {"D3": ["D1"]})
        self.assertIn("D1", state["awaitingDecision"]["a"])

    def test_one_card_cannot_account_for_nine_topics_and_partial_answers_reopen_only_dependents(self):
        self.ask("a")
        self.ask("b", question="Who reviews?")
        self.start(task("a"), task("b"), task("c"), decisionAreas=[f"Topic {i}" for i in range(1, 10)],
                   decisionRoutes=[{"topic": "Release timing", "after": ["D1", "D2"]}])
        review = ("review-decisions", "--impact", "Two independent choices and a conditional schedule")
        first = ("--area", "A1", "decision", "D1")
        self.assertIn("A2, A3, A4, A5, A6, A7, A8, A9", self.refused(*review, *first))
        self.assertIn("A2", self.refused(*review, "--area", "A2", "decision", "D9"))
        self.assertIsNone(self.ok("next")["decisionQueue"]["askNext"])
        settled = [arg for i in range(5, 10) for arg in ("--area", f"A{i}", "settled", f"Constraint {i} fixes the outcome")]
        route = ("--area", "A3", "conditional", "Release timing")
        self.ok(*review, *first, "--area", "A2", "decision", "D2", *route, "--area", "A4", "research", "c", *settled)
        self.assertEqual(self.ok("next")["decisionQueue"]["askNext"], "D1")
        self.decide("render")
        self.answer("D1", "Use main")
        queue = self.ok("next")["decisionQueue"]
        self.assertEqual(queue["gaps"], ["A1", "A3"])
        self.assertEqual(queue["revisit"], [])
        self.ok(*review, *first, *route)
        self.assertEqual(self.ok("next")["decisionQueue"]["askNext"], "D2")
        self.dispatch("c")
        self.finish("c")
        self.assertEqual(self.ok("next")["decisionQueue"]["gaps"], ["A4"])

    def test_route_requires_replanning_before_promoting_a_linked_card(self):
        self.ask("a")
        self.decide(*asked("Who reviews?", after=["D1"], blocks=["demo/b"]))
        self.start(task("a"), task("b"), task("c"), decisionRoutes=[{"topic": "Release timing", "after": ["D1"]}])
        self.ok("review-decisions", "--impact", "Timing depends on the branch")
        current = self.ok("next")
        self.assertEqual(current["decisionQueue"]["waitingOn"], {"D2": ["D1"]})
        self.assertEqual(current["decisionQueue"]["ready"], ["D1"])
        self.assertIn("c", current["launchable"])
        self.decide("render")
        self.answer("D1", "Use main")
        self.assertIn("Release timing", self.refused("review-decisions", "--impact", "done"))
        state = self.ok("next")
        self.assertEqual(state["launchable"], ["c"])
        self.assertIn("review-decisions", self.refused("reserve", "--task", "a"))
        queue = state["decisionQueue"]
        self.assertEqual(queue["revisit"], ["Release timing"])
        self.assertEqual(queue["reviewIds"], ["D1", "D2"])
        self.plan(task("a"), task("b"), task("c"))
        self.ok("sync", seen=False)
        revised(self.decide, "edit", "D2", question="Who reviews main?")
        self.ok("review-decisions", "--impact", "Main has a fixed release window; updated reviewers")
        self.assertEqual(self.ok("next")["decisionQueue"]["askNext"], "D2")
        self.plan(task("a"), task("b"), task("c"), goal="Prepare a preview only")
        self.ok("sync", seen=False)
        queue = self.ok("next")["decisionQueue"]
        self.assertTrue(queue["planChanged"])
        self.assertEqual(queue["reviewIds"], ["D1", "D2"])
        self.assertIsNone(queue["askNext"])
        self.assertEqual(decisions.load(self.ledger)["entries"][0]["ruling"]["text"], "Use main")

    def test_do_now_says_what_the_run_waits_on_and_to_show_unseen_cards(self):
        self.start(task("a"), task("b"), decisionIds=["D3"])
        self.decide(*asked("Which branch?", (*OPTIONS, "Go ahead."), blocks=["demo/a"]))
        self.ask("b", question="Ship the docs?")
        self.decide(*decided("Skip the browser tests.", "No browser."))
        self.ask(blocks=["other/a"], question="Unrelated?")
        self.ok("review-decisions", "--impact", "Both questions are independent")
        found = self.ok("next")
        self.assertEqual(found["decisionQueue"]["ready"], ["D1", "D2"])
        self.assertFalse(found["settled"])  # held tasks still have to run
        steps = found["doNow"]
        self.assertFalse(any(step.startswith("The run is settled") for step in steps))
        show = next(step for step in steps if step.startswith("Claim D1"))
        self.assertIn("D1, D3", show)
        wait = next(step for step in steps if step.startswith("Nothing else can start"))
        for part in ("D1 holds a", "D2 holds b", self.decide("summary"), "answer"):
            self.assertIn(part, wait)
        claim, card = re.findall(r"`([^`]+)`", show)
        claims = json.loads(self.shell(claim).stdout)["receipt"]
        claimed = self.ok("next")
        counts = claimed["decisions"]["counts"]
        self.assertEqual((counts["unshown"], counts["claimed"]), (4, 2))
        self.assertIn("4 not yet shown (2 claimed, delivery unconfirmed)", claimed["decisions"]["summary"])
        self.assertEqual(claimed["decisions"]["summary"], self.decide("summary"))
        self.assertFalse(claimed["decisionQueue"]["presentedAt"])
        self.assertIn(f"{DECISIONS} card D1 D3", card)
        printed = self.shell(card).stdout  # the text the lead puts in front of the owner
        self.assertNotIn("Ship the docs?", printed)
        for part in ("**D1. Which branch?**", "**Recommendation:** (a) Target main",
                     "(b) Target a release branch", "`demo/a`", "**D3.** Skip the browser tests. Decided by the lead. No browser. To undo: Reverse it."):
            self.assertIn(part, printed)
        self.assertFalse(any("Wait for the running agents" in step for step in steps))
        for item in claims:
            step = next(s for s in self.ok("next")["doNow"] if item["id"] in s)
            self.shell(step.split("`")[1].replace("<host receipt>", self.delivery(item)))
        self.assertIn("D2", self.decide("list", "--unshown"))
        steps = self.ok("next")["doNow"]
        self.assertFalse(any(step.startswith("Claim D") for step in steps))
        self.assertTrue(any("D1: reply 3" in step for step in steps))
        self.assertTrue(any(step.startswith("Nothing else can start") for step in steps))
        answer = re.findall(r"`([^`]+)`", next(s for s in steps if s.startswith("Nothing")))[0]
        self.original("owner message", "ruling", "Go ahead.", decision="D1", card=claims[0]["card"], purpose="design", at=ago(0))
        self.shell(answer.replace("<owner>", "owner").replace("<message>", "'owner message'")
                   .replace("<their words>", "'Go ahead.'"))
        self.decide("consequence", "D1", "--kind", "none", "--what", "The work already planned covers it")
        self.assertEqual(self.ok("next")["decisionQueue"]["changed"], ["D1"])
        self.ok("review-decisions", "--impact", "Docs still need a ruling")
        self.assertEqual(self.ok("next")["decisionQueue"]["askNext"], "D2")
        self.original("objection", "veto", "Test in a browser", decision="D3", card=claims[1]["card"], at=ago(0))
        self.ok("reply-card", "--source-ref", "objection", "--principal", "owner", "--text", "Test in a browser",
                "--writer", "lead", "--seen", self.ok("next")["token"])
        self.assertEqual(self.ok("next")["decisionQueue"]["changed"], ["D3"])
        steps = self.ok("next")["doNow"]
        # The changed ruling and the unseen card come before the launch, as in actions.
        self.assertEqual([" ".join(step.split()[:2]) for step in steps[:3]], ["Before asking", "Claim D2", "Launch a:"])
        self.assertFalse(any(step.startswith("Nothing else can start") for step in steps))

    def test_a_reserved_task_a_new_decision_holds_is_released(self):
        self.start(task("a"))
        self.ok("reserve", "--task", "a")
        self.ask("a")
        step = self.ok("next")["doNow"][0]
        self.assertTrue(step.startswith("a is reserved, and open decision D1 now holds it"), step)
        self.assertIn("D1", self.refused("dispatch", "--task", "a", "--handle-id", "T-a"))
        self.shell(re.findall(r"`([^`]+)`", step)[-1])
        self.assertIsNone(self.row("a")["reserved"])

    def test_every_change_to_the_ledger_makes_the_token_stale(self):
        self.start(task("a"), task("b"))
        keep_version_7(self.ledger)
        changes = (lambda: self.ask("b"), lambda: revised(self.decide, "edit", "D1", question="Which remote?"),
                   lambda: self.decide("shown", "D1", "--where", "reply 2"),
                   lambda: self.decide("answer", "D1", "--source", "owner", "--where", "owner message", "--ruling", "origin"),
                   # another skill, writing the repository's ledger from its root with no --ledger
                   lambda: self.decide(*asked("Another skill's?"), cwd=self.root,
                                       ledger=False))
        for change in changes:
            seen = self.ok("next")["token"]
            change()
            self.assertIn("from before the run last changed", self.refused("note", "--message", "x", seen=seen))
            self.assertIn("from before the run last changed",
                          self.refused("dispatch", "--task", "a", "--handle-id", "T-a", seen=seen))
        self.ok("note", "--message", "x", seen=self.ok("next")["token"])

    def test_every_change_to_the_records_makes_the_token_stale_and_reading_does_not(self):
        self.start(task("a"), task("b"))
        keep_version_7(self.ledger)  # so that migrate is one of the changes
        self.ask("b")
        self.ask(question="Which remote?")
        self.decide("shown", "D2", "--where", "reply 1")
        changes = (("migrate",), ("edit", "D1", asked("Which host?", blocks=["demo/b"])[1]), ("shown", "D1", "--where", "reply 2"),
                   ("answer", "D1", "--source", "owner", "--where", "owner message", "--ruling", "D1a"),
                   ("answer", "D2", "--source", "owner", "--where", "owner message 2", "--ruling", "D2a"),
                   ("supersede", "D1", "--by", "D2"),
                   ("consequence", "D2", "--kind", "none", "--what", "Nothing follows."),
                   asked("Another?"), ("link", "Archive", "https://example.test/a"))
        for change in changes:
            with self.subTest(change=change[0]):
                seen = self.ok("next")["token"]
                self.decide(*change)
                self.assertIn("from before the run last changed", self.refused("note", "--message", "x", seen=seen))
        seen = self.ok("next")["token"]
        for command in (("card", "D3"), ("notes", "D3"), ("list",), ("check",)):
            self.decide(*command)
        Path(self.decide("notes", "D3")).write_text("What the lead found.\n")
        self.assertEqual(self.ok("next")["token"], seen)
        self.ok("note", "--message", "x", seen=seen)

    def test_a_damaged_or_orphaned_record_holds_every_launch(self):
        self.start(task("a"))
        self.ask(question="Which remote?")
        record = self.ledger.with_suffix("") / "D1.json"
        good, settings = record.read_text(), self.ledger.read_bytes()
        for what, break_it, said in (("damaged", lambda: record.write_text("{"), str(record)),
                                     ("renamed", lambda: record.rename(record.with_name("D4.json")), "renumber D4"),
                                     ("orphaned", self.ledger.unlink, "decisions.json is missing")):
            with self.subTest(what):
                break_it()
                found = self.ok("next")
                self.assertEqual(found["launchable"], [])
                self.assertIn(said, found["decisions"]["fault"])
                record.with_name("D4.json").unlink(missing_ok=True)
                record.write_text(good)
                self.ledger.write_bytes(settings)
        self.assertEqual(self.ok("next")["launchable"], ["a"])

    def test_a_ledger_that_cannot_be_read_holds_every_launch_until_repaired(self):
        self.start(task("a"))
        keep_version_7(self.ledger)
        self.ask()
        whole = json.loads(self.ledger.read_text())  # as decisions.py writes it, holding D1
        entry = whole["entries"][0]
        broken = {"not JSON": "{", "a schema fault": json.dumps({**whole, "entries": [{"id": "D1"}]}),
                  # two branches that each added D2, merged
                  "a repeated id": json.dumps({**whole, "nextId": 3,
                                               "entries": [entry, {**entry, "id": "D2"}, {**entry, "id": "D2"}]}),
                  "a nextId not above every id": json.dumps({**whole, "entries": [entry, {**entry, "id": "D2"}]})}
        for what, text in broken.items():
            with self.subTest(ledger=what):
                self.ledger.write_text(text)
                found = self.ok("next")
                self.assertIsNotNone(found["decisions"])
                self.assertIn(str(self.ledger), found["decisions"]["fault"])
                if what.startswith("a repeated"):
                    self.assertIn("repeats D2", found["decisions"]["fault"])
                if what.startswith("a nextId"):
                    self.assertIn("D2 is in use", found["decisions"]["fault"])
                self.assertEqual((found["launchable"], found["decisions"]["summary"]), ([], None))
                self.assertTrue(found["doNow"][0].startswith("Repair the decision ledger"), found["doNow"][0])
                self.assertIn(f"{DECISIONS} check --ledger {self.ledger}", found["doNow"][0])
                for command in (("reserve", "--task", "a"), ("dispatch", "--task", "a", "--handle-id", "T-a")):
                    said = self.refused(*command)
                    self.assertIn("decision ledger cannot be read", said)
                    self.assertIn(str(self.ledger), said)
                self.assertIn("## Decisions", self.report())
        self.ledger.unlink()
        self.assertEqual(self.ok("next")["launchable"], ["a"])

    def test_a_merged_ledger_is_repaired_in_the_file_not_from_its_backup(self):
        self.start(task("a"))
        keep_version_7(self.ledger)
        self.ask("a")
        self.ask(question="Second?")  # the second save leaves decisions.json.bak, holding D1 alone
        self.assertTrue(Path(str(self.ledger) + ".bak").exists())
        data = json.loads(self.ledger.read_text())
        data["entries"].append({**data["entries"][1], "question": "The other branch's?"})  # the other branch's D2
        self.ledger.write_text(json.dumps(data))
        found = self.ok("next")
        step = found["doNow"][0]
        self.assertTrue(step.startswith("Repair the decision ledger"), step)
        for said in (step, self.refused("reserve", "--task", "a")):
            self.assertNotIn(".bak", said)
            for part in ("repeats D2", "both sides", "After a merge", "references/ledger.md"):
                self.assertIn(part, said)

    def test_the_report_gives_the_decisions_in_place_of_what_it_could_not_know(self):
        self.start(task("a"), task("b"))
        self.ask("b", blocks=["the push"])
        self.decide(*decided("Name the file decisions.json.", "Chosen."))
        self.decide("shown", "D2", "--where", "reply 4")
        self.ask("a", question="Keep the old names?")
        self.answer("D3", "Keep them.")
        text = self.report()
        blocks = text.split("\n\n")
        under = {blocks[i]: blocks[i + 1] for i in range(len(blocks) - 1)}  # a label and the list after it
        self.assertIn(self.decide("summary"), text)
        opened = under["Open asks in the repository's ledger, in priority order:"].splitlines()
        self.assertEqual(len(opened), 1)  # D3 was answered
        for part in ("D1", "Which branch?", "demo/b, the push", "not yet shown", "Holds this run's b."):
            self.assertIn(part, opened[0])
        standing = under["Decided without the owner, still standing:"]
        self.assertIn("D2: Name the file decisions.json.", standing)
        self.assertIn("reply 4", standing)
        self.assertNotIn("What you decided without asking the owner", text)
        self.assertNotIn("What the owner still has to decide", text)
        self.assertIn("- What is pushed or published", text)

    def test_the_report_gives_each_ruling_one_line(self):
        self.start(task("a"))
        self.ask("a", question="Keep the old names?")
        ruling = self.root / "ruling.md"
        ruling.write_text("Keep them.\n\nBut rename `qty` to `quantity`.\n")
        self.decide("shown", "D1", "--where", "reply 1")
        self.decide("answer", "D1", "--source", "owner", "--where", "owner message", "--ruling-file", ruling,
                    "--at", "2026-12-15T09:30:00-06:00", "--choice", "other", "--holds", "Keep the names but one.")
        self.decide("shown", "D1", "--where", "reply 2")
        self.decide(*decided("Skip the browser tests.", "No browser."))
        self.decide("veto", "D2", "--ruling", "No, run them.", "--at", "2026-12-15T10:00:00-06:00")
        self.ask(question="Which remote?")
        long = "Push to origin, " + "and tell me first, " * 12 + "every time."
        self.decide("shown", "D3", "--where", "reply 2")
        self.decide("answer", "D3", "--source", "owner", "--where", "owner message", "--ruling", long,
                    "--at", "2026-12-15T11:00:00-06:00", "--choice", "other",
                    "--holds", "Push after telling the owner.")
        self.decide("shown", "D3", "--where", "reply 3")
        text = self.report()
        section = text[text.index("## Decisions"):text.index("## What the recorder cannot know")]
        rulings = [line for line in section.splitlines() if "2026-12-15: " in line]
        self.assertEqual(rulings[:2], ['- D1: Keep the old names? Answered 2026-12-15: "Keep them. But rename `qty` to `quantity`."',
                                       '- D2: Skip the browser tests. Vetoed 2026-12-15: "No, run them."'])
        self.assertEqual(len(rulings), 3)  # one line each, and no line of the section belongs to no entry
        self.assertEqual(len([line for line in section.splitlines() if line.startswith((" ", ">"))]), 0)
        said = rulings[2].split(': "', 1)[1]
        self.assertTrue(rulings[2].startswith("- D3: Which remote? Answered 2026-12-15: "), rulings[2])
        self.assertTrue(said.startswith("Push to origin, and tell me first, ") and said.endswith('\u2026"'), said)
        self.assertLessEqual(len(said), 161)  # about 160 characters of the owner's words, then the closing quote
        self.assertNotIn("every time.", section)
        self.assertNotIn("still standing", text)  # D2 was vetoed
        # The ledger still holds every word the owner said.
        self.assertEqual(json.loads(self.decide("list", "--json"))[2]["ruling"]["text"], long)
        self.decide("supersede", "D1", "--by", "D3")
        self.assertIn("D1: Keep the old names? Superseded by D3", self.report())

    def test_the_report_ends_an_open_ask_with_its_notes_file(self):
        self.start(task("a"), task("b"))
        self.ask("a")
        self.ask("b", question="Ship the docs?")
        notes = self.decide("notes", "D1")  # the path decisions.py prints for the file it made
        self.assertEqual(notes, str(self.ledger.parent / "decisions" / "D1.md"))
        lines = {line.split(":")[0]: line for line in self.report().splitlines() if line.startswith("- D")}
        self.assertTrue(lines["- D1"].endswith(f"Holds this run's a. Notes: {notes}"), lines["- D1"])
        self.assertTrue(lines["- D2"].endswith("Holds this run's b."), lines["- D2"])  # no notes file, none named
        # Once the ledger says where notes are published, the report gives that address, which the owner can open.
        self.decide("publish-notes", "https://example.test/decisions/{id}.md")
        lines = {line.split(":")[0]: line for line in self.report().splitlines() if line.startswith("- D")}
        self.assertTrue(lines["- D1"].endswith("Holds this run's a. Notes: https://example.test/decisions/D1.md"),
                        lines["- D1"])
        self.assertTrue(lines["- D2"].endswith("Holds this run's b."), lines["- D2"])

    def test_a_ledger_from_before_cards_had_fields_is_still_read(self):
        self.start(task("a"), task("b"))
        self.ledger.parent.mkdir(exist_ok=True)
        entry = {"id": "D1", "kind": "ask", "question": "Which branch?", "recommendation": "main", "options": [],
                 "card": "**Which branch?**\n\nI recommend main.", "blocks": ["demo/b"], "status": "open",
                 "ruling": None, "withdrawn": None, "shown": None, "added": "2026-12-14T00:00:00+00:00"}
        old = json.dumps({"schemaVersion": 1, "published": None, "nextId": 3, "entries": [
            entry, {**entry, "id": "D2", "kind": "decided", "question": "Picked a name.", "recommendation": "",
                    "card": "Chosen.", "blocks": [], "status": "standing"}]})
        self.ledger.write_text(old)
        found = self.ok("next")
        self.assertEqual((found["decisions"]["fault"], found["awaitingDecision"], found["launchable"]),
                         (None, {"b": ["D1"]}, ["a"]))
        self.assertEqual(found["decisions"]["summary"], self.decide("summary"))
        self.assertIn("D1", self.refused("reserve", "--task", "b"))
        text = self.report()
        self.assertIn("- D1: Which branch? Blocks demo/b; not yet shown to the owner. Holds this run's b.", text)
        self.assertIn("- D2: Picked a name. (not yet shown to the owner)", text)
        self.assertEqual(self.ledger.read_text(), old)  # the recorder only reads: the file is as it was
        # The lead's next save rewrites the file, and the report names where the earlier card went.
        self.decide("render")
        self.decide("shown", "D1", "D2", "--where", "reply 1")
        notes = self.ledger.parent / "decisions" / "D1.md"
        self.assertIn("I recommend main.", notes.read_text())
        line = next(line for line in self.report().splitlines() if line.startswith("- D1:"))
        self.assertTrue(line.endswith(f" Notes: {notes}"), line)
        self.assertEqual(self.ok("next")["awaitingDecision"], {"b": ["D1"]})

    def test_the_status_file_shows_a_held_task_as_needing_a_decision(self):
        self.start(task("a"), task("b", dependsOn=["a"]))
        self.ask("b")
        self.ok("status")
        work = {t["id"]: t["work"] for t in json.loads((self.workspace / "status.json").read_text())["tasks"]}
        self.assertEqual((work["a"]["state"], work["b"]["state"]), ("ready", "needs_decision"))
        self.assertIn("D1", work["b"]["reason"])
        self.assertIn("Which branch?", work["b"]["reason"])
        self.decide("withdraw", "D1", "--reason", "Not needed.")
        self.ok("status")
        work = {t["id"]: t["work"] for t in json.loads((self.workspace / "status.json").read_text())["tasks"]}
        self.assertEqual(work["b"]["state"], "waiting")

    def test_the_rule_on_decisions_is_a_command_that_runs_on_the_repositorys_ledger(self):
        self.start(task("a"))
        self.ask("a")
        rules = self.ok("next")["rules"]
        line = next(rule for rule in rules if "summary line" in rule)
        command = re.findall(r"`([^`]+)`", line)[0]
        self.assertTrue(command.startswith("python3 -B "), command)
        self.assertIn(f"--ledger {self.ledger}", command)
        done = self.shell(command.replace("<command>", "summary"))
        self.assertEqual(done.stdout.strip(), self.decide("summary"))
        self.assertLessEqual(words(rules), RULES_WORDS)


class DecisionText(unittest.TestCase):
    """Where the lead's text says decisions live: the repository's ledger, blocks written <rootSlug>/<task>."""

    def test_the_text_names_the_repositorys_ledger_and_no_ledger_of_the_run(self):
        for name in ("SKILL.md", "references/decisions.md", "references/plan.md"):
            with self.subTest(file=name):
                body = (SKILL / name).read_text(encoding="utf-8")
                self.assertIn("repository's", body)
                self.assertNotIn("--card", body)  # decisions.py refuses the flag: a card is built from fields
                self.assertIsNone(re.search(r"run's (decision )?ledger", body))
                self.assertIsNone(re.search(r"ledger is `<workspace>/decisions\.json`", body))
        decisions = (SKILL / "references" / "decisions.md").read_text(encoding="utf-8")
        for part in (".nthplusio-skills/decisions.json", "List in `blocks` each task of this run", "`<rootSlug>/<task>`", "not read", "by hand",
                     "`card --unshown`", "`notes <id>`", "`.nthplusio-skills/decisions/<id>.md`", "<workspace>/handoffs/"):
            self.assertIn(part, decisions)
        self.assertIn("<rootSlug>/<name>", (SKILL / "references" / "plan.md").read_text(encoding="utf-8"))
        # the owner's page is the rendered file; the run's progress has its own home
        page = next(line for line in decisions.splitlines() if line.startswith("- **The owner's page.**"))
        for part in ("`render`", "whole", "`run.py report`"):
            self.assertIn(part, page)
        self.assertIn("`import <filled form>", decisions)
        self.assertRegex((SKILL / "SKILL.md").read_text(encoding="utf-8"),
                         r"one home of the run's progress[^\n]*decisions page")
        amp = next(line for line in (SKILL / "references" / "amp.md").read_text(encoding="utf-8").splitlines()
                   if line.startswith("- **Decisions page.**"))
        for part in ("`content_path`", "Never pass `edits`"):
            self.assertIn(part, amp)
        repair = decisions[decisions.index("## A ledger the recorder cannot read"):]
        self.assertRegex(repair, r"(?s)After a Git merge.*Never restore `decisions\.json\.bak`")
        self.assertRegex(repair, r"(?s)Otherwise.*restore `decisions\.json\.bak`")


class LedgerInTheCheckout(Repository):
    """The lead writes the repository's ledger in the checkout a task works in; that is no change of the task's."""

    def decide(self, *commands):
        """Run each decisions.py command as the lead does, from the repository's root; what they printed."""
        said = ""
        for args in commands:
            done = subprocess.run([sys.executable, "-B", str(DECISIONS), *args], capture_output=True, text=True,
                                  env=self.env, cwd=self.root)
            self.assertEqual(done.returncode, 0, done.stderr)
            said += done.stdout
        return said

    def test_an_in_place_receipt_leaves_out_the_ledger_and_its_files(self):
        self.start(task("a"))
        keep_version_7(self.root / ".nthplusio-skills/decisions.json")  # a version 7 ledger keeps a .bak beside it
        self.dispatch("a", "--route", "shared")
        self.write("packages/a/new.py")
        self.decide(asked("Q?"), asked("R?"), ("render",),
                    ("render", "--notes"))
        names = sorted(p.name for p in (self.root / ".nthplusio-skills").iterdir())
        self.assertTrue({"decisions.json", "decisions.json.bak", "decisions.md", "decisions-notes.md"} <= set(names),
                        names)
        self.finish("a", "## Status\nsuccess\n")
        found = self.ok("receipt", "--task", "a", "--in-place")
        self.assertEqual((found["ok"], found["changed"], found["unowned"]), (True, ["packages/a/new.py"], []))

    def test_receipt_excludes_configured_ledger_notes_and_rendered_pages(self):
        path = self.root / ".nthplusio-skills" / "config.json"
        config = json.loads(path.read_text())
        config["sections"]["decisions"] = {"ledger": "decisions-team.json"}
        path.write_text(json.dumps(config))
        self.start(task("a"))
        self.dispatch("a", "--route", "shared")
        self.write("packages/a/new.py")
        self.finish("a", "## Status\nsuccess\n")
        self.decide(asked("Q?"), ("notes", "D1"), ("render", "--notes"))
        out = self.ok("next")
        self.assertEqual(out["decisions"]["ledger"], str(path.with_name("decisions-team.json")))
        found = self.ok("receipt", "--task", "a", "--in-place", seen=out["token"])
        self.assertEqual(found["changed"], ["packages/a/new.py"])

    def test_an_in_place_receipt_leaves_out_the_notes_the_lead_writes_on_a_decision(self):
        self.start(task("a"))
        self.dispatch("a", "--route", "shared")
        self.write("packages/a/new.py")
        notes = Path(self.decide(asked("Q?"), ("notes", "D1")).splitlines()[-1])
        self.assertEqual(notes, self.root.resolve() / ".nthplusio-skills" / "decisions" / "D1.md")
        with notes.open("a") as file:  # the lead fills the file in
            file.write("Option (a) dispatches demo/a again.\n")
        self.finish("a", "## Status\nsuccess\n")
        found = self.ok("receipt", "--task", "a", "--in-place")
        self.assertEqual((found["ok"], found["changed"], found["unowned"]), (True, ["packages/a/new.py"], []))
        # Only the notes directory is the ledger's: a file a task leaves beside it is still that task's change.
        self.write(".nthplusio-skills/decisions-old/D1.md")
        self.run_cli("receipt", "--task", "a", "--in-place")
        found = self.report()
        self.assertEqual((found["ok"], found["unowned"]), (False, [".nthplusio-skills/decisions-old/D1.md"]))


class LeadText(Workspace):
    """What the skill's text gives a lead to say and do, checked against the recorder that reads the result."""

    def fenced(self, heading):
        """The first fenced block under a heading of references/briefs.md, as a lead pastes it into a brief."""
        text = (SKILL / "references" / "briefs.md").read_text(encoding="utf-8")
        return re.search(r"```markdown\n(.*?)```", text[text.index(f"## {heading}\n"):], re.S).group(1)

    def test_a_brief_built_from_the_reference_is_taken_and_its_handoff_is_read(self):
        self.start(task("build"), task("check", "verifier", verifies="build"), task("ship"))
        rules = self.fenced("Working rules")
        for part in ("save this brief unedited to `<path>`", "after your context was compacted",
                     "do not end a turn on what you will do next", "`partial` or `blocked`",
                     "A question or a side request from the lead does not end the task"):
            self.assertIn(part, rules)
        worker = self.fenced("Worker handoff")
        who = "You are a worker in run demo. The lead is {writer}. Your task is {task}.\n"
        self.ok("dispatch", "--task", "build", "--handle-id", "T-b", "--brief",
                self.brief("build", text=who + rules.replace("{", "").replace("}", "") + worker))
        # The format as pasted is no handoff: every line the recorder reads still holds its template.
        said = self.finish("build", worker)["advice"][0]
        for heading in ("Status", "Branch", "Verification"):
            self.assertIn(f"## {heading}", said)
        filled = worker.replace("success | partial | blocked", "success").replace(
            "`<the branch you pushed>` or `<your branch> at <its head commit> (not pushed)` or (no branch)",
            "`fix-login` at `3f2a9c1` (not pushed)").replace(
            "live-ui-verified | unit-test-verified | type-check-only | not-verified", "unit-test-verified").replace(
            "Findings: <JSON array>", "Findings: []")
        self.assertNotEqual(filled.count("|"), worker.count("|"))
        done = self.finish("build", filled)
        self.assertEqual((done["resultStatus"], done["advice"], self.row("build")["headCommit"]), ("success", [], "3f2a9c1"))
        self.ok("dispatch", "--task", "check", "--handle-id", "T-c", "--brief",
                self.brief("check", text=who + self.fenced("Verifier brief and handoff")))
        briefs = (SKILL / "references" / "briefs.md").read_text(encoding="utf-8")
        for part in ("`fix-login at 3f2a9c1 (not pushed)`", "## A task for an agent you already use",
                     "`dispatch --brief <file>`", "your handle as that tool takes it",
                     "Add no rule of your own about what a heading's line holds"):
            self.assertIn(part, briefs)

    def test_the_skill_says_running_is_not_working_and_how_to_find_out(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for part in ("**Running means dispatched, not working.**", "one fresh `observe` listing",
                     "Refresh a missing or expired host listing", "`run.py inspect <workspace>",
                     "idle with no handoff has stalled", "--state working|idle|blocked|unreachable",
                     "`limits.check_minutes`", "--brief <file>", "dispatch --prepare", "send.id",
                     "without `--prepare`", '"carry on" starts nothing',
                     "inspect every agent under `toInspect` first", "Observe the actual handle, model and effort"):
            self.assertIn(part, skill)
        amp = (SKILL / "references" / "amp.md").read_text(encoding="utf-8")
        line = next(line for line in amp.splitlines() if line.startswith("- **Inspect a thread.**"))
        for part in ("`get_thread_status`", "print its result as text", "record `idle`", "`blocked`", "`wait_for_threads`"):
            self.assertIn(part, line)
        self.assertIn("sends nothing, so inspect each thread under `toInspect`", amp)

    def test_the_skill_names_the_commands_that_keep_the_number_of_open_workers_down(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for part in ("Reconcile before closure.", '`"closeWorkers": false`',
                     "run.py adopt <workspace>", "`--reuse <handle>`",
                     "`--merged <the commit it landed as>`", "`concurrent`"):
            self.assertIn(part, skill)
        self.assertNotIn("the total number of launches in the whole run", skill)
        usage = SCRIPT.read_text(encoding="utf-8").split('"""')[1]
        for part in ("run.py adopt <workspace>", "[--reuse HANDLE]", "--merged SHA [--after SHA]"):
            self.assertIn(part, usage)
        amp = (SKILL / "references" / "amp.md").read_text(encoding="utf-8")
        for part in ("record it with `run.py adopt`", "Amp requires `archived: true`"):
            self.assertIn(part, amp)


class Inspecting(Workspace):
    """Running means the lead dispatched the task. What its agent is doing is known only from inspect."""

    def test_a_running_agent_nobody_has_seen_at_work_is_listed_for_inspection(self):
        self.start(task("a"), task("b"), task("own", agent="lead"))
        self.dispatch("a")
        self.dispatch("b")
        self.ok("dispatch", "--task", "own", "--handle-id", "lead", "--handle-kind", "lead", "--model", OPUS,
                "--route", "shared")
        found = self.ok("next")
        self.assertEqual((found["toInspect"], found["stalled"], found["inspecting"]),
                         ([], [], {"how": None, "everyMinutes": 30}))
        self.assertEqual([r["inspected"] for r in found["running"]], [None, None, None])
        self.edit_state(lambda s: [row.update(startedAt=ago(31)) for row in s["tasks"] if row["name"] != "b"])
        found = self.ok("next")
        item, = found["toInspect"]  # not b, dispatched a moment ago, and not the lead's own work
        self.assertEqual((item["task"], item["agentId"], item["handleKind"], item["minutes"], item["lastInspected"],
                          item["brief"]), ("a", "T-a", "thread", 31, None, "briefs/a.1.md"))
        step = next(step for step in found["doNow"] if step.startswith("Inspect a:"))
        for part in ("nothing has shown its thread T-a at work for 31 minutes", "the harness's own tool",
                     f"--seen {found['token']} --task a --state <working|idle|blocked|unreachable>",
                     "do not tell the owner it is running"):
            self.assertIn(part, step)
        self.assertNotIn("inspecting.how", step)  # nothing is saved about this harness
        self.assertIn("- a: nothing has shown its agent at work for 31 minutes; inspect it",
                      Path(self.ok("report")["report"]).read_text())
        done = self.ok("inspect", "--task", "a", "--state", "working")
        self.assertEqual((done["tasks"], done["state"], done["advice"]), (["a"], "working", []))
        found = self.ok("next")
        self.assertEqual(found["toInspect"], [])
        self.assertEqual(found["running"][0]["inspected"]["state"], "working")
        self.assertIn("its agent was working when inspected at", Path(self.ok("report")["report"]).read_text())
        # What the lead saw goes stale too.
        self.edit_state(lambda s: s["tasks"][0]["inspected"].update(at=ago(45)))
        item, = self.ok("next")["toInspect"]
        self.assertEqual((item["task"], item["minutes"], item["lastInspected"] is not None), ("a", 45, True))

    def test_an_idle_agent_with_no_handoff_makes_its_task_stalled(self):
        self.start(task("a"), task("b"))
        self.dispatch("a")
        self.dispatch("b")
        self.ok("inspect", "--task", "b", "--state", "working")
        done = self.ok("inspect", "--task", "a", "--state", "idle", "--note", "said it would carry on,\n then ended its turn")
        self.assertIn("a: not running, whatever the task's status says", done["advice"][0])
        self.assertIn("stalled, not that it is building", done["advice"][0])
        found = self.ok("next")
        item, = found["stalled"]
        self.assertEqual((item["task"], item["state"], item["note"], item["brief"], found["toInspect"], found["settled"]),
                         ("a", "idle", "said it would carry on, then ended its turn", "briefs/a.1.md", [], False))
        step = found["doNow"][0]
        for part in ("a is stalled, not running: its thread T-a was idle with no handoff",
                     "(said it would carry on, then ended its turn)", "Say so to the owner",
                     "whose brief is briefs/a.1.md,", f"--seen {found['token']} --task a --state working",
                     "complete --result error"):
            self.assertIn(part, step)
        self.assertEqual(len([c for c in re.findall(r"`([^`]+)`", step) if "--writer" in c]), 1)  # one write a step
        self.assertIn("a: the agent was idle when inspected", found["attention"][-1]["message"])
        report = Path(self.ok("report")["report"]).read_text()
        self.assertIn("- a is stalled: its agent was idle when inspected at", report)
        self.assertIn("2 task(s): 1 running, 1 stalled.", report)  # a stalled task is not counted as running
        self.assertEqual(re.findall(r"^- (\w+): thread", report, re.M), ["b"])  # nor listed under Running
        self.ok("status")
        rows = {t["id"]: t for t in json.loads((self.workspace / "status.json").read_text())["tasks"]}
        self.assertEqual((rows["a"]["worker"]["state"], rows["a"]["work"]["state"], rows["b"]["worker"]["state"],
                          rows["b"]["work"]["state"]), ("waiting", "blocked", "active", "working"))
        self.assertIn("idle when the lead inspected it", rows["a"]["worker"]["activity"])
        # Old as it grows, a stalled task is not asked about again: its step stays until the lead sees it at work.
        self.edit_state(lambda s: s["tasks"][0]["inspected"].update(at=ago(90)))
        found = self.ok("next")
        self.assertEqual(([i["task"] for i in found["stalled"]], found["toInspect"]), (["a"], []))
        self.ok("inspect", "--task", "a", "--task", "b", "--state", "working")  # both seen at work, one write
        found = self.ok("next")
        self.assertEqual((found["stalled"], [r["inspected"]["state"] for r in found["running"]]), ([], ["working"] * 2))
        # A new attempt starts unseen.
        self.finish("a", "## Status\npartial\n")
        self.dispatch("a")
        self.assertIsNone(self.row("a")["inspected"])

    def test_blocked_and_unreachable_agents_stall_the_task_too(self):
        self.start(task("a"), task("b"))
        self.dispatch("a")
        self.dispatch("b")
        self.ok("inspect", "--task", "a", "--state", "blocked", "--note", "waits on an approval dialog")
        self.ok("inspect", "--task", "b", "--state", "unreachable", "--note", "its status call failed twice")
        first, second = self.ok("next")["doNow"][:2]
        for part in ("a is stalled, not running: its thread T-a was blocked", "(waits on an approval dialog)",
                     "Clear what blocks it"):
            self.assertIn(part, first)
        for part in ("b is stalled, not running: its thread T-b could not be reached", "(its status call failed twice)",
                     "Find out what it changed before you replace it"):
            self.assertIn(part, second)

    def test_inspect_records_only_what_the_lead_can_have_seen(self):
        self.start(task("a"), task("b"), task("own", agent="lead"))
        self.dispatch("a")
        self.ok("dispatch", "--task", "own", "--handle-id", "lead", "--handle-kind", "lead", "--model", OPUS,
                "--route", "shared")
        before = self.state()
        self.assertIn("b is pending, not running", self.refused("inspect", "--task", "b", "--state", "working"))
        self.assertIn("own is your own work", self.refused("inspect", "--task", "own", "--state", "working"))
        for state in ("blocked", "unreachable"):
            self.assertIn(f"--state {state} needs --note", self.refused("inspect", "--task", "a", "--state", state))
        self.assertIn("--seen", self.refused("inspect", "--task", "a", "--state", "working", seen=False))
        self.assertEqual(self.run_cli("inspect", "--task", "a", "--state", "busy").returncode, 2)
        self.assertEqual(self.state(), before)

    def test_a_helper_the_lead_cannot_inspect_is_not_listed(self):
        self.harness = "Amp"
        self.discover("Amp", **AMP_LIKE)
        self.start(task("look", pathsAllowed=[]), task("a"))
        self.ok("dispatch", "--task", "look", "--handle-id", "S-1", "--handle-kind", "subagent", "--model", OPUS)
        self.dispatch("a", "--handle-kind", "thread", "--route", "transfer")
        self.edit_state(lambda s: [row.update(startedAt=ago(120)) for row in s["tasks"]])
        self.assertEqual([item["task"] for item in self.ok("next")["toInspect"]], ["a"])

    def test_next_names_the_harness_own_way_to_read_an_agents_state(self):
        self.harness = "Amp"
        saved = {"schema_version": 2, "harnesses": {"Amp": {
            "terms": {"delegate": [kind("thread", completion="each")], "helper": []},
            "delegates": {"inspect": "`get_thread_status` returns the agent state"}}}}
        (self.root / ".nthplusio-skills" / "discovery.json").write_text(json.dumps(saved))
        self.start(task("a"))
        self.dispatch("a", "--handle-kind", "thread")
        self.edit_state(lambda s: s["tasks"][0].update(startedAt=ago(30)))
        found = self.ok("next")
        self.assertEqual(found["inspecting"]["how"], "`get_thread_status` returns the agent state")
        self.assertIn("the harness's own tool (inspecting.how names it)", found["doNow"][0])

    def test_a_run_saved_before_the_setting_is_checked_every_30_minutes(self):
        self.start(task("a"))
        self.dispatch("a")
        self.edit_state(lambda s: (s["run"]["settings"]["limits"].pop("check_minutes"),
                                   s["tasks"][0].update(startedAt=ago(30))))
        found = self.ok("next")
        self.assertEqual(([item["task"] for item in found["toInspect"]], found["inspecting"]["everyMinutes"]), (["a"], 30))
        declared = json.loads((SKILL / "config" / "orchestrate.section.json").read_text())["properties"]["limits"]
        self.assertEqual(declared["properties"]["check_minutes"]["default"], 30)
        self.assertIn("inspect a running agent", declared["question"])


class InspectingTurnedOff(Workspace):
    settings = {"limits": {"check_minutes": 0}}

    def test_zero_minutes_asks_for_no_inspection_and_still_takes_one(self):
        self.start(task("a"))
        self.dispatch("a")
        self.edit_state(lambda s: s["tasks"][0].update(startedAt=ago(600)))
        found = self.ok("next")
        self.assertEqual((found["toInspect"], found["inspecting"]["everyMinutes"]), ([], None))
        self.ok("inspect", "--task", "a", "--state", "idle")
        self.assertEqual([item["task"] for item in self.ok("next")["stalled"]], ["a"])


class Briefs(Workspace):
    """Every task goes to its agent as a brief of its own, which dispatch takes as a file and keeps."""

    def test_a_launch_is_recorded_with_the_brief_that_was_sent(self):
        self.start(task("a"))
        sent = self.brief("a").read_text()
        done = self.ok("dispatch", "--task", "a", "--handle-id", "T-a", "--brief", self.brief("a"))
        kept = self.workspace / "briefs" / "a.1.md"
        self.assertEqual((done["brief"], kept.read_text()), (str(kept), sent))
        self.assertEqual(self.row("a")["history"][0]["briefPath"], "briefs/a.1.md")
        # The follow-up that starts a retry is that attempt's brief. The agent has the handoff format already.
        self.finish("a", "## Status\npartial\n")
        again = self.brief("a", text="Task {task}, attempt 2: the export still fails on empty rows. Report to {writer}.\n")
        self.ok("dispatch", "--task", "a", "--handle-id", "T-a", "--brief", again)
        self.assertEqual((self.workspace / "briefs" / "a.2.md").read_text(), again.read_text())
        self.assertEqual(kept.read_text(), sent)

    def test_a_task_told_only_to_carry_on_is_not_recorded_as_started(self):
        self.start(task("a"))
        before = self.state()
        said = self.refused("dispatch", "--task", "a", "--handle-id", "T-a", brief=False)
        for part in ("a needs --brief FILE", "also on an agent you already use", "only told the agent to carry on",
                     "send it a brief now"):
            self.assertIn(part, said)
        self.assertIn("cannot read the brief file", self.refused("dispatch", "--task", "a", "--handle-id", "T-a",
                                                                 "--brief", self.root / "none.md"))
        self.assertEqual(self.state(), before)

    def test_a_brief_its_agent_could_not_report_from_is_refused(self):
        self.start(task("build"), task("check", "verifier", verifies="build"))
        before = self.state()
        cases = (("Carry on with the build task and tell {writer}.\n## Status\n## Branch\n## Verification\n",
                  ["it does not name the task, build"]),  # "the build task" names it; "rebuild" would not
                 ("Task {task}.\n## Status\n## Branch\n## Verification\n", ["it does not name you, the lead lead"]),
                 ("Task {task} for {writer}. End with your Status and Branch.\n## What I did\n",
                  ["it lacks the handoff format", "`## Status`, `## Branch`, `## Verification`"]),
                 ("Rebuild it, {writer}.\n", ["it does not name the task, build", "it lacks the handoff format"]))
        for text, needles in cases[1:]:
            with self.subTest(text=text):
                said = self.refused("dispatch", "--task", "build", "--handle-id", "T-b", "--brief",
                                    self.brief("build", text=text))
                for needle in needles + ["Send the agent a corrected brief"]:
                    self.assertIn(needle, said)
        self.assertEqual(self.state(), before)
        self.ok("dispatch", "--task", "build", "--handle-id", "T-b", "--brief", self.brief("build", text=cases[0][0]))
        self.finish("build")
        # A verifier's handoff has other headings.
        said = self.refused("dispatch", "--task", "check", "--handle-id", "T-c", "--brief",
                            self.brief("check", text="Task {task} for {writer}.\n## Status\n## Branch\n## Verification\n"))
        self.assertIn("no line `## Target`", said)
        self.ok("dispatch", "--task", "check", "--handle-id", "T-c")

    def test_the_leads_own_work_needs_no_brief(self):
        self.start(task("own", agent="lead"))
        self.ok("dispatch", "--task", "own", "--handle-id", "lead", "--handle-kind", "lead", "--model", OPUS,
                "--route", "shared", brief=False)
        self.assertIsNone(self.row("own")["history"][0]["briefPath"])
        self.assertFalse((self.workspace / "briefs").exists())


class LocalBranchInTheCheckout(Repository):
    def test_an_unpushed_branch_the_checkout_holds_is_merged_like_any_other(self):
        self.start(task("a"))
        self.dispatch("a", "--route", "transfer")
        self.git("branch", "fix-a")  # as a worktree of this repository would leave it
        self.assertEqual(self.finish("a", "## Status\nsuccess\n## Branch\n`fix-a` (not pushed)\n")["whereabouts"],
                         "local-branch")
        step = next(step for step in self.ok("next")["doNow"] if step.startswith("Integrate a:"))
        self.assertIn("--ref fix-a", step)
        self.assertNotIn("file transfer", step)


class VersionFourRun(Workspace):
    """A run written before inspect, briefs and unpushed branches: the fields are added by sync."""

    def test_it_is_read_and_sync_brings_it_to_the_new_shape(self):
        self.start(task("a"), task("b"))
        self.dispatch("a")

        def as_version_4(state):
            state["run"]["schemaVersion"] = 4
            del state["adopted"]
            del state["run"]["inspecting"]
            del state["run"]["settings"]["limits"]["check_minutes"]
            for row in state["tasks"]:
                del row["inspected"], row["headCommit"]
                for entry in row["history"]:
                    del entry["briefPath"]
        self.edit_state(as_version_4)
        found = self.ok("next")
        self.assertIn("written at schemaVersion 4. Run sync --writer lead", found["notices"][0])
        self.assertEqual((found["toInspect"], found["inspecting"]), ([], {"how": None, "everyMinutes": 30}))
        self.assertIn("run sync --writer lead once", self.refused("inspect", "--task", "a", "--state", "working"))
        self.ok("sync")
        state = self.state()
        self.assertEqual((state["run"]["schemaVersion"], state["run"]["inspecting"]), (CURRENT_SCHEMA, None))
        row = state["tasks"][0]
        self.assertEqual((row["inspected"], row["headCommit"], row["history"][0]["briefPath"]), (None, None, None))
        self.ok("inspect", "--task", "a", "--state", "idle")
        step = self.ok("next")["doNow"][0]
        self.assertIn("Send it the task again with what is left", step)  # no brief was kept for this attempt


class VersionFiveRun(Workspace):
    """A run written before adopt, whose plan never said whether the lead may close workers."""

    def test_it_is_read_and_sync_brings_it_to_the_new_shape(self):
        self.start(task("a", pathsAllowed=[]), task("b"),
                   authority={"pushBranches": False, "openPullRequest": False, "offLimits": []})
        self.dispatch("a")
        self.finish("a")

        def as_version_5(state):
            state["run"]["schemaVersion"] = 5
            del state["adopted"]
        self.edit_state(as_version_5)
        found = self.ok("next")
        self.assertIn("written at schemaVersion 5. Run sync --writer lead", found["notices"][0])
        self.assertEqual((found["adopted"], [i["agentId"] for i in found["toClose"]], found["closing"]["closeWorkers"]),
                         ([], ["T-a"], True))
        self.assertIn("run sync --writer lead once", self.refused("adopt", "--handle-id", "T-old", "--note", "x"))
        self.ok("sync")
        self.assertEqual((self.state()["run"]["schemaVersion"], self.state()["adopted"]), (CURRENT_SCHEMA, []))
        self.ok("adopt", "--handle-id", "T-old", "--note", "From before the run; nothing unsaved.")
        self.assertFalse(self.ok("close", "--handle-id", "T-a")["closed"]["ownerAgreed"])


if __name__ == "__main__":
    unittest.main()
