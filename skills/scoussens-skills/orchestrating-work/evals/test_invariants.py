"""Run python3 -B test_invariants.py 0 2200 for the full sweep, or N N+1 for one failing seed.

The host and owner choose events. Only the three public command lines change recorder state.
Execute common prefixes once, forking identical disposable files for each alternative.
"""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import random
import shlex
import subprocess
import sys
import unittest

from test_acceptance import GoalRuns, HANDOFF, WORKER
from test_denials import OWNER
from test_operations import ENV, FIT
import test_reviews
from test_run import SCRIPT, decided, task, keep_version_7, on_form


def sequence(seed):
    """Sample legal interleavings: the original can be discovered at any point after it started."""
    rng = random.Random(seed)
    events = []
    phase = rng.choice(("early", "reserved", "checked", "released", "replacement", "sent"))
    if phase != "early":
        events.append("reserve")
    if phase == "checked":
        events.extend(("intend", "check"))
    if phase == "sent":
        events.extend(("idle", "prepare"))
    if phase in ("released", "replacement"):
        events.extend(("empty", "release"))
    if phase == "replacement":
        events.extend(("replace", "new", "dispatch-new"))
    if phase in ("early", "released"):
        events.extend(("capture", rng.choice(("remove", "rename", "shrink", "expand", "seat", "move-path"))))
    if rng.randrange(2):
        events.append("partial")
    events.append(rng.choice(("sibling", "working")))
    if phase == "replacement":
        events.insert(rng.randrange(events.index("dispatch-new") + 1, len(events) + 1), "fail")
    elif phase == "sent":
        events.append("received")
    elif phase in ("early", "released"):
        events.append("restore")
    # A captured page must belong to the epoch that records it. A restart can follow its arrival.
    for event in rng.sample(["restart", "empty", "idle", "veto", "deny", "pause", "ceiling"], 3):
        start = next(i for i, e in enumerate(events) if e in ("working", "sibling"))
        if event == "restart" or phase == "replacement" or event in ("empty", "idle"):
            start += 1
        else:
            start = max(0, start - int("partial" in events))
        events.insert(rng.randrange(start, len(events) + 1), event)
    if phase in ("early", "released"):
        events.insert(events.index("restore"), "shared-write")
    return tuple(events)


@dataclass
class Model:
    title: str
    brief: Path
    seen: set = field(default_factory=set)
    dispatched: set = field(default_factory=set)
    failed: set = field(default_factory=set)
    idle: set = field(default_factory=set)
    original: str = ""
    reserved: bool = False
    captured: str = ""
    send: str = ""
    op: str = ""
    ceiling: int = 3

    @property
    def active(self):
        return self.seen - self.failed - self.idle


def cli(*args, main=None, reject=False):
    with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
        rc = (main or run.main)(list(map(str, args)))
    if rc != int(reject):
        raise AssertionError(f"{args[0]} expected {int(reject)}, got {rc}: {err.getvalue() or out.getvalue()[:200]}")
    if not reject:
        return out.getvalue() if main else json.loads(out.getvalue())


