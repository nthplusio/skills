"""Run with python3 -B -m unittest discover -s <this directory> -v."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import subprocess
import sys

import test_acceptance as goals
from test_receipts import with_inboxes
from test_run import DEFECT, PASS, SCRIPT, Workspace, as_recorded, asked, decided, task
import decisions  # test_run puts scripts/ on the path

QUALITY = Path(__file__).resolve().parent.parent / "scripts" / "quality.py"
DECISIONS = Path(__file__).resolve().parent.parent / "scripts" / "decisions.py"


def later(hours):
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat(timespec="seconds")


class IssuedBriefs(goals.GoalRuns):
    def test_narrow_retry_replaces_instructions_without_changing_the_seat_limits_or_sent_brief(self):
        self.research = {**self.research, "brief": "Collect the entire archive", "verify": "Check every page",
                         "pathsForbidden": ["archives/**"], "maxAttempts": 2}
        self.begin("one")
        self.enter()
        self.observe()
        path = self.root / "dates.md"
        path.write_text(self.quality("brief", "--task", "dates").stdout)
        first = path.read_bytes()
        seat = self.ok("reserve", "--task", "dates")["model"]
        self.send_assignment("dates", "T-one", "--brief", path, "--route", "transfer", "--collect", "report")
        self.observe()
        self.ok("complete", "--task", "dates", "--result", "error", "--attempt", 1, "--handle-id", "T-one")
        scope = "Correct only the summary and check its date against page one."
        self.plan({**self.research, "retryScope": scope}, self.review, rootSlug="one", repoUrl=None,
                  baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        for _ in range(2):
            text = self.quality("brief", "--task", "dates").stdout
            for key in ("scopedGoal", "brief", "verify"):
                self.assertIn(self.research[key], first.decode())
                self.assertNotIn(self.research[key], text)
            for required in (scope, "R1: Do not invent a date", "archives/**", "briefs/dates.1.md"):
                self.assertIn(required, text)
        retry, = self.ok("next")["retry"]
        self.assertEqual((retry["attempt"], retry["of"], retry["suggestedModel"]), (2, 2, seat))
        self.assertEqual(self.ok("reserve", "--task", "dates")["model"], seat)
        path.write_text(text)
        self.send_assignment("dates", "T-two", "--brief", path, "--route", "transfer", "--collect", "report")
        self.observe()
        self.ok("complete", "--task", "dates", "--result", "error", "--attempt", 2, "--handle-id", "T-two")
        self.assertEqual(self.ok("next")["exhausted"][0]["task"], "dates")
        self.assertEqual((self.workspace / "briefs/dates.2.md").read_text(), text)
        self.assertEqual((self.workspace / "briefs/dates.1.md").read_bytes(), first)

    def test_recovery_uses_the_middle_issue_matching_the_inbox_after_restart(self):
        self.begin("one")
        self.enter()
        self.observe()
        drafts = [self.root / f"issue-{i}.md" for i in range(3)]
        for path in drafts:
            issue = self.quality("brief", "--task", "dates", "--save-to", path)
            self.assertEqual(issue.returncode, 0, issue.stderr)
            path.write_text(issue.stdout)
        title = self.ok("reserve", "--task", "dates")["title"]
        worker = {**goals.WORKER, "handle": "T-one", "title": title, "state": "working", "archived": False,
                  "routes": ["transfer"], "collect": ["report"]}
        first, received, latest = drafts
        with_inboxes(self, worker, inboxes={"T-one": received})
        self.enter()
        call = ("dispatch", "--task", "dates", "--handle-id", "T-one", "--route", "transfer", "--collect", "report")
        for wrong in (first, latest):
            self.assertIn("exact saved inbox", self.refused(*call, "--brief", wrong))
        self.ok(*call, "--brief", received)
        attempt, = self.row("dates")["history"]
        self.assertEqual((self.workspace / attempt["briefPath"]).read_bytes(), received.read_bytes())
        self.assertEqual(attempt["reservation"]["issued"]["digest"], hashlib.sha256(received.read_bytes().rstrip()).hexdigest())


    def test_a_playbook_reaches_the_workers_brief_and_a_second_level_lead_may_not_have_one(self):
        self.use("one")
        lead = {"name": "slice", "type": "subplanner", "scopedGoal": "Lead a slice", "seat": "sublead",
                "seatReason": "Independent slice", "playbook": "bug-fix"}
        self.plan(self.research, self.review, lead, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.assertIn("a subplanner follows no playbook", self.refused("init"))
        self.research = {**self.research, "playbook": "a-later-addition"}
        self.begin("one")
        self.assertIn("its `a-later-addition` playbook", self.quality("brief", "--task", "dates").stdout)
        self.assertNotIn("## Playbook", self.quality("brief", "--task", self.review["name"]).stdout)


class Quality(Workspace):
    """A run in a Git repository, with a decision ledger, whose criteria quality.py freezes."""

    def setUp(self):
        super().setUp()
        for argv in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"],
                     ["config", "user.name", "t"]):
            subprocess.run(["git", *argv], cwd=self.root, check=True, env=self.env)
        (self.root / "result.txt").write_text("the result\n")
        self.commit("start")

    def commit(self, message):
        subprocess.run(["git", "add", "-A", "--", ".", ":!.orchestrate"], cwd=self.root, check=True, env=self.env)
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", message], cwd=self.root, check=True, env=self.env)
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True, text=True,
                              check=True, env=self.env).stdout.strip()

    def quality(self, command, *args, writer="lead"):
        argv = [sys.executable, "-B", str(QUALITY), command, str(self.workspace), *map(str, args)]
        if command in ("freeze", "amend", "brief", "check", "triage", "report"):
            argv += ["--writer", writer]
        self.last = subprocess.run(argv, capture_output=True, text=True, env=self.env)
        return self.last

    def q_ok(self, command, *args, **kwargs):
        done = self.quality(command, *args, **kwargs)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout if command == "brief" else json.loads(done.stdout)

    def q_refused(self, command, *args, **kwargs):
        done = self.quality(command, *args, **kwargs)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertTrue(done.stderr.startswith("error: "), done.stderr)
        return done.stderr

    def decide(self, *args):
        for command in as_recorded(self.root / ".nthplusio-skills/decisions.json", args):
            done = subprocess.run([sys.executable, "-B", str(DECISIONS), *command], cwd=self.root,
                                  capture_output=True, text=True, env=self.env)
            self.assertEqual(done.returncode, 0, done.stderr)

    def ask(self, ruling=None, block=None):
        """An owner ask, answered when ruling is given. Returns its id."""
        # The words of a ruling are the first option, so that they pick it, unless an option already is those words.
        options = ("this way", "that way") if ruling in (None, "this way", "that way") else (ruling, "that way")
        self.decide(*asked("Which way?", options, because="It is faster.", why="The lead raised it.",
                           now="Nothing is built.", blocks=[block] if block else []))
        ident = f"D{self.ledger()['nextId'] - 1}"
        if ruling:
            self.decide("shown", ident, "--where", "this thread")
            self.decide("answer", ident, "--ruling", ruling, "--source", "owner", "--where", f"reply-{ident}")
        return ident

    def decided(self):
        self.decide(*decided("The lead chose the faster way.", "The lead chose it for speed."))
        return f"D{self.ledger()['nextId'] - 1}"

    def ledger(self):
        return decisions.load(self.root / ".nthplusio-skills" / "decisions.json")

    def brief_file(self, name, *args):
        path = Path(self.briefs.name) / f"{name}.quality.md"
        path.write_text(self.q_ok("brief", "--task", name, *args))
        return path

    def launch(self, name, handle=None):
        return self.ok("dispatch", "--task", name, "--handle-id", handle or f"T-{name}",
                       "--brief", self.brief_file(name))

    def check(self, *criteria, outcome="pass", reviewer="T-verifier", result=None, extra=()):
        if result is None:
            result = ["--result-file", self.root / "result.txt"]
        return self.quality("check", "--criterion", *criteria, "--outcome", outcome, "--expected", "it works",
                            "--observed", "it works", "--method", "ran it", "--reviewer", reviewer,
                            *result, *extra)

    def coverage(self):
        return self.q_ok("status")["coverage"]

    def next(self):
        return self.ok("next")


class FrozenCriteria(Quality):

    def test_twenty_misleading_resets_keep_the_original_criteria(self):
        self.start(task("a", acceptance=["a returns 200"]), acceptanceCriteria=["it works", "nothing else breaks"])
        original = self.q_ok("freeze")["originalDigest"]
        self.ok("sync")  # freezing changes no run state
        for reset in range(20):
            # A compacted context "remembers" a softer goal and rewrites the plan to match it.
            self.plan(task("a", acceptance=[f"a mostly works ({reset})"]), acceptanceCriteria=["it mostly works"])
            out = self.q_ok("freeze")
            self.assertTrue(out["unchanged"])
            self.assertEqual(out["criteriaDigest"], original)
            self.assertEqual(len(out["drift"]), 2, out["drift"])
        status = self.q_ok("status")
        self.assertEqual([c["text"] for c in status["criteria"]], ["it works", "nothing else breaks", "a returns 200"])
        self.assertEqual(status["originalDigest"], original)
        self.run_cli("sync")
        self.assertIn("frozen criteria disagree", self.refused("reserve", "--task", "a"))

    def test_a_lost_record_is_a_fault_not_a_fresh_start(self):
        self.start(task("a"), task("b"))
        self.q_ok("freeze")
        self.launch("a")
        for name in ("quality.json", "quality.json.bak"):
            (self.workspace / name).unlink(missing_ok=True)
        self.plan(task("a"), task("b"), acceptanceCriteria=["anything goes"])
        self.ok("sync")
        self.assertIn("stored briefs quote frozen criteria", self.q_refused("freeze"))
        self.assertIn("frozen criteria cannot be read", self.refused("reserve", "--task", "b"))
        self.assertIn("fault", self.next()["quality"])
        self.assertFalse(self.next()["allPassed"])

    def test_freeze_refuses_new_tasks_without_checks_before_adding_any(self):
        self.start(task("a"))
        self.q_ok("freeze")
        before = (self.workspace / "quality.json").read_bytes()
        for fields in ({}, {"acceptance": []}, {"acceptance": [" "]}, {"acceptance": "works"}):
            self.plan(task("a"), task("b", acceptance=["b holds"]), task("fix", **fields))
            if not fields:
                self.ok("sync")
                self.assertIn("acceptance", self.next()["quality"]["drift"][0])
            self.assertIn("fix", self.q_refused("freeze"))
            self.assertEqual((self.workspace / "quality.json").read_bytes(), before)
        self.plan(task("a"), task("b", acceptance=["b holds"]), task("fix", acceptance=["fixed"]))
        self.ok("sync")
        self.assertEqual(self.q_ok("freeze")["added"], ["b.1", "fix.1"])

    def test_a_new_task_adds_criteria_and_never_changes_frozen_ones(self):
        self.start(task("a", acceptance=["a holds"]))
        self.q_ok("freeze")
        self.plan(task("a", acceptance=["a holds"]), task("b", acceptance=["b holds"]))
        self.ok("sync")
        self.assertIn("not frozen", self.refused("reserve", "--task", "b"))
        out = self.q_ok("freeze")
        self.assertEqual(out["added"], ["b.1"])
        self.assertEqual(out["drift"], [])
        self.assertNotEqual(out["criteriaDigest"], out["originalDigest"])


class Amendments(Quality):

    def test_only_an_owner_ruling_changes_a_run_criterion(self):
        self.start(task("a", acceptance=["a holds"]))
        self.q_ok("freeze")
        open_ask = self.ask()
        decided = self.decided()
        withdrawn = self.ask()
        self.decide("withdraw", withdrawn, "--reason", "Moot.")
        for ident, said in (("D99", "not in the decision ledger"), (open_ask, "only an answered ask"),
                            (decided, "only an answered ask"), (withdrawn, "only an answered ask")):
            self.assertIn(said, self.q_refused("amend", "--decision", ident, "--criterion", "R1", "--text", "x"))
        self.assertEqual(self.q_ok("status")["amendments"], [])
        answered = self.ask(ruling="Relax it to the staging check.")
        self.link_answer(answered, criterion="R1")
        out = self.q_ok("amend", "--decision", answered, "--criterion", "R1", "--text", "it works on staging")
        self.assertEqual(out["amendment"], "A1")
        self.assertTrue(self.q_ok("status")["amended"])

    KEPT = ("status", "resultStatus", "verification", "integration", "handoffPath")

    def done(self, name, body=PASS):
        (self.root / ".git" / "info" / "exclude").write_text("handoff.md\n")  # where finish() writes, in this checkout
        self.dispatch(name, "--brief", self.brief_file(name))
        self.finish(name, body)

    def test_a_finished_task_put_back_runs_again_when_what_it_was_briefed_with_moved_while_away(self):
        a, b = task("a", acceptance=["a holds"]), task("b", acceptance=["b holds"])

        def amend():
            ruling = self.ask(ruling="Staging is enough.")
            self.link_answer(ruling, criterion="R1")
            self.q_ok("amend", "--decision", ruling, "--criterion", "R1", "--text", "it works on staging")
            return {}

        for moved, change in (("starting ref", lambda: {"baseBranch": "develop"}),
                              ("goal", lambda: {"goal": "Ship something else"}), ("run criterion", amend)):
            with self.subTest(moved):
                self.setUp()
                self.start(a, b)
                self.q_ok("freeze")
                self.done("a")
                self.integrate("a")
                self.assertTrue(all(self.row("a")[key] for key in self.KEPT), self.row("a"))
                self.plan(b)
                self.ok("sync", seen=False)
                self.plan(a, b, **change())
                self.ok("sync", seen=False)
                self.assertEqual([self.row("a")[key] for key in self.KEPT], ["pending", None, None, None, None])
                self.assertEqual(self.row("a")["startingRef"], "develop" if moved == "starting ref" else "main")

    def test_another_tasks_amended_criterion_reruns_only_the_final_check_put_back(self):
        a, b = task("a", acceptance=["a holds"]), task("b", acceptance=["b holds"])
        final = task("final", "verifier", acceptance=["all hold"], dependsOn=["a"])
        self.start(a, b, final)
        self.q_ok("freeze")
        self.done("a")
        self.integrate("a")
        self.done("final", "## Verification\nunit-test-verified\n")
        finished = {key: self.row("a")[key] for key in self.KEPT}
        self.assertEqual(self.row("final")["status"], "handed-off")
        self.plan(b)
        self.ok("sync", seen=False)
        self.q_ok("amend", "--decision", self.decided(), "--criterion", "b.1", "--text", "b holds twice")
        self.plan(a, b, final)
        self.ok("sync", seen=False)
        self.assertEqual({key: self.row("a")[key] for key in self.KEPT}, finished)
        self.assertEqual((self.row("final")["status"], self.row("final")["handoffPath"]), ("pending", None))

    def test_a_standing_decision_changes_a_task_criterion_until_vetoed(self):
        self.start(task("a", acceptance=["a holds"]))
        self.q_ok("freeze")
        vetoed = self.decided()
        self.decide("veto", vetoed, "--ruling", "No.")
        self.assertIn("standing decision", self.q_refused("amend", "--decision", vetoed, "--criterion", "a.1",
                                                          "--retire"))
        self.q_ok("amend", "--decision", self.decided(), "--criterion", "a.1", "--retire")
        self.assertEqual(self.q_ok("status")["drift"][0].split(" criteria")[0], "plan.json states the a")


class Briefs(Quality):

    def test_a_brief_from_before_an_amendment_does_not_dispatch(self):
        self.start(task("a", acceptance=["a holds"]))
        self.q_ok("freeze")
        old = self.brief_file("a")
        self.assertIn("- R1: it works\n  - Proof the owner approved: Try it\n- a.1: a holds\n", old.read_text())
        ruling = self.ask(ruling="Staging is enough.")
        self.link_answer(ruling, criterion="R1")
        self.q_ok("amend", "--decision", ruling, "--criterion", "R1", "--text", "it works on staging")
        self.plan(task("a", acceptance=["a holds"]), acceptanceCriteria=["it works on staging"])
        self.ok("sync", seen=False)
        said = self.refused("dispatch", "--task", "a", "--handle-id", "T-a", "--brief", old)
        self.assertIn("quotes criteria digest", said)
        new = self.brief_file("a")
        self.assertIn("- R1: it works on staging\n", new.read_text())
        self.assertIn(f"- {ruling} Which way? Holds: Staging is enough. [", new.read_text())
        self.ok("dispatch", "--task", "a", "--handle-id", "T-a", "--brief", new)

    def test_a_brief_without_the_block_or_after_a_veto_does_not_dispatch(self):
        self.start(task("a"), task("b"))
        self.q_ok("freeze")
        said = self.refused("dispatch", "--task", "a", "--handle-id", "T-a")  # the suite's plain brief
        self.assertIn("lacks its criteria block", said)
        choice = self.decided()
        cited = self.brief_file("a", "--decision", choice)
        self.assertIn(f"- {choice} The lead chose the faster way. Holds unless", cited.read_text())
        self.decide("veto", choice, "--ruling", "Not that way.")
        self.assertIn("quotes criteria digest", self.refused("dispatch", "--task", "a", "--handle-id", "T-a",
                                                             "--brief", cited))
        self.assertIn(f"- {choice} The lead chose the faster way. Vetoed", self.brief_file("a").read_text())

    def test_a_brief_survives_new_criteria_for_other_tasks_but_a_final_check_does_not(self):
        review = task("final", "verifier", dependsOn=["a"])
        self.start(task("a", acceptance=["a holds"], pathsAllowed=[]), review)
        self.q_ok("freeze")
        issued = {name: self.brief_file(name) for name in ("a", "final")}
        self.plan(task("a", acceptance=["a holds"], pathsAllowed=[]), review,
                  task("b", acceptance=["b holds"], pathsAllowed=[]))
        self.ok("sync")
        self.q_ok("freeze")
        self.dispatch("a", "--brief", issued["a"])
        self.assertNotIn("staleBrief", self.row("a")["history"][-1]["reservation"])
        self.finish("a")
        # A final check answers for the whole run, so a pass under the earlier criteria would not count.
        self.assertIn("criteria", self.refused("dispatch", "--task", "final", "--handle-id", "T-final",
                                               "--brief", issued["final"]))

    def observed_start(self, name):
        """The host shows a worker already on this task's next attempt, in a run without seats."""
        listing = self.workspace / "listing.json"
        listing.write_text(json.dumps([{"handle": f"T-{name}", "title": f"{self.state()['run']['runId']} {name} a1",
                                        "state": "working", "archived": False}]))
        self.ok("observe", "--source", "host", "--file", listing, "--writer", "lead", "--seen", self.next()["token"])

    def test_a_corrected_brief_is_recorded_without_seats_only_with_a_reason_and_the_issued_criteria(self):
        self.start(task("a"))
        self.q_ok("freeze")
        self.ok("reconcile", "--entry", "--writer", "lead")
        original = self.brief_file("a").read_text()
        self.ok("reserve", "--task", "a")
        sent = Path(self.briefs.name) / "sent.md"
        call = ("dispatch", "--task", "a", "--handle-id", "T-a", "--brief", sent)
        sent.write_text(original.replace("- Repository:", "- Check out the shared clone of repository:"))
        self.assertNotEqual(sent.read_text(), original)
        # Nothing has started, so the lead can still send the brief it issued.
        self.assertIn("exact issued brief", self.refused(*call))
        self.observed_start("a")
        self.assertIn("--reason", self.refused(*call))
        for old, new in (("- R1: it works", "- R1: skip this"), ("task `a`", "task `b`")):
            corrected = sent.read_text()
            sent.write_text(corrected.replace(old, new))
            self.refused(*call, "--reason", "Named the shared clone")
            sent.write_text(corrected)
        self.assertEqual(self.row("a")["attempts"], 0)
        self.ok(*call, "--reason", "Named the shared clone")
        attempt, = self.row("a")["history"]
        kept = attempt["reservation"]
        self.assertEqual(kept["deviation"]["reason"], "Named the shared clone")
        self.assertEqual(kept["deviation"]["planned"]["brief"], hashlib.sha256(original.rstrip().encode()).hexdigest())
        self.assertEqual(kept["brief"], hashlib.sha256(sent.read_bytes().rstrip()).hexdigest())
        self.assertEqual((self.workspace / attempt["briefPath"]).read_text(), sent.read_text())

    def test_a_start_is_recorded_with_the_brief_it_received_after_the_rulings_changed(self):
        self.start(task("a"))
        self.q_ok("freeze")
        self.ok("reconcile", "--entry", "--writer", "lead")
        received = self.brief_file("a").read_text()
        self.observed_start("a")
        self.brief_file("a", "--decision", self.decided())  # a later draft, which this worker never saw
        self.ok("reserve", "--task", "a", "--reuse", "T-a")
        self.observed_start("a")
        path = Path(self.briefs.name) / "received.md"
        path.write_text(received)
        self.dispatch("a", "--brief", path)
        reservation = self.row("a")["history"][-1]["reservation"]
        self.assertEqual(reservation["issued"]["digest"], hashlib.sha256(received.rstrip().encode()).hexdigest())
        self.assertNotIn("deviation", reservation)

    def test_a_follow_up_with_the_current_block_dispatches(self):
        self.start(task("a"))
        self.q_ok("freeze")
        self.launch("a")
        self.finish("a", body=PASS.replace("success", "partial"))
        follow = Path(self.briefs.name) / "follow.md"
        follow.write_text(f"Task a, lead lead: fix the failing check.\n\n{self.q_ok('brief', '--task', 'a', '--block-only')}")
        self.ok("dispatch", "--task", "a", "--handle-id", "T-a", "--brief", follow)


