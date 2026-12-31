"""What the owner's kickoff answers let the lead do without another grant: push and open a pull
request. And the one command that lets an effect run when no checkpoint protects it yet."""

import json
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from test_lifecycle import OWNER
from test_run import SCRIPT, Workspace, task
import test_workspace

ALLOWS = {"pushBranches": True, "openPullRequest": True, "offLimits": []}


class Effects(Workspace):
    def write_args(self):
        return "--writer", "lead", "--seen", self.ok("next")["token"]

    def effect(self, action, target, *extra, call=None):
        return (call or self.ok)("effect", "--intend", action, "--target", target, *extra, *self.write_args())

    def denied(self, action, target, *extra):
        return self.effect(action, target, *extra, call=self.refused)

    def rule(self, ref, action, target, *flags):
        self.permission(ref, action, target, "deny" if flags else "allow")
        self.ok("grant", *OWNER, "--action", action, "--target", target, *flags, "--source-ref", ref, *self.write_args())

    def from_before(self):
        """A run whose init recorded nothing about kickoff answers, as the recorder before them wrote it."""
        self.edit_state(lambda state: state["run"].pop("kickoffAuthority"))


class Answers(Effects):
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
        for target in ("main", "origin/main", "refs/heads/develop", "origin/release/next", "work:main", "refs/tags/v1", "+main"):
            with self.subTest(target):
                self.assertIn("takes the owner's grant", self.denied("push", target))
        self.rule("msg-1", "push", "main")
        self.effect("push", "main")

    def test_a_run_from_before_needs_the_grants_it_always_did(self):
        self.start(task("a"), authority=ALLOWS)
        self.from_before()
        for action in ("push", "open-pr"):
            self.assertIn("no authenticated grant", self.denied(action, "feature"))
        self.rule("msg-1", "push", "feature")
        self.effect("push", "feature")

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