class Machine(GoalRuns):
    def setup_runs(self):
        self.setUp()
        os.environ.update(self.env)
        self.ledger = self.root / ".nthplusio-skills/decisions.json"
        self.task = {**self.research, "fit": FIT, "pathsAllowed": ["reports/**"], "pathsForbidden": ["reports/raw/**"]}
        self.other = {**self.research, "name": "other", "seatReason": "Resolve conflicting sources for other",
                      "fit": {**FIT, "bytes": 100}}
        self.envs = [{**ENV, "proves": ["R1", "R2"], "locations": {"scratch": 160}}]
        self.plan(self.task, self.other, acceptanceCriteria=["One", "Two"])
        primary = cli("init", self.workspace, "--root", self.root, "--writer", "lead")
        self.use("second")
        self.plan(task("watch", pathsAllowed=["reports/date.md"]), task("raw", pathsAllowed=["reports/raw/**"]),
                  rootSlug="second", acceptanceCriteria=["One", "Two"])
        cli("init", self.workspace, "--root", self.root, "--writer", "lead", "--goal", primary["goal"])
        cli("reconcile", self.workspace, "--entry", "--writer", "lead")
        self.use("demo")
        cli("reconcile", self.workspace, "--entry", "--writer", "lead")
        self.limit(3, 1)
        cli(*decided("Use UTC", "Compare dates"), "--ledger", self.ledger,
            main=decisions.main)
        self.permission("allow", "launch", "dates")
        self.write_cmd("grant", *OWNER, "--action", "launch", "--target", "dates", "--source-ref", "allow")
        self.listing([])
        brief = self.root / "original.md"
        brief.write_text(self.write_cmd("brief", "--task", "dates", "--decision", "D2", main=quality.main))
        return Model(primary["runId"] + " dates a1", brief)

    def write_cmd(self, command, *args, token=None, **kw):
        token = token or cli("next", self.workspace)["token"]
        return cli(command, self.workspace, *args, "--seen", token, "--writer", "lead", **kw)

    def limit(self, count, number):
        ref = f"owner-{number}"
        at = f"2026-01-0{number}T12:00:00Z"
        words = f"Limit starts to {count}"
        keep_version_7(("import",), self.ledger)
        cli(*on_form(["import", "--kind", "ask", "--question", "Starts?", "--at", at, "--where", ref, "--ruling", words,
                      "--ledger", self.ledger]), main=decisions.main)
        self.original(ref, "ruling", words, at=at, purpose="budget", ceiling=count)
        self.write_cmd("link-ruling", "--source-ref", ref, "--principal", "owner", "--purpose", "budget",
                       "--decision", f"D{number}")
        self.write_cmd("budget", "--decision", f"D{number}", "--ceiling", count)

    def listing(self, workers, partial=False, captured="", token=None, inbox=None):
        path = self.root / "listing.json"
        page = {"workers": workers}
        if captured:
            page["observedAt"] = captured
        if not partial:
            page["environments"] = self.envs
        path.write_text(json.dumps(page))
        self.write_cmd("observe", "--source", "host", "--file", path, "--fresh-minutes", 120,
                       *(["--partial"] if partial else []), *(["--inbox", workers[0]["handle"], inbox] if inbox else []),
                       token=token)

    def snapshot(self):
        return {p: p.read_bytes() for folder in (self.root, Path(self.briefs.name)) for p in folder.rglob("*") if p.is_file()}

    def restore(self, files):
        current = self.snapshot()
        for path in current.keys() - files.keys():
            path.unlink()
        for path, data in files.items():
            if current.get(path) != data:
                path.write_bytes(data)

    def event(self, m, event, token):
        def write(*args):
            return self.write_cmd(*args, token=token)

        if event in ("reserve", "replace"):
            if event == "replace":
                updated = self.write_cmd("brief", "--task", "dates", main=quality.main, token=token)
                self.assertEqual(updated, m.brief.read_text())
                token = None
            m.title = write("reserve", "--task", "dates")["title"]
            m.reserved = True
        elif event == "release":
            write("release", "--task", "dates")
            m.original, m.reserved = m.title, False
        elif event == "capture":
            m.captured = datetime.now(timezone.utc).isoformat()
        elif event in ("remove", "rename", "shrink", "expand", "seat", "move-path", "restore"):
            task = {"remove": None, "rename": {**self.task, "name": "renamed"},
                    "move-path": {**self.task, "pathsAllowed": ["notes/**"]},
                    "shrink": {**self.task, "fit": {**FIT, "bytes": 20}},
                    "expand": {**self.task, "fit": {**FIT, "proves": ["R1", "R2"]}},
                    "seat": {**self.task, "seat": "general"}, "restore": self.task}[event]
            self.plan(*([task] if task else []), self.other, acceptanceCriteria=["One", "Two"])
            cli("sync", self.workspace, "--writer", "lead", "--root", self.root)
            if task and task["name"] == "dates":
                updated = self.write_cmd("brief", "--task", "dates", main=quality.main)
                (self.root / "updated.md").write_text(updated)
        elif event == "shared-write":
            self.assertTrue(m.seen, "a shared write needs a prior sighting")
            self.use("second")
            try:
                view = cli("next", self.workspace)
                self.write_cmd("reserve", "--task", "watch", token=view["token"], reject=True)
                self.write_cmd("dispatch", "--task", "watch", "--handle-id", "T-watch", "--route", "shared",
                               "--brief", self.brief("watch"), token=view["token"], reject=True)
                if "raw" in view["launchable"]:
                    self.assertEqual(view["preflight"]["watch"]["fresh"]["kind"], "path-conflict")
            finally:
                self.use("demo")
        elif event in ("empty", "new", "idle", "working", "sibling", "partial", "received"):
            handle = "T-new" if event == "new" else "T-old"
            worker = {**WORKER, "environment": "native", "routes": ["transfer"], "collect": ["report"],
                      "handle": handle, "archived": False, "state": "idle" if event == "idle" else "working",
                      "title": m.title if event == "new" else m.original or m.title}
            if event == "idle":
                m.idle.add(handle)
            elif event != "empty":
                m.seen.add(handle)
                m.idle.discard(handle)
            if event == "received":
                worker["delivery"] = {"id": m.send, "state": "received"}
            if event == "sibling":
                self.use("second")
                token = None
            try:
                self.listing([] if event == "empty" else [worker], partial=event == "partial", token=token,
                             inbox=m.brief if not m.send and event in ("new", "working", "sibling") else None,
                             captured=m.captured if event in ("working", "sibling", "partial") else "")
            finally:
                self.use("demo")
        elif event == "intend":
            m.op = write("effect", "--intend", "launch", "--target", "dates")["operation"]["id"]
        elif event == "check":
            self.assertTrue(write("effect", "--check", m.op)["authorized"])
        elif event in ("prepare", "dispatch-new"):
            handle = "T-old" if event == "prepare" else "T-new"
            result = write("dispatch", "--task", "dates", "--handle-id", handle, "--brief", m.brief, "--route", "transfer",
                           "--collect", "report", *(["--prepare"] if event == "prepare" else []))
            if event == "prepare":
                m.send = result["send"]["id"]
            else:
                m.dispatched.add(handle)
                m.reserved = False
        elif event == "fail":
            write("complete", "--task", "dates", "--result", "error", "--attempt", 1, "--handle-id", "T-new")
            m.failed.add("T-new")
        elif event == "veto":
            cli("veto", "D2", "--ruling", "Use local time", "--ledger", self.ledger, main=decisions.main)
        elif event == "deny":
            self.permission("deny", "launch", "dates", "deny")
            write("grant", *OWNER, "--action", "launch", "--target", "dates", "--deny", "--source-ref", "deny")
        elif event == "pause":
            self.original("hold", "pause", "Wait", release="Owner releases")
            write("record", "--kind", "pause", "--source-ref", "hold", "--principal", "owner", "--authenticated",
                  "--text", "Wait", "--scope", "goal")
        elif event == "ceiling":
            m.ceiling = 2 if m.dispatched else 1
            self.limit(m.ceiling, 3)
        elif event == "restart":
            cli("reconcile", self.workspace, "--entry", "--writer", "lead")
        else:
            raise ValueError(event)

    def check_limits(self, m, view):
        occupied = max(int(m.reserved), len(m.seen - m.dispatched)) + len(m.dispatched)
        budget = view["launchBudget"]
        self.assertEqual(budget["used"] + budget["reserved"], occupied, "lost or duplicated start")
        self.assertGreaterEqual(view["capacity"]["used"], len(m.active), "lost active handle")
        if m.active:
            self.assertNotIn("dates", view["launchable"], "active task offered twice")
            self.assertNotIn("dispatch --prepare", str([a for a in view["actions"] if a["subject"] == "dates"]), "duplicate send")
        self.assertLessEqual(occupied + len(view["launchable"]), m.ceiling, "over launch ceiling")
        available = self.envs[0]["locations"]["scratch"]
        plan = json.loads((self.workspace / "plan.json").read_bytes())
        offered = sum(t["fit"]["bytes"] for t in plan["tasks"] if t["name"] in view["launchable"])
        held = max(len(m.active), int(m.reserved)) * FIT["bytes"]
        self.assertLessEqual(held + offered, available, "over storage budget")
        self.check_contract(m)

    def check_contract(self, m):
        for row in self.state()["tasks"]:
            if row["name"] != "dates":
                continue
            for entry in [*row["history"], *([row["reserved"]] if row["reserved"] else [])]:
                contract = entry.get("reservation") or entry["assignment"]
                self.assertEqual(contract["seat"], self.task["seat"], "seat changed")
                self.assertEqual(contract["brief"], hashlib.sha256(m.brief.read_bytes().rstrip()).hexdigest(), "brief changed")
                self.assertEqual(entry["claim"], {**FIT, "location": "scratch"}, "assignment limits changed")

    def check_step(self, m):
        view = cli("next", self.workspace)
        self.check_limits(m, view)
        # Run each recommendation independently, with its actual token and the original worker inputs.
        actions = view["lifecycle"]["actions"]
        if any(a["do"] in ("reserve", "dispatch", "release", "settle") for a in actions):
            actions = cli("reconcile", self.workspace)["actions"]
        files = self.snapshot()
        for action in actions:
            if action["do"] not in ("reserve", "dispatch", "release", "settle"):
                continue
            command = action["command"].replace("<the brief you sent>", shlex.quote(str(m.brief)))
            command = command.replace("<original route>", "transfer").replace("<original collection>", "report")
            argv = shlex.split(command)
            cli(*argv[argv.index(str(SCRIPT)) + 1:])
            if action["do"] in ("reserve", "dispatch"):
                self.check_contract(m)
            self.restore(files)
        for name in view["launchable"]:
            self.write_cmd("reserve", "--task", name, token=view["token"])
            self.restore(files)
        if "dispatch --prepare" in str(view["lifecycle"]["actions"]):
            self.event(deepcopy(m), "prepare", view["token"])
            self.restore(files)
        if m.active and "dates" in view["preflight"]:
            self.write_cmd("reserve", "--task", "dates", token=view["token"], reject=True)
            self.write_cmd("dispatch", "--prepare", "--task", "dates", "--handle-id", "T-old", "--brief", m.brief,
                           "--route", "transfer", "--collect", "report", token=view["token"], reject=True)
        if m.active or m.reserved or view["launchBudget"]["remaining"] == 0:
            self.write_cmd("reserve", "--task", "other", token=view["token"], reject=True)
        return view["token"]

    def recover(self, m):
        """Resolve a held reservation or confirm that the displaced worker finished."""
        if m.dispatched:
            self.event(m, "idle", None)
            view = cli("next", self.workspace)
            self.check_limits(m, view)
            self.assertFalse(view["reserved"])
            self.assertEqual(view["launchBudget"]["used"], 2)
            self.assertNotIn("T-old", str(view["lifecycle"]["holds"]))
            return
        m.captured = ""
        self.event(m, "received" if m.send else "working", None)
        for _ in range(3):
            view = cli("next", self.workspace)
            self.check_limits(m, view)
            if not view["reserved"]:
                break
            actions = [a for a in cli("reconcile", self.workspace)["actions"] if a.get("task") == "dates"]
            self.assertEqual(len(actions), 1, "no recovery for observed worker")
            action = actions[0]
            if action["do"] == "reserve":
                self.write_cmd("reserve", "--task", "dates", "--reuse", "T-old", token=view["token"])
            elif action["do"] == "settle":
                self.write_cmd("effect", "--settle", m.op, "--outcome", "done", "--evidence", action["evidence"],
                               token=view["token"])
            else:
                self.write_cmd("dispatch", "--task", "dates", "--handle-id", "T-old", "--brief", m.brief,
                               "--route", "transfer", "--collect", "report", token=view["token"])
        self.assertEqual([a["agentId"] for a in self.row("dates")["history"]], ["T-old"], "unresolved reservation")
        self.check_limits(m, cli("next", self.workspace))

    def sweep(self, seeds, generate=sequence):
        initial = self.setup_runs()
        clean = self.snapshot()
        orders = {generate(i): i for i in seeds}
        prefix = ()
        states = [(clean, initial, self.check_step(initial))]
        for index, (events, seed) in enumerate(sorted(orders.items())):
            if index and index % 50 == 0:
                print(f"{index}/{len(orders)} passed", flush=True)
            while prefix and events[:len(prefix)] != prefix:
                prefix = prefix[:-1]
                states.pop()
            files, model, token = states[-1]
            self.restore(files)
            model = deepcopy(model)
            try:
                for event in events[len(prefix):]:
                    prefix += (event,)
                    self.event(model, event, token)
                    token = self.check_step(model)
                    states.append((self.snapshot(), deepcopy(model), token))
                self.recover(model)
            except Exception as exc:
                print(f"seed={seed} failing prefix={prefix}: {exc}", flush=True)
                minimal = self.minimize(prefix, clean, initial, exc, prefix == events)
                raise AssertionError(f"seed={seed} minimal sequence={minimal}") from exc
        print(f"{generate.__name__}: {len(seeds)} seeds passed, {len(orders)} distinct event orders")

    def minimize(self, events, clean, initial, exc, recover):
        """Drop one event at a time until no smaller replay produces this failure."""
        while events:
            for i in reversed(range(len(events))):
                trial = events[:i] + events[i+1:]
                self.restore(clean)
                model = deepcopy(initial)
                try:
                    for step in trial:
                        self.event(model, step, None)
                        self.check_step(model)
                    if recover:
                        self.recover(model)
                except Exception as failure:
                    if type(exc) == type(failure) and str(exc).split(":")[0] == str(failure).split(":")[0]:
                        events = trial
                        break
            else:
                break
        return events


