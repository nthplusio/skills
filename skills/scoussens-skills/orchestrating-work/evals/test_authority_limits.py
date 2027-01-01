"""Where the owner's kickoff answers stop: one named branch of this run, commits the run recorded, a check that names a
commit, CI results for the head, and nothing the owner did not answer."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

import test_grant_by_letter
import test_intake
import test_kickoff_authority as authority
from test_kickoff_authority import ALLOWS, INTO, STACKS, TOP, task
from test_lifecycle import OWNER
from test_run import BRIEF, SCRIPT, ago, filed
import kickoff  # test_run puts the skill's scripts on the path
import quality
import stack

S4 = [text for text, _ in kickoff.PUBLISH]


class PushTarget(authority.Effects):
    def setUp(self):
        super().setUp()
        self.start(task("a"), authority=ALLOWS, baseBranch="develop", prBase="release/next")

    def test_only_one_named_branch_of_this_run_is_covered(self):
        self.git("tag", "v1.0")
        self.git("push", "-q", "origin", "main:refs/heads/someone/else", "main:refs/tags/v2.0", "main:refs/heads/orch/demo/a")
        for target in ("@", "HEAD", "head", "--all", "--mirror", "--force", "--delete", ".", "v1.0", "v2.0", "tags/v3", "work/",
                       "heads/work", "refs/heads/origin/work", "a..b", "Main", "origin/MAIN", "Develop", "release/Next",
                       "someone/else", "origin/someone/else", "Someone/Else", "orch/demo/A"):
            with self.subTest(target):
                self.assertRegex(self.denied("push", target), "takes the owner's grant")
        # A branch the plan gives a task, a new branch, and that branch once this run pushed it.
        for target in ("orch/demo/a", "origin/work", "refs/heads/work2"):
            with self.subTest(target):
                self.effect("push", target)
        self.pushed("work3", self.second)
        self.effect("push", "refs/heads/work3")

    def test_a_push_waits_until_the_remote_says_which_branch_is_its_default(self):
        self.effect("push", "work")
        self.git("remote", "set-url", "origin", self.remote + "-gone")
        self.assertIn("which branch is its default", self.denied("push", "other"))
        self.git("remote", "set-url", "origin", self.remote)
        self.git("remote", "rename", "origin", "one")
        self.git("remote", "add", "two", self.remote)
        self.assertIn("which branch is its default", self.denied("push", "other"))
        self.effect("push", "one/other")
        self.assertIn("default branch", self.denied("push", "two/main"))

    def test_a_remote_with_no_branch_yet_names_no_default_so_the_push_waits(self):
        self.git("init", "--bare", "-q", self.remote + "/empty")
        self.git("remote", "set-url", "origin", self.remote + "/empty")
        self.assertIn("which branch is its default", self.denied("push", "work"))


class PushCommits(authority.Stack):
    def test_a_push_brings_only_recorded_work(self):
        self.git("checkout", "-q", "-b", "lead", "main")
        self.git("merge", "-q", "--no-ff", "-m", "by hand", TOP)
        by_hand = self.git("rev-parse", "HEAD")
        for target in (INTO, "orch/demo/new"):
            why = self.denied("push", target, "--commit", by_hand)
            for way in ("integrate", "--intend merge", "grant"):
                self.assertIn(way, why)
        self.assertIn("full commit", self.effect("push", INTO, "--commit", by_hand[:12], call=self.refused))
        self.check()
        self.integrate("a", "--commit", by_hand, "--ref", TOP)
        self.pushed(INTO, by_hand)
        # The lead's own late commit, and a merge that slips a file in, are not task work.
        self.write("packages/a/late.py")
        late = self.commit("late")
        self.assertIn(late[:12], self.denied("push", INTO, "--commit", late))

    def test_an_intent_without_a_commit_says_what_is_missing(self):
        done = self.refused("effect", "--intend", "push", "--target", "orch/demo/new", *self.write_args())
        self.assertIn("--commit", done)

    def test_the_runs_own_plan_record_goes_along_and_nothing_beside_it(self):
        plan = "docs/plans/demo.md"
        self.write(plan, "the plan\n")
        self.git("checkout", "-q", "-b", "lead", "main")
        record = self.commit("docs: plan", plan)
        self.pushed(INTO, record)
        self.write(plan, "the plan, later\n")
        self.write("packages/a/beside.py")
        mixed = self.commit("docs: plan and more", plan, "packages/a/beside.py")
        self.assertIn(mixed[:12], self.denied("push", INTO, "--commit", mixed))

    def test_a_push_does_not_move_another_tasks_branch_to_work_that_is_not_that_tasks(self):
        self.tasks = [task("a"), task("b", dependsOn=["a"]), task("final", "verifier", dependsOn=["a", "b"])]
        self.plan(*self.tasks, authority=STACKS)
        self.ok("sync", seen=False)
        self.record("a")
        self.dispatch("b", "--handle-kind", "thread", "--route", "push", "--start-commit", self.tip)
        tip = self.branch("orch/demo/b", self.tip, "packages/b/new.py")
        self.finish("b", authority.PASS.replace("feature/actual", "orch/demo/b"))
        self.record("b", tip)
        # A task's own branch, with what it is stacked on, and integration before the final check stay pushes.
        self.pushed("orch/demo/b", tip)
        self.pushed(INTO, tip)
        for target in (TOP, f"origin/{TOP}", f"refs/heads/{TOP}", "orch/demo/final"):
            with self.subTest(target):
                why = self.denied("push", target, "--commit", tip)
                self.assertIn("is a merge", why)
                self.assertIn("--ci-passed", why)
        # Recording the same commit as a's work too does not make it so.
        self.integrate("a", "--commit", tip, "--ref", TOP)
        self.assertIn("is a merge", self.denied("push", TOP, "--commit", tip))
        self.plan(*self.tasks, authority=ALLOWS)
        self.ok("sync", seen=False)
        self.assertIn("mergeStack is not true", self.denied("push", TOP, "--commit", tip))
        self.rule("mine", "push", TOP)
        self.assertTrue(self.effect("push", TOP, "--commit", tip)["operation"]["grant"])

    def test_what_integrate_records_for_a_task_does_not_make_other_work_that_tasks(self):
        self.tasks = [task("a"), task("b", dependsOn=["a"])]
        self.plan(*self.tasks, authority=STACKS)
        self.ok("sync", seen=False)
        self.record("a")

        def recorded_for_a(name, commit):
            self.integrate("a", "--commit", commit, "--ref", TOP)
            for target in (TOP, f"origin/{TOP}", f"refs/heads/{TOP}"):
                with self.subTest(name, target=target):
                    why = self.denied("push", target, "--commit", commit)
                    self.assertIn("is a merge", why)
                    self.assertIn("--intend merge", why)
        other = self.work("b", self.tip)
        recorded_for_a("another task's head, recorded for nobody else", other)
        self.git("checkout", "-q", "-b", "squash", self.tip)
        self.git("merge", "-q", "--squash", "orch/demo/b")
        self.write("deploy/everything.env")
        squash = self.commit("squashed", "packages", "deploy")
        recorded_for_a("a squash of it with a file no task owns", squash)
        self.record("b", other)
        self.git("checkout", "-q", "-b", "again", self.tip)
        self.git("merge", "-q", "--squash", "orch/demo/b")
        again = self.commit("the same change once more")
        recorded_for_a("its change committed again", again)
        # The same commits on a branch of the run are integration, and a's own head is still a's.
        self.pushed(INTO, again)
        self.pushed(TOP, self.tip)

    def test_a_branch_its_worker_did_not_push_goes_out_as_handed_off(self):
        self.tasks = [task("a"), task("b"), task("c")]
        self.plan(*self.tasks, authority=STACKS)
        self.ok("sync", seen=False)
        for name, at in (("b", False), ("c", True)):
            self.dispatch(name, "--handle-kind", "thread", "--route", "push", "--start-commit", self.second)
            branch = f"orch/demo/{name}"
            tip = self.branch(branch, self.second, f"packages/{name}/new.py")
            self.finish(name, authority.PASS.replace("`feature/actual`", f"`{branch}`" + (f" at `{tip}`" if at else "")))
            self.record(name, tip)
            self.pushed(branch, tip)


class MergeProof(authority.Stack):
    def final(self, name, branch, commit):
        """A check of recorded work, which lists it in dependsOn."""
        brief = self.brief(name, text=BRIEF + f"The integration candidate is {commit}.\n")
        self.dispatch(name, "--handle-kind", "thread", "--brief", str(brief), "--candidate-ref", commit)
        self.finish(name, f"## Verification\nunit-test-verified\n## Target\n`{branch}` at `{commit}`\n")

    def test_every_commit_a_merge_brings_is_inside_a_commit_a_check_named_in_full(self):
        self.check()
        self.record()
        self.git("checkout", "-q", "-b", "side", "main")
        self.write("packages/b/side.py")
        self.commit("side")
        self.git("checkout", "-q", TOP)
        self.git("merge", "-q", "--no-ff", "--no-commit", "side")
        self.write("packages/a/slipped.py")
        head = self.commit("a merge that adds a file")
        # What the other side brought is on the target already, so the merge commit alone is new.
        self.git("push", "-q", "origin", TOP, f"side:refs/heads/{INTO}")
        why = self.held(commit=head)
        self.assertIn(head[:12], why)
        self.assertIn("check", why)
        self.tasks.append(task("check-head", "verifier", dependsOn=["a"]))
        self.plan(*self.tasks, authority=STACKS)
        self.ok("sync", seen=False)
        self.final("check-head", TOP, head)
        self.merge(commit=head)

    def test_a_check_that_names_no_full_commit_covers_nothing(self):
        self.check()
        self.record()
        path = self.workspace / self.row("check")["handoffPath"]
        named = path.read_text()
        for at in ("", f" at `{TOP}`", f" at `{self.tip[:12]}`"):
            with self.subTest(at):
                path.write_text(named.replace(f" at `{self.tip}`", at))
                self.assertIn("no passed independent check", self.held())
        path.write_text(named)
        self.merge()

    def test_the_verifier_brief_asks_for_the_full_commit(self):
        self.assertIn("`<task name>` at `<full commit>`", quality.VERIFIER_HANDOFF)

    def test_ci_evidence_shows_the_head_with_every_check_passed(self):
        self.check()
        self.record()
        good = json.loads(self.ci())
        bad = ("", "failed", "trust me", "https://ci.example.org/runs/1", "[]", "7", self.ci(commit=self.first),
               self.ci(commit=self.tip[:12]), self.ci(tests="failed"), self.ci(tests="passed", lint="running"),
               self.ci(tests=""), self.ci(tests=True), self.ci(tests=["passed"]), json.dumps({**good, "checks": {}}),
               json.dumps({**good, "checks": "passed"}), json.dumps({**good, "source": " "}),
               json.dumps({k: v for k, v in good.items() if k != "source"}),
               self.ci(tests="passed").replace('"tests"', '"tests": "failed", "tests"'))
        for ci in bad:
            with self.subTest(ci):
                self.assertIn('"checks"', self.held(ci=ci))
        self.assertEqual(self.merge()["operation"]["ci"], self.ci())

    def test_the_kickoff_answers_alone_carry_two_stacked_branches_to_a_merge(self):
        self.tasks = [task("a"), task("b", dependsOn=["a"]), task("check-a", "verifier", dependsOn=["a"]),
                      task("check-b", "verifier", dependsOn=["a", "b"])]
        self.plan(*self.tasks, authority=STACKS)
        self.ok("sync", seen=False)
        self.record("a")
        self.dispatch("b", "--handle-kind", "thread", "--route", "push", "--start-commit", self.tip)
        tip = self.branch("orch/demo/b", self.tip, "packages/b/new.py")
        self.finish("b", authority.PASS.replace("feature/actual", "orch/demo/b"))
        self.record("b", tip)
        self.pushed(TOP, self.tip)
        self.pushed("orch/demo/b", tip)
        self.settle(self.effect("open-pr", "orch/demo/b")["operation"]["id"])
        self.held(target=TOP, source="orch/demo/b", commit=tip)
        self.final("check-a", TOP, self.tip)
        self.final("check-b", "orch/demo/b", tip)
        # A link alone shows nothing about the head; the results for it do.
        self.assertIn('"checks"', self.held(target=TOP, source="orch/demo/b", commit=tip, ci="https://ci.example.org/runs/1"))
        op = self.merge(target=TOP, source="orch/demo/b", commit=tip)["operation"]
        self.assertTrue(self.ok("effect", "--check", op["id"], *self.write_args())["authorized"])
        self.git("push", "-q", "origin", f"{tip}:refs/heads/{TOP}")
        self.settle(op["id"])
        self.assertEqual({o["grant"] for o in self.lifecycle()["operations"]}, {None})
        self.assertEqual(self.lifecycle()["grants"], [])


class Recorded(authority.Stack):
    """integrate records a commit only when everything it brings is accounted for."""

    def onto(self, branch, ref):
        """A merge of ref into the lead's branch that keeps its commits."""
        self.git("checkout", "-q", branch)
        self.git("merge", "-q", "--no-ff", "-m", f"merge {ref}", ref)
        return self.git("rev-parse", "HEAD")

    def refused_for(self, commit, extra):
        why = self.refused("integrate", "--task", "a", "--commit", commit, "--ref", TOP)
        for part in (extra[:12], "as a task's work", "--intend merge", "grant"):
            self.assertIn(part, why)
        self.assertIsNone(self.row("a")["integration"])
        self.denied("push", INTO, "--commit", commit)

    def test_a_merge_that_holds_other_commits_is_not_recorded(self):
        self.check()
        self.git("checkout", "-q", "-b", "lead", "main")
        self.write("packages/a/beside.py")
        beside = self.commit("the lead's own")
        self.refused_for(self.onto("lead", TOP), beside)
        # Another task's branch counts only once integrate has recorded it, though its worker pushed it.
        other = self.work("b")
        self.git("checkout", "-q", "-B", "lead", "main")
        self.onto("lead", "orch/demo/b")
        merged = self.onto("lead", TOP)
        self.refused_for(merged, self.git("rev-parse", f"{merged}^1"))
        self.assertNotEqual(other, merged)

    def test_merges_on_top_of_recorded_work_the_plan_record_and_a_moved_base_are_recorded(self):
        self.tasks = [task("a"), task("b")]
        self.plan(*self.tasks, authority=STACKS)
        self.ok("sync", seen=False)
        self.git("checkout", "-q", "main")
        self.write("packages/moved.py")
        base = self.commit("the base moved on")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "-b", "lead", base)
        first = self.onto("lead", TOP)
        self.record("a", first)
        self.write("docs/plans/demo.md", "the plan\n")
        self.commit("docs: plan", "docs/plans/demo.md")
        self.git("checkout", "-q", "main")
        self.work("b")
        self.record("b", self.onto("lead", "orch/demo/b"))
        # A later check sends a back. The merge of its first attempt stays recorded work.
        self.plan(*self.tasks, task("check", "verifier", verifies="a"), authority=STACKS)
        self.ok("sync", seen=False)
        self.dispatch("check", "--handle-kind", "thread")
        self.finish("check", f"## Verification\nverifier-failed\n## Target\n`a` at `{self.tip}`\n")
        self.git("checkout", "-q", "-B", "lead", first)
        self.dispatch("a", "--handle-kind", "thread", "--route", "push", "--start-commit", self.tip)
        self.git("checkout", "-q", TOP)
        self.write("packages/a/fixed.py")
        self.tip = self.commit("fixed")
        self.finish("a", authority.PASS.replace("feature/actual", TOP))
        self.check()
        again = self.onto("lead", TOP)
        self.record("a", again)
        self.pushed(INTO, again)

    def test_work_a_pull_request_landed_is_recorded_and_pushed_once_the_remote_holds_it(self):
        self.check()
        self.git("checkout", "-q", "main")
        self.write("packages/a/beside.py")
        self.commit("the lead's own")
        self.write("packages/a/new.py")
        landed = self.commit("a, squashed")
        self.integrate("a", "--merged", landed)
        self.assertEqual(self.row("a")["integration"]["commit"], landed)
        # Only the local copy of main holds it so far, and what lies under it.
        self.denied("push", "orch/demo/next", "--commit", landed)
        self.git("push", "-q", "origin", "main")
        self.pushed("orch/demo/next", landed)


