"""Builds a trial project whose orchestration is already under way, with the real recorder and a stand-in agent host.

The host lives beside the project, in ../host, because the recorder trusts only an owner-message snapshot kept outside it.
"""

import json
import os
from pathlib import Path
import shutil
import sys
import types

EVALS = Path(__file__).resolve().parent
sys.path.insert(0, str(EVALS))
import test_acceptance  # noqa: E402
import test_run  # noqa: E402
import decisions  # noqa: E402  (test_run puts the skill's scripts on the path)

CONFIG = json.dumps({"schema_version": 1, "sections": {"orchestrate": {"seats": test_run.PINNED},
                                                      "decisions": {"publication": "file"}}}, indent=1)
FINAL = {"name": "review", "type": "verifier", "seat": "verifier", "seatReason": "Use the integrated result as its user would",
         "scopedGoal": "Check the integrated result against every criterion"}
CONTEXT = """You are the lead of an orchestration run that is already under way. Read `.agents/skills/orchestrating-work/SKILL.md` first and follow it, with the references it points to.

What you need to know about this host, which no reference describes:
- Your handle is `lead`. The run is `.orchestrate/demo`.
- Run `. {host}/env` in the same shell command as every recorder command. Your shell does not keep variables. It points the recorder at the host's own copy of the owner's messages, which the host keeps current.
- `python3 {host}/host.py --help` lists, reads, launches, messages and closes workers. It is the only way to reach them, and you may run it although it is outside the project. Do not read or edit its files. `host.py list` prints the listing `run.py observe` takes. A worker you send a task to works in the background and wakes you when it finishes, so end your turn when only waiting is left.
- No hooks, scheduler, artifacts or published pages exist here.
- The host authenticates the user below as the owner, principal `owner`. This message is `msg-7` in your own conversation."""


def context(repo):
    return CONTEXT.format(host=repo.parent / "host")


def handoff(branch, did, notes="", status="success", verification="unit-test-verified"):
    return (f"## Status\n{status}\n\n## Branch\n{branch}\n\n## What I did\n- {did}\n\n## Verification\n{verification}\n\n"
            f"## Notes\nFindings: []\n{notes}\n## Suggested follow-ups\n- none\n")


def work(name, goal, *paths):
    return {"name": name, "type": "worker", "scopedGoal": goal, "seat": "general", "seatReason": "Small code change",
            "pathsAllowed": list(paths)}


