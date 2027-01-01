"""What the owner's kickoff answers let the lead do without another grant: push, open a pull request and merge the
run's own stacked branches. And the one command that lets an effect run when no checkpoint protects it yet."""

import json
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from test_lifecycle import OWNER
from test_run import BRIEF, PASS, SCRIPT, Repository, task
import test_workspace

ALLOWS = {"pushBranches": True, "openPullRequest": True, "offLimits": []}
STACKS = {**ALLOWS, "mergeStack": True}
INTO, TOP = "orch/demo/integration", "orch/demo/a"


class Effects(Repository):
    """A run whose repository has a bare remote with main as its default branch."""

    def setUp(self):
        super().setUp()
        remote = tempfile.TemporaryDirectory()
        self.addCleanup(remote.cleanup)
        self.remote = remote.name
        self.git("init", "--bare", "-q", "-b", "main", self.remote)
        self.git("remote", "add", "origin", self.remote)
        self.git("push", "-q", "origin", "main")

    def write_args(self):
        return "--writer", "lead", "--seen", self.ok("next")["token"]

    def effect(self, action, target, *extra, call=None):
        if action == "push" and "--commit" not in extra:
            extra += ("--commit", self.git("rev-parse", "main"))
        if action == "open-pr" and "--base" not in extra:
            extra += ("--base", "main")
        return (call or self.ok)("effect", "--intend", action, f"--target={target}", *extra, *self.write_args())

    def settle(self, op):
        self.ok("effect", "--settle", op, "--outcome", "done", "--evidence", "remote shows it", *self.write_args())

    def pushed(self, target, commit):
        """The lead's push on the kickoff answer, from its intent to its receipt."""
        op = self.effect("push", target, "--commit", commit)["operation"]
        self.assertIsNone(op["grant"])
        self.assertTrue(self.ok("effect", "--check", op["id"], *self.write_args())["authorized"])
        self.git("push", "-q", "origin", f"{commit}:refs/heads/{target}")
        self.settle(op["id"])

    def denied(self, action, target, *extra):
        return self.effect(action, target, *extra, call=self.refused)

    def rule(self, ref, action, target, *flags):
        self.permission(ref, action, target, "deny" if flags else "allow")
        self.ok("grant", *OWNER, "--action", action, "--target", target, *flags, "--source-ref", ref, *self.write_args())

    def from_before(self):
        """A run whose init recorded nothing about kickoff answers, as the recorder before them wrote it."""
        self.edit_state(lambda state: state["run"].pop("kickoffAuthority"))


