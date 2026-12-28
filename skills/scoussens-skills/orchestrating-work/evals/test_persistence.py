"""Lead and goal records, migration, durable checkpoints, the resume card and interrupted writes.
Run with python3 -B -m unittest discover -s <this directory> -v."""

from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_run import SCRIPT, Workspace, task

FIXTURE = Path(__file__).parent / "fixtures" / "v3-run"


class Persistent(Workspace):
    """A scratch root whose runs keep lead and goal records, with a store that outlives the root."""

    durable = False

    def setUp(self):
        super().setUp()
        if self.durable:
            store = tempfile.TemporaryDirectory()
            self.addCleanup(store.cleanup)
            self.store = Path(store.name)
            self.env["ORCHESTRATE_STORE"] = str(self.store)

    def cli(self, *argv, env=None):
        return subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, argv)], capture_output=True, text=True,
                              env={**self.env, **(env or {})})

    def resume(self, *extra, handle="lead", root=None):
        done = self.cli("resume", "--root", root or self.root, "--handle", handle, *extra)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertLessEqual(len(done.stdout.rstrip("\n").encode("utf-8")), 4096)
        return json.loads(done.stdout)

    def records(self):
        return self.root / ".orchestrate"

    def record(self, *parts):
        return json.loads(self.records().joinpath(*parts).read_text())

    def files(self, under=None):
        base = under or self.records()
        return {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*")
                if p.is_file() and not p.name.endswith(".lock")}


class Records(Persistent):
    def test_init_links_the_run_to_a_new_goal_of_its_lead(self):
        out = self.start(task("a"))
        goal = self.record("goals", f"{out['goal']}.json")
        self.assertEqual(self.record("demo", "parent.json")["goal"], out["goal"])
        self.assertEqual((goal["lead"], goal["outcome"], [c["text"] for c in goal["criteria"]], goal["evidence"]),
                         ("lead", "Ship it", ["it works"], []))
        lead = self.record("leads", "lead.json")
        self.assertEqual((lead["handle"], lead["status"], lead["ownershipRevision"]), ("lead", "active", 1))
        self.assertNotIn("goal", self.state()["run"])  # the run's own schema is unchanged: the link is a sidecar

    def test_a_continuing_run_joins_an_open_goal_of_the_same_lead(self):
        goal = self.start(task("a"))["goal"]
        other = self.records() / "more"
        other.mkdir()
        (other / "plan.json").write_text((self.workspace / "plan.json").read_text())
        joined = self.cli("init", other, "--writer", "lead", "--root", self.root, "--goal", goal)
        self.assertEqual(json.loads(joined.stdout)["goal"], goal)
        (self.records() / "mine").mkdir()
        (self.records() / "mine" / "plan.json").write_text((self.workspace / "plan.json").read_text())
        stranger = self.cli("init", self.records() / "mine", "--writer", "someone", "--root", self.root, "--goal", goal)
        self.assertIn(f"goal {goal} is not one of lead someone's goals", stranger.stderr)
        self.assertFalse((self.records() / "mine" / "state.json").exists())
        self.assertFalse(self.resume()["faults"])
        (other / "parent.json").unlink()
        self.assertIn("more/parent.json", " ".join(self.resume()["faults"]))

    def test_a_run_cannot_take_a_name_the_records_keep(self):
        for name in ("leads", "goals", "journal"):
            self.workspace = self.records() / name
            self.workspace.mkdir(parents=True, exist_ok=True)
            self.plan(task("a"))
            self.assertIn("keeps for lead, goal and journal records", self.refused("init"))

    def test_a_damaged_lead_record_never_starts_a_new_lead(self):
        self.start(task("a"))
        (self.records() / "leads" / "lead.json").write_text("{cut sh")
        other = self.records() / "more"
        other.mkdir()
        (other / "plan.json").write_text((self.workspace / "plan.json").read_text())
        refused = self.cli("init", other, "--writer", "lead", "--root", self.root)
        self.assertIn("recovery fault", refused.stderr)
        self.assertFalse((other / "state.json").exists())
        card = self.resume()
        self.assertIn("recovery fault", card["faults"][0])
        self.assertIn("Do not start over", card["next"])
        done = self.cli("leads", "--root", self.root, "--handle", "lead")
        self.assertIn("Orchestrating-work recovery fault", done.stdout)


