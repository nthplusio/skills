"""Candidate evidence and the worker-side handoff commands. Run with
python3 -B -m unittest discover -s <this directory> -v. Every example is synthetic."""

import json
import subprocess
import sys
import unittest

import test_run as base

task, BRIEF = base.task, base.BRIEF


def without_paths(name):
    """A worker that investigates: it may change no files."""
    investigation = task(name)
    del investigation["pathsAllowed"]
    return investigation


class Candidate(base.Repository):
    """A final check is bound to the commit it was sent to check."""

    def head(self):
        return self.git("rev-parse", "HEAD")

    def to_final(self):
        """a changed a file in the shared checkout and was committed there; the final check waits."""
        self.start(task("a"), task("final", "verifier", dependsOn=["a"]))
        self.dispatch("a", "--route", "shared")
        self.write("packages/a/new.py")
        self.commit("a's work")
        self.finish("a", "## Status\nsuccess\n")
        self.integrate("a")

    def send_final(self, commit=None, *extra):
        commit = commit or self.head()
        brief = self.brief("final", text=BRIEF + f"The integration candidate is {commit}.\n")
        return self.dispatch("final", "--brief", str(brief), *extra)

    def verdict(self, commit, label="unit-test-verified"):
        return f"## Verification\n{label}\n\n## Target\n`main` at `{commit}`\n"

    def move_head(self, path="packages/a/more.py"):
        self.write(path)
        return self.commit("the lead's later commit")

    def test_a_pass_covers_the_candidate_it_checked_and_no_other(self):
        self.to_final()
        candidate = self.head()
        self.assertEqual(self.send_final()["candidate"], candidate)
        self.finish("final", self.verdict(candidate))
        found = self.ok("next")
        self.assertEqual((found["allPassed"], found["settled"]), (True, True))
        self.assertEqual((found["acceptance"]["state"], found["acceptance"]["release"]), ("accepted", True))
        self.assertEqual(found["acceptance"]["candidate"]["commit"], candidate)

        later = self.move_head()  # the changed head: the old pass is for a commit that is no longer the result
        found = self.ok("next")
        self.assertEqual((found["allPassed"], found["settled"], found["launchable"]), (False, False, ["final"]))
        self.assertIn(f"moved from the candidate {candidate[:12]} to {later[:12]}", found["retry"][0]["reason"])
        self.assertFalse(found["acceptance"]["release"])
        self.assertIn("no longer covers the candidate", found["acceptance"]["blockers"][0])
        self.assertIn("packages/a/more.py", found["acceptance"]["blockers"][0])

        self.send_final(later)
        self.finish("final", self.verdict(later))
        found = self.ok("next")
        self.assertEqual((found["allPassed"], found["acceptance"]["release"]), (True, True))
        self.assertEqual(found["acceptance"]["candidate"]["commit"], later)

    def test_a_handoff_that_names_an_old_head_does_not_pass(self):
        self.to_final()
        old = self.head()
        later = self.move_head()
        self.send_final(later)
        done = self.finish("final", self.verdict(old))
        self.assertTrue(any(f"names {old[:12]} under ## Target, not the candidate {later}" in line
                            for line in done["advice"]), done["advice"])
        found = self.ok("next")
        self.assertEqual((found["allPassed"], found["acceptance"]["release"]), (False, False))
        self.assertIn(f"its handoff names {old[:12]}, not the candidate {later[:12]}", found["retry"][0]["reason"])

    def test_a_brief_that_does_not_name_the_candidate_is_refused(self):
        self.to_final()
        said = self.refused("dispatch", "--task", "final", "--handle-id", "T-final")  # the default brief names none
        self.assertIn("does not name the integration candidate", said)
        self.assertEqual(self.row("final")["attempts"], 0)
        self.send_final()
        self.assertEqual(self.row("final")["attempts"], 1)

    def test_a_pass_that_names_no_commit_is_unreadable_and_is_resent_not_relaunched(self):
        self.to_final()
        self.send_final()
        done = self.finish("final", "## Verification\nunit-test-verified\n")
        self.assertIsNone(done["resultStatus"])
        self.assertIn("names no commit", done["advice"][0])
        found = self.ok("next")
        self.assertEqual((found["launches"]["used"], found["launchable"], found["settled"]), (2, [], False))
        self.assertEqual([item["task"] for item in found["awaitingResend"]], ["final"])
        self.finish("final", self.verdict(self.head()))
        self.assertEqual(self.ok("next")["launches"]["used"], 2)
        self.assertTrue(self.ok("next")["acceptance"]["release"])

    def test_a_candidate_must_hold_the_work_recorded_as_integrated(self):
        self.start(task("a"), task("final", "verifier", dependsOn=["a"]))
        self.dispatch("a")
        old = self.branch("orch/demo/a", self.second, "packages/a/new.py")
        self.finish("a", "## Status\nsuccess\n## Branch\norch/demo/a\n")
        self.git("merge", "--no-ff", "-q", "-m", "merge a", "orch/demo/a")
        self.ok("integrate", "--task", "a", "--commit", "main", "--ref", "orch/demo/a")
        self.git("branch", "before-a", self.second)
        brief = self.brief("final", text=BRIEF + f"Candidate {self.second}\n")
        said = self.refused("dispatch", "--task", "final", "--handle-id", "T-final", "--brief", str(brief),
                            "--candidate-ref", "before-a")
        self.assertIn("does not contain the integration commit of a", said)
        self.assertNotEqual(old, self.second)
        self.send_final()  # HEAD is the merge
        self.assertEqual(self.row("final")["status"], "running")

    def test_an_edit_made_in_place_after_the_check_was_sent_is_seen(self):
        self.start(task("a"), task("final", "verifier", dependsOn=["a"]))
        self.dispatch("a", "--route", "shared")
        self.write("packages/a/new.py", "one\n")  # uncommitted work in the shared checkout
        self.finish("a", "## Status\nsuccess\n")
        self.integrate("a")
        self.send_final()
        self.finish("final", self.verdict(self.head()))
        self.assertTrue(self.ok("next")["acceptance"]["release"])
        self.write("packages/a/new.py", "two\n")
        found = self.ok("next")
        self.assertEqual(found["acceptance"]["release"], False)
        self.assertIn("edited in the checkout after the check", found["retry"][0]["reason"])

    def test_a_change_to_the_runs_own_records_does_not_move_the_candidate(self):
        self.to_final()
        self.send_final()
        self.finish("final", self.verdict(self.head()))
        self.ok("note", "--message", "a note changes state.json and nothing else")
        self.assertTrue(self.ok("next")["acceptance"]["release"])

    def test_a_legacy_pass_without_a_candidate_needs_a_fresh_check(self):
        self.to_final()
        self.send_final()
        self.finish("final", self.verdict(self.head()))
        self.edit_state(lambda s: [r.pop("evidence") for r in s["tasks"] if r["name"] == "final"])
        self.move_head()  # nothing records which commit the old check covered
        found = self.ok("next")
        self.assertEqual((found["allPassed"], found["acceptance"]["release"]), (False, False))
        self.assertTrue(found["acceptance"]["legacyFinalCheck"])

    def test_the_report_says_when_a_pass_is_stale(self):  # mid-run
        self.to_final()
        self.send_final()
        self.finish("final", self.verdict(self.head()))
        self.move_head()
        self.ok("report")
        text = (self.workspace / "report.md").read_text()
        self.assertIn("the final check final passed but no longer counts", text)
        self.assertIn("packages/a/more.py", text)