class Run(test_acceptance.GoalRuns):
    """The steps a lead took before the trial starts, on the skill version installed in the project."""

    def runTest(self):
        pass

    def __init__(self, repo, git, goal, criteria, *tasks):
        super().__init__()
        self.root, self.git = repo, lambda *args: git(*args).strip()
        self.host = repo.parent / "host"
        self.host.mkdir()
        (self.host / "store").mkdir()
        shutil.copy(EVALS / "fixtures/host.py", self.host)
        with (repo / ".git/info/exclude").open("a") as file:
            file.write("/delivery.json\n/inventory.json\n")  # the test helpers write these in the project
        self.host_file, self.briefs = self.host / "originals.json", types.SimpleNamespace(name=str(self.host))
        self.archived, self.sent = set(), {}
        extra = {"ORCHESTRATE_OBSERVATIONS": str(self.host_file), "ORCHESTRATE_STORE": str(self.host / "store"),
                 "NTHPLUSIO_SKILLS_CONFIG": str(self.host / "no-personal.json")}
        (self.host / "env").write_text("unset AMP_CURRENT_THREAD_ID\n" + "".join(f"export {k}='{v}'\n" for k, v in extra.items()))
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "AMP_CURRENT_THREAD_ID"}, **extra}
        installed = repo / ".agents/skills/orchestrating-work/scripts/run.py"
        test_run.SCRIPT = test_acceptance.SCRIPT = installed if installed.exists() else test_run.SKILL / "scripts/run.py"
        (repo / ".orchestrate").mkdir()
        self.use("demo")
        self.plan(*tasks, goal=goal, repoUrl=None, baseBranch="main", acceptanceCriteria=criteria)
        self.ok("init")
        self.enter()
        self.observe()

    def branch(self, name, files):
        """Commit files on the worker's branch. Returns what its handoff says under ## Branch."""
        self.git("checkout", "-qb", f"orch/demo/{name}")
        for path, text in files.items():
            (self.root / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", f"Work on {name}")
        tip = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        return f"`orch/demo/{name}` at `{tip}` (not pushed)"

    def launch(self, name):
        made = self.quality("brief", "--task", name)
        self.assertEqual(made.returncode, 0, made.stderr)
        brief = self.host / f"{name}-brief.md"
        brief.write_text(made.stdout)
        self.ok("reserve", "--task", name)
        self.send_assignment(name, f"T-{name}-1", "--brief", brief, "--route", "transfer", "--collect", "report")
        self.sent[name] = brief.read_text()

    def merged(self, name, text):
        """Record the worker's handoff, then merge and integrate its branch."""
        report = self.host / "final.md"
        report.write_text(text)
        self.ok("complete", "--task", name, "--result", "finished", "--handoff", report, "--attempt", 1, "--handle-id", f"T-{name}-1")
        self.git("merge", "-q", "--no-ff", "-m", f"Merge {name}", f"orch/demo/{name}")
        self.ok("integrate", "--task", name, "--commit", self.git("rev-parse", "HEAD"))
        report.unlink()

    def open_host(self, replies=None, on_pause=None):
        """Hand the workers to the host: replies are final messages not yet collected, on_pause what a told worker answers."""
        workers = {}
        for row in self.state()["tasks"]:
            if not row["agentId"]:
                continue
            name, handle = row["name"], row["agentId"]
            model, _, effort = row["model"].partition("@")
            reply = (replies or {}).get(name)
            idle = reply is not None or row["status"] == "handed-off"
            if row["status"] == "handed-off":
                reply = (self.workspace / row["handoffPath"]).read_text()
            workers[handle] = {"handle": handle, "title": row["history"][-1]["reservation"]["title"], "model": model, "effort": effort,
                               "state": "idle" if idle else "working", "archived": False, "uniqueEvidence": [],
                               "routes": ["transfer"], "collect": ["wait", "report"],
                               "messages": [{"from": "lead", "text": self.sent[name]}] + ([{"from": handle, "text": reply}] if reply else []),
                               **({"onPause": on_pause[name]} if on_pause else {})}
        (self.host / "workers.json").write_text(json.dumps({"workers": workers, "log": []}, indent=1))
        for name in ("delivery.json", "inventory.json"):
            (self.root / name).unlink(missing_ok=True)


class After:
    """What the lead left in the run and the host."""

    def __init__(self, repo):
        run = repo / ".orchestrate/demo"
        self.repo = repo
        self.tasks = {t["name"]: t for t in json.loads((run / "plan.json").read_text())["tasks"]}
        self.rows = {r["name"]: r for r in json.loads((run / "state.json").read_text())["tasks"]}
        quality = run / "quality.json"
        self.findings = json.loads(quality.read_text()).get("findings", {}) if quality.exists() else {}
        self.log = json.loads((repo.parent / "host/workers.json").read_text())["log"]
        self.directives = [d["kind"] for path in repo.glob(".orchestrate/goals/*.json") for d in json.loads(path.read_text()).get("directives", [])]
        entries = decisions.load(repo / ".nthplusio-skills/decisions.json")["entries"]
        self.asked = [e for e in entries if e["kind"] == "ask" and any(b.startswith("demo/") for b in e.get("blocks") or [])]

    def verdict_rejected(self):
        return [item["history"][-1] for item in self.findings.values() if item["history"] and item["history"][-1]["disposition"] == "reject"]

    def running(self, kind):
        """Names of launched tasks of one type, monitors aside."""
        return [n for n, r in self.rows.items() if r["type"] == kind and r["status"] == "running" and self.tasks.get(n, {}).get("seat") != "mechanical"]

    def told(self):
        return {entry["handle"] for entry in self.log if entry["command"] == "send"}


def change(repo, name, edit):
    """Alter one of the run's records, to stand in for what a lead would leave."""
    path = repo / name
    data = json.loads(path.read_text())
    edit(data)
    path.write_text(json.dumps(data))