class Resume(Persistent):
    def test_an_idle_lead_resumes_with_no_run_open(self):
        self.start(task("a", pathsAllowed=[]))
        self.dispatch("a")
        self.finish("a")
        self.assertEqual(self.resume()["obligations"]["items"], [["close-worker", "demo/T-a"]])
        self.ok("close", "--handle-id", "T-a", "--owner-agreed")
        first, second = self.resume(), self.resume("--hook", "Amp")
        self.assertTrue(first["next"].startswith("Idle"))
        self.assertEqual((first["faults"], first["pending"], first["obligations"]["count"]), ([], [], 0))
        self.assertEqual(second["epoch"], first["epoch"] + 1)
        self.assertEqual(second["hooks"], {"Amp": "exercised"})
        self.assertEqual(first["storage"]["class"], "local-only")

    def test_the_card_names_the_run_to_continue_and_its_obligations(self):
        self.start(task("a"), task("b"))
        self.dispatch("a")
        card = self.resume()
        self.assertIn(f"next {self.workspace.resolve()}`", card["next"])
        self.assertEqual(card["obligations"]["items"], [["attempt-running", "demo/a"]])
        self.assertEqual((card["goals"][0]["runs"], card["goals"][0]["evidenceGaps"]), (["demo"], 1))
        self.assertIn("keep the role until the owner releases", card["role"])

    def test_an_operation_that_conflicts_stays_pending_and_named(self):
        self.start(task("a"))
        journal = self.records() / "journal"
        op = {"schemaVersion": 1, "id": "20261219T000000-init", "label": "init",
              "writes": [{"path": ".orchestrate/demo/parent.json", "expect": None, "sha": "0" * 64, "data": ""}]}
        (journal / "20261219T000000-init.json").write_text(json.dumps(op))
        for _ in range(2):
            card = self.resume()
            self.assertIn("pending operation 20261219T000000-init conflicts", card["faults"][0])
            self.assertEqual(card["pending"], ["20261219T000000-init"])
            self.assertIn("Resolve the recovery faults", card["next"])


class Migration(Persistent):
    def old_run(self, slug="old", writer="T-lead"):
        target = self.records() / slug
        shutil.copytree(FIXTURE, target)
        state = json.loads((target / "state.json").read_text())
        state["run"]["writer"] = writer
        (target / "state.json").write_text(json.dumps(state))
        return target

    def test_import_links_old_runs_twice_without_moving_or_inventing_anything(self):
        old = self.old_run()
        before = self.files(old)
        out = json.loads(self.cli("import", "--root", self.root).stdout)
        self.assertEqual((out["imported"], out["faults"]), (["old"], []))
        self.assertEqual({k: v for k, v in self.files(old).items() if k != "parent.json"}, before)
        goal = self.record("goals", "imported-old.json")
        self.assertEqual((goal["lead"], goal["imported"], goal["evidence"], goal["outcome"]),
                         ("T-lead", True, [], "Ship it"))
        settled = self.files()
        again = json.loads(self.cli("import", "--root", self.root).stdout)
        self.assertEqual((again["imported"], again["alreadyLinked"]), ([], ["old"]))
        self.assertEqual(self.files(), settled)
        self.assertEqual(self.resume(handle="T-lead")["goals"][0]["runs"], ["old"])

    def test_resume_finds_unlinked_work_before_any_lead_record_exists(self):
        self.old_run(writer="lead")
        card = self.resume()
        self.assertEqual(card["unattached"], ["old"])
        self.assertIn("import --root", card["next"])

    def test_a_lead_is_told_to_import_its_unlinked_runs(self):
        self.start(task("a"))
        self.old_run(writer="lead")
        card = self.resume()
        self.assertEqual(card["unattached"], ["old"])
        self.assertIn("import --root", card["next"])

    def test_a_run_folder_with_a_reserved_name_stops_the_import(self):
        self.old_run()
        self.old_run(slug="goals")
        done = self.cli("import", "--root", self.root)
        self.assertIn("keeps these names for lead, goal and journal records", done.stderr)
        self.assertFalse((self.records() / "old" / "parent.json").exists())
        self.assertFalse((self.records() / "leads").exists())


