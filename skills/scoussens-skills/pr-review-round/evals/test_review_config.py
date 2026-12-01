"""Public CLI contract; temporary repositories only, no tracker or model calls."""
import os
os.environ["NTHPLUSIO_SKILLS_CONFIG"] = os.devnull  # read no personal config; a test that needs one patches this
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1]


class ConfigTests(unittest.TestCase):
    def run_config(self, root, *args, skill=SKILL, ok=True):
        result = subprocess.run([sys.executable, "-B", str(skill / "scripts/review_config.py"),
                                 "--root", str(root), "--personal", str(root / "no-personal.json"), *args],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
        if not ok:
            self.assertIn("Review configuration error:", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        return json.loads(result.stdout)

    def profile(self, root, schema_version=1, tracker=None, **review):
        path = root / ".nthplusio-skills/config.json"
        path.parent.mkdir(exist_ok=True)
        sections = {"review": review, **({"tracker": tracker} if tracker is not None else {})}
        path.write_text(json.dumps({"schema_version": schema_version, "sections": sections}))
        return path

    def test_unconfigured_and_independently_installed_skills_ship_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repository"
            root.mkdir()
            before = list(root.iterdir())
            result = self.run_config(root)
            self.assertIsNone(result["profile"])
            self.assertEqual(result["execution"], {"reviewers": "auto", "policy": []})
            self.assertEqual(result["tracker"], {"policy": []})
            self.assertEqual(result["round"], {"level": None, "approvals": False, "policies": {}})
            self.assertEqual(set(result["references"]), {"conventions", "data-layer", "integration", "security", "verification"})
            self.assertEqual(list(root.iterdir()), before, "resolution must not run setup")
            installed = Path(tmp) / "installed skill"
            shutil.copytree(SKILL, installed)
            lone = self.run_config(root, skill=installed)
            self.assertEqual(lone["revision"], result["revision"])
            for paths in lone["references"].values():
                self.assertTrue(all(Path(p).is_relative_to(installed) for p in paths))

    def test_per_repository_policies_and_reference_modes_do_not_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            for root, policy in [(a, "Hosted tracker; automation completes after deploy."),
                                 (b, "Local Markdown tickets; owner completes after acceptance.")]:
                root.mkdir()
                (root / "tickets.md").write_text(policy)
                (root / "storage.md").write_text("Repository-specific storage checks")
                (root / "api.md").write_text("Repository-specific integration checks")
                (root / "a11y.md").write_text("Repository-specific accessibility checks")
                (root / "execution.md").write_text("Use this harness's existing execution setup.")
                self.profile(root, guidance=["storage.md"], tracker={"policy": ["tickets.md"]},
                             execution={"reviewers": "serial", "policy": ["execution.md"]},
                             round={"level": "review", "approvals": True,
                                    "policies": {"auto-merge-sweep": "auto", "dismiss-human-review": "never"}}, references={
                                 "data-layer": {"files": ["storage.md"]},
                                 "integration": {"mode": "replace", "files": ["api.md"]},
                                 "security": {"mode": "disable"}, "accessibility": {"files": ["a11y.md"]}})
            first, second = self.run_config(a), self.run_config(b)
            self.assertEqual(first["execution"]["reviewers"], "serial")
            self.assertEqual(first["round"], {"level": "review", "approvals": True,
                                              "policies": {"auto-merge-sweep": "auto", "dismiss-human-review": "never"}})
            self.assertEqual(first["tracker"]["policy"], [str(a / "tickets.md")])
            self.assertEqual(second["tracker"]["policy"], [str(b / "tickets.md")])
            self.assertEqual(len(first["references"]["data-layer"]), 2)
            self.assertEqual(first["references"]["integration"], [str(a / "api.md")])
            self.assertEqual(first["references"]["accessibility"], [str(a / "a11y.md")])
            self.assertNotIn("security", first["references"])
            self.assertEqual(first["disabled"], ["security"])
            self.assertNotEqual(first["revision"], second["revision"])

    def test_revision_tracks_reference_and_policy_contents_not_repo_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "a"
            root.mkdir()
            rule = root / "rules.md"
            rule.write_text("Current rule")
            self.profile(root, tracker={"policy": ["rules.md"]}, references={"conventions": {"files": ["rules.md"]}})
            first = self.run_config(root)
            clone = Path(tmp) / "b"
            shutil.copytree(root, clone)
            self.assertEqual(first["revision"], self.run_config(clone)["revision"])
            rule.write_text("Changed acceptance and automation rule")
            self.assertNotEqual(first["revision"], self.run_config(root)["revision"])

    def test_reports_profile_files_git_has_no_committed_copy_of(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repository"
            root.mkdir()
            self.assertEqual(self.run_config(root)["uncommitted"], [], "nothing to commit without a profile")
            (root / "clean.md").write_text("Committed rule")
            (root / "edited.md").write_text("Committed rule")
            git = lambda *a: subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)
            self.profile(root, guidance=["clean.md"], references={"conventions": {"files": ["edited.md"]}})
            self.assertIsNone(self.run_config(root)["uncommitted"], "outside Git the answer is unknown")
            git("init", "-q")
            git("add", "clean.md", "edited.md")
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "rules")
            (root / "edited.md").write_text("Changed locally")
            self.assertEqual(self.run_config(root)["uncommitted"], [".nthplusio-skills/config.json", "edited.md"])
            git("add", "-A")
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "profile")
            self.assertEqual(self.run_config(root)["uncommitted"], [])

    def test_alternate_config_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "profile.json"
            template.write_text(json.dumps({"schema_version": 1, "sections": {
                "tracker": {"policy": []}, "review": {"execution": {"reviewers": "auto"}, "references": {}}}}))
            result = self.run_config(root, "--config", "profile.json")
            self.assertEqual(result["profile"], str(template))
            self.assertEqual(len(result["references"]), 5)
            self.run_config(root, "--config", "missing.json", ok=False)
            self.run_config(root, "--config", str(template), ok=False)

    def test_invalid_configuration_never_silently_falls_back(self):
        cases = [
            {"referneces": {}}, {"execution": {"reviewers": "Amp"}},
            {"guidance": "rules.md"},
            {"references": {"data-layer": {"mode": "replace"}}},
            {"references": {"security": {"mode": "optional"}}},
            {"references": {"custom": {}}},
            {"references": {"integration": {"file": ["rules.md"]}}},
            {"references": {"integration": {"mode": "disable", "files": ["rules.md"]}}},
            {"tracker": {"policy": ["missing.md"]}}, {"schema_version": True},
            {"round": {"level": "approve"}}, {"round": {"level": "assess", "approvals": True}},
            {"round": {"approvals": True}}, {"round": {"level": "review", "approvals": "yes"}},
            {"round": {"default": "review"}},
            # Policies name registered decision kinds and modes only, and auto must fit the level.
            # dismiss-review was split into dismiss-bot-review and dismiss-human-review.
            {"round": {"level": "review", "policies": {"dismiss-review": "auto"}}},
            {"round": {"level": "review", "policies": {"dismiss-bot-review": "sometimes"}}},
            {"round": {"level": "review", "policies": ["dismiss-bot-review"]}},
            {"round": {"level": "review", "approvals": False, "policies": {"auto-merge-sweep": "auto"}}},
            {"round": {"level": "assess", "policies": {"dismiss-bot-review": "auto"}}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "rules.md").write_text("Rule")
            for case in cases:
                with self.subTest(case=case):
                    self.profile(root, **case)
                    self.run_config(root, ok=False)

    def test_old_profile_stops_until_migrated_and_migration_keeps_every_setting(self):
        # Catches: reading review.json and config.json side by side, or a migration that drops the tracker.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tickets.md").write_text("Local tickets")
            old = {"schema_version": 1, "tracker": {"policy": ["tickets.md"]}, "round": {"level": "review", "approvals": True}}
            (root / ".nthplusio-skills").mkdir()
            (root / ".nthplusio-skills/review.json").write_text(json.dumps(old))
            self.assertIn("migrate", self.run_config(root, ok=False))
            run = lambda: subprocess.run([sys.executable, "-B", str(SKILL / "scripts/review_config.py"), "migrate",
                                          "--root", str(root)], text=True, capture_output=True, check=True).stdout
            self.assertIn("moved", run())
            self.assertIn("nothing to migrate", run())
            self.assertFalse((root / ".nthplusio-skills/review.json").exists())
            result = self.run_config(root)
            self.assertEqual(result["tracker"]["policy"], [str(root / "tickets.md")])
            self.assertEqual(result["round"], {"level": "review", "approvals": True, "policies": {}})

    def migrate(self, root, *args, env=None, ok=True):
        result = subprocess.run([sys.executable, "-B", str(SKILL / "scripts/review_config.py"), "migrate",
                                 "--root", str(root), *args], text=True, capture_output=True,
                                env={**os.environ, **(env or {})})
        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout if ok else result.stderr

    def test_migration_ignores_the_personal_file(self):
        # Catches: a broken or stricter personal file crashing a valid migration after review.json is gone.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".nthplusio-skills").mkdir()
            (root / ".nthplusio-skills/review.json").write_text(json.dumps({"schema_version": 1, "round": {"level": "review"}}))
            for personal in ({"schema_version": 1, "repositories": ["x"]},
                             {"schema_version": 1, "sections": {"review": {"round": {"policies": {"invented": "auto"}}}}}):
                with self.subTest(personal=personal):
                    (root / "personal.json").write_text(json.dumps(personal))
                    self.assertIn("moved", self.migrate(root, env={"NTHPLUSIO_SKILLS_CONFIG": str(root / "personal.json")}))
                    self.assertFalse((root / ".nthplusio-skills/review.json").exists())
                    (root / ".nthplusio-skills/config.json").unlink()
                    (root / ".nthplusio-skills/review.json").write_text(json.dumps({"schema_version": 1, "round": {"level": "review"}}))

    def test_a_review_json_beside_a_migrated_config_is_removed_when_equal_and_named_when_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.profile(root, round={"level": "review"})
            legacy = root / ".nthplusio-skills/review.json"
            legacy.write_text(json.dumps({"schema_version": 1, "round": {"level": "review"}}))
            self.assertIn("moved", self.migrate(root))
            self.assertFalse(legacy.exists())
            legacy.write_text(json.dumps({"schema_version": 1, "round": {"level": "major"}}))
            self.assertIn("different review", self.migrate(root, ok=False))
            self.assertTrue(legacy.exists())

    def test_migrate_converts_an_alternate_profile_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "alt.json").write_text(json.dumps({"schema_version": 1, "round": {"level": "moderate"}}))
            self.run_config(root, "--config", "alt.json", ok=False)
            self.migrate(root, "--config", "alt.json")
            self.assertEqual(self.run_config(root, "--config", "alt.json")["round"]["level"], "moderate")
            self.assertIn("already", self.migrate(root, "--config", "alt.json"))

    def test_a_personal_entry_for_the_repository_overrides_it_and_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.profile(root, round={"level": "review", "approvals": True})
            personal = root / "no-personal.json"
            personal.write_text(json.dumps({"schema_version": 1, "repositories": [
                {"match": {"path": str(root)}, "sections": {"review": {"round": {"approvals": False}}}}]}))
            result = self.run_config(root)
            self.assertEqual((result["round"]["level"], result["round"]["approvals"]), ("review", False))
            self.assertEqual(result["personal_overrides"], ["review.round.approvals"])

    def test_a_tracker_key_this_copy_does_not_know_is_ignored_and_listed(self):
        # The tracker section is shared; a newer skill may add keys before this copy knows them.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.profile(root, tracker={"policy": [], "provider": "invented"})
            result = self.run_config(root)
            self.assertEqual(result["tracker"], {"policy": []})
            self.assertEqual(result["ignored"], ["tracker.provider (repository)"])
            self.profile(root, round={"levle": "review"})
            self.run_config(root, ok=False)

    def test_references_cannot_escape_repository_by_path_or_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            outside = Path(tmp) / "private.md"
            outside.write_text("Do not read")
            (root / "link.md").symlink_to(outside)
            for name in ("../private.md", str(outside), "link.md"):
                with self.subTest(path=name):
                    self.profile(root, guidance=[name])
                    error = self.run_config(root, ok=False)
                    self.assertIn("outside-repository", error)


if __name__ == "__main__":
    unittest.main()