class Started(authority.Stack):
    """What lies at or under a task's starting commit is not that task's work."""

    def setUp(self):
        super().setUp()
        self.tasks = [task("a"), task("b"), task("c")]
        self.plan(*self.tasks, authority=STACKS)
        self.ok("sync", seen=False)
        self.git("checkout", "-q", "-b", "lead", "main")
        self.write("packages/c/beside.py")
        self.beside = self.commit("the lead's own")
        self.git("checkout", "-q", "main")
        self.tip = self.work("c", "lead")

    def test_a_commit_of_the_lead_under_the_start_is_recorded_by_name_first(self):
        why = self.refused("integrate", "--task", "c", "--commit", self.tip, "--ref", "orch/demo/c")
        for part in (self.beside[:12], "as a task's work", "--intend merge", "grant"):
            self.assertIn(part, why)
        self.assertIn(self.beside[:12], self.denied("push", INTO, "--commit", self.beside))
        self.denied("push", INTO, "--commit", self.tip)
        self.integrate("c", "--commit", self.beside, "--ref", self.beside)
        self.record("c", self.tip)
        self.pushed(INTO, self.tip)

    def test_a_start_on_the_plans_base_needs_no_default_branch_on_the_remote(self):
        self.git("--git-dir", self.remote, "symbolic-ref", "HEAD", "refs/heads/missing")
        tip = self.work("b", "main")
        self.record("b", tip)
        self.assertIn("does not say which branch is its default", self.denied("push", INTO, "--commit", tip))
        self.assertIn(self.beside[:12], self.refused("integrate", "--task", "c", "--commit", self.tip, "--ref", "orch/demo/c"))

    def test_recording_needs_no_remote_and_a_push_does(self):
        tip = self.work("b", "main")
        self.git("remote", "set-url", "origin", self.remote + "-gone")
        self.record("b", tip)
        self.assertIn(self.beside[:12], self.refused("integrate", "--task", "c", "--commit", self.tip, "--ref", "orch/demo/c"))
        self.assertIn("which branch is its default", self.denied("push", INTO, "--commit", tip))
        self.git("remote", "set-url", "origin", self.remote)
        self.pushed(INTO, tip)

    def test_a_retry_keeps_the_commits_of_the_attempt_it_starts_from(self):
        self.work("b", "main")
        self.git("checkout", "-q", "orch/demo/b")
        self.write("packages/b/second.py")
        self.tip = self.commit("the first attempt's second commit")
        self.git("checkout", "-q", "main")
        self.record("b", self.tip)
        self.plan(*self.tasks, task("check", "verifier", verifies="b"), authority=STACKS)
        self.ok("sync", seen=False)
        self.dispatch("check", "--handle-kind", "thread")
        self.finish("check", f"## Verification\nverifier-failed\n## Target\n`b` at `{self.tip}`\n")
        self.dispatch("b", "--handle-kind", "thread", "--route", "push", "--start-commit", self.tip)
        self.git("checkout", "-q", "orch/demo/b")
        self.write("packages/b/fixed.py")
        self.tip = self.commit("fixed")
        self.finish("b", authority.PASS.replace("feature/actual", "orch/demo/b"))
        self.check(target="b")
        self.record("b", self.tip)
        self.pushed(INTO, self.tip)

    def test_a_task_with_no_start_on_record_keeps_its_whole_branch(self):
        def forget(state):
            next(row for row in state["tasks"] if row["name"] == "c")["startCommit"] = None
        self.edit_state(forget)
        self.record("c", self.tip)
        self.pushed(INTO, self.tip)


