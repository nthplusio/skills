"""Recovery after losing a checkout: the lead's checkpoint with the configured ledger and one branch's committed
work, restored into a fresh clone without overwriting anything. Run with python3 -B -m unittest discover -s
<this directory> -v."""

from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

import test_run
from test_run import task

SKILL = Path(__file__).resolve().parent.parent
RECOVER = SKILL / "scripts" / "recover.py"
sys.path.insert(0, str(SKILL / "scripts"))
sys.dont_write_bytecode = True
import decisions  # noqa: E402


class Recovery(test_run.Repository):
    """A run with a store, a ledger with notes and a candidate branch, saved and put into a fresh clone."""

    def setUp(self):
        super().setUp()
        store = tempfile.TemporaryDirectory()
        self.addCleanup(store.cleanup)
        self.store = Path(store.name)
        self.env["ORCHESTRATE_STORE"] = str(self.store)
        self.start(task("a"))
        self.dispatch("a")
        (self.workspace / "handoffs").mkdir(exist_ok=True)
        (self.workspace / "handoffs" / "a.1.md").write_text(test_run.PASS)
        (self.workspace / "watchdog.paused").write_text("paused by the owner\n")
        (self.workspace / "report-cursor.json").write_text('{"cursor": 3}\n')
        folder = self.root / ".nthplusio-skills"
        (folder / "decisions.json").write_text(json.dumps(decisions.empty()))
        (folder / "decisions").mkdir()
        (folder / "decisions" / "D1.md").write_text("Why D1 was asked.\n")
        self.candidate = self.branch("cand", self.first, "packages/c/new.py")
        self.write("packages/a/old.py", "x\n")  # never committed, so never carried
        self.fresh = Path(self.tmp.name + "-fresh")
        self.addCleanup(shutil.rmtree, self.fresh, True)

    def recover(self, *args, ok=True):
        done = subprocess.run([sys.executable, "-B", str(RECOVER), *map(str, args), "--handle", "lead"],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0 if ok else 1, done.stderr or done.stdout)
        if ok:
            return json.loads(done.stdout)
        self.assertTrue(done.stderr.startswith("error: "), done.stderr)
        return done.stderr

    def save(self, *args):
        return self.recover("save", "--root", self.root, "--branch", "cand", "--base", self.first, *args)

    def clone(self):
        subprocess.run(["git", "clone", "-q", str(self.root), str(self.fresh)], check=True, env=self.env,
                       capture_output=True)
        return self.fresh

    def latest(self):
        locator = json.loads((self.store / "locators" / "lead.json").read_text())
        return locator, Path(locator["checkpoint"])

    def test_save_excludes_an_unstaged_ledger_in_the_first_status_row(self):
        ledger = ".nthplusio-skills/decisions.json"
        self.commit("track ledger", ledger)
        self.write(ledger, json.dumps(decisions.empty(), indent=2))
        saved = self.save()
        self.assertIn(ledger, {e["path"] for e in json.loads(self.latest()[1].read_text())["files"]})
        self.assertEqual(saved["uncommitted"], [".nthplusio-skills/config.json", "packages/a/old.py"])

    def test_save_preserves_an_unstaged_source_path_in_the_first_status_row(self):
        self.write("packages/a/keep.py", "changed\n")
        self.assertEqual(self.save()["uncommitted"],
                         ["packages/a/keep.py", ".nthplusio-skills/config.json", "packages/a/old.py"])

    def test_save_reports_a_source_but_not_a_checkpointed_note_with_spaces(self):
        source = "packages/a/keep both.py"
        note = ".nthplusio-skills/decisions/D1 notes.md"
        self.write(source)
        self.write(note)
        self.commit("track source and note", source, note)
        self.write(source, "edited\n")
        self.write(note, "edited\n")
        saved = self.save()
        self.assertIn(note, {e["path"] for e in json.loads(self.latest()[1].read_text())["files"]})
        self.assertEqual(saved["uncommitted"], [source, ".nthplusio-skills/config.json", "packages/a/old.py"])

    def test_save_reports_both_paths_of_a_rename_verbatim(self):
        old, new = "packages/a/keep.py", "packages/a/moved\rfile.py"
        self.git("mv", old, new)
        self.assertCountEqual(self.save()["uncommitted"],
                              [old, new, ".nthplusio-skills/config.json", "packages/a/old.py"])

    def test_unsafe_handoff_cannot_advance_the_store(self):
        self.save()
        before = self.latest()
        handoff = self.workspace / "handoffs" / "a.1.md"
        value = "x" * 32
        handoff.write_text("password=" + value)
        error = self.recover("save", "--root", self.root, ok=False)
        self.assertIn("credential", error)
        self.assertNotIn(value, error)
        handoff.unlink()
        handoff.symlink_to(self.root / "packages/a/old.py")
        self.assertIn("symbolic link", self.recover("save", "--root", self.root, ok=False))
        self.assertEqual(self.latest(), before)

    def test_a_lead_resumes_with_its_records_ledger_and_branch_in_a_fresh_clone(self):
        saved = self.save()
        # The ledger travels in the checkpoint; the settings file and the uncommitted source do not.
        self.assertEqual((saved["branch"]["commit"], saved["uncommitted"]),
                         (self.candidate, [".nthplusio-skills/config.json", "packages/a/old.py"]))
        fresh = self.clone()
        self.assertEqual(self.recover("check", "--root", fresh)["branch"]["commit"], self.candidate)
        said = self.recover("restore", "--root", fresh)
        self.assertEqual(said["branch"], {"name": "cand", "commit": self.candidate, "created": True, "renamed": False})
        self.assertEqual(subprocess.run(["git", "-C", str(fresh), "rev-parse", "cand"], capture_output=True,
                                        text=True).stdout.strip(), self.candidate)
        for name in (".orchestrate/demo/handoffs/a.1.md", ".orchestrate/demo/watchdog.paused",
                     ".orchestrate/demo/report-cursor.json", ".orchestrate/demo/state.json",
                     ".nthplusio-skills/decisions.json", ".nthplusio-skills/decisions/D1.md"):
            self.assertEqual((fresh / name).read_bytes(), (self.root / name).read_bytes(), name)
        self.assertFalse((fresh / "packages" / "a" / "old.py").exists())
        self.assertIn(".orchestrate/", (fresh / ".git" / "info" / "exclude").read_text())
        # The printed commands resume the lead and move the run's recorded root to this clone.
        self.assertIn("resume --root", said["next"][0])
        self.assertIn("sync", said["next"][1])
        workspace = fresh / ".orchestrate" / "demo"
        self.workspace = workspace
        self.root = fresh
        self.ok("sync", seen=self.ok("next")["token"])
        self.assertEqual(self.state()["run"]["root"], str(fresh.resolve()))
        self.assertEqual([r["task"] for r in self.ok("next")["running"]], ["a"])

    def test_restore_overwrites_nothing_and_never_moves_a_branch(self):
        self.save()
        fresh = self.clone()
        self.recover("restore", "--root", fresh)
        ledger = fresh / ".nthplusio-skills" / "decisions.json"
        ledger.write_text('{"mine": true}')
        subprocess.run(["git", "-C", str(fresh), "branch", "-f", "cand", "main"], check=True)
        again = self.recover("restore", "--root", fresh)
        self.assertEqual(again["branch"]["name"], f"recovered/cand-{self.candidate[:7]}")
        heads = subprocess.run(["git", "-C", str(fresh), "rev-parse", "main", "cand"], capture_output=True, text=True)
        self.assertEqual(len(set(heads.stdout.split())), 1)  # cand stays where the user put it
        self.assertIn(".nthplusio-skills/decisions.json", again["keptNewer"])
        self.assertEqual((again["restored"], ledger.read_text()), ([], '{"mine": true}'))
        self.assertFalse(self.recover("restore", "--root", fresh)["branch"]["created"])

    def test_a_removed_pause_marker_never_blocks_the_next_checkpoint(self):
        self.save()
        (self.workspace / "watchdog.paused").unlink()
        generation = self.save()["generation"]
        self.assertGreater(generation, 1)
        paths = {e["path"] for e in json.loads(self.latest()[1].read_text())["files"]}
        self.assertNotIn(".orchestrate/demo/watchdog.paused", paths)
        (self.workspace / "report-cursor.json").unlink()
        self.assertIn("restore .orchestrate/demo/report-cursor.json",
                      self.recover("save", "--root", self.root, ok=False))

    def test_a_checkpoint_holds_every_record_and_a_lost_one_is_damage(self):
        ledger = self.root / ".nthplusio-skills/decisions.json"
        ledger.unlink()

        def decide(*args):
            test_run.keep_version_7(args, self.root / ".nthplusio-skills/decisions.json")
            subprocess.run([sys.executable, "-B", str(test_run.DECISIONS), *args], check=True, cwd=self.root,
                           env=self.env, capture_output=True)

        for question in ("Which branch?", "Which remote?"):
            decide(*test_run.asked(question))
        decide("migrate")
        whole = decisions.load(ledger)
        self.save()
        record = self.root / ".nthplusio-skills/decisions/D2.json"
        good = record.read_bytes()
        record.unlink()
        self.assertIn("restore .nthplusio-skills/decisions/D2.json", self.recover("save", "--root", self.root, ok=False))
        self.recover("restore", "--root", self.root)
        self.assertEqual(record.read_bytes(), good)
        fresh = self.clone()
        self.recover("restore", "--root", fresh)
        self.assertEqual(decisions.load(fresh / ledger.relative_to(self.root)), whole)

    def test_a_snapshot_mid_operation_or_missing_a_record_is_refused(self):
        self.save()
        before = self.latest()[0]["generation"]
        journal = self.root / ".orchestrate" / "journal" / "20261219T000000-init.json"
        journal.write_text(json.dumps({"schemaVersion": 1, "id": "20261219T000000-init", "writes": []}))
        (self.workspace / "handoffs" / "a.2.md").write_text("new\n")
        self.assertIn("is still pending", self.recover("save", "--root", self.root, ok=False))
        journal.unlink()
        goal = next((self.root / ".orchestrate" / "goals").glob("*.json"))
        good = goal.read_bytes()
        goal.write_text("{cut")
        self.assertIn("would be incomplete", self.recover("save", "--root", self.root, ok=False))
        goal.write_bytes(good)
        (self.workspace / "plan.json").rename(self.root / "plan.json")
        self.assertIn("plan.json is missing", self.recover("save", "--root", self.root, ok=False))
        self.assertEqual(self.latest()[0]["generation"], before)  # the last complete checkpoint still stands

    def test_check_refuses_an_incomplete_checkpoint_a_damaged_bundle_or_the_wrong_checkout(self):
        self.save()
        stranger = Path(self.tmp.name + "-empty")
        self.addCleanup(shutil.rmtree, stranger, True)
        subprocess.run(["git", "init", "-q", str(stranger)], check=True, env=self.env)
        self.assertIn(self.first, self.recover("check", "--root", stranger, ok=False))
        self.assertFalse((stranger / ".orchestrate").exists())
        record = json.loads((self.store / "branches" / "lead.json").read_text())
        bundle = self.store / "branches" / record["bundle"]
        good = bundle.read_bytes()
        bundle.write_bytes(good + b"x")
        self.assertIn("does not match the digest", self.recover("check", "--root", self.root, ok=False))
        bundle.write_bytes(good)
        # A checkpoint whose digest matches its locator but that lacks a run's plan is still not used.
        locator, path = self.latest()
        point = json.loads(path.read_text())
        point["files"] = [e for e in point["files"] if e["path"] != ".orchestrate/demo/plan.json"]
        data = (json.dumps(point, indent=2) + "\n").encode()
        path.write_bytes(data)
        locator["digest"] = hashlib.sha256(data).hexdigest()
        (self.store / "locators" / "lead.json").write_text(json.dumps(locator))
        self.assertIn("incomplete: it lacks .orchestrate/demo/plan.json",
                      self.recover("check", "--root", self.root, ok=False))

    def test_recovery_follows_the_configured_ledger_and_its_notes(self):
        folder = self.root / ".nthplusio-skills"
        config = json.loads((folder / "config.json").read_text())
        config["sections"]["decisions"] = {"ledger": "decisions-team.json"}
        (folder / "config.json").write_text(json.dumps(config))
        (folder / "decisions.json").rename(folder / "decisions-team.json")
        (folder / "decisions").rename(folder / "decisions-team")
        self.save()
        point = json.loads(self.latest()[1].read_text())
        self.assertEqual(point["ledger"], ".nthplusio-skills/decisions-team.json")
        self.assertIn(".nthplusio-skills/decisions-team/D1.md", {e["path"] for e in point["files"]})
        fresh = self.clone()
        self.assertIn("decisions settings", self.recover("restore", "--root", fresh, ok=False))
        self.assertFalse((fresh / ".orchestrate").exists())  # refused before writing anything
        (fresh / folder.name).mkdir(exist_ok=True)
        shutil.copyfile(folder / "config.json", fresh / folder.name / "config.json")
        self.recover("restore", "--root", fresh)
        for name in ("decisions-team.json", "decisions-team/D1.md"):
            self.assertEqual((fresh / folder.name / name).read_bytes(), (folder / name).read_bytes())