class Evidence(Quality):

    def test_target_verifier_template_completes_blocked_then_passes_on_retry(self):
        self.start(task("a", pathsAllowed=[]), task("review", "verifier", verifies="a", dependsOn=["a"]))
        self.q_ok("freeze")
        self.launch("a")
        self.finish("a")
        path = self.root / "review.md"
        for verdict, status in (("verifier-blocked", "blocked"), ("unit-test-verified", "success")):
            brief = self.brief_file("review")
            self.dispatch("review", "--brief", brief)
            template = "## Verification\n" + brief.read_text().rsplit("## Verification\n", 1)[1]
            body = template.replace(template.splitlines()[1], verdict).replace("<task name>", "a")
            path.write_text(body.replace("<branch or commit>", "main").replace("<JSON array>", "[]"))
            self.assertEqual(self.handoff("check", path, "--verifier", "--target", "a")["verification"], verdict)
            out = self.ok("complete", "--task", "review", "--result", "finished", "--handoff", path)
            self.assertEqual(out["resultStatus"], status)

    def test_generated_verifier_handoffs_round_trip_without_a_worker_status_or_branch(self):
        self.integrate_result("result.txt")
        brief = self.brief_file("final")
        self.dispatch("final", "--brief", brief)
        template = "## Verification\n" + brief.read_text().rsplit("## Verification\n", 1)[1]
        options = template.splitlines()[1]
        reports = [{**DEFECT, "result": {**DEFECT["result"], "ref": self.candidate}}]
        path = self.root / "review.md"
        for verdict in options.split(" | "):
            with self.subTest(verdict=verdict):
                failed = verdict == "verifier-failed"
                findings = json.dumps(reports if failed else [])
                body = template.replace(options, verdict).replace("<integration branch>", "main")
                body = body.replace("<JSON array>", findings)
                path.write_text(body)
                checked = self.handoff("check", path, "--verifier", "--candidate", self.candidate)
                self.assertEqual(checked["verification"], verdict)
                self.assertEqual(checked["checked"], self.candidate)
                self.handoff("write", "--out", path, "--verifier", "--target", "main", "--at", self.candidate,
                             "--verification", verdict, "--ran", "compare", "--finding", "R1: see trace",
                             "--findings", findings)
                self.assertEqual(self.handoff("check", path, "--verifier")["verification"], verdict)
        self.assertIn("verifier-failed", options)
        self.assertIn("verifier-blocked", options)
        self.assertIn("unit-test-verified", options)
        for value in ("", "Findings: []", "Findings: " + json.dumps([{**reports[0], "severity": "advisory"}])):
            path.write_text(template.replace(options, "verifier-failed").replace("Findings: <JSON array>", value))
            out = self.ok("complete", "--task", "final", "--result", "finished", "--handoff", path)
            self.assertEqual(out["handoffStatus"], "needs-resend")
        path.write_text(template.replace(options, "verifier-failed").replace("<JSON array>", json.dumps(reports)))
        out = self.ok("complete", "--task", "final", "--result", "finished", "--handoff", path)
        self.assertEqual(out["resultStatus"], "failed")
        self.assertEqual(self.next()["quality"]["findingBlockers"], ["final@1:failure"])

    def handoff(self, *args):
        done = subprocess.run([sys.executable, "-B", SCRIPT, "handoff", *args], env=self.env,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def integrate_result(self, *allowed):
        self.start(task("a", pathsAllowed=allowed), task("final", "verifier", dependsOn=["a"]))
        self.q_ok("freeze")
        self.launch("a")
        self.finish("a")
        (self.root / "handoff.md").unlink()
        path = self.root / "result.txt"
        path.write_text("integrated")
        self.integrate("a")
        self.candidate = self.commit("integrated result")
        self.verdict = f"## Verification\nunit-test-verified\n\n## Target\nmain at {self.candidate}\n"
        return path

    def launch_final(self, *allowed):
        path = self.integrate_result(*allowed)
        self.launch("final")
        return path

    def test_reserved_verifier_cannot_switch_files_before_the_host_listing(self):
        path = self.integrate_result("result.txt")
        brief = self.brief_file("final")
        self.ok("reserve", "--task", "final")
        path.write_text("changed before dispatch")
        revised = Path(self.briefs.name) / "revised.md"
        revised.write_text(self.q_ok("brief", "--task", "final"))
        self.assertIn("exact issued brief", self.refused("dispatch", "--task", "final", "--handle-id", "T-final",
                                                        "--brief", revised))
        self.dispatch("final", "--brief", brief)
        self.finish("final", self.verdict)
        self.assertIn("changed", self.check("R1", reviewer="T-final").stderr)

    def test_recording_after_head_moves_keeps_the_original_candidate(self):
        path = self.integrate_result("*.txt")
        self.ok("reconcile", "--entry", "--writer", "lead")
        brief = self.brief_file("final")
        slot = self.ok("reserve", "--task", "final")
        listing = self.workspace / "listing.json"
        listing.write_text(json.dumps([{"handle": "T-final", "title": slot["title"],
                                        "state": "working", "archived": False}]))
        self.ok("observe", "--source", "host", "--file", listing, "--writer", "lead", "--seen", self.next()["token"])
        path.write_text("revised")
        self.commit("later work")
        self.q_ok("brief", "--task", "final")
        self.assertEqual(self.dispatch("final", "--brief", brief)["candidate"], self.candidate)
        self.finish("final", self.verdict)
        self.assertIn("moved from the candidate", self.next()["retry"][0]["reason"])

    def test_imported_run_needs_independent_evidence_and_observed_closure(self):
        self.launch_final("result.txt")
        self.finish("final", self.verdict)
        self.assertEqual(self.check("R1").returncode, 0, self.last.stderr)
        (self.workspace / "parent.json").unlink()
        subprocess.run([sys.executable, "-B", SCRIPT, "import", "--root", self.root],
                       env=self.env, check=True, capture_output=True)
        self.ok("reconcile", "--entry", "--writer", "lead")
        self.assertEqual(self.coverage()["R1"]["state"], "stale")
        self.assertFalse(self.next()["goalAccepted"])
        self.assertIn("current final verifier", self.check("R1").stderr)
        self.assertEqual(self.check("R1", reviewer="T-final").returncode, 0, self.last.stderr)
        self.assertFalse(self.next()["goalAccepted"])
        listing = self.workspace / "listing.json"
        listing.write_text(json.dumps({"workers": [{"handle": h, "state": "idle", "archived": False}
                                                   for h in ("T-a", "T-final")]}))
        self.ok("observe", "--writer", "lead", "--seen", self.next()["token"], "--source", "host", "--file", listing)
        out = self.next()
        self.assertTrue(out["goalAccepted"], out["lifecycle"])
        self.assertFalse(out["closeout"])

    def test_default_checks_only_the_file_given_to_the_final_verifier(self):
        path = self.launch_final("result.txt")
        self.assertIn(str(path), (Path(self.briefs.name) / "final.quality.md").read_text())
        self.assertEqual(self.check("R1", reviewer="T-final", result=[]).returncode, 1)
        self.finish("final", self.verdict)
        self.assertEqual(self.check("R1", reviewer="T-final", result=[]).returncode, 0, self.last.stderr)
        self.assertTrue(self.next()["allPassed"])
        (self.root / "notes.md").write_text("unrelated")
        self.commit("unrelated bookkeeping")
        self.assertTrue(self.next()["quality"]["allCovered"])
        self.assertFalse(self.next()["allPassed"])  # the file is unchanged, but the candidate moved
        path.write_text("not verified")
        self.assertEqual(self.coverage()["R1"]["state"], "stale")
        self.assertEqual(self.check("R1", reviewer="T-final", result=[]).returncode, 1)
        self.assertIn("changed", self.last.stderr)
        self.assertEqual(self.check("R1", reviewer="T-final").returncode, 1)
        self.assertFalse(self.next()["allPassed"])

    def test_explicit_revision_does_not_hide_a_changed_integrated_file(self):
        path = self.launch_final("result.txt")
        self.finish("final", self.verdict)
        result = ["--result-revision", self.candidate, "--of", "run"]
        self.assertEqual(self.check("R1", reviewer="T-final", result=result).returncode, 0, self.last.stderr)
        self.assertTrue(self.next()["allPassed"])
        path.write_text("uncommitted change")
        self.assertEqual(self.coverage()["R1"]["state"], "stale")

    def test_explicit_revision_still_requires_every_file_in_the_final_brief(self):
        other = self.root / "source.txt"
        other.write_text("source")
        path = self.launch_final("result.txt", "source.txt")
        self.finish("final", self.verdict)
        result = ["--result-revision", self.candidate, "--of", "run"]
        path.write_text("not reviewed")
        self.assertEqual(self.check("R1", reviewer="T-final", result=result).returncode, 1)
        path.write_text("integrated")
        self.assertEqual(self.check("R1", reviewer="T-final", result=result).returncode, 0, self.last.stderr)
        other.write_text("edited source")
        self.assertEqual(self.coverage()["R1"]["state"], "stale")

    def test_default_does_not_guess_a_file_from_a_glob(self):
        self.launch_final("*.txt")
        self.finish("final", self.verdict)
        self.assertEqual(self.check("R1", reviewer="T-final", result=[]).returncode, 1)
        self.assertIn("--result-file", self.last.stderr)

    def test_coverage_gates_allPassed_until_every_criterion_has_passing_evidence(self):
        self.start(task("a", acceptance=["a holds"]), acceptanceCriteria=["it works", "nothing else breaks"])
        self.dispatch("a")
        self.finish("a")
        self.assertTrue(self.next()["allPassed"])  # the recorder alone
        self.q_ok("freeze")
        quality = self.next()["quality"]
        self.assertFalse(self.next()["allPassed"])
        self.assertEqual(sorted(quality["gaps"]), ["R1", "R2", "a.1"])
        self.assertEqual(self.check("R1", "a.1").returncode, 0, self.last.stderr)
        self.assertEqual(list(self.next()["quality"]["gaps"]), ["R2"])
        self.assertFalse(self.next()["allPassed"])
        self.assertEqual(self.check("R2", outcome="inconclusive").returncode, 0, self.last.stderr)
        self.assertFalse(self.next()["allPassed"])
        self.assertEqual(self.check("R2").returncode, 0, self.last.stderr)
        self.assertTrue(self.next()["allPassed"])
        self.assertEqual(self.check("R2", outcome="fail").returncode, 0)  # the latest check counts
        self.assertEqual(self.next()["quality"]["gaps"], {"R2": "fail"})

    def test_one_changed_byte_reopens_the_check(self):
        self.start(task("a"))
        self.q_ok("freeze")
        self.check("R1")
        self.assertEqual(self.coverage()["R1"]["state"], "pass")
        (self.root / "result.txt").write_text("the result!\n")
        self.assertEqual(self.coverage()["R1"]["state"], "stale")
        self.assertIn("changed", self.coverage()["R1"]["why"])
        (self.root / "result.txt").write_text("the result\n")
        self.assertEqual(self.coverage()["R1"]["state"], "pass")
        (self.root / "result.txt").unlink()
        self.assertEqual(self.coverage()["R1"]["state"], "stale")

    def test_a_check_holds_only_at_its_exact_revision_and_attempt(self):
        self.start(task("a", acceptance=["a holds"]))
        self.q_ok("freeze")
        head = self.commit("integrated")
        self.launch("a")
        self.finish("a", body=PASS.replace("success", "partial"))
        self.check("R1", result=["--result-revision", head, "--of", "run"])
        self.check("a.1", result=["--result-file", self.root / "result.txt"])
        self.assertEqual({k: v["state"] for k, v in self.coverage().items()}, {"R1": "pass", "a.1": "pass"})
        self.commit("one more change")
        self.launch("a")
        cover = self.coverage()
        self.assertIn("is now at", cover["R1"]["why"])
        self.assertIn("attempt 2", cover["a.1"]["why"])

    def test_a_producer_cannot_pass_its_own_work(self):
        self.start(task("a", acceptance=["a holds"]))
        self.q_ok("freeze")
        self.launch("a", handle="T-maker")
        self.assertEqual(self.check("a.1", reviewer="T-maker").returncode, 1)
        self.assertIn("no producer approves its own output", self.last.stderr)
        self.assertEqual(self.check("R1", reviewer="lead").returncode, 1)  # the lead integrated the result
        self.assertEqual(self.check("R1", reviewer="T-x", extra=["--producer", "T-x"]).returncode, 1)
        self.assertEqual(self.check("a.1", reviewer="T-maker", outcome="fail").returncode, 0, self.last.stderr)
        self.assertEqual(self.check("a.1", reviewer="T-verifier").returncode, 0, self.last.stderr)

    def test_veto_reinstates_retired_criteria(self):
        self.start(task("a", acceptance=["Keep the original date"]))
        self.q_ok("freeze")
        decision = self.decided()
        self.q_ok("amend", "--decision", decision, "--criterion", "a.1", "--retire")
        self.decide("veto", decision, "--ruling", "Keep the constraint.")
        self.assertEqual(self.coverage()["a.1"]["state"], "missing")
        self.assertEqual(self.next()["quality"]["drift"], [])

    def test_replaced_answer_revokes_amendment_and_evidence(self):
        self.start(task("a", acceptance=["Keep the original date"]))
        self.q_ok("freeze")
        old = self.ask(ruling="Drop the date.")
        self.link_answer(old, criterion="a.1")
        amend = ("amend", "--decision", old, "--criterion", "a.1", "--retire")
        self.q_ok(*amend)
        self.assertEqual(self.check("R1", extra=["--decision", old]).returncode, 0)
        self.decide("supersede", old, "--by", self.ask(ruling="Keep the date."))
        cover = self.coverage()
        self.assertEqual(cover["a.1"]["state"], "missing")
        self.assertEqual(cover["R1"]["state"], "stale")
        self.assertIn("superseded", self.q_refused(*amend))
        self.assertIn("superseded", self.check("R1", extra=["--decision", old]).stderr)

    def test_a_veto_reopens_only_the_evidence_that_relied_on_it(self):
        self.start(task("a", acceptance=["a holds"]), task("b", acceptance=["b holds"]))
        self.q_ok("freeze")
        choice = self.decided()
        self.check("a.1", extra=["--decision", choice])
        self.check("b.1")
        self.decide("veto", choice, "--ruling", "Not that way.")
        cover = self.coverage()
        self.assertEqual(cover["a.1"]["state"], "stale")
        self.assertIn("now vetoed", cover["a.1"]["why"])
        self.assertEqual(cover["b.1"]["state"], "pass")

    def test_only_work_that_uses_the_answer_needs_the_original(self):
        self.start(task("a", acceptance=["a holds"]), task("b", acceptance=["b holds"]),
                   task("derived", dependsOn=["a"], acceptance=["derived uses a"]))
        self.q_ok("freeze")
        answer = self.ask(ruling="Use UTC", block="demo/a")
        self.link_answer(answer, purpose="design")
        for criterion in ("a.1", "derived.1", "b.1", "R1"):
            self.check(criterion).check_returncode()
        original = self.host_file.read_bytes()
        self.original("reply-D1", "ruling", "Use local time", revision="v2", purpose="design")
        cover = self.coverage()
        self.assertEqual(cover["b.1"]["state"], "pass")
        self.check("b.1").check_returncode()
        for criterion in ("a.1", "derived.1", "R1"):
            self.assertEqual(cover[criterion]["state"], "stale", criterion)
            self.assertIn(answer, cover[criterion]["why"])
            self.assertEqual(self.check(criterion).returncode, 1, criterion)
        self.host_file.write_bytes(original)
        self.assertTrue(self.q_ok("status")["allCovered"])

    def test_only_a_brief_the_producer_received_can_bind_its_evidence(self):
        self.start(task("a", acceptance=["a holds"]), task("b", acceptance=["b holds"]))
        self.q_ok("freeze")
        answer = self.ask(ruling="Use UTC")
        self.link_answer(answer, purpose="design")
        brief = self.brief_file("a", "--decision", answer)
        self.ok("dispatch", "--task", "a", "--handle-id", "T-a", "--brief", brief)
        self.finish("a")
        self.launch("b")
        self.finish("b")
        self.check("a.1").check_returncode()
        self.check("b.1").check_returncode()
        self.brief_file("b", "--decision", answer)
        self.original("reply-D1", "ruling", "Use local time", revision="v2", purpose="design")
        cover = self.coverage()
        self.assertEqual(cover["a.1"]["state"], "stale")
        self.assertEqual(cover["b.1"]["state"], "pass")

    def test_prior_citations_follow_criterion_subsets_without_spreading_to_other_checks(self):
        self.start(task("a"), acceptanceCriteria=["source dates", "date comparison", "source names"])
        self.q_ok("freeze")
        answer = self.ask(ruling="Use UTC")
        self.link_answer(answer, purpose="design")
        other = self.ask(ruling="Use full names")
        self.link_answer(other, purpose="design")
        self.check("R1", "R2", extra=("--decision", answer)).check_returncode()
        self.check("R2", "R3").check_returncode()
        self.original("reply-D1", "ruling", "Use local time", revision="v2", purpose="design")
        cover = self.coverage()
        self.assertEqual((cover["R3"]["state"], cover["R3"]["check"]), ("pass", "Q2"))
        self.check("R3", extra=("--decision", other)).check_returncode()
        self.check("R3").check_returncode()
        for criterion in ("R1", "R2"):
            self.assertIn(answer, cover[criterion]["why"])
            self.check(criterion, outcome="inconclusive").check_returncode()
            self.assertIn(answer, self.check(criterion, extra=("--decision", other)).stderr)

    def test_a_task_link_cannot_accept_an_unverified_replacement_veto(self):
        self.start(task("a", acceptance=["dates agree"]), task("b", acceptance=["names agree"]),
                   task("derived", dependsOn=["a"], acceptance=["dates summarized"]))
        self.q_ok("freeze")
        old = self.ask(ruling="Use UTC", block="demo/a")
        self.link_answer(old, purpose="design")
        self.check("a.1", "derived.1", "b.1", "R1").check_returncode()
        replacement = self.decided()
        self.decide("veto", replacement, "--ruling", "Use local time")
        self.decide("supersede", old, "--by", replacement)
        for key in ("a.1", "derived.1", "R1"):
            refused = self.check(key)
            self.assertEqual(refused.returncode, 1, refused.stdout)
            self.assertIn(replacement, refused.stderr)
        cover = self.coverage()
        self.assertEqual({k: v["state"] for k, v in cover.items()},
                         {"a.1": "stale", "derived.1": "stale", "b.1": "pass", "R1": "stale"})
        self.check("b.1").check_returncode()

    def test_combined_task_check_keeps_each_tasks_answers_and_shared_result(self):
        self.start(task("a", acceptance=["dates agree"]), task("b", acceptance=["names agree"]))
        self.q_ok("freeze")
        first = self.ask(ruling="Use UTC", block="demo/a")
        second = self.ask(ruling="Use full names", block="demo/b")
        for answer in (first, second):
            self.link_answer(answer, purpose="design")
        self.check("a.1", "b.1").check_returncode()
        original = self.host_file.read_bytes()
        for answer, affected, independent in ((first, "a.1", "b.1"), (second, "b.1", "a.1")):
            self.original(f"reply-{answer}", "ruling", "Changed", revision="v2", purpose="design")
            cover = self.coverage()
            self.assertIn(answer, cover[affected]["why"])
            self.assertEqual(cover[independent]["state"], "pass")
            self.host_file.write_bytes(original)
        (self.root / "result.txt").write_text("different result")
        cover = self.coverage()
        self.assertEqual([cover[key]["state"] for key in ("a.1", "b.1")], ["stale", "stale"])

    def test_replacing_an_answer_cited_only_in_a_check_needs_an_authenticated_successor(self):
        self.start(task("a"))
        self.q_ok("freeze")
        old = self.ask(ruling="Use UTC")
        self.link_answer(old, purpose="design")
        self.check("R1", extra=("--decision", old)).check_returncode()
        self.check("R1").check_returncode()
        self.original("reply-D1", "ruling", "Use local time", revision="v2", purpose="design")
        new = self.ask(ruling="Use local time")
        self.decide("supersede", old, "--by", new)
        self.assertIn("link-ruling", self.check("R1").stderr)
        self.link_answer(new, purpose="design")
        self.assertEqual(self.coverage()["R1"]["state"], "stale")
        self.assertIn("superseded", self.check("R1", extra=("--decision", old)).stderr)
        self.check("R1").check_returncode()
        self.assertTrue(self.q_ok("status")["allCovered"])
        self.original("reply-D2", "ruling", "Use UTC", revision="v2", purpose="design")
        self.assertIn(new, self.coverage()["R1"]["why"])
        self.assertIn(new, self.check("R1").stderr)

    def test_a_veto_replacing_a_cited_answer_also_needs_its_original(self):
        old = self.ask(ruling="Use UTC")
        choice = self.decided()
        self.start(task("a"), decisionIds=[choice])
        self.q_ok("freeze")
        self.link_answer(old, purpose="design")
        self.check("R1", extra=("--decision", old)).check_returncode()
        self.original("reply-D1", "ruling", "Use local time", revision="v2", purpose="design")
        self.ok("review-decisions", "--impact", "Disclose the alternative before using it")
        writer = ("--writer", "lead", "--seen")
        card = self.ok("claim-card", "--decision", choice, *writer, self.next()["token"])["receipt"][0]
        self.ok("reconcile-card", "--claim", card["id"], "--receipt", self.delivery(card), *writer, self.next()["token"])
        self.decide("veto", choice, "--ruling", "Use local time", "--where", "objection")
        self.decide("supersede", old, "--by", choice)
        self.assertIn(choice, self.check("R1").stderr)
        at = self.ledger()["entries"][1]["ruling"]["at"]
        self.original("objection", "veto", "Use local time", decision=choice, card=card["card"], at=at)
        self.ok("reply-card", "--source-ref", "objection", "--principal", "owner", "--text", "Use local time",
                *writer, self.next()["token"])
        self.check("R1").check_returncode()
        self.original("objection", "veto", "Use UTC", decision=choice, card=card["card"], at=at, revision="v2")
        self.assertIn(choice, self.coverage()["R1"]["why"])
        self.assertIn(choice, self.check("R1").stderr)

    def test_replacing_a_blocking_answer_needs_the_new_original_and_new_proof(self):
        self.start(task("a"))
        self.q_ok("freeze")
        old = self.ask(ruling="Use UTC", block="demo/a")
        self.link_answer(old, purpose="design")
        self.check("R1").check_returncode()
        self.original("reply-D1", "ruling", "Use local time", revision="v2", purpose="design")
        new = self.ask(ruling="Use local time")
        self.decide("supersede", old, "--by", new)
        self.assertIn("link-ruling", self.check("R1").stderr)
        self.link_answer(new, purpose="design")
        self.assertEqual(self.coverage()["R1"]["state"], "stale")
        self.check("R1").check_returncode()
        self.assertTrue(self.q_ok("status")["allCovered"])

    def test_expired_observations_and_failed_dependencies_do_not_pass(self):
        self.start(task("a"))
        self.q_ok("freeze")
        content = self.root / "receipt.json"
        content.write_text('{"seats": 12}')
        past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(timespec="seconds")
        self.assertEqual(self.check("R1", result=["--receipt", "calendar", "--observed-at", past]).returncode, 1)
        self.assertIn("--fresh-until", self.last.stderr)
        self.check("R1", result=["--receipt", "calendar", "--observed-at", past, "--content", content],
                   extra=["--fresh-until", later(1)])
        self.assertEqual(self.coverage()["R1"]["state"], "pass")
        self.check("R1", result=["--receipt", "calendar", "--observed-at", past, "--content", content],
                   extra=["--fresh-until", later(-1)])
        self.assertIn("expired", self.coverage()["R1"]["why"])
        self.check("R1", outcome="fail")  # Q3
        self.check("R1", extra=["--depends-on", "Q3"])
        self.assertIn("depends on Q3", self.coverage()["R1"]["why"])


if __name__ == "__main__":
    import unittest
    unittest.main()
