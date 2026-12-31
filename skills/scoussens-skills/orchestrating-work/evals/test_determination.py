"""Run with python3 -B -m unittest discover -s <this directory> -p 'test_determination.py' -v.

Every test runs scripts/determination.py as a command, the way a lead does, in a scratch directory outside any Git
repository, with an empty PATH and a home of its own. The expected routing is the policy table as the plan states
it, typed out here rather than read from the script.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parent.parent
SCRIPT = SKILL / "scripts" / "determination.py"
DECISIONS = SKILL / "scripts" / "decisions.py"
REFERENCE = SKILL / "references" / "determination.md"
ASK_FIELDS = ("--recommend", "a", "--because", "It comes first.", "--why", "The lead cannot settle it.", "--now", "Nothing started.",
              "--option", "first", "--option", "second")

# The policy as the plan states it: who settles each row at low, balanced and high.
POLICY = {
    "routine-method": ("worker", "worker", "worker"),
    "difficult-method": ("lead", "lead", "lead"),
    "minor-one": ("owner", "lead", "lead"),
    "minor-several": ("owner", "owner", "lead"),
    "material-one": ("owner", "owner", "lead"),
    "material-tradeoff": ("owner", "owner", "owner"),
    "irreversible": ("owner", "owner", "owner"),
}
EVIDENCE = ("--reversible", "Reverting is one commit.")
# One choice that falls in each row, as a lead describes it.
CHOICES = {
    "routine-method": ("--impact", "routine"),
    "difficult-method": ("--impact", "difficult"),
    "minor-one": ("--impact", "minor", "--criterion", "C1", *EVIDENCE),
    "minor-several": ("--impact", "minor", "--criterion", "C1", "--criterion", "C2", *EVIDENCE),
    "material-one": ("--impact", "material", "--criterion", "C1", *EVIDENCE),
    "material-tradeoff": ("--impact", "material", "--criterion", "C1", "--across-outcomes", *EVIDENCE),
    "irreversible": ("--impact", "goal", "--criterion", "C1"),
}


class CliTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / "bin").mkdir()
        self.work = self.root / "work"
        self.work.mkdir()
        self.ledger = self.root / "private" / "decisions.json"

    def env(self):
        return {"PATH": str(self.root / "bin"), "HOME": str(self.root), "XDG_CONFIG_HOME": str(self.root / "config"),
                "LC_ALL": "C", "PYTHONDONTWRITEBYTECODE": "1", "GIT_CEILING_DIRECTORIES": str(self.root)}

    def run_script(self, script, *args):
        done = subprocess.run([sys.executable, "-B", str(script), *args], cwd=str(self.work), env=self.env(),
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)
        return done

    def ok(self, *args):
        done = self.run_script(SCRIPT, *args)
        self.assertEqual((done.returncode, done.stderr), (0, ""), args)
        return json.loads(done.stdout)

    def refused(self, *args, needles=()):
        done = self.run_script(SCRIPT, *args)
        self.assertEqual((done.returncode, done.stdout), (1, ""), done.stderr)
        self.assertTrue(done.stderr.startswith("error: ") and done.stderr.count("\n") == 1, done.stderr)
        for needle in needles:
            self.assertIn(needle, done.stderr)

    def decisions(self, *args):
        done = self.run_script(DECISIONS, *args, "--ledger", str(self.ledger))
        self.assertEqual((done.returncode, done.stderr), (0, ""), args)
        return done.stdout.strip()


class EveryCell(CliTest):
    def test_each_row_at_each_level_goes_to_the_policy_actor(self):
        for row, actors in POLICY.items():
            for level, actor in zip(("low", "balanced", "high"), actors):
                with self.subTest(row=row, level=level):
                    out = self.ok("assess", "--level", level, *CHOICES[row])
                    self.assertEqual((out["row"], out["actor"], out["level"], out["policyVersion"]),
                                     (row, actor, level, 1))
                    self.assertEqual(out["record"], {"owner": "ask", "lead": "decided", "worker": None}[actor])

    def test_the_reference_shows_the_table_the_script_applies(self):
        table = subprocess.run([sys.executable, "-B", str(SCRIPT), "table"], capture_output=True, text=True,
                               check=True).stdout.strip()
        self.assertIn(table, REFERENCE.read_text(encoding="utf-8"))
        self.assertEqual(len(table.splitlines()), 2 + len(POLICY))


class Classification(CliTest):
    def test_when_unsure_the_more_consequential_row_applies(self):
        out = self.ok("assess", "--level", "high", "--impact", "minor", "--impact", "material", "--criterion", "C1",
                      *EVIDENCE)
        self.assertEqual((out["row"], out["actor"]), ("material-one", "lead"))
        out = self.ok("assess", "--level", "balanced", "--impact", "minor", "--impact", "material", "--criterion",
                      "C1", *EVIDENCE)
        self.assertEqual((out["row"], out["actor"]), ("material-one", "owner"))
        out = self.ok("assess", "--level", "high", "--impact", "goal", "--impact", "minor", "--criterion", "C1",
                      *EVIDENCE)
        self.assertEqual((out["row"], out["actor"]), ("irreversible", "owner"))

    def test_a_claim_of_reversibility_needs_evidence(self):
        for extra in ((), ("--reversible", "   ")):
            with self.subTest(extra=extra):
                out = self.ok("assess", "--level", "high", "--impact", "minor", "--criterion", "C1", *extra)
                self.assertEqual((out["row"], out["actor"]), ("irreversible", "owner"))

    def test_a_method_that_changes_a_criterion_is_at_least_a_minor_detail(self):
        out = self.ok("assess", "--level", "balanced", "--impact", "routine", "--criterion", "C1", *EVIDENCE)
        self.assertEqual((out["row"], out["actor"]), ("minor-one", "lead"))
        out = self.ok("assess", "--level", "low", "--impact", "difficult", "--criterion", "C1", *EVIDENCE)
        self.assertEqual((out["row"], out["actor"]), ("minor-one", "owner"))

    def test_a_material_choice_across_several_criteria_goes_to_the_owner_even_at_high(self):
        out = self.ok("assess", "--level", "high", "--impact", "material", "--criterion", "C1", "--criterion", "C2",
                      *EVIDENCE)
        self.assertEqual((out["row"], out["actor"]), ("material-tradeoff", "owner"))

    def test_a_choice_spanning_runs_uses_the_least_delegated_level(self):
        out = self.ok("assess", "--level", "high", "--level", "low", "--level", "balanced", *CHOICES["minor-one"])
        self.assertEqual((out["level"], out["actor"]), ("low", "owner"))

    def test_inputs_that_name_no_row_are_refused(self):
        self.refused("assess", "--level", "balanced", "--impact", "minor", needles=("--criterion",))
        self.refused("assess", "--level", "balanced", needles=("--impact",))
        self.refused("assess", "--level", "balanced", "--impact", "huge", needles=("huge",))
        self.refused("assess", "--level", "extreme", "--impact", "routine", needles=("extreme",))


class Rulings(CliTest):
    def setUp(self):
        super().setUp()
        self.decisions("add", "--question", "Which date wins?", *ASK_FIELDS)  # D1 stays open
        self.decisions("add", "--question", "Which title?", *ASK_FIELDS)  # D2 is answered
        self.decisions("shown", "D2", "--where", "reply")
        self.decisions("answer", "D2", "--ruling", "The short one.", "--source", "owner", "--where", "reply")
        self.decisions("add", "--kind", "decided", "--question", "Kept the newer date", "--why", "Lead chose.")  # D3
        self.decisions("add", "--kind", "decided", "--question", "Dropped the appendix", "--why", "Lead chose.")  # D4
        self.decisions("veto", "D4", "--ruling", "Keep it.")
        self.decisions("add", "--question", "Which colour?", *ASK_FIELDS)  # D5 is withdrawn
        self.decisions("withdraw", "D5", "--reason", "The brief settles it.")

    def assess(self, ruling):
        return self.ok("assess", "--level", "high", *CHOICES["minor-one"], "--ruling", ruling, "--ledger",
                       str(self.ledger))

    def test_an_open_ask_is_never_settled_in_the_meantime(self):
        out = self.assess("D1")
        self.assertEqual((out["actor"], out["follows"], out["record"], out["ledgerFlags"]), ("owner", "D1", None, []))

    def test_an_answer_a_veto_and_a_standing_choice_are_followed(self):
        for ident in ("D2", "D3", "D4"):
            with self.subTest(ruling=ident):
                out = self.assess(ident)
                self.assertEqual((out["actor"], out["follows"], out["record"]), ("ruling", ident, None))

    def test_a_withdrawn_ask_rules_nothing(self):
        out = self.assess("D5")
        self.assertEqual((out["actor"], out["row"], out["follows"]), ("lead", "minor-one", None))

    def test_superseded_answer_no_longer_rules(self):
        self.decisions("supersede", "D2", "--by", "D4")
        self.refused("assess", "--level", "high", *CHOICES["minor-one"], "--ruling", "D2", "--ledger",
                     str(self.ledger), needles=("superseded by D4",))

    def test_a_ruling_needs_an_explicit_ledger_that_holds_it(self):
        self.refused("assess", "--level", "high", *CHOICES["minor-one"], "--ruling", "D1", needles=("--ledger",))
        self.refused("assess", "--level", "high", *CHOICES["minor-one"], "--ruling", "D9", "--ledger",
                     str(self.ledger), needles=("D9",))


class Ledger(CliTest):
    """The flags assess prints record the determination in a ledger kept outside any Git repository."""

    def test_assessments_round_trip_through_a_ledger_outside_git(self):
        self.assertFalse(any((d / ".git").exists() for d in (self.ledger.parent, *self.ledger.parent.parents)))
        owner = self.ok("assess", "--level", "balanced", *CHOICES["minor-several"], "--evidence", "Brief, line 4.")
        lead = self.ok("assess", "--level", "balanced", *CHOICES["minor-one"])
        worker = self.ok("assess", "--level", "balanced", *CHOICES["routine-method"])
        self.assertEqual(worker["ledgerFlags"], [])
        ask = self.decisions("add", "--question", "Which date wins?", *ASK_FIELDS, *owner["ledgerFlags"])
        choice = self.decisions("add", "--question", "Kept the newer date", "--why", "Lead chose.",
                                *lead["ledgerFlags"])
        entries = {e["id"]: e for e in json.loads(self.ledger.read_text(encoding="utf-8"))["entries"]}
        self.assertEqual((entries[ask]["kind"], entries[ask]["determination"]),
                         ("ask", {"actor": "owner", "level": "balanced", "policyVersion": 1, "row": "minor-several",
                                  "criteria": ["C1", "C2"],
                                  "evidence": ["Reverting is one commit.", "Brief, line 4."]}))
        self.assertEqual((entries[choice]["kind"], entries[choice]["determination"]["actor"],
                          entries[choice]["determination"]["row"]), ("decided", "lead", "minor-one"))
        default = self.run_script(DECISIONS, "list")  # outside Git there is no default ledger to fall back to
        self.assertEqual(default.returncode, 1)
        self.assertIn("--ledger", default.stderr)


class Level(CliTest):
    def write_repository_config(self, value):
        path = self.work / ".nthplusio-skills" / "config.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"schema_version": 1, "sections": {"orchestrate": {"determination": value}}}),
                        encoding="utf-8")

    def test_the_default_is_balanced(self):
        out = self.ok("level", "--root", str(self.work))
        self.assertEqual((out["level"], out["source"], out["policyVersion"]), ("balanced", "default", 1))

    def test_settings_then_an_explicit_override_for_this_run(self):
        self.write_repository_config("high")
        out = self.ok("level", "--root", str(self.work))
        self.assertEqual((out["level"], out["source"]), ("high", "repository"))
        out = self.ok("level", "--root", str(self.work), "--override", "low")
        self.assertEqual((out["level"], out["source"]), ("low", "override"))
        personal = self.root / "config" / "nthplusio-skills" / "config.json"
        personal.parent.mkdir(parents=True)
        personal.write_text(json.dumps({"schema_version": 1, "sections": {"orchestrate": {"determination": "low"}}}),
                            encoding="utf-8")
        out = self.ok("level", "--root", str(self.work))  # the repository's setting wins over the personal one
        self.assertEqual((out["level"], out["source"]), ("high", "repository"))
        self.assertEqual(self.ok("assess", "--root", str(self.work), *CHOICES["minor-several"])["actor"], "lead")
        self.assertEqual(self.ok("assess", "--root", str(self.work), "--override", "balanced",
                                 *CHOICES["minor-several"])["actor"], "owner")

    def test_an_unknown_level_is_refused_wherever_it_comes_from(self):
        self.refused("level", "--root", str(self.work), "--override", "max", needles=("max",))
        self.write_repository_config("extreme")
        self.refused("level", "--root", str(self.work), needles=("determination",))
        self.refused("assess", "--level", "high", "--root", str(self.work), *CHOICES["minor-one"],
                     needles=("not both",))


if __name__ == "__main__":
    unittest.main()