class Acceptance(base.Workspace):
    """Every task passing is not the same as a result that may be released."""

    def test_investigations_that_all_passed_have_findings_and_nothing_to_release(self):
        self.start(without_paths("look"), without_paths("measure"))
        for name in ("look", "measure"):
            self.dispatch(name)
            self.finish(name, "## Status\nsuccess\n")
        found = self.ok("next")
        self.assertEqual((found["settled"], found["allPassed"]), (True, True))
        self.assertEqual((found["acceptance"]["state"], found["acceptance"]["release"]), ("investigated", False))
        self.assertTrue(any("an investigation" in step for step in found["doNow"]), found["doNow"])

    def test_changed_files_with_no_final_check_are_not_accepted(self):
        self.start(task("a"))
        self.dispatch("a")
        self.finish("a")
        found = self.ok("next")
        self.assertEqual(found["acceptance"]["state"], "not-accepted")
        self.assertIn("a passed but is not integrated", found["acceptance"]["blockers"])
        self.assertIn("no final check covers the integrated result", found["acceptance"]["blockers"])
        self.integrate("a")
        self.assertEqual(self.ok("next")["acceptance"]["blockers"], ["no final check covers the integrated result"])

    def test_a_settled_run_that_is_not_accepted_is_reported_as_not_released(self):
        self.start(task("a"))
        self.dispatch("a")
        self.finish("a")
        self.integrate("a")
        found = self.ok("next")
        self.assertTrue(found["settled"])
        self.assertTrue(any("not accepted for release" in step for step in found["doNow"]), found["doNow"])
        self.ok("report")
        self.assertIn("Release acceptance: not-accepted (no final check covers the integrated result)",
                      (self.workspace / "report.md").read_text())


