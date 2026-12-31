"""Findings outlive the check or handoff that reported them. Every transition uses a fresh CLI."""

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
import zipfile

from test_acceptance import GoalRuns
import test_continuation
import test_run
from test_quality import Quality
from test_run import DEFECT, PASS, SCRIPT, SKILL, asked, keep_version_7, task

sys.path.insert(0, str(SCRIPT.parent))
import decisions  # noqa: E402
import findings  # noqa: E402
import run  # noqa: E402


class Reports(Quality):
    def setUp(self):
        super().setUp()
        self.path = self.root / "result.txt"
        self.start(task("a", pathsAllowed=[]), task("repair", pathsAllowed=[], acceptance=["Reject a missing move"]))
        self.q_ok("freeze")
        self.launch("a")
        self.report = {**DEFECT, "id": "roster", "role": "verifier", "claim": "Valid substitution rejected",
                       "evidence": "Roster changed between moves 2 and 3",
                       "result": {"kind": "file", "path": str(self.path),
                                  "digest": hashlib.sha256(self.path.read_bytes()).hexdigest()}}
        self.key = "a@1:roster"

    def submit(self, *reports):
        return self.finish("a", PASS.replace("[]", json.dumps(reports)))

    def triage(self, action, *args, key=None, refuse=False):
        call = self.q_refused if refuse else self.q_ok
        return call("triage", "--finding", key or self.key, "--disposition", action, *args)

    def test_lost_quality_report_cannot_erase_the_handoff_defect(self):
        self.submit(self.report)
        path = self.workspace / "quality.json"
        record = json.loads(path.read_text())
        del record["findings"][self.key]
        path.write_text(json.dumps(record))
        self.assertIn(self.key, self.q_refused("status"))
        self.assertIn("quality-fault", [a["type"] for a in self.next()["actions"]])

    def test_bad_or_missing_structure_needs_resend_not_legacy_review(self):
        path = self.root / "new.md"
        for line in ("", "Findings: not-json", "Findings: []\nFindings: []", "Findings: [{}]",
                     "Findings: " + json.dumps([{**self.report, "criteria": ["R99"]}])):
            path.write_text(PASS.split("Findings:")[0] + line)
            result = self.ok("complete", "--task", "a", "--result", "finished", "--handoff", path)
            self.assertFalse(result["handoffAccepted"], line)
            self.assertEqual(self.next()["quality"]["legacy"], {})
        self.assertTrue(self.submit()["handoffAccepted"])

    def test_deduplication_and_recurrence_keep_original_claim_and_disposition(self):
        self.submit(self.report)
        self.assertTrue(self.submit(self.report)["unchanged"])
        args = ("report", "--source", "a@1", "--findings")
        self.assertTrue(self.q_ok(*args, json.dumps([self.report]))["unchanged"])
        self.assertIn("different report", self.q_refused(*args, json.dumps([{**self.report, "claim": "works"}])))
        self.triage("reject", refuse=True)
        self.triage("reject", "--contrary", "Trace 18 records the substitution")
        recurrence = {**self.report, "recurs": self.key}
        self.assertEqual(self.check("R1", outcome="fail", extra=["--findings", json.dumps([recurrence])]).returncode,
                         0, self.last.stderr)
        self.assertEqual(self.check("R1").returncode, 0, self.last.stderr)
        current = self.next()["quality"]
        self.assertEqual(current["findingBlockers"], ["Q1:roster"])
        self.assertEqual(current["findings"][self.key]["report"], self.report)
        self.assertEqual(current["findings"][self.key]["state"], "reject")
        self.assertEqual(current["findings"]["Q1:roster"]["report"], recurrence)

    def test_a_second_independent_review_reopens_a_case_fix_across_tasks_and_revisions(self):
        self.submit()
        first = {**self.report, "guarantee": "roster continuity", "tasks": ["a"]}
        self.check("R1", outcome="fail", extra=["--findings", json.dumps([first])]).check_returncode()
        self.triage("fix", "--task", "repair", key="Q1:roster")
        self.assertTrue(self.q_ok("report", "--source", "Q1", "--findings", json.dumps([first]))["unchanged"])
        self.path.write_text("new candidate")
        recurrence = {"id": "transfer", "recurs": "Q1:roster", "tasks": ["repair"], "severity": "defect",
                      "role": "worker", "claim": "Transfer loses move 2", "evidence": "trace 12"}
        for reviewer in ("T-verifier", "T-a", "T-independent"):
            self.assertEqual(self.next()["quality"]["recurrences"], {})
            self.check("R1", outcome="fail", reviewer=reviewer,
                       extra=["--findings", json.dumps([recurrence])]).check_returncode()
        current = self.next()["quality"]
        self.assertEqual(current["findings"]["Q1:roster"]["state"], "reopened")
        key = "Q4:transfer"
        self.assertEqual(current["recurrences"][key], {"guarantee": "roster continuity",
                                                      "reviewers": ["T-independent", "T-verifier"]})
        design = {"invariant": "Moves follow the seat across substitutions", "counterexample": "swap before move 2",
                  "negativeControl": {"generator": "drop each move in turn", "expected": "reject every gap",
                                      "observed": "all three gaps rejected"}}
        for missing in design:
            incomplete = json.dumps({k: v for k, v in design.items() if k != missing})
            self.assertIn("invariant", self.triage("fix", "--task", "repair", "--basis", incomplete, key=key, refuse=True))
        replay = json.dumps({**design, "negativeControl": "replayed trace 12"})
        self.assertIn("generator", self.triage("investigate", "--task", "repair", "--basis", replay, key=key, refuse=True))
        self.assertIn("before repair proof", self.check("R1", extra=["--addresses", key]).stderr)
        self.assertIn("before repair proof", self.triage("resolve", "--proof", "Q4", key=key, refuse=True))
        for action in ("fix", "investigate"):
            self.assertIn("invariant", self.triage(action, "--task", "repair", key=key, refuse=True))
            decision = self.triage(action, "--task", "repair", "--basis", json.dumps(design), key=key)
            self.assertEqual(decision["redesign"], {**design, **current["recurrences"][key]})
        self.assertIn("corrected result", self.check("R1", extra=["--addresses", key]).stderr)

    def test_verifier_repair_needs_linked_current_positive_and_negative_proof(self):
        self.submit(self.report)
        self.assertIn("observable", self.triage("investigate", "--task", "a", refuse=True))
        self.triage("fix", "--task", "repair")
        self.launch("repair")
        self.assertFalse(any(a["type"] == "finding" for a in self.next()["actions"]))
        self.finish("repair")
        self.assertEqual(self.check("R1", "repair.1").returncode, 0, self.last.stderr)
        self.assertFalse(self.next()["quality"]["allCovered"])
        self.assertEqual(self.coverage()["R1"]["blockingFindings"], [self.key])
        self.triage("resolve", "--proof", "Q1", refuse=True)
        link = ["--addresses", self.key]
        self.assertIn("corrected result", self.check("R1", extra=link).stderr)  # same bytes
        self.path.write_text("import sys\nprint('pass' if [s.split(':')[0] for s in sys.argv[1:]] == ['1','2','3'] else 'fail')\n")
        both = list(link)
        for label, moves, expected in (("substitution", ["1:A", "2:A", "3:B"], "pass"),
                                       ("missing move", ["1:A", "3:B"], "fail")):
            observed = subprocess.check_output([sys.executable, "-B", self.path, *moves], text=True).strip()
            self.assertEqual(observed, expected)
            both.extend(["--control", f"{label}: {expected}", observed])
        self.assertEqual(self.check("R1", result=["--result-file", self.root / "handoff.md"], extra=both).returncode, 1)
        self.assertIn("distinct --control", self.check("R1", extra=both[:-3]).stderr)
        self.assertIn("observable checks", self.check("R1", extra=both).stderr)
        self.assertEqual(self.check("R1", reviewer="T-repair", extra=both).returncode, 1)
        self.assertEqual(self.check("R1", "repair.1", extra=both).returncode, 0, self.last.stderr)
        self.assertFalse(self.next()["allPassed"])
        self.triage("resolve", "--proof", "Q2")
        self.assertTrue(self.next()["allPassed"])
        self.path.write_text("new unverified edits")
        self.triage("resolve", "--proof", "Q2", refuse=True)
        self.assertEqual(self.check("R1", "repair.1").returncode, 0, self.last.stderr)
        reopened = self.next()
        self.assertEqual(reopened["quality"]["findings"][self.key]["state"], "reopened")
        self.assertEqual(reopened["acceptance"]["state"], "not-accepted")
        self.assertIn(self.key, " ".join(reopened["doNow"]))

    def test_advice_may_concern_no_criterion_but_a_defect_must_name_one(self):
        advice = {**self.report, "severity": "advisory", "criteria": []}
        self.assertFalse(self.submit({**self.report, "criteria": []})["handoffAccepted"])
        without = {k: v for k, v in advice.items() if k != "criteria"}
        self.assertTrue(self.submit(advice, {**without, "id": "nearby"})["handoffAccepted"])
        self.assertEqual(self.next()["quality"]["findingBlockers"], [self.key, "a@1:nearby"])
        for key in (self.key, "a@1:nearby"):
            self.triage("reject", "--contrary", "Outside this work", key=key)
        self.assertEqual(self.next()["quality"]["findingBlockers"], [])

    def test_wait_and_defer_expose_dependency_and_limitations_never_supply_proof(self):
        self.submit(self.report)
        wait = ("--dependency", "roster data", "--party", "organizer", "--trigger", "roster published")
        self.triage("wait", *wait[:-2], refuse=True)
        self.triage("defer", *wait, refuse=True)
        self.triage("wait", *wait)
        out = self.next()
        self.assertEqual(out["gates"][0]["party"], "organizer")
        self.assertIn("roster published", out["gates"][0]["recovery"])
        self.assertFalse(any(a["type"] == "finding" for a in out["actions"]))
        self.triage("defer", *wait, "--basis", "next event")
        self.assertIn(self.key, self.next()["quality"]["findingBlockers"])
        self.triage("limitation", "--decision", self.decided(), "--basis", "only local data", refuse=True)
        ruling = self.ask("Limit this review to the local roster")
        self.link_answer(ruling, purpose="limitation", scope=self.workspace.name, finding=self.key)
        self.triage("limitation", "--decision", ruling, "--basis", "only local data")
        quality = self.next()["quality"]
        self.assertEqual(quality["findingBlockers"], [])
        self.assertIn("R1", quality["gaps"])
        self.assertFalse(quality["allCovered"])
        self.host_file.unlink()
        self.assertEqual(self.q_ok("status")["findings"][self.key]["state"], "reopened")