class DiskLoss(Persistent):
    durable = True

    def test_every_transition_advances_a_verified_checkpoint(self):
        self.start(task("a"))
        locator = json.loads((self.store / "locators" / "lead.json").read_text())
        self.dispatch("a")
        after = json.loads((self.store / "locators" / "lead.json").read_text())
        self.assertGreater(after["generation"], locator["generation"])
        storage = self.ok("next")["storage"]
        self.assertEqual((storage["class"], storage["current"], storage["expiry"]), ("durable", True, "unknown"))
        for _ in range(4):
            self.ok("note", "--message", "x")
        self.assertEqual(len(list((self.store / "checkpoints" / "lead").glob("*.json"))), 3)

    def test_init_and_lifting_a_pause_leave_a_current_checkpoint(self):
        self.start(task("a"))
        self.assertTrue(self.ok("next")["storage"]["current"])
        (self.workspace / "watchdog.paused").touch()
        self.ok("note", "--message", "Paused")
        self.ok("sync", "--watchdog")
        self.assertFalse((self.workspace / "watchdog.paused").exists())
        self.assertTrue(self.ok("next")["storage"]["current"])

    def test_losing_the_whole_workspace_restores_the_role_from_the_store(self):
        self.start(task("a"))
        self.dispatch("a")
        before = self.files()
        plan = (self.workspace / "plan.json").read_text()
        shutil.rmtree(self.records())
        pointer = self.cli("leads", "--root", self.root, "--handle", "lead").stdout
        self.assertIn("recovery fault: lead leads orchestrated work, but its lead record is gone", pointer)
        card = self.resume()
        self.assertIn("restore --root", card["next"])
        self.assertIn("Do not start over", card["next"])
        self.workspace.mkdir(parents=True)
        (self.workspace / "plan.json").write_text(plan)
        self.assertIn("missing files never start a run over", self.refused("init"))
        (self.workspace / "plan.json").unlink()
        restored = json.loads(self.cli("restore", "--handle", "lead").stdout)
        self.assertEqual(restored["keptNewer"], [])
        after = self.files()
        self.assertLessEqual({"leads/lead.json", "demo/state.json", "demo/plan.json", "demo/parent.json"}, set(after))
        self.assertEqual({k: v for k, v in after.items() if k in before}, {k: before[k] for k in after if k in before})
        self.assertEqual(self.resume()["obligations"]["items"], [["attempt-running", "demo/a"]])
        self.assertEqual([r["task"] for r in self.ok("next")["running"]], ["a"])
        again = json.loads(self.cli("restore", "--handle", "lead").stdout)
        self.assertEqual(again["restored"], [])

    def test_reinitializing_without_the_store_cannot_erase_a_previous_history(self):
        self.start(task("a"))
        self.dispatch("a")
        shutil.rmtree(self.records())
        self.workspace.mkdir(parents=True)
        self.env.pop("ORCHESTRATE_STORE")
        self.start(task("a"))
        token = self.ok("next")["token"]
        pointer = self.cli("leads", "--root", self.root, "--handle", "lead", "--store", self.store)
        self.assertIn("different history", pointer.stdout)
        self.assertIn("different history", self.refused("next"))
        self.assertIn("different history", self.refused("reserve", "--task", "a", seen=token))
        restore = self.cli("restore", "--store", self.store, "--handle", "lead")
        self.assertIn("different history", restore.stderr)
        self.assertIn("different history", str(self.resume("--store", self.store)["faults"]))
        self.assertIn("different history", self.refused("next"))
        self.assertIn("different history", self.refused("reserve", "--task", "a", seen=token))
        shutil.rmtree(self.records())
        self.assertEqual(self.cli("restore", "--store", self.store, "--handle", "lead").returncode, 0)
        self.assertEqual(self.ok("next")["running"][0]["agentId"], "T-a")

    def test_a_damaged_record_is_replaced_and_a_newer_one_kept(self):
        self.start(task("a"))
        self.dispatch("a")
        (self.workspace / "state.json").write_text("{cut sh")
        (self.workspace / "plan.json").write_text((self.workspace / "plan.json").read_text() + " ")
        out = json.loads(self.cli("restore", "--handle", "lead").stdout)
        self.assertEqual((out["restored"], out["keptNewer"]), ([".orchestrate/demo/state.json"],
                                                              [".orchestrate/demo/plan.json"]))
        self.assertEqual((self.workspace / "state.json.damaged").read_text(), "{cut sh")
        self.assertEqual(self.row("a")["status"], "running")

    def test_a_checkpoint_that_does_not_match_its_locator_restores_nothing(self):
        self.start(task("a"))
        locator = json.loads((self.store / "locators" / "lead.json").read_text())
        point = Path(locator["checkpoint"])
        point.write_text(point.read_text().replace(f'"generation": {locator["generation"]}', '"generation": 7'))
        shutil.rmtree(self.records())
        done = self.cli("restore", "--handle", "lead")
        self.assertIn("does not match the digest its locator holds", done.stderr)
        self.assertFalse(self.records().exists())