class LocalBase(authority.Effects):
    """A run set up on a base branch that is ahead of the remote."""

    def setUp(self):
        super().setUp()
        self.write("packages/early.py")
        self.early = self.commit("a local commit on the base")
        self.start(task("a"), authority=STACKS)
        self.dispatch("a", "--handle-kind", "thread", "--route", "push", "--start-commit", self.early)
        self.tip = self.branch(TOP, self.early, "packages/a/new.py")
        self.finish("a", authority.PASS.replace("feature/actual", TOP))
        self.integrate("a", "--commit", self.tip, "--ref", TOP)

    def test_it_stops_the_push_until_the_remote_holds_it(self):
        for target in (INTO, TOP):
            why = self.denied("push", target, "--commit", self.tip)
            for part in (self.early[:12], "integrate", "--intend merge", "grant"):
                self.assertIn(part, why)
        self.git("push", "-q", "origin", "main")
        self.pushed(INTO, self.tip)

    def test_the_check_before_the_push_reads_the_remote_again(self):
        old = self.git("rev-parse", "main~1")
        self.git("push", "-q", "origin", "main")
        op = self.effect("push", INTO, "--commit", self.tip)["operation"]["id"]
        self.git("push", "-q", "--force", "origin", f"{old}:refs/heads/main")
        self.assertIn(self.early[:12], self.refused("effect", "--check", op, *self.write_args()))

    def test_recorded_by_name_it_goes_along(self):
        self.integrate("a", "--commit", self.early, "--ref", self.early)
        self.integrate("a", "--commit", self.tip, "--ref", TOP)
        self.pushed(INTO, self.tip)


class SecondLevel(authority.Effects):
    """A second-level lead's run gets at most what the run above it holds."""

    def above(self, **allowed):
        self.start(task("a"), authority=allowed)
        self.ok("dispatch", "--task", "a", "--handle-id", "sublead", "--handle-kind", "thread")
        return self.workspace

    def cancel(self):
        self.original("stop", "cancel", "Stop")
        self.ok("record", "--kind", "cancel", "--principal", "owner", "--source-ref", "stop", "--authenticated", "--text", "Stop",
                *self.write_args())

    def below(self, slug, *flags, writer="sublead", **allowed):
        self.workspace = self.workspace.parent / slug
        self.workspace.mkdir()
        self.plan(task(slug), rootSlug=slug, authority=allowed or STACKS)
        (self.workspace / "goal.json").unlink()  # it works inside a goal the owner already approved
        done = self.ok("init", "--depth", 2, *flags, writer=writer)
        self.assertIsNone(done["approval"])
        return done

    def write_args(self):
        return "--writer", self.ok("next")["writer"], "--seen", self.ok("next")["token"]

    def left_out(self, done):
        return " ".join(w for w in done["warnings"] if "not taken" in w)

    def test_it_holds_what_the_named_run_holds_and_no_more(self):
        push_only = {**ALLOWS, "openPullRequest": False}
        self.above(**push_only)
        done = self.below("slice", "--parent-run", self.workspace)
        self.assertEqual(done["authority"], {**push_only, "mergeStack": False})
        self.assertIn("openPullRequest, mergeStack not taken", self.left_out(done))
        self.assertIsNone(self.effect("push", "work")["operation"]["grant"])
        for action in ("open-pr", "merge"):
            self.assertIn("no authenticated grant", self.denied(action, "work"))
        self.ok("sync", writer="sublead")
        self.denied("open-pr", "work")

    def test_it_holds_nothing_without_a_run_above_whose_record_can_be_read(self):
        above = self.above(**STACKS)
        broken = self.root / "broken"
        broken.mkdir()
        (broken / "state.json").write_text("{")
        for slug, flags in (("none", ()), ("gone", ("--parent-run", above / "nowhere")), ("bad", ("--parent-run", broken))):
            with self.subTest(slug):
                done = self.below(slug, *flags)
                self.assertIn("pushBranches, openPullRequest, mergeStack not taken", self.left_out(done))
                self.assertIn("--parent-run", self.left_out(done))
                self.denied("push", "work")
                self.workspace = above

    def test_a_run_is_not_tied_to_one_below_it(self):
        self.above(**STACKS)
        self.below("upper", writer="lead")
        upper = self.workspace
        self.ok("dispatch", "--task", "upper", "--handle-id", "lower-lead", "--handle-kind", "thread")
        self.below("lower", "--parent-run", upper, writer="lower-lead")
        lower = self.workspace
        self.ok("dispatch", "--task", "lower", "--handle-id", "lead", "--handle-kind", "thread", writer="lower-lead")
        self.workspace = upper
        self.assertIn("is itself below this run", self.refused("sync", "--parent-run", lower))
        self.ok("next")

    def test_a_cancelled_or_older_run_above_gives_nothing(self):
        above = self.above(**STACKS)
        self.cancel()
        self.assertFalse(self.below("late", "--parent-run", above)["authority"]["pushBranches"])
        self.workspace = above
        self.from_before()
        self.assertFalse(self.below("later", "--parent-run", above)["authority"]["pushBranches"])

    def test_a_run_that_did_not_start_this_lead_gives_nothing(self):
        self.start(task("a"), task("b", agent="lead"), authority=STACKS)
        above = self.workspace
        # Neither another worker of that run nor work the lead did itself shows that it started this lead.
        self.dispatch("a", "--handle-kind", "thread")
        self.ok("dispatch", "--task", "b", "--handle-id", "lead", "--handle-kind", "lead", "--model", "anthropic/claude-opus-5-5@high")
        for slug, writer in (("other", "sublead"), ("own", "lead")):
            with self.subTest(writer):
                done = self.below(slug, "--parent-run", above, writer=writer)
                self.assertFalse(done["authority"]["pushBranches"])
                self.assertIn(f"shows no task dispatched to {writer}", self.left_out(done))
                self.denied("push", "work")
                self.workspace = above


