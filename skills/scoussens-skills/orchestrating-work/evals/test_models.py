"""Seats that name a model family: which version a run launches, and when that changes."""

import json
import subprocess
import sys

from test_run import SCRIPT, SONNET, Workspace, task

LEVELS = ["low", "medium", "high", "xhigh"]


def listing(*extra, **efforts):
    """A harness's model list. A keyword replaces the efforts of the model whose family it names."""
    rows = [("anthropic/claude-haiku-5-5", LEVELS), ("anthropic/claude-sonnet-5-5", LEVELS),
            ("anthropic/claude-opus-5-9", LEVELS), ("anthropic/claude-opus-5", LEVELS),
            ("anthropic/claude-fable-5-2", LEVELS), ("openai/gpt-6.3-astra", LEVELS), ("openai/gpt-6-astra", LEVELS), *extra]
    return {"models": [{"id": name, "efforts": next((e for f, e in efforts.items() if f in name), levels)}
                       for name, levels in rows]}


class Families(Workspace):
    work = [{"name": "dates", "type": "worker", "scopedGoal": "Reconcile dates", "seat": "judgment",
             "seatReason": "Two sources disagree"},
            {"name": "copy", "type": "worker", "scopedGoal": "Copy the table", "seat": "general", "seatReason": "Clear checks"}]

    def setUp(self):
        super().setUp()
        self.config = self.root / ".nthplusio-skills/config.json"
        self.seats()

    def seats(self, **seats):
        self.config.write_text(json.dumps({"schema_version": 1, "sections": {
            "orchestrate": {"seats": seats}, "decisions": {"publication": "file"}}}))

    def list(self, *extra, **efforts):
        path = self.root / "models.json"
        path.write_text(json.dumps(listing(*extra, **efforts)))
        return "--models", path

    def models(self):
        return {row["name"]: row["model"] for row in self.state()["tasks"]}

    def choice(self, name, *rows):
        """What `name` means in a list of just these models, through a seat of a real plan check."""
        others = dict.fromkeys(("lead", "lead_hard", "general", "mechanical", "verifier", "sublead", "step_up"), "sonnet@high")
        self.seats(**others, judgment=f"{name}@high")
        self.plan(*self.work)
        done = self.run_cli("init", *self.list(*rows))
        if done.returncode:
            return done.stderr
        (self.workspace / "state.json").rename(self.workspace / "old.json")
        found = json.loads(done.stdout)
        return found["seats"]["judgment"].partition("@")[0]

    def test_defaults_need_the_harness_list_and_take_its_latest_versions(self):
        self.plan(*self.work)
        self.assertIn("pass it with --models", self.refused("init"))
        self.assertIn("pass it with --models", self.refused("check"))
        newer = self.list(("anthropic/claude-opus-5-10", LEVELS))  # As text, 5-9 sorts above 5-10.
        self.ok("check", *newer)
        self.assertEqual(self.ok("init", *newer)["seats"]["lead"], "anthropic/claude-opus-5-10@high")
        self.assertEqual(self.models(), {"dates": "anthropic/claude-opus-5-10@medium", "copy": "anthropic/claude-sonnet-5-5@high"})

    def test_a_name_finds_its_family_and_no_neighbour(self):
        cases = [
            ("astra", "openai/gpt-6.3-astra", ()),
            ("anthropic/opus", "anthropic/claude-opus-5-9", (("other/claude-opus-6", LEVELS),)),
            ("opus", "anthropic/claude-opus-5-9", (("anthropic/claude-opus-6-fast", LEVELS),)),
            ("opus", "anthropic/claude-opus-5-9", (("~anthropic/claude-opus-latest", LEVELS),)),
            ("opus", "anthropic/claude-opus-5-9", (("anthropic/claude-opus-5-20991231", LEVELS),)),
            ("flash", "gemini", (("google/gemini-4-flash", LEVELS), ("z/glm-5-flash", LEVELS))),
            ("opus", "other/claude-opus", (("other/claude-opus-5-9", LEVELS),)),
            ("opsu", "offers no opsu", ()),
            ("anthropic/claude-opus-5-8", "does not offer", ()),
        ]
        for number, (name, expected, rows) in enumerate(cases):
            with self.subTest(name=name, rows=rows):
                self.workspace = self.root / ".orchestrate" / f"case-{number}"
                self.workspace.mkdir()
                found = self.choice(name, *rows)
                (self.assertIn if found.startswith("error") else self.assertEqual)(expected, found)

    def test_the_owner_hears_about_a_newer_version_that_was_not_used(self):
        self.seats(judgment="anthropic/claude-opus-5@high")
        self.plan(*self.work)
        begun = self.ok("init", *self.list(("anthropic/claude-sonnet-5-6", [])))
        self.assertEqual(self.models(), {"dates": "anthropic/claude-opus-5@high", "copy": "anthropic/claude-sonnet-5-5@high"})
        said = "\n".join(begun["warnings"])
        self.assertRegex(said, r"seats\.judgment names anthropic/claude-opus-5, but .*claude-opus-5-9")
        self.assertRegex(said, r"seats\.general .*claude-sonnet-5-6 is newer, but the harness lists no efforts")

    def test_problems_that_would_only_show_later_are_reported_at_the_start(self):
        config = json.loads(self.config.read_text())
        config["sections"]["orchestrate"]["backup_seats"] = {"general": "opsu@high"}
        self.config.write_text(json.dumps(config))
        self.plan(*self.work)
        said = self.ok("check", *self.list())["warnings"]
        self.assertIn("backup_seats.general: the harness offers no opsu model", said)
        self.seats(**{seat: "anthropic/opus@high" for seat in ("lead", "lead_hard", "general", "judgment", "mechanical",
                                                                "verifier", "sublead", "step_up")})
        unchecked = [w for w in self.ok("init")["warnings"] if "nothing checked that the harness offers it" in w]
        self.assertEqual(len(unchecked), 8)

    def test_a_run_changes_version_only_when_given_a_new_list(self):
        self.plan(*self.work)
        self.ok("init", *self.list())
        before = self.models()
        newer = self.list(("anthropic/claude-opus-6", LEVELS))
        self.assertIn("--refresh-settings", self.refused("sync", *newer))
        self.ok("sync", "--refresh-settings")
        self.assertEqual(self.models(), before)
        self.ok("sync", "--refresh-settings", *newer)
        self.assertEqual(self.models(), {**before, "dates": "anthropic/claude-opus-6@medium"})
        self.assertIn("judgment from anthropic/claude-opus-5-9@medium to anthropic/claude-opus-6@medium",
                      self.state()["attention"][-1]["message"])

    def test_effort_must_be_one_the_model_offers(self):
        self.plan(*self.work)
        said = self.refused("init", *self.list(sonnet=["low", "max"]))
        self.assertIn("claude-sonnet-5-5 does not offer effort high; use one of low, max", said)
        # A seat this plan does not use may stay unresolved; the owner only hears about it.
        begun = self.ok("init", *self.list(haiku=["low"]))
        self.assertTrue([w for w in begun["warnings"] if w.startswith("seats.mechanical: ")])

    def test_a_retry_steps_to_the_next_effort_the_model_offers(self):
        self.plan(task("a", model=f"{SONNET}@low"))
        self.ok("init", *self.list(sonnet=["low", "high"]))
        self.dispatch("a")
        self.finish("a", "## Status\nblocked\n")
        self.ok("reassess", "--task", "a", "--capability-failure", "--evidence", "Worker missed nested conflicts",
                "--approach", "Construct cases from a truth table")
        self.assertEqual(self.ok("next")["retry"][0]["suggestedModel"], f"{SONNET}@high")

    def test_ranks_follow_a_family_to_its_next_version(self):
        final = {"name": "final", "type": "verifier", "dependsOn": ["dates", "copy"], "scopedGoal": "Check it all",
                 "seat": "verifier", "seatReason": "Independent check"}
        self.seats(lead="sonnet@high")
        self.plan(*self.work, final)
        begun = self.ok("init", *self.list(("anthropic/claude-opus-7", LEVELS), ("anthropic/claude-sonnet-7", LEVELS)))
        above = [w for w in begun["warnings"] if "ranks above the lead anthropic/claude-sonnet-7@high" in w]
        self.assertEqual([w.split(":")[0] for w in above], ["dates", "final"])

    def test_setup_questions_show_the_versions_the_run_will_use(self):
        def ask(*args):
            return subprocess.run([sys.executable, "-B", str(SCRIPT.with_name("kickoff.py")), "questions", "--root",
                                   str(self.root), *map(str, args)], capture_output=True, text=True, env=self.env)
        self.assertIn("--models", ask().stderr)
        full = json.loads(ask(*self.list()).stdout)
        self.assertIn("`anthropic/claude-opus-5-9@medium` for work that needs judgment", full["message"])
        self.assertEqual(full["warnings"], [])
        path = self.root / "short.json"
        path.write_text(json.dumps({"models": [m for m in listing()["models"] if "fable" not in m["id"]]}))
        self.assertEqual(json.loads(ask("--models", path).stdout)["warnings"], ["seats.lead_hard: the harness offers no fable model"])
