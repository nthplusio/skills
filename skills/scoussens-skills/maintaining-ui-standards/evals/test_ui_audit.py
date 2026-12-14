"""Run with python3 -B -m unittest discover -s <this directory> -v.

Each case names the shortcut from a real audit that the checker refuses. Temporary files only.
"""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

os.environ["NTHPLUSIO_SKILLS_CONFIG"] = os.devnull  # read no personal config
SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import skills_config  # noqa: E402
import ui_audit  # noqa: E402

THEMES, VIEWPORTS = ["light", "dark"], ["1280x800", "390x844"]


def captures(page, data="real"):
    return [{"state": "default", "role": "member", "theme": t, "viewport": v, "data": data,
             "file": f"{page}__{t}__{v}.png"} for t in THEMES for v in VIEWPORTS]


LEDGER = {
    "commit": "abc1234",
    "document": "docs/ui/standards.md",
    "themes": THEMES,
    "viewports": VIEWPORTS,
    "pages": [
        {"id": "orders", "route": "/orders", "states": ["default"], "roles": ["member"], "captures": captures("orders")},
        {"id": "home", "route": "/", "states": ["default"], "roles": ["member"], "captures": captures("home")},
        {"id": "invite", "route": "/invite/$token", "excluded": "Needs a mailed one-time token."},
    ],
    "rules": [{
        "id": "W1", "source": "written", "text": "Links are never the brand colour.", "where": "docs/ui/standards.md:9",
        "method": "rendered", "measure": "Computed colour of every a[href]",
        "results": {"orders": {"status": "pass"},
                    "home": {"status": "breach", "evidence": "home__dark: rgb(220,38,38); src/home.tsx:4"},
                    "invite": {"status": "n/a", "evidence": "Excluded page."}},
    }],
    "proposals": [{
        "id": "P1", "wording": "A page's own actions sit at the right of its heading.",
        "follow": ["a.tsx:1", "b.tsx:2", "c.tsx:3"], "break": ["d.tsx:4"],
        "enforce": {"kind": "component", "detail": "PageHead takes actions."},
    }],
}


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.ledger = copy.deepcopy(LEDGER)
        for page in self.ledger["pages"]:
            for c in page.get("captures", []):
                (self.dir / c["file"]).write_bytes(b"png")

    def tearDown(self):
        self.tmp.cleanup()

    def errors(self):
        return ui_audit.check(self.ledger, self.dir)

    def assertGap(self, fragment):
        errors = self.errors()
        self.assertTrue(any(fragment in e for e in errors), f"expected {fragment!r} in {errors}")

    def test_a_complete_ledger_passes(self):
        self.assertEqual(self.errors(), [])

    def test_a_skipped_theme_is_a_missing_capture(self):
        """The audit captured light only; dark breaches went unseen."""
        page = self.ledger["pages"][0]
        page["captures"] = [c for c in page["captures"] if c["theme"] == "light"]
        self.assertGap("missing capture: orders default/member/dark/1280x800")
        self.assertEqual(len(ui_audit.missing(self.ledger)), 2)

    def test_a_skipped_role_is_a_missing_capture(self):
        """An admin with and without a change grant sees different controls; each is a role."""
        self.ledger["pages"][0]["roles"] = ["member", "admin"]
        self.assertGap("missing capture: orders default/admin/light/390x844")

    def test_a_public_page_left_out_without_a_reason_fails(self):
        """The public front page was skipped with no stated reason."""
        self.ledger["pages"].append({"id": "front", "route": "/", "states": ["default"], "roles": ["anonymous"], "captures": []})
        self.assertGap("missing capture: front default/anonymous/light/1280x800")
        self.assertGap("rule W1: no result for 1 page(s): front")

    def test_an_exclusion_needs_a_reason(self):
        self.ledger["pages"][2]["excluded"] = " "
        self.assertGap("page invite: `excluded` must be a sentence")

    def test_mocked_data_needs_a_reason_on_the_page(self):
        """Every page was rendered from fixture responses, and the report did not open with it."""
        self.ledger["pages"][0]["captures"] = captures("orders", data="mocked")
        self.assertGap("mocked data needs `mock_reason`")
        self.ledger["pages"][0]["mock_reason"] = "The payment provider has no local stub."
        self.assertEqual(self.errors(), [])
        self.assertEqual(ui_audit.summary(self.ledger)["mocked_pages"], {"orders": "The payment provider has no local stub."})

    def test_a_capture_that_was_never_saved_fails(self):
        (self.dir / "orders__dark__390x844.png").unlink()
        self.assertGap("capture file 'orders__dark__390x844.png' does not exist")

    def test_a_rule_checked_on_a_sample_fails(self):
        """'Holds on the pages checked closely' was reported as a result."""
        del self.ledger["rules"][0]["results"]["home"]
        self.assertGap("rule W1: no result for 1 page(s): home")

    def test_a_breach_and_a_not_applicable_need_evidence(self):
        self.ledger["rules"][0]["results"]["home"] = {"status": "breach"}
        self.ledger["rules"][0]["results"]["invite"] = {"status": "n/a"}
        self.assertGap("rule W1 on home: breach needs `evidence`")
        self.assertGap("rule W1 on invite: n/a needs `evidence`")

    def test_a_rule_needs_a_named_measurement(self):
        self.ledger["rules"][0]["method"] = "eyeballed"
        del self.ledger["rules"][0]["measure"]
        self.assertGap("`method` must be lint, code or rendered")
        self.assertGap("`measure` must say exactly what was measured")
        self.ledger["rules"][0].update(method="rendered+code", measure="probe and search")
        self.assertEqual(self.errors(), [])

    def test_a_tied_proposal_needs_the_owners_decision(self):
        """A 7-7 split was proposed as a standard on the agent's own judgement."""
        self.ledger["proposals"][0]["break"] = ["d.tsx:4", "e.tsx:5", "f.tsx:6"]
        self.assertGap("3 follow and 3 break is not a clear majority")
        self.ledger["proposals"][0]["decision"] = "Card actions in the heading or the body?"
        self.assertEqual(self.errors(), [])

    def test_an_owners_ruling_settles_a_pattern_the_count_goes_against(self):
        """A body-placement majority was recommended over the owner's ruling for the heading's right."""
        self.ledger["rulings"] = [{"id": "R1", "quote": "Should move to here, to match our conventions",
                                   "source": "owner, on a screenshot of one card"}]
        self.ledger["proposals"][0].update(follow=["a.tsx:1"], **{"break": ["d.tsx:4", "e.tsx:5", "f.tsx:6"]}, ruling="R1")
        self.assertEqual(self.errors(), [])
        self.assertEqual(ui_audit.summary(self.ledger)["proposals"][0]["ruling"], "R1")

    def test_reopening_a_ruling_must_say_what_premise_changed(self):
        self.ledger["rulings"] = [{"id": "R1", "quote": "Move it to the heading.", "source": "owner"}]
        self.ledger["proposals"][0].update(ruling="R1", decision="Keep the ruling?")
        self.assertGap("follows ruling R1; a decision on it needs `premise_changed`")
        self.ledger["proposals"][0]["premise_changed"] = "The ruling assumed every card has one action; 9 have three."
        self.assertEqual(self.errors(), [])

    def test_a_ruling_needs_its_quote_and_a_proposal_needs_a_real_ruling(self):
        self.ledger["rulings"] = [{"id": "R1", "source": "owner"}]
        self.ledger["proposals"][0]["ruling"] = "R2"
        self.assertGap("ruling R1: needs the owner's exact `quote`")
        self.assertGap("ruling 'R2' is not in `rulings`")

    def test_a_proposal_with_two_examples_is_not_a_pattern(self):
        self.ledger["proposals"][0].update(follow=["a.tsx:1", "b.tsx:2"], **{"break": []})
        self.assertGap("2 follow and 0 break")

    def test_a_proposal_names_how_it_is_enforced(self):
        self.ledger["proposals"][0]["enforce"] = {"kind": "hope"}
        self.assertGap("`enforce` needs a kind")

    def test_cli_exits_non_zero_and_prints_the_gaps(self):
        page = self.ledger["pages"][0]
        page["captures"] = [c for c in page["captures"] if c["theme"] == "light"]
        path = self.dir / "ledger.json"
        path.write_text(json.dumps(self.ledger))
        script = str(SKILL / "scripts/ui_audit.py")
        done = subprocess.run([sys.executable, "-B", script, "check", str(path)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 1)
        self.assertIn("missing capture: orders default/member/dark/390x844", done.stdout)
        matrix = subprocess.run([sys.executable, "-B", script, "matrix", str(path)], capture_output=True, text=True)
        self.assertEqual([json.loads(line)["theme"] for line in matrix.stdout.splitlines()], ["dark", "dark"])


class SettingsCase(unittest.TestCase):
    def test_the_declaration_loads_with_its_guide_and_defaults(self):
        path = SKILL / "config/ui_standards.section.json"
        declared = skills_config.load_declaration(path, check_guide=True)
        self.assertEqual(declared["section"], "ui_standards")
        with tempfile.TemporaryDirectory() as repo:
            subprocess.run(["git", "init", "-q", repo], check=True)
            values = skills_config.resolve(Path(repo), "ui_standards", path, Path(os.devnull))["values"]
        self.assertEqual(values["themes"], ["light", "dark"])
        self.assertEqual(values["viewports"], ["1280x800", "390x844"])


if __name__ == "__main__":
    unittest.main()