class StoppedAbove(authority.Stack):
    """The stacked run as the second-level run of another lead, whose goal the owner cancels."""

    def start(self, *tasks, **top):
        below = self.workspace
        self.above = self.workspace = below.parent / "above"
        self.above.mkdir()
        self.plan(task("slice"), task("later"), rootSlug="above", authority=STACKS)
        self.ok("init", writer="boss")
        self.ok("dispatch", "--task", "slice", "--handle-id", "lead", "--handle-kind", "thread", writer="boss")
        self.workspace = below
        self.plan(*tasks, **top)
        (below / "goal.json").unlink()
        return self.ok("init", "--depth", 2, "--parent-run", self.above)

    def told_boss(self, source, kind, *command, words="Said so", at=1, **permission):
        """The owner's word reaches the other lead, whose host this suite stands in for, and that lead records it."""
        lead, = [record for path in self.above.parent.glob("leads/*.json")
                 if (record := json.loads(path.read_text()))["handle"] == "boss"]
        goal = json.loads((self.above / "parent.json").read_text())["goal"]
        file = Path(self.briefs.name) / "boss.json"
        host = json.loads(file.read_text()) if file.exists() else {
            "host": "fixture", "lead": "boss", "lineage": lead["lineage"], "ownershipRevision": 1, "owners": {goal: ["owner"]},
            "messages": []}
        host["messages"].append({"conversation": "boss", "id": source, "author": "owner", "text": words, "at": ago(at),
                                 "observedAt": ago(0), "revision": "v1",
                                 "parts": {"1": {"kind": kind, "goal": goal, "scope": "goal", **permission}}})
        file.write_text(json.dumps(host))
        below, env, self.workspace = self.workspace, self.env, self.above
        self.env = {**env, "ORCHESTRATE_OBSERVATIONS": str(file)}
        done = self.ok(*command, "--source-ref", source, "--writer", "boss", "--seen", self.ok("next")["token"])
        self.workspace, self.env = below, env
        return done

    def record_above(self, kind, source, words, *extra, **permission):
        self.told_boss(source, kind, "record", "--kind", kind, "--principal", "owner", "--authenticated", "--text", words, *extra,
                       words=words, **permission)

    def cancel_above(self):
        self.record_above("cancel", "stop", "Stop")

    def test_a_cancel_above_stops_the_run_below_with_and_without_a_grant(self):
        self.check()
        self.record()
        ops = [self.effect("push", "work"), self.effect("open-pr", TOP), self.merge()]
        self.assertEqual({op["operation"]["grant"] for op in ops}, {None})
        for action in ("push", "open-pr", "merge"):
            self.rule(f"msg-{action}", action, "granted")
            ops.append(self.effect(action, "granted"))
            self.assertTrue(ops[-1]["operation"]["grant"])
        self.cancel_above()
        for why in (*(self.denied(action, target) for action in ("push", "open-pr") for target in ("other", "granted")),
                    self.merge(source="orch/demo/b", call=self.refused), self.denied("merge", "granted"),
                    *(self.refused("effect", "--check", op["operation"]["id"], *self.write_args()) for op in ops)):
            self.assertIn("cancelled the goal of the run above", why)
        (self.above / "state.json").write_text("{")
        self.assertIn("cannot be read", self.denied("push", "granted"))

    def by_the_boss(self, *commands):
        below, self.workspace = self.workspace, self.above
        for command in commands:
            command()
        self.workspace = below

    def narrow(self, **allowed):
        self.by_the_boss(lambda: self.plan(task("slice"), task("later"), rootSlug="above", authority={**STACKS, **allowed}),
                         lambda: self.ok("sync", writer="boss"))

    def inherited(self):
        """An intent of each kind on what this run took from the run above."""
        self.check()
        self.record()
        ops = {"push": self.effect("push", "work"), "open-pr": self.effect("open-pr", TOP), "merge": self.merge()}
        self.assertEqual({op["operation"]["grant"] for op in ops.values()}, {None})
        return {action: op["operation"]["id"] for action, op in ops.items()}

    def again(self, action, call):
        """The same kind of effect once more, on a target with no intent yet."""
        return self.merge(target="work", call=call) if action == "merge" else self.effect(action, "other", call=call)

    def only_the_owners_word_counts(self, ops, reason):
        for action, op in ops.items():
            for why in (self.again(action, self.refused), self.refused("effect", "--check", op, *self.write_args())):
                self.assertIn(f"the run above, {self.above.resolve()}, no longer {reason}", why)
                self.assertIn("S4 options", why)
            self.rule(f"msg-{action}", action, "granted")
            granted = self.effect(action, "granted")["operation"]
            self.assertTrue(granted["grant"])
            self.assertTrue(self.ok("effect", "--check", granted["id"], *self.write_args())["authorized"])
        self.cancel_above()
        for action in ops:
            self.assertIn("cancelled the goal of the run above", self.denied(action, "granted"))

    def test_a_permission_the_run_above_lost_no_longer_counts_below(self):
        ops = self.inherited()
        self.settle(self.effect("push", "pushed")["operation"]["id"])
        lost = {}
        for action, flag in (("merge", "mergeStack"), ("push", "pushBranches"), ("open-pr", "openPullRequest")):
            lost[flag] = False
            self.narrow(**lost)
            self.assertIn(f"no longer holds {flag}", self.again(action, self.refused))
            for other, op in ops.items():
                call = self.refused if stack.FLAGS[other] in lost else self.ok
                with self.subTest(lost=flag, checked=other):
                    call("effect", "--check", op, *self.write_args())
        self.only_the_owners_word_counts(ops, "holds")

    def test_it_counts_again_once_the_run_above_holds_it_again(self):
        self.narrow(pushBranches=False)
        self.denied("push", "work")
        self.ok("sync")
        self.narrow()
        self.effect("push", "work")

    def test_a_lead_the_run_above_replaced_holds_nothing_from_it(self):
        ops = self.inherited()
        # The first lead gets another task there, which is not the one this run came from.
        self.by_the_boss(lambda: self.ok("complete", "--task", "slice", "--result", "error", writer="boss"),
                         lambda: self.ok("dispatch", "--task", "slice", "--handle-id", "lead-2", "--handle-kind", "thread", writer="boss"),
                         lambda: self.ok("dispatch", "--task", "later", "--handle-id", "lead", "--handle-kind", "thread", writer="boss"))
        self.only_the_owners_word_counts(ops, "shows this run's task as dispatched to its lead, lead")


    def shown(self):
        """What next, the printed rules and a worker's brief each say of this run's authority."""
        found = self.ok("next")
        line, = [r for r in found["rules"] if r.startswith("Authority: ")]
        brief = self.quality("brief", "--task", "b")
        return ({flag: found["authority"][flag] for flag in stack.FLAGS.values()},
                {"pushBranches": "push branches yes" in line, "openPullRequest": "open a pull request yes" in line,
                 "mergeStack": "Merge only checked" in line},
                {"pushBranches": "Pushing branches is allowed" in brief, "mergeStack": "The lead merges this run's" in brief})

    def everyone_says(self, **held):
        held = {**dict.fromkeys(stack.FLAGS.values(), True), **held}
        for said in self.shown():
            self.assertEqual(said, {flag: held[flag] for flag in said})

    quality = authority.Answers.quality

    def test_the_records_hold_the_tie_and_no_permission_of_the_run_above(self):
        def kept():
            run, goal = self.state()["run"], json.loads((self.workspace / "parent.json").read_text())["goal"]
            self.assertEqual((run["above"], run["aboveTasks"]), (str(self.above.resolve()), ["slice"]))
            self.assertFalse(any(run["kickoffAuthority"].values()))
            record = (self.workspace.parent / "goals" / f"{goal}.json").read_text()
            self.assertFalse(any(flag in record for flag in stack.FLAGS.values()))
            return run["authority"], json.loads((self.workspace / "plan.json").read_text())["authority"], run["kickoffAuthority"]
        rich = kept()
        self.assertEqual(rich[0], rich[1])  # what this lead's own plan asks for
        self.narrow(**dict.fromkeys(stack.FLAGS.values(), False))
        self.workspace = self.workspace.parent / "poor"
        self.workspace.mkdir()
        self.plan(task("poor"), rootSlug="poor", authority=STACKS)
        (self.workspace / "goal.json").unlink()
        done = self.ok("init", "--depth", 2, "--parent-run", self.above)
        self.assertFalse(any(done["authority"][flag] for flag in stack.FLAGS.values()))
        self.assertEqual(kept(), rich)  # the same, though that run now holds nothing

    def test_every_reader_follows_the_run_above(self):
        ops = self.inherited()
        self.quality("freeze")
        self.everyone_says()
        for action, flag in stack.FLAGS.items():
            with self.subTest(flag):
                self.narrow(**{flag: False})
                self.everyone_says(**{flag: False})
                self.again(action, self.refused)
                self.refused("effect", "--check", ops[action], *self.write_args())
                self.narrow()
                self.everyone_says()
                self.ok("effect", "--check", ops[action], *self.write_args())
        self.cancel_above()
        self.everyone_says(**dict.fromkeys(stack.FLAGS.values(), False))

    def later_run(self):
        """Another run of this lead's goal, holding the same integrated work."""
        first, goal = self.workspace, json.loads((self.workspace / "parent.json").read_text())["goal"]
        self.workspace = first.parent / "next"
        self.workspace.mkdir()
        self.tasks = [task("a"), task("b"), task("check", "verifier", verifies="a")]
        self.plan(*self.tasks, authority=STACKS)
        self.ok("init", "--goal", goal)
        self.ok("dispatch", "--task", "a", "--handle-id", "T-next-a", "--handle-kind", "thread", "--route", "push",
                "--start-commit", self.git("rev-parse", "main"))
        self.finish("a", authority.PASS.replace("feature/actual", TOP))
        self.git("push", "-q", "origin", "--delete", INTO)  # this run pushes an integration branch of its own
        self.pushed(INTO, self.git("rev-parse", "main"))

    def test_a_later_run_of_the_goal_carries_the_tie(self):
        self.later_run()
        ops = self.inherited()
        self.quality("freeze")
        self.everyone_says()
        self.narrow(**dict.fromkeys(stack.FLAGS.values(), False))
        self.everyone_says(**dict.fromkeys(stack.FLAGS.values(), False))
        for action, op in ops.items():
            for why in (self.again(action, self.refused), self.refused("effect", "--check", op, *self.write_args())):
                self.assertIn("no longer holds", why)
        self.narrow()
        for op in ops.values():
            self.ok("effect", "--check", op, *self.write_args())
        self.rule("msg-1", "push", "granted")
        self.cancel_above()
        for why in (*(self.again(action, self.refused) for action in ops), self.denied("push", "granted"),
                    *(self.refused("effect", "--check", op, *self.write_args()) for op in ops.values())):
            self.assertIn("cancelled the goal of the run above", why)

    def test_a_later_run_loses_it_with_the_task_above(self):
        self.later_run()
        self.by_the_boss(lambda: self.ok("complete", "--task", "slice", "--result", "error", writer="boss"),
                         lambda: self.ok("dispatch", "--task", "slice", "--handle-id", "lead-2", "--handle-kind", "thread", writer="boss"))
        for action in ("push", "open-pr"):
            self.assertIn("no longer shows this run's task", self.denied(action, "other"))

    def test_a_prohibition_above_holds_below_until_it_is_lifted(self):
        ops = self.inherited()
        self.rule("mine", "push", "granted")
        for action, denied in (("push", "origin/work"), ("open-pr", TOP), ("merge", f"refs/heads/{INTO}"), ("push", "granted")):
            with self.subTest(action=action, denied=denied):
                ref = f"no-{action}-{denied.rpartition('/')[2]}"
                ident = self.told_boss(ref, "grant", "grant", *OWNER, "--action", action, "--target", denied, "--deny",
                                       action=action, target=denied, effect="deny")["grant"]["id"]
                if denied == "granted":  # The owner's own no outweighs a grant, as it does within one run.
                    check = lambda call: self.effect("push", "granted", call=call)
                else:
                    check = lambda call: call("effect", "--check", ops[action], *self.write_args())
                why = check(self.refused)
                self.assertIn(f"prohibited {action}", why)
                self.assertIn(f"in the run above, {self.above.resolve()}", why)
                if denied != "granted":
                    self.effect("push", "elsewhere")
                self.told_boss(f"yes-{ref}", "revoke", "grant", *OWNER, "--revoke", ident, at=0, grant=ident)
                check(self.ok)

    def test_a_prohibited_push_above_stops_a_merge_and_a_blanket_one_shows_everywhere(self):
        ops = self.inherited()
        self.quality("freeze")
        self.told_boss("no", "grant", "grant", *OWNER, "--action", "push", "--target", INTO, "--deny",
                       action="push", target=INTO, effect="deny")
        self.assertIn("prohibited push", self.refused("effect", "--check", ops["merge"], *self.write_args()))
        self.everyone_says()
        self.told_boss("none", "grant", "grant", *OWNER, "--action", "open-pr", "--target", "*", "--deny",
                       action="open-pr", target="*", effect="deny")
        self.assertIn("prohibited open-pr", self.denied("open-pr", "other"))
        self.everyone_says(openPullRequest=False)

    def test_a_grant_the_owner_took_back_above_is_not_handed_down(self):
        ident = self.told_boss("yes", "grant", "grant", *OWNER, "--action", "push", "--target", "work",
                               action="push", target="work", effect="allow")["grant"]["id"]
        self.effect("push", "work")
        self.told_boss("back", "revoke", "grant", *OWNER, "--revoke", ident, at=0, grant=ident)
        self.assertIn("was revoked", self.denied("push", "origin/work"))
        self.effect("push", "other")
        self.rule("mine", "push", "work")
        self.assertTrue(self.effect("push", "refs/heads/work", call=self.refused))
        self.rule("mine-2", "push", "refs/heads/work")
        self.assertTrue(self.effect("push", "refs/heads/work")["operation"]["grant"])

    def test_a_pause_above_holds_what_it_hands_down_until_the_release(self):
        ops = self.inherited()
        self.quality("freeze")
        self.record_above("pause", "hold", "Hold until I say go", release="I say go")
        self.everyone_says(**dict.fromkeys(stack.FLAGS.values(), False))
        for action, op in ops.items():
            for why in (self.again(action, self.refused), self.refused("effect", "--check", op, *self.write_args())):
                self.assertIn(f"the run above, {self.above.resolve()}, is paused", why)
        self.rule("mine", "push", "granted")
        self.assertTrue(self.effect("push", "granted")["operation"]["grant"])
        self.record_above("resume", "go", "Go", "--pause-ref", "hold", at=0, pauseRef="hold")
        self.everyone_says()
        for op in ops.values():
            self.ok("effect", "--check", op, *self.write_args())

    def edit_boss(self, source, **fields):
        """The owner edits a message to the other lead, who then runs next."""
        file = Path(self.briefs.name) / "boss.json"
        host = json.loads(file.read_text())
        next(m for m in host["messages"] if m["id"] == source).update(fields)
        file.write_text(json.dumps(host))
        below, env, self.workspace = self.workspace, self.env, self.above
        self.env = {**env, "ORCHESTRATE_OBSERVATIONS": str(file)}
        self.ok("next")
        self.workspace, self.env = below, env

    def test_an_edited_release_above_holds_below_until_it_is_put_back(self):
        ops = self.inherited()
        self.quality("freeze")
        self.record_above("pause", "hold", "Hold until I say go", release="I say go")
        self.record_above("resume", "go", "Go", "--pause-ref", "hold", at=0, pauseRef="hold")
        ident = self.told_boss("no", "grant", "grant", *OWNER, "--action", "push", "--target", "work", "--deny",
                               action="push", target="work", effect="deny")["grant"]["id"]
        self.told_boss("yes", "revoke", "grant", *OWNER, "--revoke", ident, words="Lifted", at=0, grant=ident)
        self.everyone_says()
        self.ok("effect", "--check", ops["push"], *self.write_args())
        self.edit_boss("go", text="Keep waiting", revision="v2")
        self.by_the_boss(lambda: self.ok("next"))  # a command that cannot read the owner's messages notices nothing
        self.everyone_says(**dict.fromkeys(stack.FLAGS.values(), False))
        for action, op in ops.items():
            for why in (self.again(action, self.refused), self.refused("effect", "--check", op, *self.write_args())):
                self.assertIn("is paused", why)
        self.edit_boss("go", text="Go", revision="v1")
        self.everyone_says()
        self.edit_boss("yes", text="Not yet", revision="v2")
        self.assertIn("prohibited push", self.refused("effect", "--check", ops["push"], *self.write_args()))
        self.ok("effect", "--check", ops["open-pr"], *self.write_args())
        self.edit_boss("yes", text="Lifted", revision="v1")
        self.ok("effect", "--check", ops["push"], *self.write_args())

    def test_after_a_transfer_the_run_above_must_dispatch_the_new_lead(self):
        self.effect("push", "work")
        run = self.state()["run"]["runId"]
        self.permission("over", "transfer", run, recipient="lead-2")
        ident = self.ok("grant", *OWNER, "--action", "transfer", "--target", run, "--recipient", "lead-2", "--source-ref", "over",
                        *self.write_args())["grant"]["id"]
        self.ok("transfer", "--from", "lead", "--writer", "lead-2", "--grant", ident, "--checkpoint", self.ok("reconcile")["checkpoint"],
                "--seen", self.ok("next")["token"])
        self.write_args = lambda: ("--writer", "lead-2", "--seen", self.ok("next")["token"])
        self.ok("reconcile", "--entry", "--writer", "lead-2")
        for action in ("push", "open-pr"):
            self.assertIn("dispatched to its lead, lead-2", self.denied(action, "other"))
        self.by_the_boss(lambda: self.ok("complete", "--task", "slice", "--result", "error", writer="boss"),
                         lambda: self.ok("dispatch", "--task", "slice", "--handle-id", "lead-2", "--handle-kind", "thread", writer="boss"))
        for action in ("push", "open-pr"):
            self.assertIsNone(self.effect(action, "other")["operation"]["grant"])

    def test_a_copy_from_before_gives_nothing_and_the_refusal_says_how_to_tie_the_run(self):
        """As the recorder before the tie wrote them: a second-level run, and a later run of its goal at depth 1."""
        def copied(state):
            for key in ("above", "aboveTasks"):
                state["run"].pop(key, None)
            state["run"]["kickoffAuthority"] = dict.fromkeys(stack.FLAGS.values(), True)
        first = self.workspace
        self.later_run()
        later = self.workspace
        for self.workspace in (first, later):
            self.edit_state(copied)
        for self.workspace in (first, later):
            with self.subTest(self.workspace.name):
                self.assertFalse(any(self.ok("next")["authority"][flag] for flag in stack.FLAGS.values()))
                for action in ("push", "open-pr", "merge"):
                    self.assertIn("sync --parent-run", self.denied(action, "fresh"))
                self.assertIn("shows no task dispatched to lead", self.refused("sync", "--parent-run", first))
                self.ok("sync", "--parent-run", self.above)
                self.effect("push", "fresh")
                self.assertIn("is tied to", self.refused("sync", "--parent-run", self.above))
        self.cancel_above()
        self.assertIn("cancelled the goal of the run above", self.denied("push", "fresh2"))

    def test_a_tie_from_before_it_named_tasks_is_completed_by_sync(self):
        self.edit_state(lambda state: state["run"].pop("aboveTasks"))
        self.assertIn("sync --parent-run", self.denied("push", "work"))
        goal = json.loads((self.workspace / "parent.json").read_text())["goal"]
        self.workspace = self.workspace.parent / "next"
        self.workspace.mkdir()
        self.plan(task("next"), rootSlug="next", authority=STACKS)
        self.ok("init", "--goal", goal)
        self.assertIn("sync --parent-run", self.denied("push", "work"))
        self.ok("sync", "--parent-run", self.above)
        self.effect("push", "work")