def reuse_sequence(seed):
    rng = random.Random(seed)
    events = ["old-id", "old-result", "sibling-result", "wrong-source"]
    rng.shuffle(events)
    if seed % 2:
        events.insert(0, "switch")
    events.insert(rng.randrange(len(events) + 1), "restart")
    events.append(rng.choice(("new-result", "working")))
    return tuple(events)


@dataclass
class Reuse(Model):
    switched: bool = False
    proof: str = ""


class ReuseMachine(Machine):
    def setup_runs(self):
        self.setUp()
        os.environ.update(self.env)
        self.ledger = self.root / ".nthplusio-skills/decisions.json"
        self.envs = []
        primary = self.start(self.research, {**self.research, "name": "totals", "seatReason": "Check the totals"})
        self.use("second")
        self.plan(task("watch"), rootSlug="second")
        cli("init", self.workspace, "--root", self.root, "--writer", "lead", "--goal", primary["goal"])
        cli("reconcile", self.workspace, "--entry", "--writer", "lead")
        self.worker = {**WORKER, "handle": "T-record", "archived": False, "routes": ["transfer"], "collect": ["report"]}
        self.listing([{**self.worker, "delivery": {"result": "msg-16"}}], partial=True)
        self.use("demo")
        cli("reconcile", self.workspace, "--entry", "--writer", "lead")
        self.limit(2, 1)
        self.listing([])
        for name in ("dates", "totals"):
            brief = self.root / f"{name}.md"
            brief.write_text(self.write_cmd("brief", "--task", name, main=quality.main))
            reuse = ["--reuse", "T-record"] if name == "totals" else []
            slot = self.write_cmd("reserve", "--task", name, *reuse)
            self.worker.setdefault("title", slot["title"])
            self.listing([self.worker])
            self.call = ("dispatch", "--task", name, "--handle-id", "T-record", "--brief", brief, "--route", "transfer")
            send = self.write_cmd(*self.call, "--prepare")["send"]["id"]
            if name == "dates":
                first = send
                self.listing([{**self.worker, "delivery": {"id": send, "state": "received", "result": "msg-17"}}])
                self.write_cmd(*self.call, "--evidence", "msg-17")
                report = self.root / "report.md"
                report.write_text(HANDOFF)
                self.write_cmd("complete", "--task", name, "--handle-id", "T-record", "--attempt", 1,
                               "--result", "finished", "--handoff", report)
        return Reuse(slot["title"], brief, original=first, send=send)

    def event(self, m, event, token):
        if event == "switch":
            m.switched = True
        elif event == "restart":
            super().event(m, event, token)
        else:
            worker = dict(self.worker)
            if m.switched:
                worker.update(model="other/records", effort="low")
            result = {"sibling-result": "msg-16", "new-result": "msg-18", "wrong-source": "msg-19"}.get(event, "msg-17")
            previous = event in ("old-id", "wrong-source")
            worker["delivery"] = {"id": m.original if previous else m.send, "state": "received", "result": result}
            if event == "working":
                worker["state"] = "working"
            self.listing([worker], inbox=m.brief if previous else None, token=token)
            if event in ("working", "new-result"):
                m.proof = event
            else:
                extra = ["--model", "other/records@low", "--reason", "Owner switched"] if m.switched else []
                self.write_cmd(*self.call, "--evidence", result, *extra, reject=True)

    def check_step(self, m):
        view = cli("next", self.workspace)
        self.assertEqual(view["launchBudget"]["used"], 1)
        dispatches = [a for a in cli("reconcile", self.workspace)["actions"] if a["do"] == "dispatch"]
        self.assertEqual(len(dispatches), int(bool(m.proof)))
        return view["token"]

    def recover(self, m):
        extra = ["--model", "other/records@low", "--reason", "Owner switched"] if m.switched else []
        if m.proof == "new-result":
            self.write_cmd(*self.call, *extra, "--evidence", "msg-17", reject=True)
            extra.extend(("--evidence", "msg-18"))
        self.write_cmd(*self.call, *extra)
        self.write_cmd(*self.call, *extra, reject=True)
        self.assertEqual(cli("next", self.workspace)["launchBudget"]["used"], 2)