class Answers(Effects):
    quality = test_workspace.Assignment.quality

    def test_the_kickoff_answer_covers_push_and_open_pr_and_false_still_refuses(self):
        self.start(task("a"), authority=ALLOWS)
        for action in ("push", "open-pr"):
            self.assertIsNone(self.effect(action, "orch/demo/a")["operation"]["grant"])
        self.plan(task("a"), authority={**ALLOWS, "pushBranches": False, "openPullRequest": False})
        self.ok("sync", seen=False)
        for action in ("push", "open-pr"):
            self.assertIn("no authenticated grant", self.denied(action, "orch/demo/b"))
        self.rule("msg-1", "push", "orch/demo/b")
        self.assertTrue(self.effect("push", "orch/demo/b")["operation"]["grant"])

    def test_a_prohibition_wins_however_either_side_spells_the_branch(self):
        self.start(task("a"), authority=ALLOWS)
        for number, (denied, spelled) in enumerate((("feature", "origin/feature"), ("origin/other", "other"),
                                                    ("third", "refs/heads/third"))):
            self.rule(f"msg-{number}", "push", denied, "--deny")
            self.assertIn("prohibited push", self.denied("push", spelled))
        self.rule("msg-9", "open-pr", "*", "--deny")
        self.assertIn("prohibited open-pr", self.denied("open-pr", "feature"))

    def test_a_push_to_a_branch_the_owner_merges_into_takes_a_grant(self):
        self.start(task("a"), authority=ALLOWS, baseBranch="develop", prBase="release/next")
        for target in ("main", "origin/main", "refs/heads/develop", "origin/release/next", "work:main", "refs/tags/v1", "+main",
                       "origin/HEAD"):
            with self.subTest(target):
                self.assertIn("takes the owner's grant", self.denied("push", target))
        self.rule("msg-1", "push", "main")
        self.effect("push", "main")

    def test_a_run_from_before_needs_the_grants_it_always_did(self):
        self.start(task("a"), authority=ALLOWS)
        self.from_before()
        for action in ("push", "open-pr"):
            self.assertIn("no authenticated grant", self.denied(action, "feature"))
        self.assertIn("name a concrete guarded action", self.denied("merge", "feature"))
        self.rule("msg-1", "push", "feature")
        self.effect("push", "feature")
        # An edit of the plan is not the owner's answer, so it changes none of this.
        self.plan(task("a"), authority=STACKS)
        self.assertFalse(self.ok("sync", seen=False)["authority"]["mergeStack"])
        self.assertIn("no authenticated grant", self.denied("open-pr", "other"))
        self.rule("msg-2", "*", "*")
        self.assertIn("name a concrete guarded action", self.denied("merge", "feature"))

    def test_the_rules_line_and_the_brief_say_what_the_run_may_merge(self):
        # The narrower answer comes second: only the owner's own answer could widen the first.
        for authority, may in ((STACKS, "Merge only checked stacked branches."), (ALLOWS, "Merging needs a grant.")):
            self.plan(test_workspace.Assignment.research, authority=authority)
            if (self.workspace / "state.json").exists():
                self.ok("sync", seen=False)
            else:
                self.ok("init")
                self.quality("freeze")
            line, = [r for r in self.ok("next")["rules"] if r.startswith("Authority: ")]
            self.assertTrue(line.endswith(may), line)
            self.assertEqual("The lead merges this run's branches into its integration branch once each passes its check "
                             "and CI. Merging into the default or base branch stays the owner's."
                             in self.quality("brief", "--task", "dates"), authority is STACKS)