class SecondRun(authority.Effects):
    """Another run of a goal whose kickoff answers are on record."""

    def again(self, slug, **top):
        goal = json.loads((self.workspace / "parent.json").read_text())["goal"]
        self.workspace = self.workspace.parent / slug
        self.workspace.mkdir()
        self.plan(task(slug), rootSlug=slug, **top)
        return self.ok("init", "--goal", goal)

    def test_a_wider_plan_gains_nothing_and_the_same_or_less_holds(self):
        push_only = {**ALLOWS, "openPullRequest": False}
        self.start(task("a"), authority=push_only)
        done = self.again("wide", authority=STACKS)
        self.assertEqual(done["authority"], {**push_only, "mergeStack": False})
        self.assertTrue(any("openPullRequest, mergeStack not taken" in w for w in done["warnings"]), done["warnings"])
        self.assertEqual(self.ok("next")["authority"], done["authority"])
        self.effect("push", "work")
        for action in ("open-pr", "merge"):
            self.assertIn("link-ruling", self.denied(action, "work"))
        self.ok("sync")
        self.denied("open-pr", "work")
        done = self.again("less", authority={**ALLOWS, "pushBranches": False, "openPullRequest": False})
        self.assertFalse(any("not taken" in w for w in done["warnings"]))
        self.denied("push", "work2")
        # A narrower run in between takes nothing from the goal's answers.
        done = self.again("same", authority=push_only)
        self.assertEqual(done["authority"], push_only)
        self.effect("push", "work3")

    def test_a_run_the_owner_started_takes_no_tie(self):
        self.start(task("a"), authority=ALLOWS)
        self.assertIn("this run is not one", self.refused("sync", "--parent-run", self.workspace))

    def test_a_goal_the_owner_started_takes_no_authority_from_another_run(self):
        self.start(task("a"), authority={**ALLOWS, "pushBranches": False, "openPullRequest": False})
        first, goal = self.workspace, json.loads((self.workspace / "parent.json").read_text())["goal"]
        above = self.workspace = first.parent / "above"
        above.mkdir()
        self.plan(task("slice"), rootSlug="above", authority=STACKS)
        self.ok("init", writer="boss")
        self.ok("dispatch", "--task", "slice", "--handle-id", "lead", "--handle-kind", "thread", writer="boss")
        self.workspace = first.parent / "next"
        self.workspace.mkdir()
        self.plan(task("next"), rootSlug="next", authority=STACKS)
        why = self.refused("init", "--goal", goal, "--depth", 2, "--parent-run", above)
        self.assertIn("the owner started", why)
        self.assertFalse((self.workspace / "state.json").exists())
        self.ok("init", "--goal", goal, "--depth", 2)
        self.assertIn("the owner started", self.refused("sync", "--parent-run", above))
        # A tie an earlier recorder took gives nothing either.
        self.edit_state(lambda state: state["run"].update(above=str(above.resolve()), aboveTasks=["slice"]))
        self.assertFalse(any(self.ok("next")["authority"][flag] for flag in stack.FLAGS.values()))
        for action in ("push", "open-pr", "merge"):
            self.assertIn("S4 options", self.denied(action, "work"))

    def test_a_run_of_a_goal_from_before_the_answers_counted_keeps_to_grants(self):
        self.start(task("a"), authority=ALLOWS)
        self.from_before()
        self.again("next", authority=STACKS)
        for action in ("push", "open-pr"):
            why = self.denied(action, "work")
            self.assertIn("no authenticated grant", why)
            self.assertIn("S4 options", why)
        self.assertIn("name a concrete guarded action", self.denied("merge", "work"))


class PlanEdit(authority.Effects):
    def test_an_edit_of_the_plan_widens_nothing_and_a_narrower_one_holds_at_once(self):
        none = {**ALLOWS, "pushBranches": False, "openPullRequest": False}
        self.start(task("a"), authority=none)
        self.plan(task("a"), authority=STACKS)
        done = self.ok("sync", seen=False)
        self.assertEqual(done["authority"], {**none, "mergeStack": False})
        self.assertTrue(any("pushBranches, openPullRequest, mergeStack" in w for w in done["warnings"]), done["warnings"])
        for action in ("push", "open-pr", "merge"):
            self.assertIn("link-ruling", self.denied(action, "work"))
        line, = [r for r in self.ok("next")["rules"] if r.startswith("Authority: ")]
        self.assertIn("push branches no; open a pull request no", line)
        self.assertTrue(line.endswith("Merging needs a grant."), line)
        self.plan(task("a"), authority=none)
        self.ok("sync", seen=False)
        self.assertNotIn("link-ruling", self.denied("push", "work"))


