"""Run with python3 -B -m unittest discover -s <this directory> -v."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parent.parent
STATE = SKILL / "scripts" / "state.py"
FORK_COMMANDS = ("state.py",)


EVENT_FACTS = ("context_event", "summary_event", "nearest_event")


def compaction_facts():
    """Every fact under `compaction` recorded: the three event facts name an event, the others are plain."""
    facts = {}
    for key in json.loads((SKILL / "assets" / "discovery.template.json").read_text())["harnesses"][
            "REPLACE_WITH_DISCOVERED_HARNESS_NAME"]["compaction"]:
        facts[key] = {"text": f"What {key} is", "basis": "documented", "source": "https://example.test/docs (read 2026-10-09)"}
        if key in EVENT_FACTS:
            facts[key].update(name="PreCompact", configured="hooks object in settings.json")
    return facts


# An entry without its own fingerprint falls back to the shipped registry's, which asks the installed CLI
# for its version. A test that reads `due` gives its entries this one, so its result does not depend on
# which harness CLIs are on PATH.
UNVERIFIABLE = {"command": "exit 3", "value": None}


def discovery_document():
    discovery = json.loads((SKILL / "assets" / "discovery.template.json").read_text())
    facts = discovery["harnesses"].pop("REPLACE_WITH_DISCOVERED_HARNESS_NAME")
    facts["compaction"] = compaction_facts()
    facts.update(context="Local terminal", observed_at="2026-10-09T12:00:00Z", sources=["Inspected tool inventory"],
                 delegate_term="session", helper_term="subagent")
    facts["skills"]["load"] = "Load by skill name"
    other = deepcopy(facts)
    other.update(context="Orb", delegate_term="thread")
    discovery["harnesses"] = {"Claude Code": facts, "Amp": other}
    return discovery


class StateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repository = self.root / "repository"
        self.discovery_path = self.repository / ".nthplusio-skills" / "discovery.json"
        self.discovery_path.parent.mkdir(parents=True)
        self.save(discovery_document())

    def save(self, discovery):
        self.discovery_path.write_text(json.dumps(discovery))

    def state(self, *arguments, cwd=None, root=True):
        command = [sys.executable, "-B", str(STATE), *arguments] + (["--root", str(self.repository)] if root else [])
        return subprocess.run(command, cwd=cwd or self.root, capture_output=True, text=True)

    def test_resolve_prints_the_entry_with_its_key_and_slug(self):
        for name in ("Claude Code", "claude-code", "CLAUDE CODE"):
            with self.subTest(name=name):
                result = self.state("resolve", "--harness", name)
                self.assertEqual(result.returncode, 0, result.stderr)
                entry = json.loads(result.stdout)
                self.assertEqual(entry["harness"], {"name": "Claude Code", "slug": "claude-code", "context": "Local terminal",
                                                    "delegate_term": "session", "helper_term": "subagent"})
                self.assertEqual(entry["skills"]["load"], "Load by skill name")
                self.assertNotIn("run_root", entry)

    def test_unknown_harness_is_not_guessed(self):
        result = self.state("resolve", "--harness", "Claude")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("run harness-discovery in it", result.stderr)

    def test_keys_must_have_distinct_slugs(self):
        discovery = discovery_document()
        discovery["harnesses"]["claude code"] = deepcopy(discovery["harnesses"]["Claude Code"])
        self.save(discovery)
        result = self.state("check", "discovery")
        self.assertEqual(result.returncode, 1)
        self.assertIn("share the slug claude-code", result.stderr)
        discovery["harnesses"] = {"--": discovery["harnesses"]["Amp"]}
        self.save(discovery)
        self.assertIn("needs letters or digits", self.state("check", "discovery").stderr)

    def registry(self, fingerprint=None, name="Claude Code", **changes):
        """A registry directory holding one entry built from the test document, pointed at by the env var."""
        registry = self.root / "registry"
        registry.mkdir(exist_ok=True)
        entry = deepcopy(discovery_document()["harnesses"]["Claude Code"])
        entry.update(changes)
        document = {"name": name, "fingerprint": fingerprint or {"command": "printf 'v1 extra words'", "value": "v1"},
                    "entry": entry}
        (registry / f"{name.lower().replace(' ', '-')}.json").write_text(json.dumps(document))
        return registry

    def state_with_registry(self, registry, *arguments):
        command = [sys.executable, "-B", str(STATE), *arguments, "--root", str(self.repository)]
        env = {**os.environ, "NTHPLUSIO_REGISTRY": str(registry)}
        return subprocess.run(command, cwd=self.root, capture_output=True, text=True, env=env)

    def test_seed_creates_the_entry_from_the_registry(self):
        registry = self.registry(context="Seeded context")
        self.discovery_path.unlink()
        result = self.state_with_registry(registry, "seed", "--harness", "claude-code")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[0], "fresh claude-code registry=v1 observed=v1")
        self.assertTrue(result.stdout.splitlines()[1].startswith("seeded Claude Code in "))
        resolved = json.loads(self.state_with_registry(registry, "resolve", "--harness", "claude-code").stdout)
        self.assertEqual(resolved["context"], "Seeded context")
        self.assertIn("registry/claude-code.json", resolved["sources"])
        self.assertEqual(self.state_with_registry(registry, "check", "discovery").returncode, 0)

    def test_seed_does_not_replace_an_existing_entry_without_force(self):
        registry = self.registry(context="Seeded context")
        before = self.discovery_path.read_bytes()
        result = self.state_with_registry(registry, "seed", "--harness", "Claude Code")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.splitlines()[1].startswith("kept Claude Code in "))
        self.assertEqual(self.discovery_path.read_bytes(), before)
        forced = self.state_with_registry(registry, "seed", "--harness", "Claude Code", "--force")
        self.assertTrue(forced.stdout.splitlines()[1].startswith("replaced Claude Code in "))
        resolved = json.loads(self.state_with_registry(registry, "resolve", "--harness", "claude-code").stdout)
        self.assertEqual(resolved["context"], "Seeded context")
        self.assertEqual(resolved["harness"]["slug"], "claude-code")

    def test_seed_reports_a_stale_or_unverifiable_fingerprint(self):
        stale = self.registry(fingerprint={"command": "printf 'v2'", "value": "v1"})
        result = self.state_with_registry(stale, "seed", "--harness", "claude-code")
        self.assertEqual(result.stdout.splitlines()[0], "stale claude-code registry=v1 observed=v2")
        for command in ("no-such-command-here --version", "true", "printf ''"):
            with self.subTest(command=command):
                missing = self.registry(fingerprint={"command": command, "value": "v1"})
                result = self.state_with_registry(missing, "seed", "--harness", "claude-code")
                self.assertEqual(result.stdout.splitlines()[0], "unverifiable claude-code registry=v1 observed=none")
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_export_strips_repository_facts_and_root_paths(self):
        registry = self.registry()
        discovery = discovery_document()
        discovery["repository"]["guidance"] = ["AGENTS.md"]
        discovery["harnesses"]["Claude Code"]["skills"]["locations"] = f"{self.repository}/.agents/skills and ~/.claude/skills"
        self.save(discovery)
        result = self.state_with_registry(registry, "export", "--harness", "claude-code")
        self.assertEqual(result.returncode, 0, result.stderr)
        exported = json.loads((registry / "claude-code.json").read_text())
        self.assertEqual(exported["name"], "Claude Code")
        self.assertEqual(exported["entry"]["skills"]["locations"], "<repository>/.agents/skills and ~/.claude/skills")
        self.assertNotIn("repository", exported)
        self.assertEqual(exported["fingerprint"]["value"], "v1")
        self.assertEqual(self.state_with_registry(registry, "check", "discovery").returncode, 0)

    def test_check_fails_on_a_broken_registry_file(self):
        registry = self.registry()
        broken = json.loads((registry / "claude-code.json").read_text())
        del broken["entry"]["delegate_term"]
        (registry / "claude-code.json").write_text(json.dumps(broken))
        result = self.state_with_registry(registry, "check", "discovery")
        self.assertEqual(result.returncode, 1)
        self.assertIn("registry/claude-code.json", result.stderr)
        self.assertIn("delegate_term", result.stderr)

    def test_check_accepts_frontmatter_and_definitions_fields(self):
        discovery = discovery_document()
        amp = discovery["harnesses"]["Amp"]
        amp["skills"]["frontmatter"] = "name and description; mode is an agent-mode override"
        amp["helpers"]["definitions"] = None
        self.save(discovery)
        self.assertEqual(self.state("check", "discovery").returncode, 0)
        amp["helpers"]["definitions"] = 3
        self.save(discovery)
        result = self.state("check", "discovery")
        self.assertEqual(result.returncode, 1)
        self.assertIn("helpers.definitions", result.stderr)

    def test_root_defaults_to_the_working_directorys_git_repository(self):
        subprocess.run(["git", "init", "-q", str(self.repository)], check=True)
        inside = self.repository / "nested" / "folder"
        inside.mkdir(parents=True)
        result = self.state("check", cwd=inside, root=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[0], f"PASS: discovery {self.discovery_path.resolve()}")
        outside = self.root / "not-a-repository"
        outside.mkdir()
        result = self.state("check", cwd=outside, root=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("pass --root", result.stderr)

    def test_optional_fields_are_checked_when_present(self):
        discovery = discovery_document()
        entry = discovery["harnesses"]["Amp"]
        entry["instructions"] = {"user": "~/.config/amp/AGENTS.md", "project": "AGENTS.md in each directory"}
        entry["ask_user"] = "A choice tool with two to five options, only when the user asked for questions"
        entry["models"] = {"select": "Start a thread with an agent mode", "list": "List the agent modes"}
        entry["skills"].update(locations=".agents/skills/ in the project", reload="The reload-skills tool")
        self.save(discovery)
        result = self.state("resolve", "--harness", "amp")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["models"]["list"], "List the agent modes")
        for section, field in (("instructions", "user"), ("models", "select"), ("skills", "reload"), ("helpers", "readonly")):
            with self.subTest(field=f"{section}.{field}"):
                broken = deepcopy(discovery)
                broken["harnesses"]["Amp"][section][field] = ""
                self.save(broken)
                result = self.state("check", "discovery")
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"Amp.{section}.{field} must be nonempty text", result.stderr)
        for field, value, message in (("ask_user", 3, "Amp.ask_user must be nonempty text"),
                                      ("models", "Task tool", "Amp.models must be an object")):
            with self.subTest(field=field):
                broken = deepcopy(discovery)
                broken["harnesses"]["Amp"][field] = value
                self.save(broken)
                self.assertIn(message, self.state("check", "discovery").stderr)

    def test_entries_saved_before_the_optional_fields_still_validate(self):
        discovery = discovery_document()
        for facts in discovery["harnesses"].values():
            for field in ("instructions", "ask_user", "models", "compaction"):
                del facts[field]
            del facts["helpers"]["readonly"], facts["skills"]["locations"], facts["skills"]["reload"]
        self.save(discovery)
        result = self.state("check", "discovery")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_check_holds_the_adapter_fact_to_its_shape(self):
        discovery = discovery_document()
        amp = discovery["harnesses"]["Amp"]
        for adapter in (None, "tidewater-originals"):
            amp["evidence"]["adapter"] = adapter
            self.save(discovery)
            self.assertEqual(self.state("check", "discovery").returncode, 0, adapter)
        for adapter in (True, "", ["one"]):
            with self.subTest(adapter=adapter):
                amp["evidence"]["adapter"] = adapter
                self.save(discovery)
                result = self.state("check", "discovery")
                self.assertEqual(result.returncode, 1)
                self.assertIn("evidence.adapter", result.stderr)

    def test_compaction_facts_follow_their_rule(self):
        """Each fact is null or {text, basis, source}; the three event facts add name and configured, both text or both
        null. basis is exercised or documented. Nothing is exercised in an entry written from documentation."""
        discovery = discovery_document()
        compaction = discovery["harnesses"]["Amp"]["compaction"]
        compaction["skills"] = None
        compaction["context_event"].update(name=None, configured=None, text="None. The documented events do not fire at a compaction.")
        compaction["restore"]["basis"] = "exercised"
        self.save(discovery)
        self.assertEqual(self.state("check", "discovery").returncode, 0, "null facts, absent events and exercised facts are valid")

        exercised_without_basis = deepcopy(discovery)
        exercised_without_basis["harnesses"]["Amp"]["basis"] = "observed"
        self.save(exercised_without_basis)
        self.assertEqual(self.state("check", "discovery").returncode, 0)

        def refused(change, message):
            broken = deepcopy(discovery)
            change(broken["harnesses"]["Amp"])
            self.save(broken)
            result = self.state("check", "discovery")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn(message, result.stderr)

        plain = "Amp.compaction.guidance must be null or an object with exactly the keys basis, source, text"
        event = "Amp.compaction.nearest_event must be null or an object with exactly the keys basis, configured, name, source, text"
        refused(lambda e: e["compaction"].pop("restore"), "Amp.compaction must have exactly the keys")
        refused(lambda e: e["compaction"].update(invented=None), "Amp.compaction must have exactly the keys")
        refused(lambda e: e.update(compaction=[]), "Amp.compaction must have exactly the keys")
        refused(lambda e: e["compaction"].update(guidance="Root guidance stays"), plain)
        refused(lambda e: e["compaction"]["guidance"].pop("source"), plain)
        refused(lambda e: e["compaction"]["guidance"].update(name="x", configured="y"), plain)
        refused(lambda e: e["compaction"]["nearest_event"].pop("name"), event)
        refused(lambda e: e["compaction"]["nearest_event"].update(extra="x"), event)
        refused(lambda e: e["compaction"]["guidance"].update(text=""), "Amp.compaction.guidance.text must be nonempty text")
        refused(lambda e: e["compaction"]["guidance"].update(source="  "), "Amp.compaction.guidance.source must be nonempty text")
        refused(lambda e: e["compaction"]["guidance"].update(basis="guessed"),
                "Amp.compaction.guidance.basis must be one of exercised, documented")
        refused(lambda e: e["compaction"]["nearest_event"].update(name=""), "Amp.compaction.nearest_event.name must be nonempty text")
        refused(lambda e: e["compaction"]["nearest_event"].update(configured=None),
                "Amp.compaction.nearest_event: name and configured are both text or both null")
        refused(lambda e: e["compaction"]["nearest_event"].update(name=None),
                "Amp.compaction.nearest_event: name and configured are both text or both null")
        refused(lambda e: (e.update(basis="documentation"), e["compaction"]["restore"].update(basis="exercised")),
                "Amp.compaction.restore is exercised, but Amp.basis says nothing in this entry was tried in the harness")

    def test_an_entry_saved_before_compaction_facts_is_due_for_them_until_they_are_recorded(self):
        discovery = self.mapped()
        entry = discovery["harnesses"]["Claude Code"]
        del entry["compaction"]
        self.save(discovery)
        self.assertEqual(self.state("check", "discovery").returncode, 0, "an older entry still validates")
        self.assertEqual(self.state("resolve", "--harness", "claude-code").returncode, 0, "and still resolves")
        lines = self.due()
        self.assertTrue(lines[0].startswith("due claude-code reasons=compaction "), lines)
        self.assertEqual(lines[1].split(": ")[0], "compaction")
        for key in compaction_facts():
            self.assertIn(key, lines[1])
        refused = self.state("stamp", "--harness", "claude-code")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("record what a compaction keeps under compaction before stamping", refused.stderr)

        entry["compaction"] = {**compaction_facts(), "skills": None}
        self.save(discovery)
        lines = self.due()
        self.assertTrue(lines[0].startswith("due claude-code reasons=compaction "), lines)
        self.assertTrue(lines[1].endswith(": skills"), "a null fact is not established, and only it is named")

        entry["compaction"] = compaction_facts()
        self.save(discovery)
        self.assertEqual(self.due()[0].split()[0], "current")
        self.assertEqual(self.state("stamp", "--harness", "claude-code").returncode, 0)

    def test_versions_this_tool_cannot_read_are_refused(self):
        for found, message in ((0, "is older than 2"), (1, "is older than 2"), (3, "update these skills"), ("2", "update these skills")):
            with self.subTest(found=found):
                discovery = discovery_document()
                discovery["schema_version"] = found
                self.save(discovery)
                result = self.state("check", "discovery")
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)

    def test_a_failure_names_exactly_one_skill(self):
        phrases = ("run harness-discovery", "run state.py migrate")

        def expect(arguments, phrase):
            result = self.state(*arguments)
            self.assertEqual(result.returncode, 1, result.stdout)
            present = [hint for hint in phrases if hint in result.stderr]
            self.assertEqual(present, [phrase], result.stderr)
            self.assertEqual(result.stderr.count(phrase), 1, result.stderr)

        discovery = discovery_document()
        del discovery["repository"]
        self.save(discovery)
        expect(("check", "discovery"), "run harness-discovery")

        self.discovery_path.write_text("{not JSON")
        expect(("resolve", "--harness", "Amp"), "run harness-discovery")

        discovery = discovery_document()
        discovery["schema_version"] = 0
        self.save(discovery)
        expect(("check", "discovery"), "run state.py migrate")

        discovery = discovery_document()
        discovery["schema_version"] = 3
        self.save(discovery)
        expect(("check", "discovery"), "run harness-discovery")

        discovery = discovery_document()
        discovery["harnesses"] = []
        self.save(discovery)
        expect(("check", "discovery"), "run harness-discovery")

        self.save(discovery_document())
        expect(("resolve", "--harness", "Claude"), "run harness-discovery")

    def mapped(self, days_old=0, fingerprint=None, **delegate):
        """The test document with Claude Code's agents mapped to our terms and evaluated `days_old` days ago."""
        discovery = discovery_document()
        entry = discovery["harnesses"]["Claude Code"]
        entry["delegate_term"] = "teammate"
        entry["terms"] = {
            "delegate": [{"native": "teammate", "tool": "TeamCreate", "model": True, "effort": None, "workspace": "shared",
                          "notes": "Teammates share the lead's checkout.", **delegate}],
            "helper": [{"native": "subagent", "tool": "Agent", "model": True, "effort": False, "workspace": "shared"}],
        }
        entry["observed_at"] = (datetime.now(timezone.utc) - timedelta(days=days_old, minutes=5)).isoformat()
        entry["fingerprint"] = fingerprint or dict(UNVERIFIABLE)
        discovery["harnesses"]["Amp"]["fingerprint"] = dict(UNVERIFIABLE)
        self.save(discovery)
        return discovery

    def test_migrate_renames_the_agent_kind_a_schema_1_entry_called_owner(self):
        current = self.mapped()
        claude = current["harnesses"]["Claude Code"]
        old = deepcopy(current)
        old["schema_version"] = 1
        for facts in old["harnesses"].values():
            facts["owner_term"] = facts.pop("delegate_term")
            facts["owners"] = facts.pop("delegates")
        old_claude = old["harnesses"]["Claude Code"]
        old_claude["terms"] = {"owner": old_claude["terms"]["delegate"], "helper": old_claude["terms"]["helper"]}
        old_claude["owners"]["close"] = "Stop the teammate"
        self.save(old)
        self.assertIn("run state.py migrate", self.state("check", "discovery").stderr)

        result = self.state("migrate")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.state("check", "discovery").returncode, 0)
        saved = json.loads(self.discovery_path.read_text())
        self.assertEqual(saved["schema_version"], 2)
        migrated = saved["harnesses"]["Claude Code"]
        self.assertEqual((migrated["delegate_term"], saved["harnesses"]["Amp"]["delegate_term"]), ("teammate", "thread"))
        self.assertEqual(migrated["delegates"]["close"], "Stop the teammate")
        self.assertEqual(migrated["terms"], claude["terms"])
        self.assertFalse({"owner_term", "owners"} & set(migrated))
        self.assertEqual({key: value for key, value in migrated.items() if key not in ("delegates", "terms")},
                         {key: value for key, value in claude.items() if key not in ("delegates", "terms")})

    def due(self, *arguments, harness="claude-code"):
        result = self.state("due", "--harness", harness, *arguments)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def test_terms_must_map_native_agents_onto_our_terms_only(self):
        self.mapped()
        self.assertEqual(self.state("check", "discovery").returncode, 0)
        resolved = json.loads(self.state("resolve", "--harness", "claude-code").stdout)
        self.assertEqual([agent["native"] for agent in resolved["terms"]["delegate"]], ["teammate"])

        def refused(change, message):
            discovery = self.mapped()
            change(discovery["harnesses"]["Claude Code"])
            self.save(discovery)
            result = self.state("check", "discovery")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn(message, result.stderr)

        refused(lambda e: e["terms"].update(teammate=e["terms"].pop("delegate")), "exactly the keys delegate, helper")
        refused(lambda e: e["terms"].pop("helper"), "exactly the keys delegate, helper")
        refused(lambda e: e["terms"]["helper"][0].update(native="teammate"), "names teammate twice")
        refused(lambda e: e.update(delegate_term="session"), "delegate_term must be the native name")
        refused(lambda e: e["terms"]["delegate"][0].update(workspace="worktree"), "terms.delegate.workspace must be one of")
        refused(lambda e: e["terms"]["delegate"][0].update(model="yes"), "terms.delegate.model must be boolean or null")
        refused(lambda e: e["terms"]["delegate"][0].pop("tool"), "missing field 'tool'")
        refused(lambda e: e["terms"]["delegate"][0].update(completion="sometimes"), "terms.delegate.completion must be one of each, together, pull")
        refused(lambda e: e["terms"]["helper"][0].update(launch="magic"), "terms.helper.launch must be one of tool, shell, api, user")
        refused(lambda e: e["terms"]["helper"][0].update(follow_up="yes"), "terms.helper.follow_up must be boolean or null")
        discovery = self.mapped()
        discovery["harnesses"]["Claude Code"]["terms"]["helper"][0].update(completion="together", launch="tool", follow_up=True)
        discovery["harnesses"]["Claude Code"]["terms"]["delegate"][0].update(completion=None, launch=None, follow_up=None)
        self.save(discovery)
        self.assertEqual(self.state("check", "discovery").returncode, 0, "the three fields are optional and may be null")

    def test_a_term_the_harness_cannot_serve_keeps_an_empty_list(self):
        discovery = self.mapped()
        entry = discovery["harnesses"]["Claude Code"]
        entry["terms"]["helper"] = []
        entry["helper_term"] = "none"
        self.save(discovery)
        self.assertEqual(self.state("check", "discovery").returncode, 0)
        self.assertEqual(self.due("--max-age-days", "30")[0].split()[0], "current")

    def test_due_applies_the_age_limit_on_both_sides(self):
        self.mapped(days_old=30)
        lines = self.due("--max-age-days", "30")
        self.assertEqual(lines, [f"current claude-code evaluated={(datetime.now(timezone.utc) - timedelta(days=30, minutes=5)).date()}"
                                 " age=30d limit=30d fingerprint=unverifiable"])
        self.mapped(days_old=31)
        lines = self.due("--max-age-days", "30")
        self.assertTrue(lines[0].startswith("due claude-code reasons=aged "), lines)
        self.assertIn("31 days ago; discovery.max_age_days is 30", lines[1])
        self.assertEqual(self.due("--max-age-days", "0")[0].split()[0], "current")

    def test_due_reads_the_age_limit_from_the_discovery_setting(self):
        self.mapped(days_old=20)
        self.assertEqual(self.due()[0].split()[0], "current", "the declared default is 30 days")
        (self.repository / ".nthplusio-skills" / "config.json").write_text(
            json.dumps({"schema_version": 1, "sections": {"discovery": {"max_age_days": 14}}}))
        lines = self.due()
        self.assertEqual(lines[0].split()[:3], ["due", "claude-code", "reasons=aged"])
        self.assertIn("limit=14d", lines[0])
        self.assertEqual(self.due("--max-age-days", "21")[0].split()[0], "current", "the flag overrides the setting")

    def test_due_names_every_reason(self):
        self.mapped(days_old=40, fingerprint={"command": "printf 'v2'", "value": "v1"})
        lines = self.due("--max-age-days", "30")
        self.assertTrue(lines[0].startswith("due claude-code reasons=aged,changed "), lines)
        self.assertIn("changed: fingerprint v1 recorded, v2 now", lines)
        self.mapped(fingerprint={"command": "printf 'v1'", "value": "v1"})
        self.assertTrue(self.due()[0].endswith("fingerprint=fresh"))
        self.mapped(fingerprint={"command": "no-such-command-here", "value": "v1"})
        self.assertEqual(self.due()[0].split()[0], "current", "a fingerprint that cannot run is not a reason")

        unmapped = discovery_document()
        unmapped["harnesses"]["Claude Code"]["fingerprint"] = dict(UNVERIFIABLE)
        self.save(unmapped)
        self.assertEqual(self.due("--max-age-days", "0")[0].split()[:3], ["due", "claude-code", "reasons=unmapped"])
        self.assertEqual(self.due(harness="Cursor"), ["due cursor reasons=missing",
                                                      f"missing: no saved entry for Cursor in {self.discovery_path.resolve()}"])
        self.discovery_path.unlink()
        self.assertEqual(self.due()[0], "due claude-code reasons=missing")

    def test_stamp_records_the_evaluation_and_refuses_an_unmapped_entry(self):
        result = self.state("stamp", "--harness", "claude-code")
        self.assertEqual(result.returncode, 1)
        self.assertIn("map this harness's agents under terms", result.stderr)

        self.mapped(days_old=90, fingerprint={"command": "printf 'v2'", "value": "v1"})
        self.assertTrue(self.due()[0].startswith("due claude-code reasons=aged,changed "))
        result = self.state("stamp", "--harness", "claude-code")
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = json.loads(self.discovery_path.read_text())
        entry = saved["harnesses"]["Claude Code"]
        self.assertEqual(entry["fingerprint"]["value"], "v2")
        age = datetime.now(timezone.utc) - datetime.fromisoformat(entry["observed_at"])
        self.assertLess(age.total_seconds(), 60)
        self.assertIn("Amp", saved["harnesses"], "other entries are kept")
        self.assertTrue(self.due()[0].endswith("age=0d limit=30d fingerprint=fresh"))

    def test_seed_keeps_the_evaluation_time_and_export_returns_the_fingerprint(self):
        registry = self.registry(observed_at="2026-01-02T03:04:05+00:00")
        self.discovery_path.unlink()
        self.assertEqual(self.state_with_registry(registry, "seed", "--harness", "claude-code").returncode, 0)
        entry = json.loads(self.discovery_path.read_text())["harnesses"]["Claude Code"]
        self.assertEqual(entry["observed_at"], "2026-01-02T03:04:05+00:00", "seeding is not an evaluation")
        self.assertEqual(entry["fingerprint"], {"command": "printf 'v1 extra words'", "value": "v1"})
        (registry / "claude-code.json").unlink()
        result = self.state_with_registry(registry, "export", "--harness", "claude-code")
        self.assertEqual(result.returncode, 0, result.stderr)
        exported = json.loads((registry / "claude-code.json").read_text())
        self.assertEqual(exported["fingerprint"], {"command": "printf 'v1 extra words'", "value": "v1"})
        self.assertNotIn("fingerprint", exported["entry"])
        self.assertEqual(exported["entry"]["observed_at"], "2026-01-02T03:04:05+00:00")

    def test_resolve_lists_the_adapters_installed_skills_ship_for_the_harness(self):
        skills = self.root / "skills"
        for path in ("alpha/references/claude-code.md", "alpha/references/amp.md", "alpha/references/claude-code-notes.md",
                     "beta/adapters/claude-code/run.ts", "beta/docs/claude-code.md", "gamma/SKILL.md"):
            (skills / path).parent.mkdir(parents=True, exist_ok=True)
            (skills / path).write_text("x")
        command = [sys.executable, "-B", str(STATE), "resolve", "--harness", "Claude Code", "--root", str(self.repository)]
        result = subprocess.run(command, capture_output=True, text=True, env={**os.environ, "NTHPLUSIO_SKILLS": str(skills)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["adapters"], ["alpha/references/claude-code.md", "beta/adapters/claude-code"])

    def test_an_entry_written_from_documentation_is_due_until_it_is_stamped_in_the_harness(self):
        discovery = self.mapped()
        discovery["harnesses"]["Claude Code"]["basis"] = "documentation"
        self.save(discovery)
        lines = self.due("--max-age-days", "30")
        self.assertEqual(lines[0].split()[:3], ["due", "claude-code", "reasons=unexercised"])
        self.assertEqual(self.due("--max-age-days", "0", harness="amp")[0].split()[:3], ["due", "amp", "reasons=unmapped"],
                         "an entry with no basis was observed, so it is not unexercised")
        self.assertEqual(self.state("stamp", "--harness", "claude-code").returncode, 0)
        self.assertEqual(json.loads(self.discovery_path.read_text())["harnesses"]["Claude Code"]["basis"], "observed")
        self.assertEqual(self.due("--max-age-days", "30")[0].split()[0], "current")
        discovery["harnesses"]["Claude Code"]["basis"] = "guessed"
        self.save(discovery)
        result = self.state("check", "discovery")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Claude Code.basis must be one of observed, documentation", result.stderr)

    def test_adapters_names_the_known_harnesses_a_skill_does_not_serve(self):
        skills, registry = self.root / "skills", self.registry()
        self.registry(name="Cursor")
        for path in ("alpha/references/claude-code.md", "alpha/references/plan.md", "beta/adapters/amp/run.ts",
                     "beta/adapters/cursor.md", "beta/adapters/claude-code.md", "gamma/references/notes.md",
                     "delta/references/codex.md"):
            (skills / path).parent.mkdir(parents=True, exist_ok=True)
            (skills / path).write_text("x")
        command = [sys.executable, "-B", str(STATE), "adapters", "--root", str(self.repository)]
        env = {**os.environ, "NTHPLUSIO_SKILLS": str(skills), "NTHPLUSIO_REGISTRY": str(registry)}
        result = subprocess.run(command, capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        found = json.loads(result.stdout)
        self.assertEqual(found["harnesses"], ["amp", "claude-code", "cursor"], "the registry and the saved file together")
        self.assertEqual(found["skills"], {"alpha": ["claude-code"], "beta": ["amp", "claude-code", "cursor"]},
                         "a file named for no known harness does not make a skill an adapter owner")
        self.assertEqual(found["missing"], [{"skill": "alpha", "harness": "amp"}, {"skill": "alpha", "harness": "cursor"}])

    def test_a_harness_answers_to_its_aliases(self):
        discovery = self.mapped()
        discovery["harnesses"]["Claude Code"]["aliases"] = ["Claude Build", "CC"]
        self.save(discovery)
        for name in ("Claude Build", "claude-build", "cc"):
            with self.subTest(name=name):
                result = self.state("resolve", "--harness", name)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["harness"]["name"], "Claude Code")
        self.assertEqual(self.due("--max-age-days", "30", harness="Claude Build")[0].split()[:2], ["current", "claude-code"])
        self.assertEqual(self.state("stamp", "--harness", "CC").returncode, 0)
        self.assertEqual(self.due(harness="Claude")[0], "due claude reasons=missing", "part of a name is not an alias")
        self.assertEqual(self.state("resolve", "--harness", "Claude").returncode, 1)

    def test_one_name_means_one_harness(self):
        def refused(aliases, message):
            discovery = self.mapped()
            discovery["harnesses"]["Claude Code"]["aliases"] = aliases
            self.save(discovery)
            result = self.state("check", "discovery")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn(message, result.stderr)

        refused(["AMP"], "Claude Code.aliases: AMP is already the name or an alias of Amp")
        refused(["claude code"], "Claude Code.aliases: claude code is already the name or an alias of Claude Code")
        refused(["Build", "build!"], "Claude Code.aliases: build! is already the name or an alias of Claude Code")
        refused(["--"], "Claude Code.aliases: -- needs letters or digits")
        refused("Build", "Claude Code.aliases must be a list of text")
        refused([""], "Claude Code.aliases must be nonempty text")
        discovery = self.mapped()
        discovery["harnesses"]["Claude Code"]["aliases"] = ["Build"]
        discovery["harnesses"]["Amp"]["aliases"] = ["build"]
        self.save(discovery)
        self.assertIn("Amp.aliases: build is already the name or an alias of Claude Code", self.state("check", "discovery").stderr)

    def test_seed_finds_a_registry_entry_by_its_alias(self):
        registry = self.registry(aliases=["Claude Build"])
        self.discovery_path.unlink()
        result = self.state_with_registry(registry, "seed", "--harness", "Claude Build")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.splitlines()[1].startswith("seeded Claude Code in "), result.stdout)
        again = self.state_with_registry(registry, "seed", "--harness", "claude-build")
        self.assertTrue(again.stdout.splitlines()[1].startswith("kept Claude Code in "), again.stdout)
        resolved = json.loads(self.state_with_registry(registry, "resolve", "--harness", "Claude Build").stdout)
        self.assertEqual(resolved["harness"]["slug"], "claude-code")
        self.assertEqual(self.state_with_registry(registry, "check", "discovery").returncode, 0)
        missing = self.state_with_registry(registry, "seed", "--harness", "Build")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("no registry entry for Build", missing.stderr)

    def test_seed_keeps_an_entry_saved_under_the_registry_entrys_alias(self):
        registry = self.registry(name="Cursor", aliases=["Claude Code"])
        before = self.discovery_path.read_bytes()
        result = self.state_with_registry(registry, "seed", "--harness", "Cursor")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.splitlines()[1].startswith("kept Claude Code in "), result.stdout)
        self.assertEqual(self.discovery_path.read_bytes(), before)

    def test_check_refuses_an_alias_shared_by_two_registry_entries(self):
        registry = self.registry(aliases=["Build"])
        self.registry(name="Cursor", aliases=["build"])
        result = self.state_with_registry(registry, "check", "discovery")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("registry: Cursor.aliases: build is already the name or an alias of Claude Code", result.stderr)

    def test_an_adapter_named_for_an_alias_serves_the_harness(self):
        skills, registry = self.root / "skills", self.registry(aliases=["Claude Build"])
        self.registry(name="Cursor")
        for path in ("alpha/references/claude-build.md", "alpha/references/cursor.md", "beta/references/cursor.md"):
            (skills / path).parent.mkdir(parents=True, exist_ok=True)
            (skills / path).write_text("x")
        env = {**os.environ, "NTHPLUSIO_SKILLS": str(skills), "NTHPLUSIO_REGISTRY": str(registry)}
        command = [sys.executable, "-B", str(STATE), "adapters", "--root", str(self.repository)]
        found = json.loads(subprocess.run(command, capture_output=True, text=True, env=env).stdout)
        self.assertEqual(found["harnesses"], ["amp", "claude-code", "cursor"])
        self.assertEqual(found["skills"]["alpha"], ["claude-code", "cursor"])
        self.assertIn({"skill": "beta", "harness": "claude-code"}, found["missing"])

    def test_the_shipped_cursor_entry_answers_to_grok_build(self):
        self.discovery_path.unlink()
        result = self.state("seed", "--harness", "Grok Build")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.splitlines()[1].startswith("seeded Cursor in "), result.stdout)
        for name in ("Cursor", "grok-build"):
            with self.subTest(name=name):
                self.assertEqual(json.loads(self.state("resolve", "--harness", name).stdout)["harness"]["name"], "Cursor")

    def test_check_notes_discovery_that_git_does_not_track(self):
        self.assertEqual(len(self.state("check", "discovery").stdout.splitlines()), 2, "outside Git there is nothing to note")
        subprocess.run(["git", "init", "-q", str(self.repository)], check=True)
        result = self.state("check", "discovery")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"NOTE: {self.discovery_path.resolve()} is not tracked by Git", result.stdout)
        subprocess.run(["git", "-C", str(self.repository), "add", ".nthplusio-skills/discovery.json"], check=True)
        self.assertNotIn("NOTE:", self.state("check", "discovery").stdout)

    def test_every_shipped_registry_entry_maps_its_agents(self):
        for path in sorted((SKILL / "registry").glob("*.json")):
            with self.subTest(entry=path.name):
                entry = json.loads(path.read_text())["entry"]
                self.assertTrue(entry["terms"]["delegate"] or entry["terms"]["helper"], "a seeded entry must not start unmapped")


    def test_the_template_and_every_shipped_entry_record_whether_an_adapter_ships(self):
        template = json.loads((SKILL / "assets/discovery.template.json").read_text())
        entries = {"template": next(iter(template["harnesses"].values()))}
        entries.update({path.name: json.loads(path.read_text())["entry"] for path in (SKILL / "registry").glob("*.json")})
        for name, entry in entries.items():
            with self.subTest(name):
                self.assertIn("adapter", entry["evidence"])

    def test_every_shipped_registry_entry_records_what_a_compaction_keeps(self):
        for path in sorted((SKILL / "registry").glob("*.json")):
            with self.subTest(entry=path.name):
                entry = json.loads(path.read_text())["entry"]
                self.assertEqual([key for key, fact in entry["compaction"].items() if fact is None], [],
                                 "a seeded entry must not start due for its compaction facts")