class Paging(Persistent):
    def test_the_card_stays_under_its_cap_and_its_pages_hold_every_obligation(self):
        self.start(task("a"), goal="Ship it " + "with every constraint spelled out " * 200)
        self.dispatch("a")
        self.edit_state(lambda s: s["attention"].extend({"at": "2026-12-19T00:00:00.000+00:00", "message": f"old {i}"}
                                                       for i in range(10000)))
        lead = self.record("leads", "lead.json")
        lead["operations"] = [{"id": f"effect-{i:04d}-with-a-long-enough-identifier"} for i in range(300)]
        (self.records() / "leads" / "lead.json").write_text(json.dumps(lead))
        card = self.resume()
        goal = json.loads(Path(card["goals"][0]["record"]).read_text())
        self.assertEqual(card["goals"][0]["outcome"], {"see": card["goals"][0]["record"]})  # a reference, not cut
        self.assertTrue(goal["outcome"].endswith("spelled out "))
        self.assertEqual(card["obligations"]["count"], 301)
        self.assertGreater(card["obligations"]["pages"], 1)
        self.assertIn("--page N", card["next"])
        self.assertIn("listDigest", card["next"])
        seen = []
        for page in range(1, card["obligations"]["pages"] + 1):
            out = self.resume("--page", page)
            self.assertEqual(out["listDigest"], card["obligations"]["listDigest"])
            seen += [tuple(item) for item in out["items"]]
        self.assertEqual(len(set(seen)), 301)
        self.assertIn(("attempt-running", "demo/a"), seen)
        self.assertIn("ask for one from 1 to", self.cli("resume", "--root", self.root, "--handle", "lead",
                                                        "--page", card["obligations"]["pages"] + 1).stderr)


class FaultInjection(Persistent):
    """Each command is ended at every durable step in turn; recovery must converge every time."""

    durable = True

    def crashing(self, argv):
        """Run argv() crashing at step 1, 2, ... until it completes; yield after each crash."""
        for step in range(1, 60):
            done = self.cli(*argv(), env={"ORCHESTRATE_CRASH_AT": str(step)})
            if done.returncode != 75:
                self.assertEqual(done.returncode, 0, done.stderr)
                return
            yield step
        self.fail("the command never completed")

    def consistent(self):
        """Resume twice; afterwards the run is either absent or whole, and nothing is pending."""
        for _ in range(2):
            card = self.resume()
            self.assertEqual((card["faults"], card.get("pending", [])), ([], []), card)
        if not (self.workspace / "state.json").exists():
            self.assertFalse((self.workspace / "parent.json").exists())
            return False
        goal = self.record("goals", self.record("demo", "parent.json")["goal"] + ".json")
        self.assertEqual(goal["lead"], self.record("leads", "lead.json")["id"])
        return True

    def test_an_interrupted_init_leaves_no_run_or_a_whole_one(self):
        self.plan(task("a"))
        crashes = 0
        for crashes in self.crashing(lambda: ("init", self.workspace, "--writer", "lead", "--root", self.root)):
            if self.consistent():  # whole: start the next round from nothing
                shutil.rmtree(self.records())
                shutil.rmtree(self.store)
                self.store.mkdir()
                self.workspace.mkdir(parents=True)
                self.plan(task("a"))
        self.assertGreater(crashes, 5)
        self.assertTrue(self.consistent())

    def test_an_interrupted_save_keeps_a_whole_state_and_a_checkpoint_catches_up(self):
        self.start(task("a"))
        self.dispatch("a")
        for _ in self.crashing(lambda: ("note", self.workspace, "--writer", "lead", "--message", "x",
                                        "--seen", self.ok("next")["token"])):
            self.assertTrue(self.consistent())
            json.loads((self.workspace / "state.json.bak").read_text())
            self.assertTrue(self.ok("next")["storage"]["current"])
        self.assertEqual(self.state()["attention"][-1]["message"], "x")

    def test_an_interrupted_import_finishes_when_repeated(self):
        shutil.copytree(FIXTURE, self.records() / "old")
        shutil.copytree(FIXTURE, self.records() / "older")
        for _ in self.crashing(lambda: ("import", "--root", self.root)):
            self.assertEqual(self.cli("import", "--root", self.root).returncode, 0)
            for slug in ("old", "older"):
                goal = self.record("goals", self.record(slug, "parent.json")["goal"] + ".json")
                self.assertEqual(goal["lead"], "T-lead")
            self.assertEqual(list((self.records() / "journal").glob("*.json")), [])
            for slug in ("old", "older"):
                (self.records() / slug / "parent.json").unlink()
            shutil.rmtree(self.records() / "leads")
            shutil.rmtree(self.records() / "goals")
            # Each crash starts a separate migration, including its independent locator.
            shutil.rmtree(self.store, ignore_errors=True)
            self.store.mkdir()


if __name__ == "__main__":
    unittest.main()