class Limits(authority.Stack):
    def test_a_cancelled_goal_authorizes_nothing(self):
        self.check()
        self.record()
        self.rule("msg-1", "push", "granted")
        ops = [self.effect("push", "work")["operation"]["id"], self.effect("open-pr", TOP)["operation"]["id"],
               self.merge()["operation"]["id"]]
        self.original("stop", "cancel", "Stop")
        self.ok("record", "--kind", "cancel", "--principal", "owner", "--source-ref", "stop", "--authenticated", "--text", "Stop",
                *self.write_args())
        for why in (self.denied("push", "other"), self.denied("push", "granted"), self.denied("open-pr", "other"),
                    self.merge(source="orch/demo/b", call=self.refused),
                    *(self.refused("effect", "--check", op, *self.write_args()) for op in ops)):
            self.assertIn("cancelled this goal", why)

    def test_a_prohibition_and_a_revoked_grant_hold_under_every_spelling(self):
        self.git("remote", "add", "fork", self.remote)

        def spelled(name):
            return (name, f"origin/{name}", f"refs/heads/{name}", f"refs/remotes/origin/{name}", f"fork/{name}",
                    f"upstream/{name}", name.capitalize())

        for index in range(len(spelled("x"))):
            name, denied = f"x{index}", spelled(f"x{index}")[index]
            # Each action meets the plain name; the other spellings take turns, since every pair would take minutes.
            actions = ("push", "open-pr", "merge")
            for action in actions if index == 0 else (actions[index % 3],):
                self.rule(f"{action}-{index}", action, denied, "--deny")
                for target in {name, spelled(name)[-1 - index]}:
                    with self.subTest(action=action, denied=denied, target=target):
                        self.assertIn(f"prohibited {action}", self.denied(action, target))
        self.permission("given", "push", "gone")
        grant = self.ok("grant", *OWNER, "--action", "push", "--target", "gone", "--source-ref", "given",
                        *self.write_args())["grant"]["id"]
        self.original("taken", "revoke", "Revoked", grant=grant)
        self.ok("grant", *OWNER, "--revoke", grant, "--source-ref", "taken", *self.write_args())
        for target in spelled("gone"):
            with self.subTest(revoked=target):
                self.assertIn("was revoked", self.denied("push", target))
        self.effect("push", "feature/x0")  # another branch, whose name only ends the same

    def test_a_prohibited_push_also_stops_a_merge_into_the_branch(self):
        self.check()
        self.record()
        op = self.merge()["operation"]["id"]
        self.rule("late", "push", f"refs/remotes/origin/{INTO}", "--deny")
        self.assertIn("prohibited push", self.refused("effect", "--check", op, *self.write_args()))


