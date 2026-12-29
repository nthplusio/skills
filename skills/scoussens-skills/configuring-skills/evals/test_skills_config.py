"""Run with python3 -B -m unittest discover -s <this directory> -v.

Each case names the wrong implementation it catches. Temporary repositories only.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import skills_config  # noqa: E402

DECLARATION = {
    "section": "triage", "version": 1,
    "properties": {
        "intake": {"type": "object", "properties": {"defect": {"type": "string"}, "suggestion": {"type": "string"}}},
        "priority": {"type": "array", "items": {"type": "string"}, "default": ["urgent", "high", "medium", "low"]},
        "duplicates": {"type": "string", "enum": ["native", "comment"], "default": "comment"},
        "placement": {"type": "array", "items": {"type": "string", "file": True}},
        "environments": {"type": "object", "additionalProperties": {"type": "object", "properties": {
            "build_lookup": {"type": "string"}}}},
    },
}
TARGET = "github.com/nthplusio/skills"


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.repo, self.home = base / "repo", base / "home"
        (self.repo / ".nthplusio-skills").mkdir(parents=True)
        (self.repo / "docs").mkdir()
        (self.repo / "docs/placement.md").write_text("No new children under a Done parent.\n")
        self.home.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "remote", "add", "origin", "git@github.com:NthPlusIO/Skills.git"], check=True)
        self.declaration = base / "triage.section.json"
        self.declaration.write_text(json.dumps(DECLARATION))
        self.personal = self.home / "config.json"

    def write(self, repository=None, personal=None, sections=None):
        if repository is not None:
            (self.repo / skills_config.REPOSITORY_FILE).write_text(
                json.dumps({"schema_version": 1, "sections": {"triage": repository, **(sections or {})}}))
        if personal is not None:
            self.personal.write_text(json.dumps({"schema_version": 1, **personal}))

    def targeted(self, triage):
        return {"repositories": [{"match": {"remote": TARGET}, "sections": {"triage": triage}}]}

    def get(self, **kwargs):
        return skills_config.resolve(self.repo, "triage", self.declaration, self.personal, **kwargs)

    def cli(self, *args, ok=True):
        done = subprocess.run([sys.executable, "-B", str(SKILL / "scripts/skills_config.py"), *map(str, args),
                               "--root", str(self.repo), "--personal", str(self.personal)], text=True, capture_output=True)
        self.assertEqual(done.returncode, 0 if ok else 2, done.stderr)
        if not ok:
            self.assertIn("Skills configuration error:", done.stderr)
            self.assertNotIn("Traceback", done.stderr)
            return done.stderr
        return json.loads(done.stdout)

    def test_four_layers_in_order(self):
        # Catches: personal defaults beating the repository, or the repository beating a targeted entry.
        self.write(repository={"duplicates": "native", "intake": {"defect": "INT-1", "suggestion": "INT-2"}},
                   personal={"sections": {"triage": {"duplicates": "comment", "intake": {"defect": "MINE-0"}}},
                             **self.targeted({"intake": {"suggestion": "INT-9"}})})
        got = self.get()
        self.assertEqual(got["values"]["duplicates"], "native")
        self.assertEqual(got["values"]["intake"], {"defect": "INT-1", "suggestion": "INT-9"})
        self.assertEqual(got["values"]["priority"], ["urgent", "high", "medium", "low"])
        self.assertEqual((got["sources"]["duplicates"], got["sources"]["intake.suggestion"], got["sources"]["priority"]),
                         ("repository", "personal:repository[0]", "default"))
        self.assertEqual(got["personal_overrides"], ["intake.suggestion"])
        self.assertEqual([layer["layer"] for layer in got["layers"]], ["personal", "repository", "personal:repository[0]"])

    def test_personal_default_applies_when_repository_is_silent(self):
        self.write(repository={}, personal={"sections": {"triage": {"duplicates": "native"}}})
        got = self.get()
        self.assertEqual((got["values"]["duplicates"], got["sources"]["duplicates"]), ("native", "personal"))
        self.assertEqual(got["personal_overrides"], [])

    def test_lists_replace_and_do_not_concatenate(self):
        # Catches: list append, which could never shorten a list.
        self.write(repository={"priority": ["p0", "p1", "p2"]}, personal=self.targeted({"priority": ["now", "later"]}))
        self.assertEqual(self.get()["values"]["priority"], ["now", "later"])

    def test_null_restores_the_default_and_counts_as_an_override(self):
        # Catches: null kept as a value, null deleting the built-in default, or an unset missing from the report.
        self.write(repository={"duplicates": "native", "intake": {"defect": "INT-1"}},
                   personal=self.targeted({"duplicates": None, "intake": None}))
        got = self.get()
        self.assertEqual((got["values"]["duplicates"], got["sources"]["duplicates"]), ("comment", "default"))
        self.assertNotIn("intake", got["values"])
        self.assertFalse([k for k in got["sources"] if k.startswith("intake")])
        self.assertEqual(got["personal_overrides"], ["duplicates", "intake"])

    def test_a_targeted_value_equal_to_no_repository_value_is_not_an_override(self):
        # Catches: reporting every targeted key, which would accuse a personal entry of changing shared settings.
        self.write(repository={"duplicates": "native"}, personal=self.targeted({"priority": ["now"]}))
        self.assertEqual(self.get()["personal_overrides"], [])

    def test_remote_forms_match_and_other_repositories_do_not(self):
        for url, expected in (("git@github.com:nthplusio/skills.git", "native"),
                              ("ssh://git@github.com/nthplusio/skills", "native"),
                              ("https://user@GitHub.com/NthPlusIO/Skills.git/", "native"),
                              ("github.com/nthplusio/skills-private", "comment"),
                              ("github.com/other/skills", "comment")):
            with self.subTest(url=url):
                self.write(personal={"repositories": [{"match": {"remote": url}, "sections": {"triage": {"duplicates": "native"}}}]})
                self.assertEqual(self.get()["values"]["duplicates"], expected)

    def test_path_match_and_combined_match_needs_both(self):
        self.write(personal={"repositories": [
            {"match": {"path": str(self.repo)}, "sections": {"triage": {"duplicates": "native"}}},
            {"match": {"path": str(self.repo), "remote": "github.com/other/thing"}, "sections": {"triage": {"priority": ["wrong"]}}}]})
        got = self.get()
        self.assertEqual(got["values"]["duplicates"], "native")
        self.assertNotEqual(got["values"]["priority"], ["wrong"])

    def test_invalid_values_are_errors_with_one_line_and_no_traceback(self):
        for bad, text in (({"duplicats": "native"}, "unknown key"),
                          ({"duplicates": "merge"}, "expected one of"),
                          ({"priority": "high"}, "expected array"),
                          ({"placement": ["docs/nope.md"]}, "missing or outside-repository"),
                          ({"placement": ["../home/config.json"]}, "missing or outside-repository"),
                          ({"environments": {"staging": {"build_lookup": "use ghp_abcdefghijklmnopqrstuvwxyz0123"}}}, "looks like a secret")):
            with self.subTest(bad=bad):
                self.write(repository=bad)
                self.assertIn(text, self.cli("get", "triage", "--declaration", self.declaration, ok=False))

    def test_a_declaration_outside_the_schema_subset_is_rejected(self):
        # Catches: silently ignoring a keyword such as `required` that the resolver does not enforce.
        self.declaration.write_text(json.dumps({**DECLARATION, "properties": {"x": {"type": "string", "required": True}}}))
        self.assertIn("uses keys outside", self.cli("get", "triage", "--declaration", self.declaration, ok=False))

    def test_a_guide_must_be_a_file_in_the_declaring_skill(self):
        # Catches: a guide path nobody checks, which the interview would then fail to read.
        skill = Path(self.tmp.name) / "some-skill"
        (skill / "config").mkdir(parents=True)
        (skill / "references").mkdir()
        (skill / "references/guide.md").write_text("Ask about X.")
        declaration = skill / "config/triage.section.json"
        for guide, ok in (("references/guide.md", True), ("references/missing.md", False), ("../repo/docs/placement.md", False)):
            with self.subTest(guide=guide):
                declaration.write_text(json.dumps({**DECLARATION, "guide": guide}))
                if ok:
                    self.assertEqual(skills_config.load_declaration(declaration, check_guide=True)["guide"], guide)
                else:
                    with self.assertRaisesRegex(ValueError, "guide must name a file"):
                        skills_config.load_declaration(declaration, check_guide=True)

    def test_revision_and_files_follow_pointed_file_contents(self):
        self.write(repository={"placement": ["docs/placement.md"]})
        first = self.get()
        (self.repo / "docs/placement.md").write_text("Changed rule.\n")
        self.assertEqual(first["files"], ["docs/placement.md"])
        self.assertNotEqual(first["revision"], self.get()["revision"])

    def test_no_files_resolves_defaults_and_other_sections_are_ignored(self):
        got = self.get()
        self.assertEqual(got["values"], {"priority": ["urgent", "high", "medium", "low"], "duplicates": "comment"})
        self.assertIsNone(got["config"])
        self.write(repository={}, sections={"some-future-skill": {"anything": 1}})
        self.assertEqual(self.get()["values"], got["values"])

    def test_check_lists_sections_without_a_declaration(self):
        self.write(repository={"duplicates": "native"}, sections={"review": {"round": {}}},
                   personal={"repositories": [{"match": {"remote": TARGET}, "sections": {"voice": {}}}]})
        result = self.cli("check", "--declaration", self.declaration)
        self.assertEqual(list(result["checked"]), ["triage"])
        self.assertEqual(result["unchecked"], ["review", "voice"])

    def test_alternate_repository_file_replaces_the_standard_one(self):
        self.write(repository={"duplicates": "native"})
        (self.repo / "alt.json").write_text(json.dumps({"schema_version": 1, "sections": {"triage": {"priority": ["one"]}}}))
        got = self.get(config="alt.json")
        self.assertEqual((got["values"]["duplicates"], got["values"]["priority"]), ("comment", ["one"]))
        with self.assertRaisesRegex(ValueError, "missing or outside-repository config"):
            self.get(config="missing.json")

    def test_uncommitted_names_the_config_and_pointed_files(self):
        self.write(repository={"placement": ["docs/placement.md"]})
        self.assertEqual(self.cli("get", "triage", "--declaration", self.declaration)["uncommitted"],
                         [".nthplusio-skills/config.json", "docs/placement.md"])
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c"], check=True)
        self.assertEqual(self.cli("get", "triage", "--declaration", self.declaration)["uncommitted"], [])

    def test_environment_variable_names_the_personal_file(self):
        self.write(personal={"sections": {"triage": {"duplicates": "native"}}})
        with mock.patch.dict(os.environ, {"NTHPLUSIO_SKILLS_CONFIG": str(self.personal)}):
            self.assertEqual(skills_config.resolve(self.repo, "triage", self.declaration)["values"]["duplicates"], "native")

    def test_an_empty_object_keeps_the_lower_values(self):
        # Catches: {} replacing a whole object, which wiped a repository's round settings.
        self.write(repository={"intake": {"defect": "INT-1", "suggestion": "INT-2"}}, personal=self.targeted({"intake": {}}))
        got = self.get()
        self.assertEqual(got["values"]["intake"], {"defect": "INT-1", "suggestion": "INT-2"})
        self.assertEqual(got["sources"]["intake.defect"], "repository")
        self.assertEqual(got["personal_overrides"], [])

    def test_a_targeted_value_equal_to_the_repository_value_is_not_an_override(self):
        self.write(repository={"duplicates": "native"}, personal=self.targeted({"duplicates": "native"}))
        self.assertEqual(self.get()["personal_overrides"], [])

    def test_a_malformed_personal_file_is_an_error_not_a_traceback_or_a_silent_skip(self):
        for personal, text in (({"repositories": ["x"]}, "expected an object with only match and sections"),
                               ({"repositories": [{"match": {"remote": 42}, "sections": {}}]}, "match values must be strings"),
                               ({"repositories": [{"match": {"remote": TARGET}, "section": {}}]}, "expected an object with only match and sections")):
            with self.subTest(personal=personal):
                self.write(personal=personal)
                self.assertIn(text, self.cli("get", "triage", "--declaration", self.declaration, ok=False))

    def test_a_shared_section_ignores_keys_an_older_copy_lacks_and_check_still_rejects_them(self):
        # Catches: a new tracker key stopping every older consumer, or `check` letting a typo through.
        self.declaration.write_text(json.dumps({**DECLARATION, "shared": True}))
        self.write(repository={"duplicates": "native", "kind": "linear"})
        got = self.cli("get", "triage", "--declaration", self.declaration)
        self.assertEqual(got["values"]["duplicates"], "native")
        self.assertNotIn("kind", got["values"])
        self.assertEqual(got["ignored"], [{"layer": "repository", "key": "kind"}])
        self.assertIn("kind: unknown key", self.cli("check", "--declaration", self.declaration, ok=False))
        self.declaration.write_text(json.dumps(DECLARATION))
        self.assertIn("unknown key", self.cli("get", "triage", "--declaration", self.declaration, ok=False))

    def test_a_renamed_key_reads_its_old_name_and_reports_the_new_one(self):
        # Catches: an old key failing as unknown, being dropped, losing to the default, or winning over the new name.
        declared = {**DECLARATION, "properties": {**DECLARATION["properties"], "seats": {"type": "object", "properties": {
            "general": {"type": "string", "default": "a@high", "renamedFrom": "worker"},
            "lead": {"type": "string", "default": "b@high"}}}}}
        self.declaration.write_text(json.dumps(declared))
        self.write(repository={"seats": {"worker": "c@low"}}, personal=self.targeted({"seats": {"lead": "d@low"}}))
        got = self.cli("get", "triage", "--declaration", self.declaration)
        self.assertEqual(got["values"]["seats"], {"general": "c@low", "lead": "d@low"})
        self.assertEqual(got["sources"]["seats.general"], "repository")
        self.assertEqual(got["renamed"], [{"layer": "repository", "from": "seats.worker", "to": "seats.general"}])
        self.write(repository={"seats": {"general": "e@low"}})
        self.assertEqual(self.cli("get", "triage", "--declaration", self.declaration)["renamed"], [])
        self.write(repository={"seats": {"worker": "c@low", "general": "e@low"}})
        self.assertIn("set only seats.general", self.cli("get", "triage", "--declaration", self.declaration, ok=False))
        declared["properties"]["seats"]["properties"]["lead"]["renamedFrom"] = "worker"
        self.declaration.write_text(json.dumps(declared))
        self.assertIn("renamedFrom must name one old key", self.cli("get", "triage", "--declaration", self.declaration, ok=False))

    def test_a_key_with_a_dot_is_rejected(self):
        # Catches: override paths such as environments."a.b" that cannot be told apart from nesting.
        self.write(repository={"environments": {"staging.eu": {"build_lookup": "x"}}})
        self.assertIn("must not contain a dot", self.cli("get", "triage", "--declaration", self.declaration, ok=False))

    def test_a_repository_config_symlinked_outside_the_repository_is_refused(self):
        outside = Path(self.tmp.name) / "outside.json"
        outside.write_text(json.dumps({"schema_version": 1, "sections": {"triage": {"duplicates": "native"}}}))
        (self.repo / skills_config.REPOSITORY_FILE).symlink_to(outside)
        self.assertIn("outside-repository config", self.cli("get", "triage", "--declaration", self.declaration, ok=False))

    def test_a_missing_guide_fails_check_but_not_get(self):
        # A broken guide is an installation fault for setup; it must not stop a skill reading its settings.
        skill = Path(self.tmp.name) / "some-skill"
        (skill / "config").mkdir(parents=True)
        declaration = skill / "config/triage.section.json"
        declaration.write_text(json.dumps({**DECLARATION, "guide": "references/missing.md"}))
        self.assertEqual(self.cli("get", "triage", "--declaration", declaration)["values"]["duplicates"], "comment")
        self.assertIn("guide must name a file", self.cli("check", "--declaration", declaration, ok=False))


class SharedCopies(unittest.TestCase):
    """The skills CLI installs each skill folder alone, so every consumer carries a copy of what this skill owns."""

    def test_every_copy_matches_this_skill(self):
        owned = {"scripts/skills_config.py": (SKILL / "scripts/skills_config.py").read_bytes(),
                 "config/tracker.section.json": (SKILL / "config/tracker.section.json").read_bytes()}
        for skill in sorted(SKILL.parent.iterdir()):
            for path, content in owned.items():
                copy = skill / path
                if skill != SKILL and copy.exists():
                    with self.subTest(copy=f"{skill.name}/{path}"):
                        self.assertEqual(copy.read_bytes(), content, f"copy configuring-skills/{path} to {skill.name}/{path}")

    def test_every_shipped_declaration_is_valid(self):
        for path in sorted(SKILL.parent.glob("*/config/*.section.json")):
            with self.subTest(path=str(path.relative_to(SKILL.parent))):
                declared = skills_config.load_declaration(path, check_guide=True)
                self.assertEqual(path.name, f"{declared['section']}.section.json")


if __name__ == "__main__":
    unittest.main()