def review_sequence(seed):
    rng = random.Random(seed)
    phase = seed % 6
    change = rng.choice(("edit-file", "owner-veto", "change-instructions"))
    if phase in (0, 1):
        change = "edit-file" if phase == 0 else "owner-veto"
        events = ["draft", "send-first", "capture", "reserve", "empty", "release", "replacement", "listing"]
        position = rng.choice((3, 4, 6))
        events[position:position] = [change, "regenerate"]
    elif phase == 2:
        events = ["draft", change, "regenerate", "send-second", "capture", "listing"]
        if rng.randrange(2):
            events.insert(-1, "reserve")
    elif phase == 3:
        events = ["capture", "listing", "draft", change, "regenerate"]
    elif phase == 4:
        events = ["draft", "send-first", "capture", change, "regenerate", "reserve", "listing"]
    else:
        events = ["draft"] + (["reserve"] if rng.randrange(2) else []) + ["send-first", "capture", change, "regenerate"]
        events.insert(rng.randrange(events.index("capture") + 1, len(events) + 1), "listing")
    if phase in (0, 1, 4) and rng.randrange(2):
        events.remove("capture")  # The first listing itself, not just its import, was late.
    events.insert(rng.randrange(events.index("listing") + 1, len(events) + 1), "restart")
    events.extend(("inbox", "restart"))
    return tuple(events)