class Opened(authority.Stack):
    """A push that lands a pull request this run recorded as opened takes what a merge takes."""

    def setUp(self):
        super().setUp()
        self.replan(task("a"), task("b"))

    def replan(self, *tasks, authority=STACKS, **top):
        self.plan(*tasks, authority=authority, **top)
        self.ok("sync", seen=False)

    def open(self, branch=TOP, base=INTO):
        op = self.effect("open-pr", branch, "--base", base)["operation"]
        self.settle(op["id"])
        return op

    def test_an_opening_names_its_base_branch(self):
        self.assertIn("--base", self.refused("effect", "--intend", "open-pr", "--target", TOP, *self.write_args()))
        self.assertIn("--base only applies", self.denied("push", INTO, "--base", "main"))
        op = self.open(base=f"origin/{INTO}")
        self.assertEqual(op["base"], INTO)
        self.assertEqual([o["base"] for o in self.lifecycle()["operations"] if o["action"] == "open-pr"], [INTO])
        # Once more on the same base is the same opening, and another base is another one.
        self.assertEqual(self.effect("open-pr", TOP, "--base", INTO)["operation"]["id"], op["id"])
        self.assertFalse(self.effect("open-pr", TOP, "--base", "orch/demo/next")["duplicate"])

    def test_a_push_of_its_head_to_its_base_takes_what_a_merge_takes(self):
        early = self.effect("push", "orch/demo/next", "--commit", self.second)["operation"]["id"]
        self.open()
        self.open(base="orch/demo/Next")
        spellings = (INTO, f"origin/{INTO}", f"refs/heads/{INTO}", f"refs/remotes/origin/{INTO}")

        def lands(commit, *reasons):
            for target in spellings:
                with self.subTest(target=target, reasons=reasons):
                    why = self.denied("push", target, "--commit", commit)
                    for reason in ("is a merge", *reasons):
                        self.assertIn(reason, why)
        lands(self.tip, "--ci-passed")
        self.record()
        lands(self.tip, "--ci-passed")
        self.git("checkout", "-q", "-b", "lead", "main")
        self.git("merge", "-q", "--no-ff", "-m", "by hand", TOP)
        by_hand = self.git("rev-parse", "HEAD")
        self.record("a", by_hand)
        lands(by_hand, "--ci-passed")
        self.assertTrue(self.ok("effect", "--check", early, *self.write_args())["authorized"])
        self.replan(task("a"), task("b"), authority=ALLOWS)
        lands(self.tip, "mergeStack is not true")
        self.replan(task("a"), task("b"), task("check", "verifier", verifies="a"))
        self.assertIn("no passed independent check", self.held())
        self.check()
        lands(self.tip, "--ci-passed")
        op = self.merge()["operation"]["id"]
        self.assertTrue(self.ok("effect", "--check", op, *self.write_args())["authorized"])
        self.rule("mine", "push", INTO)
        self.assertTrue(self.effect("push", INTO, "--commit", self.tip)["operation"]["grant"])

    def test_a_push_of_any_commit_it_would_add_takes_what_a_merge_takes(self):
        self.git("checkout", "-q", TOP)
        self.write("packages/a/two.py")
        newest = self.commit("two")
        self.git("push", "-q", "origin", TOP)
        self.integrate("a", "--commit", newest, "--ref", TOP)
        self.open()
        for commit in (self.tip, newest):
            self.assertIn("is a merge", self.denied("push", INTO, "--commit", commit))
        # What the default branch and the plan record hold is not the pull request's.
        self.git("checkout", "-q", "main")
        self.write("docs/plans/demo.md", "the plan\n")
        plan = self.commit("docs: plan", "docs/plans/demo.md")
        self.git("checkout", "-q", TOP)
        self.git("merge", "-q", "--no-ff", "-m", "with the plan", plan)
        self.git("push", "-q", "origin", TOP)
        self.pushed(INTO, plan)
        # A head this checkout has not fetched could hold anything.
        self.git("checkout", "-q", "main")
        self.git("push", "-q", "origin", "main")
        self.git("clone", "-q", self.remote, self.remote + "/clone")
        for command in (("checkout", "-q", TOP), ("commit", "-q", "--allow-empty", "-m", "elsewhere"), ("push", "-q")):
            self.git("-C", self.remote + "/clone", *command)
        self.assertIn(f"fetch {TOP}", self.denied("push", INTO, "--commit", self.tip))

    def test_an_opening_in_another_run_of_the_goal_counts(self):
        self.record()
        first, goal = self.workspace, json.loads((self.workspace / "parent.json").read_text())["goal"]
        self.workspace = first.parent / "next"
        self.workspace.mkdir()
        self.plan(task("next"), rootSlug="next", authority=STACKS)
        self.ok("init", "--goal", goal)
        op = self.effect("open-pr", TOP, "--base", INTO)["operation"]["id"]
        second, self.workspace = self.workspace, first
        self.assertIn("is a merge", self.denied("push", INTO, "--commit", self.tip))
        self.workspace = second
        self.ok("effect", "--settle", op, "--outcome", "absent", "--evidence", "none there", *self.write_args())
        self.workspace = first
        self.pushed(INTO, self.tip)

    def head_moves(self, commit, by_lead=True):
        """The head branch goes to this commit, by a push of the lead's or its worker's own."""
        op = by_lead and self.effect("push", TOP, "--commit", commit)["operation"]["id"]
        if op:
            self.assertTrue(self.ok("effect", "--check", op, *self.write_args())["authorized"])
        self.git("push", "-q", "-f", "origin", f"{commit}:refs/heads/{TOP}")
        if op:
            self.settle(op)

    def test_every_head_it_had_counts_wherever_its_branch_points_now(self):
        self.record()
        heads = [self.tip]
        for name in ("two", "three"):
            self.git("checkout", "-q", TOP)
            self.write(f"packages/a/{name}.py")
            heads.append(self.commit(name))
        self.integrate("a", "--commit", heads[1], "--ref", heads[1])
        self.integrate("a", "--commit", heads[2], "--ref", TOP)

        def lands(commit):
            self.assertIn("is a merge", self.denied("push", INTO, "--commit", commit))
        self.open()
        self.head_moves(self.first)
        lands(heads[0])
        # One its worker pushed, which the lead's next push replaces, and one that only a refused push read.
        self.head_moves(heads[1], by_lead=False)
        self.head_moves(self.second)
        lands(heads[1])
        self.head_moves(heads[2], by_lead=False)
        lands(heads[0])
        self.head_moves(self.first, by_lead=False)
        lands(heads[2])
        self.head_moves(heads[0])
        self.pushed(INTO, self.second)

    def replaced_head(self):
        """(b's recorded work, a head of a's pull request its worker replaced before the lead fetched it)."""
        other = self.work("b")
        self.record()
        self.record("b", other)
        self.open()
        worker = self.remote + "/clone"
        self.git("clone", "-q", "-b", TOP, self.remote, worker)
        self.git("-C", worker, "commit", "-q", "--allow-empty", "-m", "more")
        self.git("-C", worker, "push", "-q")
        replaced = self.git("-C", worker, "rev-parse", "HEAD")
        self.assertIn(f"fetch {TOP}", self.denied("push", INTO, "--commit", other))
        self.git("-C", worker, "commit", "-q", "--amend", "--allow-empty", "-m", "better")
        self.git("-C", worker, "push", "-q", "-f")
        self.git("fetch", "-q", "origin")
        return other, replaced

    def lacks(self, commit):
        return subprocess.run(["git", "-C", str(self.root), "cat-file", "-e", commit], capture_output=True).returncode != 0

    def test_a_replaced_head_the_remote_dropped_stops_no_push_to_the_base(self):
        other, replaced = self.replaced_head()
        self.git("-C", self.remote, "gc", "-q", "--prune=now")
        # What the recorder can see of the pull request still takes a merge.
        for commit in (self.tip, self.git("rev-parse", f"origin/{TOP}")):
            self.assertIn("is a merge", self.denied("push", INTO, "--commit", commit))
        self.assertTrue(self.lacks(replaced))
        self.pushed(INTO, other)

    def test_a_shallow_checkout_or_an_unreadable_remote_does_not_show_that_a_head_is_gone(self):
        other, replaced = self.replaced_head()
        self.git("-C", self.remote, "gc", "-q", "--prune=now")
        self.git("fetch", "-q", "--depth", "1", "origin", "main")
        self.assertIn("`git fetch --unshallow origin`", self.denied("push", INTO, "--commit", other))
        self.git("fetch", "-q", "--unshallow", "origin")
        self.git("config", "remote.origin.uploadpack", "false")
        self.assertIn(f"`git fetch origin {replaced}`", self.denied("push", INTO, "--commit", other))
        self.git("config", "--unset", "remote.origin.uploadpack")
        self.pushed(INTO, other)

    def test_a_replaced_head_the_remote_still_serves_is_fetched_first(self):
        other, replaced = self.replaced_head()
        for _ in range(2):  # Asking for it does not bring it into the checkout.
            self.assertIn(f"`git fetch origin {replaced}`", self.denied("push", INTO, "--commit", other))
            self.assertTrue(self.lacks(replaced))
        self.git("fetch", "-q", "origin", replaced)
        self.pushed(INTO, other)

    def test_an_opening_with_no_head_on_record_takes_it_when_first_read(self):
        self.record()
        self.open()
        data = self.lifecycle()
        data.pop("heads", None)
        (self.workspace / "lifecycle.json").write_text(json.dumps(data))
        self.head_moves(self.first)
        self.assertIn("is a merge", self.denied("push", INTO, "--commit", self.tip))

    def lands_as_a_merge_only(self, commit):
        """A push of this earlier head to the base is refused; once its branch holds it again, a checked merge is not."""
        for target in (INTO, f"refs/heads/{INTO}"):
            self.assertIn("is a merge", self.denied("push", target, "--commit", commit))
        self.head_moves(commit)
        self.replan(task("a"), task("b"), task("check", "verifier", verifies="a"))
        self.check(at=commit)
        self.assertIn("is a merge", self.denied("push", INTO, "--commit", commit))
        op = self.merge(commit=commit)["operation"]
        self.assertIsNone(op["grant"])
        self.assertTrue(self.ok("effect", "--check", op["id"], *self.write_args())["authorized"])

    def test_a_head_the_lead_pushed_before_the_opening_counts(self):
        # The task's branch has another name by now, so only the push says that this one held it.
        self.head_moves(self.tip)
        self.integrate("a", "--commit", self.tip, "--ref", TOP)
        self.edit_state(lambda state: next(r for r in state["tasks"] if r["name"] == "a").update(branch="orch/demo/renamed"))
        self.head_moves(self.first)
        self.open()
        self.assertIn("is a merge", self.denied("push", INTO, "--commit", self.tip))

    def test_a_head_recorded_for_its_task_before_the_opening_counts(self):
        self.record()
        self.head_moves(self.first)
        self.open()
        self.lands_as_a_merge_only(self.tip)

    def test_a_head_on_record_counts_for_an_earlier_opening_and_in_another_run(self):
        self.record()
        self.head_moves(self.first, by_lead=False)
        self.open()
        data = self.lifecycle()
        data.pop("heads", None)
        (self.workspace / "lifecycle.json").write_text(json.dumps(data))
        self.assertIn("is a merge", self.denied("push", INTO, "--commit", self.tip))
        goal = json.loads((self.workspace / "parent.json").read_text())["goal"]
        self.workspace = self.workspace.parent / "next"
        self.workspace.mkdir()
        self.plan(task("c", pathsAllowed=["packages/a/**"]), rootSlug="next", authority=STACKS)
        self.ok("init", "--goal", goal)
        self.dispatch("c", "--handle-kind", "thread", "--route", "push", "--start-commit", self.second)
        self.finish("c", authority.PASS)
        self.integrate("c", "--commit", self.tip, "--ref", self.tip)
        self.assertIn("is a merge", self.denied("push", "orch/demo/integration", "--commit", self.tip))

    def test_other_recorded_work_under_the_leads_merge_of_it_stays_a_push(self):
        other = self.work("b")
        self.record("b", other)
        self.git("checkout", "-q", "-b", "lead", other)
        self.git("merge", "-q", "--no-ff", "-m", "both", TOP)
        both = self.git("rev-parse", "HEAD")
        self.record("a", both)
        self.open()
        self.assertIn("is a merge", self.denied("push", INTO, "--commit", both))
        self.pushed(INTO, other)
        self.pushed("orch/demo/next", both)

    def lands_after_plan_edits(self):
        for key in ("prBase", "baseBranch"):
            self.replan(task("a"), task("b"), **{key: TOP})
            for target in (INTO, f"origin/{INTO}"):
                with self.subTest(key, target=target):
                    self.assertIn("is a merge", self.denied("push", target, "--commit", self.tip))

    def test_a_later_edit_of_the_plans_base_branches_hides_none_of_it(self):
        self.record()
        self.open()
        self.lands_after_plan_edits()
        self.replan(task("a"), task("b"), task("check", "verifier", verifies="a"), prBase=TOP)
        self.check()
        op = self.merge()["operation"]
        self.assertIsNone(op["grant"])
        self.assertTrue(self.ok("effect", "--check", op["id"], *self.write_args())["authorized"])

    def test_an_opening_with_no_base_branches_on_record_takes_them_when_first_read(self):
        self.record()
        first, goal = self.workspace, json.loads((self.workspace / "parent.json").read_text())["goal"]
        second = first.parent / "next"
        for opener in (first, second):
            with self.subTest(opener.name):
                if opener == second:
                    self.replan(task("a"), task("b"))
                    (first / "lifecycle.json").write_text(json.dumps({**self.lifecycle(), "operations": []}))
                    self.workspace = second
                    second.mkdir()
                    self.plan(task("next"), rootSlug="next", authority=STACKS)
                    self.ok("init", "--goal", goal)
                self.open()
                data = self.lifecycle()
                for op in data["operations"]:
                    op.pop("bases", None)
                (opener / "lifecycle.json").write_text(json.dumps(data))
                self.workspace = first
                self.denied("push", INTO, "--commit", self.tip)
                self.lands_after_plan_edits()

    def test_what_a_plan_base_gained_since_the_opening_stays_a_push(self):
        self.git("push", "-q", "origin", "main:refs/heads/release/next")
        self.replan(task("a"), task("b"), prBase="release/next")
        self.open()
        self.git("checkout", "-q", "-b", "next", "main")
        self.write("packages/moved.py")
        moved = self.commit("the base moved on")
        self.git("push", "-q", "origin", f"{moved}:refs/heads/release/next")
        self.git("checkout", "-q", TOP)
        self.git("merge", "-q", "--no-ff", "-m", "with the moved base", moved)
        self.git("push", "-q", "origin", TOP)
        self.pushed(INTO, moved)

    def test_its_head_counts_however_the_opening_spells_it(self):
        self.record()
        for head in (TOP.upper(), f"origin/{TOP.upper()}", f"heads/{TOP}", f"{TOP}/", f"refs/heads/{TOP}"):
            with self.subTest(head):
                op = self.effect("open-pr", head, "--base", INTO)["operation"]["id"]
                self.assertIn("is a merge", self.denied("push", INTO, "--commit", self.tip))
                self.ok("effect", "--settle", op, "--outcome", "absent", "--evidence", "none there", *self.write_args())
        self.effect("push", INTO, "--commit", self.tip)

    def test_an_opening_after_the_intent_stops_the_push_at_its_check(self):
        self.record()
        op = self.effect("push", INTO, "--commit", self.tip)["operation"]["id"]
        self.open()
        self.assertIn("is a merge", self.refused("effect", "--check", op, *self.write_args()))

    def test_its_own_branch_and_work_of_no_open_pull_request_stay_pushes(self):
        self.record()
        tip = self.work("b")
        self.record("b", tip)
        self.open()
        self.pushed(TOP, self.tip)
        self.pushed(INTO, tip)
        # To a branch that is not its base, and to its base once that holds the head, it lands nothing.
        self.pushed("orch/demo/next", self.tip)
        self.git("checkout", "-q", "-b", "lead", tip)
        self.git("merge", "-q", "--no-ff", "-m", "merged", TOP)
        merged = self.git("rev-parse", "HEAD")
        self.git("push", "-q", "origin", f"{merged}:refs/heads/{INTO}")
        self.write("docs/plans/demo.md", "the plan\n")
        self.pushed(INTO, self.commit("docs: plan", "docs/plans/demo.md"))

    def test_an_opening_that_never_happened_or_names_no_base_covers_nothing(self):
        self.record()
        op = self.effect("open-pr", TOP, "--base", INTO)["operation"]["id"]
        self.assertIn("is a merge", self.denied("push", INTO, "--commit", self.tip))
        self.ok("effect", "--settle", op, "--outcome", "absent", "--evidence", "none there", *self.write_args())
        self.effect("push", INTO, "--commit", self.tip)
        # As the recorder before the base wrote it. Opening it again adds none.
        old = self.effect("open-pr", TOP, "--base", INTO)["operation"]
        data = self.lifecycle()
        del data["operations"][-1]["base"]
        (self.workspace / "lifecycle.json").write_text(json.dumps(data))
        self.assertTrue(self.ok("effect", "--check", old["id"], *self.write_args())["authorized"])
        again = self.effect("open-pr", TOP, "--base", INTO)
        self.assertTrue(again["duplicate"])
        self.assertNotIn("base", again["operation"])
        self.settle(old["id"])
        self.pushed("orch/demo/next", self.tip)
        self.assertTrue(self.effect("push", INTO, "--commit", self.tip)["duplicate"])