class Store(Effects):
    """A seated run, whose effects wait for a checkpoint."""

    def setUp(self):
        super().setUp()
        self.state_home = tempfile.TemporaryDirectory()
        self.addCleanup(self.state_home.cleanup)
        self.env["XDG_STATE_HOME"] = self.state_home.name
        for name in ("ORCHESTRATE_STORE", "AMP_ORB"):
            self.env.pop(name, None)

    def command(self, words):
        command, = [part for part in words.split("`") if " --handle " in part]
        return shlex.split(command)

    def run_command(self, words):
        done = subprocess.run(self.command(words), capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_hold_names_one_command_and_a_push_follows_it(self):
        self.start(test_workspace.Assignment.research, authority=ALLOWS)
        why = self.denied("push", "feature")
        self.assertIn("until a verified durable checkpoint exists", why)
        self.assertNotIn("owner", why)
        self.assertTrue(self.command(why)[-1].startswith(str(Path(self.state_home.name) / "orchestrate")))
        self.assertEqual(self.ok("next")["pendingEffects"], [])
        self.run_command(why)
        self.assertTrue(self.ok("next")["storage"]["current"])
        op = self.effect("push", "feature")["operation"]["id"]
        # The protection stands: without a current checkpoint the same effect waits again.
        for path in Path(self.state_home.name).rglob("checkpoints/*/*.json"):
            path.write_text("{}")
        self.assertIn("checkpoint --root", self.refused("effect", "--check", op, *self.write_args()))
        self.assertIn("until a verified durable checkpoint exists", self.denied("push", "other"))

    def test_the_folder_is_the_one_the_environment_or_the_adapter_names(self):
        self.harness = "Amp"
        self.start(test_workspace.Assignment.research, authority=ALLOWS)
        self.env["AMP_ORB"] = "1"
        self.assertIn(str((self.root / ".amp/in/orb-backup").resolve()), [str(Path(w).resolve()) for w in
                                                                        self.command(self.denied("push", "feature"))])
        self.env["ORCHESTRATE_STORE"] = str(self.root / "named")
        self.assertIn(str((self.root / "named").resolve()), self.command(self.denied("push", "feature")))

    def test_a_held_close_names_the_command_too(self):
        self.start(test_workspace.Assignment.research, authority={**ALLOWS, "closeWorkers": False})
        self.run_command(f"`{sys.executable} -B {SCRIPT} resume --root {self.root} --handle lead`")
        self.ok("adopt", "--handle-id", "T-old", "--note", "Work retained in the report")
        self.rule("msg-1", "archive", "T-old")
        listing = Path(self.briefs.name) / "listing.json"
        listing.write_text(json.dumps({"workers": [{"handle": "T-old", "state": "idle", "archived": False, "uniqueEvidence": []}]}))
        self.ok("observe", "--source", "host", "--file", listing, *self.write_args())
        hold, = self.ok("reconcile")["holds"]
        step, = [s for s in self.ok("next")["doNow"] if "T-old" in s]
        for words in (hold["why"], step, self.denied("archive", "T-old")):
            self.assertIn("resume", self.command(words))


class Stack(Effects):
    """One checked task on a branch stacked on the integration branch, both pushed."""

    def setUp(self):
        super().setUp()
        self.tasks = [task("a"), task("b"), task("check", "verifier", verifies="a"), task("check-b", "verifier", verifies="b")]
        self.start(*self.tasks, authority=STACKS)
        op = self.effect("push", f"origin/{INTO}")["operation"]["id"]
        self.git("push", "-q", "origin", f"main:refs/heads/{INTO}")
        self.settle(op)
        self.tip = self.work("a")

    def work(self, name, start="main"):
        """The worker's branch, pushed and handed off."""
        self.dispatch(name, "--handle-kind", "thread", "--route", "push",
                      "--start-commit", self.git("rev-parse", start))
        tip = self.branch(f"orch/demo/{name}", start, f"packages/{name}/new.py")
        self.git("push", "-q", "origin", f"orch/demo/{name}")
        self.finish(name, PASS.replace("feature/actual", f"orch/demo/{name}"))
        return tip

    def check(self, name="check", target="a", at=None):
        self.dispatch(name, "--handle-kind", "thread")
        self.finish(name, f"## Verification\nunit-test-verified\n## Target\n`{target}` at `{at or self.tip}`\n")

    def record(self, name="a", tip=None):
        self.integrate(name, "--commit", tip or self.tip, "--ref", f"orch/demo/{name}")

    def ci(self, commit=None, **checks):
        return json.dumps({"commit": commit or self.tip, "source": "https://ci.example.org/runs/1",
                           "checks": checks or {"tests": "passed", "lint": "passed"}})

    def merge(self, target=INTO, source=TOP, commit=None, ci=True, call=None):
        evidence = () if ci is None else ("--ci-passed", self.ci(commit) if ci is True else ci)
        return self.effect("merge", target, "--source", source, "--commit", commit or self.tip, *evidence, call=call)

    def held(self, **kwargs):
        why = self.merge(call=self.refused, **kwargs)
        self.assertEqual([op for op in self.lifecycle()["operations"] if op["action"] == "merge"], [])
        return why

    def lifecycle(self):
        return json.loads((self.workspace / "lifecycle.json").read_text())


class Merge(Stack):
    def test_a_checked_integrated_branch_merges_and_an_unproven_one_does_not(self):
        self.assertIn("not recorded as integrated", self.held())
        self.check()
        self.assertIn("not recorded as integrated", self.held())
        self.record()
        for ci in (None, "  "):
            self.assertIn("CI result", self.held(ci=ci))
        op = self.merge(target=f"origin/{INTO}")["operation"]
        self.assertEqual((op["grant"], op["source"], op["commit"]), (None, TOP, self.tip))
        self.assertTrue(self.ok("effect", "--check", op["id"], *self.write_args())["authorized"])
        self.ok("effect", "--settle", op["id"], "--outcome", "done", "--evidence", "remote shows it", *self.write_args())
        self.assertTrue(self.merge(target=f"origin/{INTO}")["duplicate"])

    def test_a_task_without_a_passed_check_holds_the_branch_that_carries_it(self):
        self.tasks = [t for t in self.tasks if t["name"] != "check"]
        self.plan(*self.tasks, authority=STACKS)
        self.ok("sync", seen=False)
        self.record()
        self.assertIn("a, which has no passed independent check", self.held())
        # Its work travels in the branch stacked on it, however well that one was checked.
        tip = self.work("b", self.tip)
        self.check("check-b", "b", tip)
        self.record("b", tip)
        self.assertIn("a, which has no passed independent check", self.held(source="orch/demo/b", commit=tip))
        self.tasks.append(task("check", "verifier", verifies="a"))
        self.plan(*self.tasks, authority=STACKS)
        self.ok("sync", seen=False)
        self.check()
        self.merge(source="orch/demo/b", commit=tip)

    def test_one_check_of_the_combined_result_covers_the_branch_it_read(self):
        self.tasks = [t for t in self.tasks if t["name"] == "a"] + [task("final", "verifier", dependsOn=["a"])]
        self.plan(*self.tasks, authority=STACKS)
        self.ok("sync", seen=False)
        self.record()
        self.assertIn("no passed independent check", self.held())
        brief = self.brief("final", text=BRIEF + f"The integration candidate is {self.tip}.\n")
        self.dispatch("final", "--handle-kind", "thread", "--brief", str(brief), "--candidate-ref", TOP)
        self.finish("final", f"## Verification\nunit-test-verified\n## Target\n`{TOP}` at `{self.tip}`\n")
        self.merge()

    def test_a_check_of_an_earlier_commit_does_not_cover_what_came_after(self):
        self.check(at=self.first)
        self.record()
        self.assertIn("no passed independent check", self.held())

    def test_commits_no_checked_task_recorded_hold_the_branch(self):
        self.check()
        self.record()
        self.git("checkout", "-q", TOP)
        self.write("packages/a/late.py")
        late = self.commit("late")
        self.git("push", "-q", "origin", TOP)
        self.assertIn(f"is not at {self.tip[:12]}", self.held())
        self.assertIn(late[:12], self.held(commit=late))

    def test_the_head_must_still_be_the_one_ci_passed_when_the_merge_runs(self):
        self.check()
        self.record()
        op = self.merge()["operation"]["id"]
        self.git("push", "-q", "-f", "origin", f"main:refs/heads/{TOP}")
        self.assertIn("is not at", self.refused("effect", "--check", op, *self.write_args()))

    def test_the_owner_keeps_the_default_base_and_unpushed_targets(self):
        self.check()
        self.record()
        self.assertIn("base branch", self.held(target="main"))
        self.git("push", "-q", "origin", "main:refs/heads/elsewhere")
        self.assertIn("not a branch this run pushed", self.held(target="elsewhere"))
        # The remote says which branch is its default, whatever it is called and whoever pushed it.
        self.pushed("trunk", self.second)
        self.git("--git-dir", self.git("remote", "get-url", "origin"), "symbolic-ref", "HEAD", "refs/heads/trunk")
        self.assertIn("default branch", self.held(target="origin/trunk"))
        self.rule("msg-1", "merge", "main")
        self.assertTrue(self.effect("merge", "main")["operation"]["grant"])

    def test_the_answer_must_be_there_and_a_prohibition_beats_it(self):
        self.check()
        self.record()
        for authority in (ALLOWS, {**ALLOWS, "mergeStack": False}):
            self.plan(*self.tasks, authority=authority)
            self.ok("sync", seen=False)
            self.assertIn("mergeStack is not true", self.held())
        self.plan(*self.tasks, authority=STACKS)  # what the owner's kickoff answer allowed, so no wider than it
        self.ok("sync", seen=False)
        op = self.merge()["operation"]["id"]
        self.rule("msg-1", "merge", f"origin/{INTO}", "--deny")
        self.assertIn("prohibited merge", self.refused("effect", "--check", op, *self.write_args()))
        self.assertIn("prohibited merge", self.merge(call=self.refused))