class Overruled(Quality):
    """A failed check whose defects the lead rejected, because the starting version had them too."""

    settings = {"retry": {"rounds": 1}}

    def open(self, *checks):
        self.start(task("a", pathsAllowed=[]), *checks)
        self.q_ok("freeze")
        self.launch("a")
        self.finish("a")

    def fail(self, name, *ids):
        reports = [{**DEFECT, "id": ident, "role": "worker"} for ident in ids]
        return self.verdict(name, "verifier-failed", reports)

    def verdict(self, name, label, reports=()):
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True, text=True, check=True).stdout
        target = "`main` at" if name == "final" else "`a` at"
        return self.finish(name, f"## Verification\n{label}\n## Target\n{target} `{head.strip()}`\n"
                                 f"Findings: {json.dumps(list(reports))}\n")

    def reject(self, *keys):
        for key in keys:
            self.q_ok("triage", "--finding", key, "--disposition", "reject", "--contrary", "The start fails",
                      "--contrary", "The result fails the same way")

    def test_a_final_check_runs_again_only_when_every_defect_was_rejected(self):
        self.open(task("final", "verifier", dependsOn=["a"]))
        self.launch("final")
        self.assertIn("triage that defect with reject", self.fail("final", "old", "other")["advice"][0])
        self.reject("final@1:old")
        self.assertEqual(json.loads((self.workspace / "quality.json").read_text())["findings"]["final@1:old"]["history"][-1]["contrary"],
                         "The start fails\nThe result fails the same way")
        self.assertEqual(list(self.ok("next")["held"]), ["final"])
        self.reject("final@1:other")
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["held"], found["allPassed"]), (["final"], {}, False))
        self.assertEqual(found["obligations"]["fixes"], {})
        self.launch("final")
        self.verdict("final", "unit-test-verified")
        self.assertEqual((self.row("final")["resultStatus"], self.ok("next")["launchable"]), ("success", []))

    def test_a_rejected_defect_moves_the_ask_that_now_holds_ready_work_first(self):
        self.open(task("check", "verifier", verifies="a"), task("x", pathsAllowed=[]),
                  task("later", pathsAllowed=[], dependsOn=["x"]))
        self.launch("check")
        self.fail("check", "old")
        for name in ("later", "check"):
            self.decide(*asked(f"How should {name} go?", blocks=[f"demo/{name}"]))
        self.reject("check@1:old")
        self.assertEqual(self.ok("next")["decisions"]["priority"], ["D2", "D1"])

    def test_rejecting_defects_does_not_buy_unlimited_checks(self):
        self.open(task("final", "verifier", dependsOn=["a"]))
        for attempt in (1, 2):
            self.launch("final")
            self.fail("final", "old")
            self.reject(f"final@{attempt}:old")
        found = self.ok("next")
        self.assertEqual((found["launchable"], [e["task"] for e in found["exhausted"]]), ([], ["final"]))

    def test_a_check_of_one_task_runs_again_without_sending_the_work_back(self):
        self.open(task("check", "verifier", verifies="a"))
        self.launch("check")
        self.fail("check", "old")
        self.assertEqual([r["task"] for r in self.ok("next")["retry"]], ["a"])
        self.reject("check@1:old")
        self.assertEqual([r["task"] for r in self.ok("next")["retry"]], ["check"])
        self.launch("check")
        self.assertEqual(self.ok("next")["retry"], [])
        self.verdict("check", "unit-test-verified")
        self.assertEqual((self.row("check")["resultStatus"], self.ok("next")["retry"]), ("success", []))

    def test_rerunning_one_rejected_check_does_not_hide_another_failure(self):
        self.open(task("old", "verifier", verifies="a"), task("real", "verifier", verifies="a"))
        for name in ("old", "real"):
            self.launch(name)
            self.fail(name, "crash")
        self.reject("old@1:crash")
        sent_back = lambda: "a" in [r["task"] for r in self.ok("next")["retry"]]
        self.assertTrue(sent_back())
        self.launch("old")
        self.assertTrue(sent_back())
        self.verdict("old", "unit-test-verified")
        self.assertTrue(sent_back())
        self.assertEqual(self.ok("next")["toIntegrate"], [])


