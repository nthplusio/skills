import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import record  # noqa: E402

IDS = record.checklist_ids()


def good_record():
    items = [{"id": i, "scope": "repo", "status": "pass", "evidence": "observed"} for i in IDS]
    items[IDS.index("validation.verify-command")]["status"] = "gap"
    items[IDS.index("guardrails.branch")]["status"] = "gap"
    items.append({"id": "verification.drive-surface", "scope": "apps/web", "status": "gap", "evidence": "no harness"})
    return {
        "schema_version": 1, "revision": "abc123", "assessed_at": "2026-12-10", "scopes": ["repo", "apps/web"],
        "items": items,
        "plan": [
            {"id": "P1", "scope": "repo", "items": ["validation.verify-command"], "fix": "Add npm run verify",
             "mechanism": "script", "reversible": True, "shared": False, "state": "done", "proof": "exit 0, then 1, then 0"},
            {"id": "P2", "scope": "repo", "items": ["guardrails.branch"], "fix": "Require verify on main",
             "mechanism": "setting", "reversible": True, "shared": True, "state": "approved"},
            {"id": "P3", "scope": "apps/web", "items": ["verification.drive-surface"], "fix": "Add verify-web skill",
             "mechanism": "script", "reversible": True, "shared": False, "state": "deferred", "reason": "needs a seeded database"},
        ],
    }


class RecordTest(unittest.TestCase):
    def problems(self, data):
        return record.validate(data, set(IDS))

    def test_checklist_ids_are_unique_and_cover_every_area(self):
        self.assertEqual(len(IDS), len(set(IDS)))
        self.assertEqual({i.split(".")[0] for i in IDS},
                         {"instructions", "guardrails", "validation", "verification", "planning", "flow", "environment", "access", "evidence"})

    def test_a_complete_record_is_valid(self):
        self.assertEqual(self.problems(good_record()), [])

    def test_validate_prints_status_counts_per_scope(self):
        # Catches: summing scopes together, which agents then quote as the repo checklist's counts.
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(good_record(), handle)
        self.addCleanup(os.remove, handle.name)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(record.main(["validate", handle.name]), 0)
        self.assertIn(f"(repo: {len(IDS) - 2} pass, 2 gap; apps/web: 1 gap)", out.getvalue())

    def test_each_broken_field_is_named(self):
        # Catches: a validator that accepts an unproven or unapproved change, or a plan that silently drops a gap.
        cases = {
            "evidence must cite": lambda r: r["items"][0].update(evidence=" "),
            "unknown id": lambda r: r["items"][0].update(id="validation.vibes"),
            "missing items": lambda r: r["items"].pop(0),
            "needs proof": lambda r: r["plan"][0].pop("proof"),
            "owner's approval": lambda r: r["plan"][1].update(state="done", proof="setting read back"),
            "needs a reason": lambda r: r["plan"][2].pop("reason"),
            "leaves gaps": lambda r: r["plan"].pop(2),
            "not an assessed item": lambda r: r["plan"][2].update(scope="apps/api"),
            "scope is not listed": lambda r: r["items"][-1].update(scope="apps/api"),
        }
        for expected, breaker in cases.items():
            with self.subTest(expected):
                data = copy.deepcopy(good_record())
                breaker(data)
                problems = self.problems(data)
                self.assertTrue(any(expected in p for p in problems), problems)

    def test_an_irreversible_change_needs_approval_even_when_not_shared(self):
        data = good_record()
        data["plan"][0]["reversible"] = False
        self.assertTrue(any("approval" in p for p in self.problems(data)))
        data["plan"][0]["approval"] = "owner approved in thread on 2026-12-10"
        self.assertEqual(self.problems(data), [])

    def test_malformed_records_are_reported_not_raised(self):
        data = good_record()
        data["items"][0]["id"] = ["validation.fast"]
        data["plan"][0]["items"] = [{}]
        problems = self.problems(data)
        self.assertTrue(any("must be strings" in p for p in problems), problems)
        self.assertTrue(any("must list the checklist IDs" in p for p in problems), problems)
        self.assertEqual(record.diff([], {"items": [{"id": "x"}, "junk", {"id": "y", "scope": "repo", "status": "weird"}]})["added"],
                         ["x@None: None", "y@repo: weird"])

    def test_diff_puts_regressions_apart_from_improvements(self):
        old, new = good_record(), good_record()
        status = {i["id"]: i for i in new["items"] if i["scope"] == "repo"}
        status["validation.verify-command"]["status"] = "pass"
        status["validation.fast"]["status"] = "gap"
        status["guardrails.branch"]["status"] = "unknown"
        groups = record.diff(old, new)
        self.assertEqual(groups["regressed"], ["validation.fast@repo: pass -> gap"])
        self.assertEqual(groups["improved"], ["validation.verify-command@repo: gap -> pass"])
        # Catches: reporting a gap that lost its evidence as progress.
        self.assertEqual(groups["changed"], ["guardrails.branch@repo: gap -> unknown"])


if __name__ == "__main__":
    unittest.main()
