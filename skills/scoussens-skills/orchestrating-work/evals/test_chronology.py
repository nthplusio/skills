"""Launch rulings can arrive in a different order from the owner's messages."""

import shutil
import subprocess
import sys

from test_acceptance import GoalRuns
from test_run import SCRIPT, keep_version_7, on_form


EARLY = "2026-01-01T12:00:00+02:00"
LATE = "2026-01-01T11:00:00Z"
LATER = "2026-01-01T11:00:01Z"


class LaunchChronology(GoalRuns):
    def setUp(self):
        super().setUp()
        self.begin("one")
        self.enter()
        self.observe()

    def link(self, source, at, ceiling):
        words = "Release the ceiling" if ceiling is None else f"Allow {ceiling} starts"
        keep_version_7(("import",), self.root / ".nthplusio-skills/decisions.json")
        decision = subprocess.check_output(on_form([
            sys.executable, "-B", SCRIPT.with_name("decisions.py"), "import", "--ledger",
            self.root / ".nthplusio-skills/decisions.json", "--kind", "ask", "--question", "How many starts?",
            "--where", source, "--at", at, "--ruling", words]), env=self.env, text=True).strip()
        self.link_answer(decision, "budget", ceiling=ceiling)
        return decision

    def apply(self, decision, ceiling):
        flags = ("--unlimited",) if ceiling is None else ("--ceiling", ceiling)
        return self.ok("budget", "--decision", decision, *flags, *self.writer())

    def test_late_import_of_release_or_increase_cannot_relax_a_newer_ceiling(self):
        current = self.link("stop", LATE, 0)
        self.apply(current, 0)
        for source, ceiling in (("release", None), ("increase", 4)):
            old = self.link(source, EARLY, ceiling)
            budget = self.apply(old, ceiling)["launchBudget"]
            self.assertEqual((budget["decision"], budget["ceiling"]), (current, 0))
            view = self.ok("next")
            self.assertEqual(view["launchable"], [])
            self.assertIn(budget["reason"], self.refused("reserve", "--task", "dates"))
            for decision, value in ((current, 0), (old, ceiling)):
                self.assertTrue(self.apply(decision, value)["unchanged"])
            self.assertEqual(self.ok("next")["token"], view["token"])

    def test_newer_limit_holds_an_earlier_release_even_between_link_and_budget(self):
        self.apply(self.link("release", EARLY, None), None)
        self.assertIn("dates", self.ok("next")["launchable"])
        stop = self.link("stop", LATE, 0)
        self.assertIn(stop, self.refused("reserve", "--task", "dates"))
        self.apply(stop, 0)
        self.assertIn("ceiling", self.refused("reserve", "--task", "dates"))
        self.apply(self.link("increase", LATER, 1), 1)
        self.ok("reserve", "--task", "dates")

    def test_a_recorded_budget_directive_holds_older_permission_before_linking(self):
        self.original("stop", "directive", "No starts", at=LATE, purpose="budget", ceiling=0)
        self.ok("record", "--kind", "directive", "--source-ref", "stop", "--principal", "owner",
                "--authenticated", "--text", "No starts", *self.writer())
        self.apply(self.link("earlier", EARLY, None), None)
        self.assertIn("stop", self.refused("reserve", "--task", "dates"))
        self.apply(self.link("later", LATER, None), None)
        self.ok("reserve", "--task", "dates")

    def test_newer_release_survives_older_restriction_and_checkpoint_restore(self):
        self.attempt("dates")
        self.ok("reserve", "--task", "review")
        release = self.link("release", LATE, None)
        self.apply(release, None)
        self.apply(self.link("stop", EARLY, 0), 0)
        shutil.rmtree(self.workspace.parent)
        subprocess.run([sys.executable, "-B", SCRIPT, "restore", "--handle", "lead"], env=self.env,
                       check=True, capture_output=True)
        self.enter()
        self.observe()
        budget = self.ok("next")["launchBudget"]
        self.assertEqual((budget["decision"], budget["remaining"], budget["reason"]), (release, None, None))
        self.assertEqual((budget["used"], budget["reserved"]), (1, 1))
        budget = self.apply(self.link("exact", LATER, 2), 2)["launchBudget"]
        self.assertEqual((budget["remaining"], budget["reservationHold"]), (0, None))

    def test_conflicting_same_instant_holds_reserved_work_until_a_later_release(self):
        self.ok("reserve", "--task", "dates")
        self.apply(self.link("stop", LATE, 0), 0)
        self.apply(self.link("release", "2026-01-01T06:00:00-05:00", None), None)
        hold = self.ok("next")["launchBudget"]["reservationHold"]
        self.assertIn("D1", hold)
        self.assertIn("D2", hold)
        self.apply(self.link("confirm", LATER, None), None)
        self.assertIsNone(self.ok("next")["launchBudget"]["reason"])

    def test_matching_same_instant_allows_a_start(self):
        self.apply(self.link("one", LATE, 1), 1)
        self.apply(self.link("also-one", LATE, 1), 1)
        self.ok("reserve", "--task", "dates")

    def test_changed_latest_original_never_falls_back_to_older_permission(self):
        latest = self.link("latest", LATE, 1)
        self.apply(latest, 1)
        self.original("latest", "ruling", "No starts", at=LATE, purpose="budget", ceiling=0, revision="v2")
        self.apply(self.link("release", EARLY, None), None)
        self.assertIn(latest, self.refused("reserve", "--task", "dates"))
        self.refused("budget", "--decision", latest, "--ceiling", 1, *self.writer())
        self.apply(self.link("confirm", LATER, 1), 1)
        self.ok("reserve", "--task", "dates")