class PausedChecks(GoalRuns, Quality):
    """A check that ends during the owner's pause keeps its own advice, held until the release."""

    def finish_paused(self, body):
        self.begin("one")
        self.enter()
        self.observe()
        self.attempt("dates")
        brief = self.root / ".orchestrate/review.md"
        brief.write_text(self.quality("brief", "--task", "review").stdout)
        self.ok("reserve", "--task", "review")
        self.send_assignment("review", "T-review", "--brief", brief, "--route", "transfer", "--collect", "report")
        self.original("msg-7", "pause", "Pause until Monday", release="Monday")
        self.ok("record", "--kind", "pause", "--scope", "goal", "--principal", "owner", "--source-ref", "msg-7",
                "--authenticated", "--text", "Pause until Monday", *self.writer())
        report = self.root / ".orchestrate/final.md"
        report.write_text(body)
        advice, = self.ok("complete", "--task", "review", "--result", "finished", "--handoff", report,
                          "--attempt", 1, "--handle-id", "T-review")["advice"]
        self.assertIn("Launch nothing", advice)
        return advice

    def head(self):
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True, text=True, check=True).stdout.strip()

    def test_a_failed_check_still_asks_for_triage_or_a_fix(self):
        advice = self.finish_paused(f"## Verification\nverifier-failed\n## Target\n`main` at `{self.head()}`\nFindings: "
                                    + json.dumps([{**DEFECT, "role": "worker"}]) + "\n")
        self.assertIn("add a fix task", advice)
        self.assertNotIn("retryScope", advice)

    def test_a_pass_on_the_wrong_commit_is_not_rerun_during_the_pause(self):
        advice = self.finish_paused(f"## Verification\nunit-test-verified\n## Target\n`main` at `{'b' * 40}`\nFindings: []\n")
        self.assertIn("names the candidate", advice)