FIXTURES = Path(__file__).resolve().parent / "fixtures"
LEGACY = FIXTURES / "orchestration"


def delegate_shape(old):
    """A schema 1 discovery as schema 2 expects it: the agent-kind keys renamed, nothing else changed."""
    new = deepcopy(old)
    new["schema_version"] = 2
    for facts in new["harnesses"].values():
        facts["delegate_term"] = facts.pop("owner_term")
        facts["delegates"] = facts.pop("owners")
        if "terms" in facts:
            facts["terms"]["delegate"] = facts["terms"].pop("owner")
    return new


class MigrationTests(unittest.TestCase):
    """Each fixture is a legacy folder exactly as an earlier version saved it, named after that
    folder without its leading dot. The retired orchestration skills' config.json and run folders
    sit beside discovery.json there; migrate moves only what a current skill reads."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repository = self.root / "repository"
        self.legacy = self.repository / ".orchestration"
        self.state_dir = self.repository / ".nthplusio-skills"
        shutil.copytree(LEGACY, self.legacy)
        self.run_file = self.legacy / "runs" / "amp" / "run-1" / "status.json"
        self.run_file.parent.mkdir(parents=True)
        self.run_file.write_text("{}")

    def state(self, *arguments):
        return subprocess.run([sys.executable, "-B", str(STATE), *arguments, "--root", str(self.repository)],
                              cwd=self.root, capture_output=True, text=True)

    def migrate(self, *arguments):
        result = self.state("migrate", *arguments)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_every_fixture_migrates_to_the_current_schema(self):
        for fixture in sorted(path for path in FIXTURES.iterdir() if path.is_dir()):
            with self.subTest(fixture=fixture.name):
                repository = self.root / fixture.name
                shutil.copytree(fixture, repository / ("." + fixture.name))
                migrated = subprocess.run([sys.executable, "-B", str(STATE), "migrate", "--root", str(repository)],
                                          capture_output=True, text=True)
                self.assertEqual(migrated.returncode, 0, migrated.stderr)
                checked = subprocess.run([sys.executable, "-B", str(STATE), "check", "--root", str(repository)],
                                         capture_output=True, text=True)
                self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_migrate_moves_discovery_and_leaves_what_nothing_reads(self):
        summary = self.migrate()
        self.assertTrue(summary["changed"])
        self.assertEqual([Path(target).name for _, target in summary["moved"]], ["discovery.json"])
        self.assertEqual([(step["from"], step["to"]) for step in summary["upgraded"]], [(1, 2)])
        self.assertEqual(summary["left"], [str(self.legacy / "config.json"), str(self.legacy / "runs")])
        self.assertEqual(json.loads((self.state_dir / "discovery.json").read_text()),
                         delegate_shape(json.loads((LEGACY / "discovery.json").read_text())))
        self.assertFalse((self.state_dir / "orchestration.json").exists())
        self.assertFalse((self.legacy / "discovery.json").exists())
        self.assertEqual((self.legacy / "config.json").read_bytes(), (LEGACY / "config.json").read_bytes())
        self.assertTrue(self.run_file.exists())
        resolved = self.state("resolve", "--harness", "amp")
        self.assertEqual(resolved.returncode, 0, resolved.stderr)
        self.assertEqual(json.loads(resolved.stdout)["harness"]["slug"], "amp")

    def test_an_empty_legacy_folder_is_removed(self):
        (self.legacy / "config.json").unlink()
        shutil.rmtree(self.run_file.parents[2])
        self.assertTrue(self.migrate()["changed"])
        self.assertFalse(self.legacy.exists())

    def test_dry_run_reports_the_changes_without_writing(self):
        summary = self.migrate("--dry-run")
        self.assertTrue(summary["dry_run"] and summary["changed"])
        self.assertEqual(len(summary["moved"]), 1)
        self.assertFalse(self.state_dir.exists())
        self.assertEqual((self.legacy / "discovery.json").read_bytes(), (LEGACY / "discovery.json").read_bytes())

    def test_a_second_run_changes_nothing(self):
        self.migrate()
        before = {path: path.read_bytes() for path in self.state_dir.iterdir()}
        self.assertFalse(self.migrate()["changed"])
        self.assertEqual({path: path.read_bytes() for path in self.state_dir.iterdir()}, before)

    def test_conflicting_current_state_is_refused_and_left_alone(self):
        self.state_dir.mkdir()
        current = json.loads((LEGACY / "discovery.json").read_text())
        current["harnesses"]["Amp"]["context"] = "Local terminal"
        (self.state_dir / "discovery.json").write_text(json.dumps(current))
        result = self.state("migrate")
        self.assertEqual(result.returncode, 1)
        self.assertIn("both exist and differ", result.stderr)
        self.assertTrue((self.legacy / "discovery.json").exists())
        self.assertEqual(json.loads((self.state_dir / "discovery.json").read_text()), current)

    def test_an_identical_legacy_copy_is_removed(self):
        old = json.loads((LEGACY / "discovery.json").read_text())
        for kept in (old, delegate_shape(old)):
            with self.subTest(kept_schema=kept["schema_version"]):
                shutil.rmtree(self.legacy)
                shutil.rmtree(self.state_dir, ignore_errors=True)
                shutil.copytree(LEGACY, self.legacy)
                self.state_dir.mkdir()
                (self.state_dir / "discovery.json").write_text(json.dumps(kept))
                summary = self.migrate()
                self.assertEqual(summary["removed_duplicates"], [str(self.legacy / "discovery.json")])
                self.assertFalse((self.legacy / "discovery.json").exists())
                self.assertTrue((self.legacy / "config.json").exists())
                self.assertEqual(json.loads((self.state_dir / "discovery.json").read_text()), delegate_shape(old))

    def test_a_schema_without_an_upgrade_step_is_refused(self):
        discovery = json.loads((self.legacy / "discovery.json").read_text())
        discovery["schema_version"] = 0
        (self.legacy / "discovery.json").write_text(json.dumps(discovery))
        result = self.state("migrate")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no upgrade from discovery schema_version 0", result.stderr)
        self.assertFalse(self.state_dir.exists())

    def test_check_and_resolve_name_the_migrate_command_for_legacy_state(self):
        for arguments in (("check",), ("resolve", "--harness", "Amp")):
            with self.subTest(command=arguments[0]):
                result = self.state(*arguments)
                self.assertEqual(result.returncode, 1)
                self.assertIn("legacy state at", result.stderr)
                self.assertIn("run state.py migrate", result.stderr)

    def test_tracked_legacy_files_move_with_git(self):
        def git(*arguments):
            return subprocess.run(["git", "-C", str(self.repository), "-c", "user.name=Test",
                                   "-c", "user.email=test@example.com", *arguments],
                                  check=True, capture_output=True, text=True).stdout
        git("init", "-q")
        git("add", ".orchestration/config.json", ".orchestration/discovery.json")
        git("commit", "-q", "-m", "Save orchestration state")
        self.migrate()
        status = git("status", "--porcelain").splitlines()
        # Git records the move; the upgrade to the current schema is an unstaged change on top of it.
        self.assertIn("RM .orchestration/discovery.json -> .nthplusio-skills/discovery.json", status)
        self.assertNotIn("D  .orchestration/config.json", status)


if __name__ == "__main__":
    unittest.main()