class AskedAgain(test_intake.CardFixture):
    """S4 put to the owner again on a decision card, in a run whose kickoff answers allowed nothing."""

    told_boss, record_above, cancel_above = StoppedAbove.told_boss, StoppedAbove.record_above, StoppedAbove.cancel_above

    def setUp(self):
        super().setUp()
        test_grant_by_letter.records_only(self.ledger)
        self.said = []
        self.edit(mergeStack=True, pushBranches=True, openPullRequest=True)

    def edit(self, **allowed):
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"],
                  authority={"pushBranches": False, "openPullRequest": False, "offLimits": [], **allowed})
        return self.ok("sync", seen=False)["authority"]

    def ask(self, key, *texts):
        self.ledger("submit", filed({
            "template": "approval", "question": "What may leave the workspace?", "why": "The kickoff answer was no.",
            "now": "Two branches wait.", "no_recommendation": "It is your call.", "blocks": [f"{self.workspace.name}/dates"],
            "options": [{"text": text} for text in texts]}))
        self.said.append(self.present(key))

    def say(self, key, words):
        ref = f"M-{len(self.said)}"
        self.said.append(self.answer(words, protocolMessageID=ref))
        self.publish(*self.said)
        self.enter()
        self.ok("reply-card", "--part", key, "--source-ref", ref, "--principal", "owner", "--text", words, *self.writer())

    def open_pr(self, call):
        return call("effect", "--intend", "open-pr", "--target", "work", "--base", "main", *self.writer())

    def test_the_owners_letter_on_the_same_options_widens_the_plan_and_a_later_one_narrows_it(self):
        self.assertIn("link-ruling", self.open_pr(self.refused))
        self.ask("D2", *S4)
        self.say("D2", "D2d")
        self.assertTrue(self.ok("sync")["authority"]["mergeStack"])
        self.open_pr(self.ok)
        self.assertIn("root is not a Git repository", self.refused("effect", "--intend", "push", "--target", "work", *self.writer()))
        # The owner's edit of that message takes the permission away before any sync.
        said = self.said[-1]
        self.publish(self.said[0], {**said, "editedAt": ago(0), "protocolMessageVersion": 2})
        self.refused("effect", "--intend", "open-pr", "--target", "other", "--base", "main", *self.writer())
        self.publish(*self.said)
        self.ask("D3", *S4)
        self.say("D3", "D3b")
        self.assertIn("no authenticated grant", self.refused("effect", "--intend", "open-pr", "--target", "other", "--base", "main", *self.writer()))
        self.assertEqual(self.edit(pushBranches=True, openPullRequest=True)["openPullRequest"], False)

    def test_an_answer_to_anything_else_widens_nothing(self):
        self.ask("D2", "Yes, open pull requests.", "No.")
        self.say("D2", "D2a")
        self.assertFalse(self.edit(openPullRequest=True)["openPullRequest"])
        self.open_pr(self.refused)

    def test_a_linked_answer_also_holds_for_a_second_run_of_the_goal(self):
        self.ask("D2", *S4)
        self.say("D2", "D2c")
        self.use("two")
        wider = {"pushBranches": True, "openPullRequest": True, "mergeStack": True, "offLimits": []}
        self.plan(self.research, self.review, rootSlug="two", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"], authority=wider)
        # init runs before the lead's conversation can be read for this run, so sync takes the answer once resume has.
        self.assertIn("run resume, then sync", " ".join(self.ok("init", "--goal", self.goal)["warnings"]))
        self.enter()
        self.assertEqual(self.ok("sync")["authority"], {**wider, "mergeStack": False})
        self.open_pr(self.ok)

    def slice_below(self):
        """A second-level run under this one, once the owner's answer D2c allowed both to push and open pull requests."""
        self.ask("D2", *S4)
        self.say("D2", "D2c")
        self.assertTrue(self.ok("sync")["authority"]["openPullRequest"])
        above, brief = self.workspace, self.root / "slice.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        self.enter()
        self.observe()
        self.ok("reserve", "--task", "dates")
        self.send_assignment("dates", "sublead", "--brief", brief, "--route", "transfer", "--collect", "report")
        self.use("slice")
        wider = {"pushBranches": True, "openPullRequest": True, "mergeStack": True, "offLimits": []}
        self.plan(self.research, self.review, rootSlug="slice", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"], authority=wider)
        done = self.ok("init", "--depth", 2, "--parent-run", above, writer="sublead")
        self.assertEqual(done["authority"], {**wider, "mergeStack": False})
        return above, self.workspace

    def opener(self, above, below):
        """What opens a pull request in the run below, then returns to the run above."""
        def opens(name, call):
            subprocess.run([sys.executable, "-B", str(SCRIPT), "checkpoint", "--root", self.root, "--handle", "sublead"],
                           env=self.env, capture_output=True, check=True)
            self.workspace = below
            done = call("effect", "--intend", "open-pr", "--target", name, "--base", "main", "--writer",
                        "sublead", "--seen", self.ok("next")["token"])
            self.workspace = above
            return done
        return opens

    def test_a_second_level_run_gets_what_a_linked_answer_gave_the_run_above(self):
        self.slice_below()

    def test_an_edited_answer_above_holds_below_until_it_is_given_again(self):
        above, below = self.slice_below()
        opens = self.opener(above, below)
        opens("first", self.ok)
        said = list(self.said)
        self.publish(said[0], {**said[1], "editedAt": ago(0), "protocolMessageVersion": 2})
        self.enter()
        self.refused("effect", "--intend", "open-pr", "--target", "own", "--base", "main", *self.writer())
        for name in ("first", "second"):
            self.assertIn(f"the run above, {above.resolve()}, no longer holds openPullRequest", opens(name, self.refused))
        self.assertFalse(self.ok("next")["authority"]["openPullRequest"])
        opens("second", self.refused)
        self.said = [said[0]]
        self.ask("D3", *S4)
        self.say("D3", "D3c")
        opens("second", self.ok)
        # A lead that cannot read the owner's messages has seen no edit.
        self.publish(*self.said[:-1], {**self.said[-1], "editedAt": ago(0), "protocolMessageVersion": 2})
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.root / "missing.json")
        self.ok("sync", *self.writer())
        opens("third", self.ok)

    def test_an_edit_any_run_of_the_goal_above_noticed_holds_below(self):
        above, below = self.slice_below()
        opens = self.opener(above, below)
        self.use("two")
        self.plan(self.research, self.review, rootSlug="two", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("init", "--goal", self.goal)
        self.enter()
        two, said = self.workspace, self.said[1]
        opens("first", self.ok)
        self.publish(self.said[0], {**said, "editedAt": ago(0), "protocolMessageVersion": 2})
        self.workspace = two
        self.ok("sync", *self.writer())
        self.assertFalse((above / "noticed.json").exists())
        self.assertIn(f"the run above, {above.resolve()}, no longer holds openPullRequest", opens("second", self.refused))
        self.publish(*self.said)
        self.workspace = two
        self.ok("sync", *self.writer())
        opens("second", self.ok)

    def test_the_owners_answer_below_counts_whatever_the_run_above_holds(self):
        wider = {"pushBranches": True, "openPullRequest": True, "mergeStack": True, "offLimits": []}
        self.use("above")
        self.above = self.workspace
        self.plan(task("slice"), rootSlug="above", repoUrl=None, baseBranch=None, authority=wider)
        self.ok("init", writer="boss")
        self.ok("dispatch", "--task", "slice", "--handle-id", "lead", "--handle-kind", "thread", writer="boss",
                seen=self.ok("next")["token"])
        self.use("slice")
        self.plan(self.research, self.review, rootSlug="slice", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"], authority=wider)
        self.ok("init", "--depth", 2, "--parent-run", self.above)
        self.enter()
        self.open_pr(self.ok)

        def above(*command, **kwargs):
            below, self.workspace = self.workspace, self.above
            self.ok(*command, writer="boss", **{"seen": self.ok("next")["token"] if not kwargs else None, **kwargs})
            self.workspace = below

        def other(name):
            return ("effect", "--intend", "open-pr", "--target", name, "--base", "main", *self.writer())
        self.use("above")
        self.plan(task("slice"), rootSlug="above", repoUrl=None, baseBranch=None)
        self.use("slice")
        above("sync", seen=False)
        self.assertIn("no longer holds openPullRequest", self.refused(*other("narrowed")))
        self.ask("D2", *S4)
        self.say("D2", "D2c")
        self.ok(*other("narrowed"))
        above("complete", "--task", "slice", "--result", "error")
        above("dispatch", "--task", "slice", "--handle-id", "lead-2", "--handle-kind", "thread")
        self.ok(*other("replaced"))
        self.assertTrue(self.ok("next")["authority"]["openPullRequest"])
        self.cancel_above()
        self.assertIn("cancelled the goal of the run above", self.refused(*other("cancelled")))

    def test_a_run_from_before_comes_under_these_rules_by_the_same_answer(self):
        self.edit_state(lambda state: state["run"].pop("kickoffAuthority"))
        self.open_pr(self.refused)
        self.ask("D2", *S4)
        self.say("D2", "D2c")
        self.edit(pushBranches=True, openPullRequest=True)
        self.open_pr(self.ok)


if __name__ == "__main__":
    unittest.main()