class StopRules(GoalRuns, Quality):
    git = test_run.Repository.git

    def failed_review(self, number, revision):
        handle = f"reviewer-{number}"
        brief = self.root / "review.md"
        brief.write_text(self.quality("brief", "--task", "review").stdout)
        self.ok("reserve", "--task", "review")
        self.send_assignment("review", handle, "--brief", brief, "--route", "transfer", "--collect", "report")
        self.observe()
        defect = {**DEFECT, "result": {**DEFECT["result"], "ref": revision}, "guarantee": "date accuracy"}
        path = self.root / "failed.md"
        path.write_text(f"## Verification\nverifier-failed\n## Target\nmain at {revision}\n"
                        f"## Findings\n- R1: not met, see trace\n## Notes\nFindings: {json.dumps([defect])}\n")
        out = self.ok("complete", "--task", "review", "--result", "finished", "--handoff", path,
                      "--attempt", number, "--handle-id", handle)
        self.assertEqual(out["resultStatus"], "failed")

    def review_after_repair(self):
        (self.root / ".git/info/exclude").write_text("/*.md\n/inventory.json\n/delivery.json\n")
        self.begin("first")
        self.enter()
        self.observe()
        self.attempt("dates")
        self.failed_review(1, self.commit("first candidate"))
        self.quality("triage", "--finding", "review@1:failure", "--disposition", "reject",
                     "--contrary", "The first date does have two sources").check_returncode()
        repair = {**self.research, "name": "repair", "seatReason": "Resolve the second date's conflicting sources",
                  "acceptance": ["Check the second date"], "pathsAllowed": ["result.txt"]}
        self.plan(self.research, repair, {**self.review, "dependsOn": ["dates", "repair"]}, rootSlug="first",
                  repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        self.quality("freeze").check_returncode()
        (self.root / "result.txt").write_text("Date uncertain\n")
        self.attempt("repair")
        self.integrate("repair")
        self.ok("plan-record", *self.writer())
        revision = self.commit("one repair")
        self.failed_review(2, revision)
        return {"run": "first", "condition": {"after": "review@1", "repair": "repair@1", "review": "review@2"},
                "reviewedRevision": revision, "exceptions": {"review@2:failure": "Treat the second date as uncertain"}}

    def close_records(self, *, notes=False, block=False):
        rule = self.review_after_repair()
        decision = self.ask("Stop and document the uncertain date", block="first/repair" if block else None)
        if notes:
            self.decide("notes", decision)
        self.link_answer(decision, purpose="limitation", **rule)
        self.ok("accept-limits", "--decision", decision, *self.writer())
        self.archived.update(self.handles())
        self.ok("record-close", "--evidence", self.observe()["observation"]["id"], *self.writer())
        ledger = ".nthplusio-skills/decisions.json"
        self.git("add", ledger)
        self.git("commit", "-qm", "closing ruling", "--", ledger)
        record = self.ok("next")["repositoryPlan"]
        self.assertEqual(record["decisionIds"], [decision])
        self.assertEqual(record["readyToConsolidate"], not notes and not block)
        if notes:
            name = f".nthplusio-skills/decisions/{decision}.md"
            self.assertIn(name, record["files"])
            note = self.root / name
            original = note.read_bytes()
            note.write_bytes(original + b"Other evidence\n")
            self.assertEqual(self.ok("next")["delivery"], "open")
            note.write_bytes(original)
        if block:
            self.assertEqual(record["state"], "stale")
            self.ok("plan-record", *self.writer())
        if notes or block:
            self.git("add", *record["files"])
            self.assertFalse(self.ok("next")["repositoryPlan"]["readyToConsolidate"])
            self.git("commit", "-qm", "required records", "--", *record["files"])
        out = self.ok("next")
        self.assertEqual(out["delivery"], "accepted-with-limits")
        self.assertTrue(out["repositoryPlan"]["readyToConsolidate"])
        return self.root / record["path"]

    def consolidate(self, plan, *, adr=False):
        files = [plan.relative_to(self.root).as_posix()]
        decision = "- None recorded."
        if adr:
            decision = "- D1: answered ADR [Date policy](../adr/0001-date.md) · Preserve uncertainty."
            files.append("docs/adr/0001-date.md")
            path = self.root / files[-1]
            path.parent.mkdir()
            path.write_text("Status: Accepted\n## Context\nSources conflict.\n## Decision\nLeave dates uncertain.\n"
                            "## Consequences\nNo invented dates.\n")
        plan.write_text("<!-- orchestration-result: first -->\n# first\n## Result\nAccepted with documented limits.\n"
                        "## Criteria and evidence\nR1 unmet after the second review.\n## Delivery\nNo release.\n"
                        f"## Follow-ups\nConfirm the second date.\n## Decisions\n{decision}\n")
        checker = SKILL.parent / "consolidating-orchestration" / "scripts" / "check.py"
        checked = subprocess.run([sys.executable, "-B", checker, files[0]], cwd=self.root, env=self.env,
                                 capture_output=True, text=True)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.git("add", *files)
        self.git("commit", "-qm", "record partial outcome", "--", *files)
        self.enter()
        out = self.ok("next")
        self.assertEqual(out["delivery"], "accepted-with-limits")
        self.assertFalse(out["goalAccepted"] or out["acceptance"]["release"])
        record = out["repositoryPlan"]
        self.assertEqual(record["state"], "consolidated")
        self.assertTrue(record["committed"])
        self.assertFalse(record["readyToConsolidate"])
        self.assertIn(files[-1], record["files"])

    def test_ledger_alone_then_consolidation(self):
        self.consolidate(self.close_records())

    def test_required_notes_then_consolidation(self):
        self.consolidate(self.close_records(notes=True))

    def test_checker_and_restarted_stop_read_the_same_outcome_files(self):
        adr = "Status: Accepted\n## Context\nConflict.\n## Choice\nKeep offset.\n## Consequences\nNo guessing.\n"
        existing = self.root / "docs/adr"
        existing.mkdir(parents=True)
        (existing / "reuse.md").write_text(adr)
        (existing / "rewrite.md").write_text(adr + "Earlier decision.\n")
        plan = self.close_records(block=True)
        tip = self.git("rev-parse", "HEAD")
        checker = SKILL.parent / "consolidating-orchestration" / "scripts" / "check.py"
        outcome = ("<!-- orchestration-result: first -->\n## Result\nPartial: R1 remains unmet.\n"
                   "## Criteria and evidence\nR1: uncertain date.\n## Delivery\nNo release.\n"
                   "## Follow-ups\nConfirm date.\n## Decisions\n- D1: answered ADR [Date](../{}) · Keep offset.\n")
        for link, accepted in (("adr/date.md", True), ("decisions/date.md", True), ("adr/crlf.md", True),
                               ("adr/reuse.md", True), ("adr/rewrite.md", False), ("adr/executable.md", False),
                               ("adr/nested/date.md", False), ("adr/./date.md", False), ("custom/date.md", False),
                               ("adr/alias.md", False), ("adr/draft.md", False), ("adr/incomplete.md", False)):
            with self.subTest(link=link):
                path = self.root / "docs" / link
                path.parent.mkdir(parents=True, exist_ok=True)
                newline = "\r\n" if link == "adr/crlf.md" else "\n"
                text = outcome.format(link)
                if link == "adr/incomplete.md":
                    text = text.replace("No release.", "")
                plan.write_bytes(text.replace("\n", newline).encode())
                if link == "adr/alias.md":
                    path.with_name("real.md").write_text(adr)
                    path.symlink_to("real.md")
                else:
                    content = adr.replace("Accepted", "Draft") if link == "adr/draft.md" else adr
                    path.write_bytes(content.replace("\n", newline).encode())
                    if link == "adr/executable.md":
                        path.chmod(0o755)
                self.git("add", plan, path)
                checked = subprocess.run([sys.executable, "-B", checker, plan.relative_to(self.root), "--adr-dir", "docs"],
                                         cwd=self.root, env=self.env, capture_output=True, text=True)
                self.assertEqual(checked.returncode, 0 if accepted else 2, checked.stderr)
                self.git("commit", "-qm", "outcome", "--", plan, path)
                self.enter()
                out = self.ok("next")
                self.assertEqual(out["delivery"], "accepted-with-limits" if accepted else "open")
                self.assertEqual(out["goalWide"]["closeout"], accepted)
                self.assertFalse(out["goalAccepted"] or out["acceptance"]["release"])
                self.git("switch", "--detach", tip)

    def test_cancelled_outcome_keeps_an_open_local_decision_after_restart(self):
        self.begin("first")
        self.enter()
        self.ask(block="first/dates")
        self.original("stop", "cancel", "Stop")
        self.ok("record", "--kind", "cancel", "--principal", "owner", "--source-ref", "stop", "--authenticated",
                "--text", "Stop", *self.writer())
        record = self.ok("plan-record", *self.writer())["repositoryPlan"]
        self.git("add", *record["files"])
        self.git("commit", "-qm", "cancelled plan", "--", *record["files"])
        self.assertTrue(self.ok("next")["repositoryPlan"]["readyToConsolidate"])
        plan = self.root / record["path"]
        checker = SKILL.parent / "consolidating-orchestration" / "scripts" / "check.py"
        tip = self.git("rev-parse", "HEAD")
        for name in ("Result", "Outcome"):  # The second is a plan consolidated before the rename.
            with self.subTest(name=name):
                self.git("switch", "--detach", tip)
                plan.write_text(f"<!-- orchestration-{name.lower()}: first -->\n## {name}\nCancelled: owner stopped work.\n"
                                "## Criteria and evidence\nR1 unchecked.\n## Delivery\nNone.\n## Follow-ups\nNone.\n"
                                "## Decisions\n- D1: open local · Abandoned.\n")
                subprocess.run([sys.executable, "-B", checker, record["path"]], cwd=self.root, env=self.env,
                               capture_output=True, check=True)
                self.git("commit", "-qm", "cancelled result", "--", plan)
                self.enter()
                out = self.ok("next")
                self.assertEqual(out["delivery"], "cancelled")
                self.assertTrue(out["repositoryPlan"]["committed"] and out["goalWide"]["closeout"], out["repositoryPlan"])
                self.assertFalse(out["goalAccepted"] or out["goalWide"]["accepted"])

    def test_generated_plan_then_consolidation_with_only_its_linked_adr(self):
        plan = self.close_records(block=True)
        generated = plan.read_bytes()
        tip = self.git("rev-parse", "HEAD")
        body = generated.partition(b"\n")[2] + b"Hand edit\n"
        for invalid in (f"<!-- orchestration-plan: first {hashlib.sha256(body).hexdigest()} -->\n".encode() + body,
                        "<!-- orchestration-result: first -->\n# Outcome\n- D1: answered local · Stop.\n".encode()):
            plan.write_bytes(invalid)
            self.assertEqual(self.ok("next")["delivery"], "open")
            self.git("commit", "-qm", "hand edit", "--", plan)
            self.assertEqual(self.ok("next")["delivery"], "open")
            plan.write_bytes(generated)
            self.git("commit", "-qm", "restore generated bytes", "--", plan)
            self.assertEqual(self.ok("next")["delivery"], "open")
            self.git("switch", "--detach", tip)
        self.consolidate(plan, adr=True)
        tip = self.git("rev-parse", "HEAD")
        for name in ("docs/adr/0001-date.md", "docs/adr/other.md", ".nthplusio-skills/decisions/D9.md", "other.txt"):
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_text((self.root / "docs/adr/0001-date.md").read_text() + "Other change.\n")
            self.git("add", name)
            self.git("commit", "-qm", "other change", "--", name)
            self.assertEqual(self.ok("next")["delivery"], "open")
            self.git("revert", "--no-edit", "HEAD")
            self.assertEqual(self.ok("next")["delivery"], "open")
            self.git("switch", "--detach", tip)

    def test_only_the_current_owner_can_stop_after_one_repair_with_the_documented_failures(self):
        rule = self.review_after_repair()
        revision = rule["reviewedRevision"]
        key = "review@2:failure"
        with patch.dict(os.environ, self.env, clear=True):
            self.assertIn("answered owner", self.refused("accept-limits", "--decision", self.decided(), *self.writer()))
            for invalid in ({"run": "other"}, {"exceptions": {"review@1:failure": "older review"}},
                            {"reviewedRevision": "a" * 40}, {"condition": {**rule["condition"], "repair": "dates@1"}}):
                decision = self.ask("Accept a different scope")
                self.link_answer(decision, purpose="limitation", **{**rule, **invalid})
                self.decide("consequence", decision, "--kind", "none", "--what", "It accepts nothing here")
                self.refused("accept-limits", "--decision", decision, *self.writer())
            decision = self.ask("Stop after the repair and document the uncertain date")
            self.link_answer(decision, purpose="limitation", **rule)
            self.decide("consequence", decision, "--kind", "none", "--what", "The run stops here")
            receipt = self.ok("accept-limits", "--decision", decision, *self.writer())["receipt"]
            self.assertEqual(receipt["failedCriteria"], ["R1"])
            self.assertEqual(receipt["reviewedRevision"], revision)
            self.assertEqual(findings.current_limits(run.Run(self.workspace)), receipt)
            out = self.ok("next")
            self.assertEqual(out["delivery"], "accepted-with-limits")
            self.assertEqual(out["acceptedLimits"], receipt)
            self.assertFalse(out["goalWide"]["accepted"] or out["goalAccepted"] or out["launchable"])
            self.assertEqual({a["type"] for a in out["actions"]}, {"close-worker"})
            self.assertFalse(out["quality"]["allCovered"] or out["acceptance"]["release"])
            self.assertIn(key, out["quality"]["findingBlockers"])
            self.assertEqual(out["quality"]["recurrences"][key]["reviewers"], ["reviewer-1", "reviewer-2"])
            original = self.host_file.read_bytes()
            self.host_file.unlink()
            reopened = self.ok("next")
            self.assertEqual(reopened["delivery"], "open")
            self.assertNotIn("acceptedLimits", reopened)
            self.assertIn("finding", [a["type"] for a in reopened["actions"]])
            self.host_file.write_bytes(original)
            self.original(f"reply-{decision}", "ruling", "Use another date instead", revision="v2",
                          purpose="limitation", **rule)
            self.assertEqual(self.ok("next")["delivery"], "open")
            self.host_file.write_bytes(original)
            changed = run.Run(self.workspace)
            changed.goal["members"].append("sibling")
            self.assertIsNone(findings.current_limits(changed))
            self.assertEqual(self.ok("next")["acceptedLimits"], receipt)
            self.archived.update(self.handles())
            obs = self.observe()["observation"]["id"]
            archived = self.ok("next")
            self.assertEqual([a["type"] for a in archived["actions"]], ["reconcile"])
            self.assertEqual(sum("record-close" in step for step in archived["doNow"]), 1)
            self.ok("record-close", "--evidence", obs, *self.writer())
            closed = self.ok("next")
            self.assertTrue(closed["goalWide"]["closeout"])
            self.assertFalse(closed["goalWide"]["accepted"] or closed["acceptance"]["release"])
            resumed = test_continuation.Checkpoint.resumed_items(self)
            self.assertNotIn("evidence", [kind for kind, ref in resumed])
            self.assertIn("R1", self.ok("next")["quality"]["gaps"])
            self.commit("changed result")
            self.assertEqual(self.ok("next")["delivery"], "open")
            self.assertIn(["evidence", "first/R1"], test_continuation.Checkpoint.resumed_items(self))

    def test_only_a_saved_stop_survives_a_linear_history_of_ledger_updates(self):
        rule = self.review_after_repair()
        revision = rule["reviewedRevision"]
        decision = self.ask("Stop and document the uncertain date")
        self.link_answer(decision, purpose="limitation", **rule)
        ledger = self.root / ".nthplusio-skills/decisions.json"
        original = ledger.read_bytes()
        self.git("add", ledger)
        self.git("commit", "-qm", "ledger before acceptance", "--", ledger)
        self.assertIn("current revision", self.refused("accept-limits", "--decision", decision, *self.writer()))
        self.git("switch", "--detach", revision)
        ledger.write_bytes(original)
        receipt = self.ok("accept-limits", "--decision", decision, *self.writer())["receipt"]
        self.archived.update(self.handles())
        obs = self.observe()["observation"]["id"]
        self.ok("record-close", "--evidence", obs, *self.writer())

        def closed(committed):
            out = self.ok("next")
            self.assertEqual(out["delivery"], "accepted-with-limits")
            self.assertEqual(out["acceptedLimits"], receipt)
            self.assertFalse(out["goalAccepted"] or out["acceptance"]["release"])
            plan = out["repositoryPlan"]
            self.assertEqual(plan["decisionIds"], [decision])
            self.assertIn(ledger.relative_to(self.root).as_posix(), plan["files"])
            self.assertEqual((plan["state"], plan["committed"], plan["readyToConsolidate"]),
                             ("current", committed, committed))

        closed(False)
        self.git("add", ledger)
        self.git("commit", "-qm", "closing ruling", "--", ledger)
        closed(True)
        self.decide("publish", "https://example.test/decisions")
        self.assertEqual(self.ok("next")["delivery"], "open")  # bytes do not yet match HEAD
        self.git("commit", "-qm", "record publication", "--", ledger)
        closed(True)
        tip = self.git("rev-parse", "HEAD")

        result = self.root / "result.txt"
        result.write_text("Invented date\n")
        self.assertEqual(self.ok("next")["delivery"], "open")
        result.write_text("Date uncertain\n")
        with patch.dict(os.environ, self.env, clear=True):
            changed = run.Run(self.workspace)
            changed.plan["goal"] = "Different goal"
            self.assertIsNone(findings.current_limits(changed))
            changed = run.Run(self.workspace)
            changed.quality["criteria"][0]["text"] = "Different criterion"
            self.assertIsNone(findings.current_limits(changed))
        closed(True)

        updated = self.ledger()
        updated["entries"][0]["ruling"]["text"] = "Continue instead"
        ledger.write_text(json.dumps(updated))
        self.git("commit", "-qm", "different ruling", "--", ledger)
        self.assertEqual(self.ok("next")["delivery"], "open")
        ledger.write_bytes(original)
        self.git("commit", "-qm", "restore ruling", "--", ledger)
        self.assertEqual(self.ok("next")["delivery"], "open")
        self.git("switch", "--detach", tip)

        ledger.write_bytes(original)
        result.write_text("Invented date\n")
        self.git("commit", "-qm", "also edit result", "--", ledger, result)
        self.assertEqual(self.ok("next")["delivery"], "open")
        result.write_text("Date uncertain\n")
        self.git("commit", "-qm", "restore result", "--", result)
        self.assertEqual(self.git("diff", "--name-only", revision, "HEAD"), ledger.relative_to(self.root).as_posix())
        self.assertEqual(self.ok("next")["delivery"], "open")
        merge = self.git("commit-tree", "HEAD^{tree}", "-p", tip, "-p", revision, "-m", "ledger-only merge")
        self.git("switch", "--detach", merge)
        self.assertEqual(self.ok("next")["delivery"], "open")


class StopRulesInRecords(StopRules):
    """The same closing records and history when each decision is its own file. A commit of the ledger here is a
    commit of its settings and every record."""

    def ask(self, *args, **kwargs):
        found = super().ask(*args, **kwargs)
        self.decide("migrate")
        if decisions.to_confirm(decisions.find(self.ledger(), found, "ledger")):  # answered on version 8, in words
            self.decide("answer", found, "--holds", "Stop and document the uncertain date.")
            self.decide("shown", found, "--where", "reply 2")
        return found

    def ledger(self):
        return decisions.load(self.root / ".nthplusio-skills/decisions.json")

    def git(self, *args):
        ledger = ".nthplusio-skills/decisions.json"
        if ledger in map(str, args) or self.root / ledger in args:
            args = (*args, *(path for path in decisions.ledger_files(self.root / ledger)[1:] if str(path) not in args))
        return super().git(*args)

    def test_only_a_saved_stop_survives_a_linear_history_of_ledger_updates(self):
        decision = self.ask()  # a decision this run never cites
        plan = self.close_records()
        record = self.root / ".nthplusio-skills/decisions/D2.json"
        self.assertEqual(self.ok("next")["repositoryPlan"]["decisionIds"], ["D2"])
        self.decide("edit", decision, "--block", "other/task")
        self.git("commit", "-qm", "another run's decision", "--", self.root / ".nthplusio-skills/decisions.json")
        self.assertEqual(self.ok("next")["delivery"], "accepted-with-limits")
        tip, good = self.git("rev-parse", "HEAD"), record.read_bytes()
        changed = json.loads(good)
        changed["ruling"]["text"] = "Continue instead"
        record.write_text(json.dumps(changed))
        self.git("commit", "-qm", "different ruling", "--", record)
        self.assertEqual(self.ok("next")["delivery"], "open")
        record.write_bytes(good)
        self.git("commit", "-qm", "restore ruling", "--", record)
        self.assertEqual(self.ok("next")["delivery"], "open")  # a net diff would hide the other ruling
        self.git("switch", "--detach", tip)
        record.write_bytes(good + b"\n")
        self.assertEqual(self.ok("next")["delivery"], "open")  # the record does not match HEAD
        record.write_bytes(good)
        self.consolidate(plan)


class Delivery(GoalRuns):
    def test_only_current_owner_authority_for_this_run_and_finding_can_accept_a_limitation(self):
        self.begin("dates")
        self.accept()
        self.close()
        path = self.root / "dates-dates-handoff.md"
        self.quality("check", "--criterion", "R1", "--reviewer", self.handles()[-1], "--outcome", "fail",
                     "--expected", "no invented date", "--observed", "date uncertain", "--method", "compare",
                     "--result-file", path).check_returncode()
        self.check("--result-file", path)
        key = "Q2:failure"

        def ruling(question, source, words):
            keep_version_7(("import",), self.root / ".nthplusio-skills/decisions.json")
            subprocess.run([sys.executable, "-B", SCRIPT.with_name("decisions.py"), "import", "--ledger",
                            self.root / ".nthplusio-skills/decisions.json", "--kind", "ask", "--question", question,
                            "--where", source, "--at", "2026-01-01T10:00:00Z", "--ruling", words],
                           env=self.env, check=True, capture_output=True)

        def limit(decision):
            return self.quality("triage", "--finding", key, "--disposition", "limitation", "--decision", decision,
                                "--basis", "Treat date as uncertain")

        ruling("Which font?", "font", "Sans serif")
        self.assertIn("link-ruling", limit("D1").stderr)
        self.link_answer("D1", purpose="design")
        self.assertIn("does not authorize", limit("D1").stderr)
        ruling("Limit the previous review?", "previous", "Accept the earlier limitation")
        self.link_answer("D2", purpose="limitation", scope="dates", finding="Q1:failure")
        self.assertIn("does not authorize", limit("D2").stderr)
        ruling("Allow this across runs?", "general", "Accept the general limitation")
        self.link_answer("D3", purpose="limitation", finding=key)
        self.assertIn("does not authorize", limit("D3").stderr)
        self.assertEqual(self.ok("next")["quality"]["findings"][key]["history"], [])
        self.assertIn(key, self.deliver(self.refused))

        words = "Accept the uncertainty reported in Q2"
        ruling("Accept this date limitation?", "dates-answer", words)
        self.link_answer("D4", purpose="limitation", scope="dates", finding=key)
        limit("D4").check_returncode()
        self.ok("review-decisions", "--impact", "Date remains uncertain", "--area", "R1", "settled", words)
        self.assertTrue(self.wide()["accepted"])
        self.original("dates-answer", "ruling", words, scope="dates", purpose="limitation", finding=key, revision="v2")
        status = self.ok("next")["quality"]
        self.assertEqual(status["findings"][key]["state"], "reopened")
        self.assertEqual(len(status["findings"][key]["history"]), 1)
        self.assertFalse(self.wide()["accepted"])
        self.assertIn(key, self.deliver(self.refused))

    def test_a_passing_rerun_cannot_clear_a_defect_but_disposed_advice_does_not_veto_delivery(self):
        self.begin("first")
        self.assertTrue(self.accept()["goalAccepted"])
        failed = self.quality("check", "--criterion", "R1", "--reviewer", self.handles()[-1], "--outcome", "fail",
                              "--expected", "no invented date", "--observed", "ambiguous date", "--method", "compare",
                              "--result-file", self.root / "first-dates-handoff.md")
        self.assertEqual(failed.returncode, 0, failed.stderr)
        result = self.quality("triage", "--finding", "Q2:failure", "--disposition", "wait", "--dependency", "date",
                              "--party", "editor", "--trigger", "original date supplied")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(any(a["type"] in ("finding", "evidence") for a in self.ok("next")["actions"]))
        self.check("--result-file", self.root / "first-dates-handoff.md")
        self.assertFalse(self.wide()["accepted"])
        self.assertIn("Q2:failure", self.deliver(self.refused))
        self.assertEqual(self.quality("triage", "--finding", "Q2:failure", "--disposition", "reject", "--contrary",
                                      "Both dated source extracts agree").returncode, 0)
        advisory = {**DEFECT, "severity": "advisory", "claim": "Improve source label"}
        result = self.quality("report", "--source", "review@1", "--findings", json.dumps([advisory]))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.wide()["accepted"])
        result = self.quality("triage", "--finding", "review@1:failure", "--disposition", "defer", "--basis",
                              "formatting outside date accuracy", "--dependency", "style guide", "--party", "editor",
                              "--trigger", "style guide approved")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = self.ok("next")
        self.assertEqual(out["quality"]["findingBlockers"], [])
        self.assertTrue(out["decisionQueue"]["reviewRequired"])
        self.assertFalse(out["goalWide"]["accepted"])
        self.ok("review-decisions", "--impact", "The source label does not change either date",
                "--area", "R1", "settled", "Both dated source extracts agree")
        self.assertTrue(self.wide()["accepted"])
        self.deliver(self.ok)