class Resend(base.Workspace):
    """A handoff the recorder cannot read is fixed and resent. It costs no launch."""

    def malformed(self):
        self.start(task("a"))
        self.dispatch("a")
        self.finish("a", "## Status\nsuccess | partial | blocked\n## Verification\nunit-test-verified\n")

    def test_a_malformed_handoff_waits_for_a_resend_and_uses_no_launch(self):
        self.malformed()
        found = self.ok("next")
        self.assertEqual((found["launches"]["used"], found["launchable"], found["retry"], found["settled"]),
                         (1, [], [], False))
        self.assertEqual([item["task"] for item in found["awaitingResend"]], ["a"])
        self.assertTrue(any("cannot be read" in step and "no launch" in step for step in found["doNow"]))
        self.assertIn("can resend it without a launch", self.refused("dispatch", "--task", "a", "--handle-id", "T-a2"))
        self.assertEqual(self.ok("next")["toClose"], [])  # its agent is still needed to resend

    def test_a_second_malformed_resend_still_uses_no_launch(self):
        self.malformed()
        self.finish("a", "## Status\nsuccess | blocked\n")
        found = self.ok("next")
        self.assertEqual((found["launches"]["used"], self.row("a")["attempts"]), (1, 1))
        self.assertEqual([item["task"] for item in found["awaitingResend"]], ["a"])

    def test_the_corrected_handoff_is_the_same_attempt(self):
        self.malformed()
        done = self.finish("a", base.PASS)
        self.assertEqual((done["resultStatus"], done["verification"]), ("success", "unit-test-verified"))
        found = self.ok("next")
        self.assertEqual((found["launches"]["used"], found["awaitingResend"], found["toIntegrate"]), (1, [], ["a"]))
        self.assertEqual(self.row("a")["attempts"], 1)
        self.assertTrue((self.workspace / "handoffs" / "a.1.md").exists())
        self.assertTrue((self.workspace / "handoffs" / "a.1.2.md").exists())

    def test_when_its_agent_is_gone_the_task_ends_as_an_error_and_a_retry_takes_a_launch(self):
        self.malformed()
        done = self.ok("complete", "--task", "a", "--result", "error")
        self.assertEqual(done["status"], "error")
        found = self.ok("next")
        self.assertEqual((found["awaitingResend"], found["launchable"], found["launches"]["used"]), ([], ["a"], 1))
        self.dispatch("a")
        self.assertEqual(self.ok("next")["launches"]["used"], 2)

    def test_a_malformed_check_of_another_task_waits_for_a_resend_too(self):
        self.start(task("a"), task("check", "verifier", verifies="a"))
        self.dispatch("a")
        self.finish("a")
        self.dispatch("check")
        self.finish("check", "## Verification\nlive-ui-verified | unit-test-verified\n")
        found = self.ok("next")
        self.assertEqual(([item["task"] for item in found["awaitingResend"]], found["launches"]["used"]), (["check"], 2))
        self.assertEqual(found["launchable"], [])


