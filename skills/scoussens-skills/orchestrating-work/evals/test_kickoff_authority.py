"""What the owner's kickoff answers let the lead do without another grant: push and open a pull
request."""

from test_lifecycle import OWNER
from test_run import Workspace, task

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