class Legacy(GoalRuns):
    long_running = True
    settings = {**GoalRuns.settings, "seats": test_run.OLD_NAMES}

    def setUp(self):
        super().setUp()
        self.old = Path(self.briefs.name) / "previous"
        archive = subprocess.run(["git", "archive", "--format=zip",
                                  "3a5537a246aca6f7114d1f9366d131ce809e1912:skills/scoussens-skills/orchestrating-work"],
                                 cwd=SKILL.parents[2], capture_output=True)
        if archive.returncode:
            self.skipTest("needs the actual pre-upgrade recorder and its unstructured fixture")
        with zipfile.ZipFile(io.BytesIO(archive.stdout)) as source:
            source.extractall(self.old)

    def migrate(self, finish, start="t.begin('first')"):
        # Run the previous release's own CLI fixture. Its reader and writer know nothing about findings.
        setup = """from test_acceptance import GoalRuns
from pathlib import Path
import sys
t = GoalRuns()
t.setUp()
t.root = Path(sys.argv[1])
t.env['ORCHESTRATE_STORE'] = sys.argv[2]
"""
        # This fixture launches the archived commands from a nested interpreter.
        # Give it the same process isolation as this suite, rooted at its own copy.
        if sys.pycache_prefix and "fork_cli" in sys.modules:
            launcher = sys.modules["fork_cli"].__file__
            setup += (f"import runpy\nrunpy.run_path({launcher!r})['install']("
                      "Path.cwd().parent / 'scripts', ('run.py', 'quality.py', 'decisions.py'))\n")
        old = subprocess.run([sys.executable, "-B", "-c", setup + start + "\n" + finish, self.root, self.briefs.name],
                             cwd=self.old / "evals", text=True, capture_output=True, env=self.env)
        self.assertEqual(old.returncode, 0, old.stderr)
        self.use("first")
        cmd = [sys.executable, "-B", SCRIPT.with_name("recover.py"), "migrate", "--root", self.root, "--handle",
               "lead", "--cutover", "--apply", "--previous-skill", self.old]
        for repeated in (False, True):
            result = subprocess.run(cmd, capture_output=True, text=True, env=self.env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout).get("unchanged", False), repeated)
        self.enter()

    def test_archived_delivered_goal_survives_two_imports_and_staleness_still_counts(self):
        self.migrate("t.accept(); t.close(); t.deliver(t.ok); t.ok('report')")
        self.archived.update(self.handles())
        self.observe()
        view = self.ok("next")
        self.assertEqual(view["delivery"], "delivered")
        self.assertTrue(view["goalWide"]["accepted"])
        self.assertTrue(view["closeout"])
        self.assertEqual(view["actions"], [])
        self.assertEqual(view["quality"]["legacy"]["dates@1"]["kind"], "legacy-unstructured")
        self.assertEqual(view["quality"]["findings"], {})
        (self.root / "first-dates-handoff.md").write_text("changed")
        self.assertFalse(self.wide()["accepted"])

    def test_old_coverage_alone_allows_a_stop_but_one_unreported_failure_wakes_the_lead(self):
        # Seed the previous recorder with 95 completed reviews lacking linked checks. The first
        # attempt of one reviewer also has an older handoff restored after the move.
        start = """t.use('first')
checks = [{**t.review, 'name': f'old-{i}', 'seatReason': f'Check source {i}'} for i in range(95)]
t.plan(t.research, t.review, *checks, rootSlug='first', repoUrl=None, baseBranch=None,
       acceptanceCriteria=['Do not invent a date'])
t.ok('init')"""
        self.migrate("""t.accept(); t.close()
sys.path.insert(0, str(Path.cwd().parent / 'scripts'))
import run
with run.Lock(t.workspace):
    prior = run.Run(t.workspace)
    for check in checks:
        prior.rows[check['name']] = {**prior.rows['review'], 'name': check['name']}
    row = prior.rows['old-17']
    last, = row['history']
    row.update(attempts=2, history=[{**last, 'handoffPath': 'handoffs/old-17.1.md'}, {**last, 'attempt': 2}])
    prior.save()
t.ok('review-decisions', '--impact', 'All sources reviewed', '--area', 'R1', 'settled', 'No reliable date')
t.ok('report')""", start)
        self.archived.update(self.handles())
        self.observe()
        self.ok("sync", "--watchdog")
        out = self.ok("next")
        self.assertTrue(out["watchdog"])
        self.assertFalse(out["goalAccepted"] or out["goalWide"]["accepted"])
        self.assertEqual(out["actions"], [])
        gate, = out["gates"]
        self.assertEqual((gate["kind"], gate["count"]), ("legacy-coverage", 95))
        self.assertEqual(out["acceptance"]["blockers"], [gate["what"]])
        verdict = test_continuation.Checkpoint.check(self)
        self.assertEqual((verdict["verdict"], verdict["canEndTurn"]), ("blocked", True))
        self.assertIn("95", verdict["blocked"]["condition"])
        self.assertFalse(test_continuation.Watchdog.wakes(self))

        (self.workspace / "handoffs/old-17.1.md").write_text("## Verification\nverifier-failed\n")
        verdict = test_continuation.Checkpoint.check(self, safe=False)
        self.assertFalse(verdict["canEndTurn"])
        self.assertEqual(verdict["gates"][0]["count"], 95)
        action, = verdict["refusals"]
        self.assertEqual((action["type"], action["subject"]), ("legacy-review", "old-17@1"))
        self.assertTrue(test_continuation.Watchdog.wakes(self))

    def test_one_uncovered_attempt_has_one_gate_until_covered(self):
        self.migrate("t.enter(); t.observe(); t.attempt('dates')")
        self.observe()
        for _ in range(2):
            out = self.ok("next")
            self.assertEqual(out["quality"]["legacyReviews"], ["dates@1"])
            self.assertEqual([g["count"] for g in out["gates"] if g["kind"] == "legacy-coverage"], [1])
            self.assertFalse(any(a["type"] == "legacy-review" for a in out["actions"]))
            self.assertEqual(self.verdict()["verdict"], "continue")  # the independent review can still launch
        self.attempt("review")
        self.check("--result-file", self.root / "first-dates-handoff.md")
        self.assertEqual(self.ok("next")["quality"]["legacyReviews"], [])

    def test_later_independent_review_of_the_same_contribution_covers_the_earlier_review(self):
        start = """t.use('first')
t.plan(t.research, t.review, {**t.review, 'name': 'audit'}, rootSlug='first', repoUrl=None,
       baseBranch=None, acceptanceCriteria=['Do not invent a date'])
t.ok('init')"""
        self.migrate("""t.accept()
t.attempt('audit')
t.check('--result-file', t.root / 'first-dates-handoff.md')
""", start)
        self.observe()
        out = self.ok("next")
        self.assertEqual(out["delivery"], "open")
        self.assertCountEqual(out["quality"]["legacy"], ["dates@1", "review@1", "audit@1"])
        self.assertEqual(out["quality"]["legacyReviews"], [])
        self.assertTrue(out["quality"]["allCovered"])

    def test_importing_a_prose_failure_once_preserves_the_original_and_replaces_its_review(self):
        self.migrate(r"""t.enter(); t.observe(); t.attempt('dates')
brief = t.root / 'review.md'
brief.write_text(t.quality('brief', '--task', 'review').stdout)
t.ok('reserve', '--task', 'review')
t.ok('dispatch', '--task', 'review', '--handle-id', 'reviewer', '--brief', brief, '--route', 'transfer', '--collect', 'wait')
t.observe()
path = t.root / 'old.md'
path.write_text('## Verification\nverifier-failed\n## Target\ndates\n## Findings\nR1: invented month\n')
t.ok('complete', '--task', 'review', '--result', 'finished', '--handoff', path, '--attempt', 1, '--handle-id', 'reviewer')
""")
        self.observe()
        source = self.workspace / self.row("review")["handoffPath"]
        self.assertEqual(self.ok("next")["quality"]["legacyReviews"].count("review@1"), 1)
        self.assertEqual([a["subject"] for a in self.verdict()["refusals"] if a["type"] == "legacy-review"], ["review@1"])
        path = self.root / "first-dates-handoff.md"
        report = {**DEFECT, "claim": "Invented month", "evidence": "R1 in the original review",
                  "result": {"kind": "file", "path": str(path), "digest": hashlib.sha256(path.read_bytes()).hexdigest()}}
        for _ in range(2):
            self.quality("report", "--source", "review@1", "--findings", json.dumps([report])).check_returncode()
        quality = self.ok("next")["quality"]
        self.assertEqual(quality["legacyReviews"], ["dates@1"])
        self.assertEqual(quality["findingBlockers"], ["review@1:failure"])
        self.assertEqual(source.read_bytes(), (self.root / "old.md").read_bytes())

    def test_open_goal_reviews_a_known_failure_once_instead_of_rechecking_every_contributor(self):
        self.migrate("""t.accept()
path = t.root / 'first-dates-handoff.md'
t.quality('check', '--criterion', 'R1', '--reviewer', t.handles()[-1], '--outcome', 'fail',
          '--expected', 'no invention', '--observed', 'invented month', '--method', 'compare',
          '--result-file', path).check_returncode()
""")
        self.observe()
        for _ in range(2):
            out = self.ok("next")
            self.assertEqual(out["delivery"], "open")
            self.assertEqual(out["quality"]["gaps"], {"R1": "fail"})
            self.assertEqual(out["quality"]["legacyReviews"], [])
            self.assertEqual(out["quality"]["findingBlockers"], ["Q2:failure"])
        (self.root / "first-dates-handoff.md").write_text("changed after the check")
        quality = self.ok("next")["quality"]
        self.assertIn("stale", quality["gaps"]["R1"])
        self.assertCountEqual(quality["legacyReviews"], ["dates@1", "review@1"])
        self.assertEqual(quality["findingBlockers"], ["Q2:failure"])

    def test_an_old_run_check_keeps_its_limits_and_rechecks_a_later_linked_answer(self):
        self.migrate("""from test_continuation import Checkpoint
from test_run import FIELDS
t.ledger = t.root / '.nthplusio-skills/decisions.json'
Checkpoint.decide(t, 'add', '--question', 'Which time zone?', *FIELDS, '--block', 'first/dates')
Checkpoint.decide(t, 'shown', 'D1', '--where', 'question')
Checkpoint.decide(t, 'answer', 'D1', '--source', 'owner', '--where', 'answer', '--ruling', 'Use UTC')
Checkpoint.decide(t, 'consequence', 'D1', '--kind', 'none', '--what', 'The sources already use UTC')
t.accept()
""")
        self.observe()
        self.assertTrue(self.ok("next")["quality"]["allCovered"])
        self.link_answer("D1", purpose="design")
        original = self.host_file.read_bytes()
        self.original("answer", "ruling", "Use local time", revision="v2", purpose="design")
        self.assertIn("D1", self.ok("next")["quality"]["gaps"]["R1"])
        self.host_file.write_bytes(original)
        self.assertTrue(self.ok("next")["quality"]["allCovered"])

    def test_an_old_rerun_without_the_citation_still_depends_on_the_original_answer(self):
        self.migrate("""from test_continuation import Checkpoint
t.ledger = t.root / '.nthplusio-skills/decisions.json'
Checkpoint.decide(t, 'import', '--kind', 'ask', '--question', 'Which time zone?', '--where', 'choice',
                  '--ruling', 'Use UTC', '--at', '2026-01-01T10:00:00+00:00')
Checkpoint.decide(t, 'consequence', 'D1', '--kind', 'none', '--what', 'Both sources already use UTC')
path = t.root / 'first-dates-handoff.md'
t.accept('--result-file', path, '--decision', 'D1')
path.write_text(path.read_text() + 'More evidence.')
t.attempt('review')
t.check('--result-file', path)
""")
        self.observe()
        self.assertTrue(self.ok("next")["quality"]["allCovered"])
        self.link_answer("D1", purpose="design")
        original = self.host_file.read_bytes()
        self.original("choice", "ruling", "Use local time", revision="v2", purpose="design")
        self.assertIn("D1", self.ok("next")["quality"]["gaps"]["R1"])
        self.host_file.write_bytes(original)
        self.assertTrue(self.ok("next")["quality"]["allCovered"])

        from test_continuation import Checkpoint
        self.ledger = self.root / ".nthplusio-skills/decisions.json"
        Checkpoint.decide(self, "import", "--kind", "ask", "--question", "Which time zone?", "--where", "new",
                          "--ruling", "Use local time", "--at", "2026-01-02T10:00:00+00:00")
        Checkpoint.decide(self, "supersede", "D1", "--by", "D2")
        self.assertFalse(self.ok("next")["quality"]["allCovered"])
        self.link_answer("D2", purpose="design")
        self.assertFalse(self.ok("next")["quality"]["allCovered"])
        self.check("--result-file", self.root / "first-dates-handoff.md")
        self.assertTrue(self.ok("next")["quality"]["allCovered"])

    def test_an_old_failed_check_survives_an_old_passing_rerun(self):
        self.migrate("""t.accept()
path = t.root / 'first-dates-handoff.md'
failed = t.quality('check', '--criterion', 'R1', '--reviewer', t.handles()[-1], '--outcome', 'fail',
                   '--expected', 'no invention', '--observed', 'invented month', '--method', 'compare', '--result-file', path)
failed.check_returncode()
t.check('--result-file', path)
""")
        self.observe()
        out = self.ok("next")
        self.assertFalse(out["goalAccepted"])
        self.assertEqual(out["quality"]["legacyReviews"], [])
        self.assertEqual(out["quality"]["findingBlockers"], ["Q2:failure"])
        self.assertEqual(out["quality"]["findings"]["Q2:failure"]["report"]["evidence"], "invented month")