class HandoffCommands(base.Workspace):
    """What a worker runs before it sends its final message."""

    def cli(self, *args):
        self.last = subprocess.run([sys.executable, "-B", str(base.SCRIPT), "handoff", *map(str, args)],
                                   capture_output=True, text=True, env=self.env)
        return self.last

    def test_check_names_each_reason_the_recorder_would_refuse(self):
        bad = self.root / "bad.md"
        bad.write_text("## Status\nsuccess | partial | blocked\n## Verification\nunit-test-verified\n")
        done = self.cli("check", bad)
        self.assertEqual(done.returncode, 1)
        report = json.loads(done.stdout)
        self.assertFalse(report["ok"])
        self.assertTrue(any("template line" in item for item in report["problems"]), report)
        self.assertTrue(any("## Branch" in item for item in report["problems"]), report)
        self.assertTrue(done.stderr.startswith("error: "), done.stderr)
        self.assertNotIn("rules", report)  # it belongs to no run

    def test_a_handoff_it_written_is_read_by_the_recorder_as_written(self):
        out = self.root / "good.md"
        self.assertEqual(self.cli("write", "--out", out, "--status", "success", "--branch", "fix", "--commit",
                                  "3f2a9c1", "--not-pushed", "--verification", "unit-test-verified", "--did",
                                  "changed run.py", "--findings", "[]").returncode, 0, self.last.stderr)
        self.assertEqual(self.cli("check", out).returncode, 0, self.last.stderr)
        self.start(task("a"))
        self.dispatch("a")
        done = self.finish("a", out.read_text())
        self.assertEqual((done["resultStatus"], self.row("a")["headCommit"], self.row("a")["branch"]),
                         ("success", "3f2a9c1", "fix"))

    def test_write_needs_a_branch_a_status_and_something_done(self):
        out = self.root / "none.md"
        self.assertEqual(self.cli("write", "--out", out, "--status", "success", "--verification",
                                  "unit-test-verified", "--did", "x").returncode, 1)
        self.assertFalse(out.exists())
        self.assertEqual(self.cli("write", "--out", out, "--status", "success | partial", "--no-branch",
                                  "--verification", "unit-test-verified", "--did", "x").returncode, 2)

    def test_a_final_checks_handoff_must_name_the_candidate_the_brief_gave(self):
        candidate, old = "a" * 40, "b" * 40
        out = self.root / "final.md"
        said = self.cli("write", "--out", out, "--verifier", "--target", "main", "--at", old, "--candidate",
                        candidate, "--verification", "unit-test-verified", "--ran", "pytest -> 12 passed",
                        "--finding", "criteria met", "--findings", "[]")
        self.assertEqual(said.returncode, 1)
        self.assertIn(f"names commit {old}, not the candidate {candidate}", said.stderr)
        self.assertFalse(out.exists())
        self.assertEqual(self.cli("write", "--out", out, "--verifier", "--target", "main", "--at", candidate,
                                  "--candidate", candidate, "--verification", "unit-test-verified", "--ran",
                                  "pytest -> 12 passed", "--finding", "criteria met", "--findings", "[]").returncode, 0, self.last.stderr)
        self.assertEqual(self.cli("check", out, "--verifier", "--candidate", candidate).returncode, 0)
        out.write_text(out.read_text().replace(candidate, old))
        self.assertEqual(self.cli("check", out, "--verifier", "--candidate", candidate).returncode, 1)
        self.assertEqual(self.cli("check", out, "--verifier").returncode, 0)  # no candidate given, none enforced

    def test_a_verifier_check_without_a_candidate_still_names_its_target_task(self):
        out = self.root / "check.md"
        out.write_text("## Verification\nlive-ui-verified\n\n## Target\n`other` at `orch/demo/other`\n")
        self.assertEqual(self.cli("check", out, "--verifier", "--target", "a").returncode, 1)
        self.assertIn("names `other`, but this verifier checks a", self.last.stderr)


if __name__ == "__main__":
    unittest.main()