def correction_sequence(seed):
    events = ["draft", "correct"]
    if seed % 3 == 0:
        events += ["listing", "inbox", "owner-veto", "regenerate"]
    elif seed % 3 == 1:
        events += ["capture", "reserve", "empty", "release", "replacement",
                   "owner-veto" if seed % 2 else "amend", "regenerate", "listing", "inbox"]
    elif seed % 2:
        events += ["owner-veto", "regenerate"]
        if seed % 4 == 1:
            events.append("reserve")
        events += ["listing", "inbox"]
    else:
        events += ["capture", "change-instructions", "regenerate", "listing", "inbox"]
    return (*events, "restart")


@dataclass
class Review(Model):
    report: str = ""
    delivered: bytes = b""
    stale: bool = False
    inbox_seen: bool = False


class ReviewMachine(Machine):
    """The host chooses the sent bytes independently of draft and reservation order."""
    write = test_reviews.Cards.write
    decide = test_reviews.Cards.decide

    def setup_runs(self):
        self.setUp()
        os.environ.update(self.env)
        self.ledger = self.root / ".nthplusio-skills/decisions.json"
        self.decide(*decided("Use UTC", "Sources agree"))
        primary = self.start({**self.research, "pathsAllowed": ["result.md"]}, self.review,
                             decisionIds=["D1"], repoUrl=None, baseBranch=None)
        self.enter()
        self.observe()
        self.result = self.root / "result.md"
        self.result.write_text("original")
        self.ok("review-decisions", "--impact", "Use UTC", "--area", "R1", "research", "dates")
        self.card = test_reviews.Cards.claim(self, "D1")
        test_reviews.Cards.reconcile(self, self.card, self.delivery(self.card))
        self.attempt("dates")
        self.integrate("dates")
        self.envs = []
        self.revised = self.root / "revised.md"
        self.replacement = self.root / "replacement.md"
        self.inbox = self.root / "worker-inbox.md"
        return Review(primary["runId"] + " review a1", self.root / "original.md")

    def event(self, m, event, token):
        if event == "draft":
            m.brief.write_text(self.write_cmd("brief", "--task", "review", "--decision", "D1", main=quality.main, token=token))
        elif event in ("send-first", "send-second"):
            m.delivered = (m.brief if event == "send-first" else self.revised).read_bytes()
        elif event == "correct":
            m.delivered = m.brief.read_bytes().replace(b"Review the integrated finding",
                                                       b"Review the integrated finding and state any discrepancy in days.")
        elif event == "reserve":
            self.assertEqual(self.write_cmd("reserve", "--task", "review", token=token)["title"], m.title)
            m.reserved = True
        elif event == "release":
            self.write_cmd("release", "--task", "review", token=token)
            m.reserved = False
            m.original = m.title
        elif event == "replacement":
            self.replacement.write_text(self.write_cmd("brief", "--task", "review", "--report", "New assignment.",
                                                       main=quality.main, token=token))
        elif event in ("listing", "inbox"):
            if event == "inbox":
                # Supply even a plausible later copy when there was no brief before the start.
                self.inbox.write_bytes(m.delivered or m.brief.read_bytes())
                m.inbox_seen = True
            self.listing([{"handle": "T-v", "title": m.title, "state": "working", "archived": False,
                           "model": self.row("review")["model"], "routes": ["transfer"], "collect": ["report"]}],
                         captured=m.captured if event == "listing" else "", token=token,
                         inbox=self.inbox if event == "inbox" else None)
            m.seen.add("T-v")
        elif event == "edit-file":
            self.result.write_text("revised")
            m.stale = bool(m.delivered)
        elif event == "owner-veto":
            test_reviews.Cards.reply(self, self.card, "objection", "Use local time", kind="veto")
            m.stale = bool(m.delivered)
        elif event == "amend":
            words = "Compare dates in local time"
            cli(*on_form(["import", "--kind", "ask", "--question", "Which dates?", "--at", "2026-01-01T00:00:00Z",
                          "--where", "owner", "--ruling", words, "--ledger", self.ledger]), main=decisions.main)
            self.link_answer("D2", criterion="R1")
            self.write_cmd("amend", "--criterion", "R1", "--decision", "D2", "--text", words, main=quality.main)
            path = self.workspace / "plan.json"
            path.write_text(json.dumps({**json.loads(path.read_text()), "acceptanceCriteria": [words]}))
            cli("sync", self.workspace, "--writer", "lead", "--root", self.root)
            m.stale = True
        elif event == "change-instructions":
            m.report = "Report a different way."
        elif event == "regenerate":
            report = ["--report", m.report] if m.report else []
            self.revised.write_text(self.write_cmd("brief", "--task", "review", *report, main=quality.main, token=token))
            self.assertNotEqual(m.brief.read_bytes(), self.revised.read_bytes())
        else:
            super().event(m, event, token)

    def check_step(self, m):
        view = cli("next", self.workspace)
        if m.seen:
            self.assertNotIn("review", view["launchable"])
            self.assertGreaterEqual(view["capacity"]["used"], 1)
            steps = [a["do"] for a in view["lifecycle"]["actions"] if a.get("task") == "review"]
            if not m.inbox_seen or not m.delivered:
                self.assertEqual(steps, [])
                reason = view["preflight"]["review"]["fresh"]["blockedBy"]
                self.assertEqual(reason["kind"], "brief")
                self.assertIn("full brief terms" if m.inbox_seen else "--inbox T-v", reason["message"])
            else:
                self.assertEqual(steps, ["dispatch" if m.reserved or m.original else "reserve"])
        return view["token"]

    def recover(self, m):
        self.assertTrue(self.revised.exists())
        if not m.delivered:
            self.write_cmd("reserve", "--task", "review", "--reuse", "T-v", reject=True)
            self.write_cmd("dispatch", "--task", "review", "--handle-id", "T-v", "--brief", m.brief,
                           "--route", "transfer", "--collect", "report", reject=True)
            return
        if not m.reserved and not m.original:
            bind, = [a for a in cli("reconcile", self.workspace)["actions"] if a.get("task") == "review"]
            argv = shlex.split(bind["command"])
            cli(*argv[argv.index(str(SCRIPT)) + 1:])
        action, = [a for a in cli("reconcile", self.workspace)["actions"] if a.get("task") == "review"]
        self.assertEqual(action["do"], "dispatch")
        command = action["command"].replace("<original route>", "transfer").replace("<original collection>", "report")
        command = command.replace("<why the start differed>", "'Clarified units before sending'")
        for brief in (self.replacement, self.revised, m.brief, self.inbox):
            if not brief.exists() or brief != self.inbox and brief.read_bytes() == m.delivered:
                continue
            argv = shlex.split(command.replace("<the brief you sent>", shlex.quote(str(brief))))
            cli(*argv[argv.index(str(SCRIPT)) + 1:], reject=brief != self.inbox)
        attempt, = self.row("review")["history"]
        self.assertEqual(attempt["send"]["brief"], hashlib.sha256(m.delivered).hexdigest())
        self.assertEqual(attempt["reservation"]["issued"]["title"], m.title)
        if m.delivered not in (m.brief.read_bytes(), self.revised.read_bytes()):
            change = attempt["reservation"]["deviation"]
            self.assertEqual(change["planned"]["brief"], hashlib.sha256(m.brief.read_bytes().rstrip()).hexdigest())
            self.assertEqual(change["actual"]["brief"], hashlib.sha256(m.delivered.rstrip()).hexdigest())
            self.assertEqual(bool(attempt["reservation"].get("staleBrief")), m.stale)
        self.assertEqual((self.workspace / attempt["briefPath"]).read_bytes(), m.delivered)
        self.listing([{**WORKER, "handle": "T-v", "archived": False}])
        report = self.root / "review.md"
        report.write_text("## Verification\nunit-test-verified\n## Target\ndates\nFindings: []\n")
        self.write_cmd("complete", "--task", "review", "--attempt", 1, "--handle-id", "T-v",
                       "--result", "finished", "--handoff", report)
        self.write_cmd("check", "--criterion", "R1", "--reviewer", "T-v", "--outcome", "pass", "--method", "compare",
                       "--expected", "one", "--observed", "one", "--result-file", self.result,
                       main=quality.main, reject=m.stale)


class StartInvariants(unittest.TestCase):
    long_running = True

    def test_generated_orders(self):
        subprocess.run([sys.executable, "-B", __file__], check=True)


if __name__ == "__main__":
    sys.path.insert(0, str(SCRIPT.parent))
    import decisions
    import quality
    import run

    seeds = range(*map(int, sys.argv[1:])) if sys.argv[1:] else [1, 2, 3, 7, 10, 12, 13, 18, 19, 31, 43, 67, 113]
    for machine, generate in ((Machine(), sequence), (ReviewMachine(), review_sequence),
                              (ReviewMachine(), correction_sequence), (ReuseMachine(), reuse_sequence)):
        try:
            machine.sweep(seeds, generate)
        finally:
            machine.doCleanups()