class HookCoverage(test_run.Workspace):
    """The card reports hook coverage from harness-discovery's saved events, not from a fixed list of harnesses."""

    def resume(self, *extra):
        done = subprocess.run([sys.executable, "-B", str(test_run.SCRIPT), "resume", "--root", str(self.root),
                               "--handle", "lead", *extra], capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_recorder_and_checkpoint_use_the_same_non_git_ledger(self):
        folder = self.root / ".nthplusio-skills"
        config = json.loads((folder / "config.json").read_text())
        config["sections"]["decisions"] = {"ledger": "decisions-team.json"}
        (folder / "config.json").write_text(json.dumps(config))
        ledger = folder / "decisions-team.json"
        ledger.write_text(json.dumps(decisions.empty()))
        self.env["ORCHESTRATE_STORE"] = str(self.root / "store")
        self.start(task("a"))
        self.assertEqual(self.ok("next")["decisions"]["ledger"], str(ledger))
        locator = json.loads((self.root / "store/locators/lead.json").read_text())
        point = json.loads(Path(locator["checkpoint"]).read_text())
        self.assertIn(".nthplusio-skills/decisions-team.json", {e["path"] for e in point["files"]})

    def test_every_discovered_harness_is_listed_with_how_a_hook_reaches_it(self):
        saved = {"schema_version": 2, "harnesses": {
            "Amp": {"compaction": {"context_event": {"name": None}, "nearest_event": {"name": "agent.start"}}},
            "OpenAI Codex": {"aliases": ["codex"], "compaction": {"context_event": {"name": "SessionStart"}}},
            "Cursor": {"compaction": {"context_event": {"name": None}, "nearest_event": None}}}}
        (self.root / ".nthplusio-skills" / "discovery.json").write_text(json.dumps(saved))
        self.start(task("a"))
        self.assertEqual(self.resume()["hooks"], {"Amp": "untested: agent.start", "OpenAI Codex": "untested: SessionStart",
                                                  "Cursor": "none"})
        self.resume("--hook", "codex")
        self.assertEqual(self.resume("--hook", "Grok Build")["hooks"],
                         {"Amp": "untested: agent.start", "OpenAI Codex": "exercised", "Cursor": "none",
                          "Grok Build": "exercised"})

    def test_facts_that_cannot_be_read_leave_the_card_and_say_why(self):
        path = self.root / ".nthplusio-skills" / "discovery.json"
        self.start(task("a"))
        self.assertNotIn("hookFacts", self.resume("--hook", "Amp"))
        path.write_text(json.dumps({"schema_version": 1, "harnesses": {"Amp": {}}}))
        card = self.resume()
        self.assertEqual(card["hooks"], {"Amp": "exercised"})
        self.assertIn("state.py migrate", card["hookFacts"])
        self.assertEqual(card["faults"], [])


if __name__ == "__main__":
    unittest.main()
