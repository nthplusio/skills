"""A ledger kept as one record per decision (schemaVersion 8): the same ledger to every reader, in more files."""

import copy
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import unittest

import test_decisions as base


def module():
    spec = base.importlib.util.spec_from_file_location("decisions_for_records", base.SCRIPT)
    found = base.importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


DECISIONS = module()


def fixtures():
    """{name: ledger file} for every fixture ledger any skill of the pack keeps."""
    found = {}
    for file in sorted(base.SKILL.parent.glob("*/evals/**/*.json")):
        data = json.loads(file.read_text(encoding="utf-8"))
        if isinstance(data, dict) and {"schemaVersion", "nextId", "entries"} <= data.keys():
            found[file.name] = file
    return found


class RecordsTest(base.CliTest):
    """A ledger at version 8, reached with the ordinary commands."""

    def records(self):
        return {file.name: file.read_bytes() for file in self.ledger.with_suffix("").glob("D*.json")}

    def files(self):
        return {"decisions.json": self.ledger.read_bytes(), **self.records()}

    def everything(self):
        return {str(file.relative_to(self.ledger.parent)): file.read_bytes()
                for file in self.ledger.parent.rglob("*") if file.is_file()}

    def lay_out(self):
        DECISIONS.lay_out(self.ledger, DECISIONS.load(self.ledger))

    def changed(self, *args, **kwargs):
        """The ledger's files that one command added or rewrote."""
        before = self.files()
        self.ok(*args, **kwargs)
        return sorted(name for name, data in self.files().items() if before.get(name) != data)


class BothLayouts(RecordsTest):
    def same_both_ways(self, ledger):
        self.fresh("one"), self.write_ledger(ledger)
        whole = DECISIONS.load(self.ledger)
        self.fresh("many")
        DECISIONS.lay_out(self.ledger, copy.deepcopy(whole))
        self.assertEqual(json.loads(self.ledger.read_text())["schemaVersion"], 8)
        self.assertNotIn("entries", json.loads(self.ledger.read_text()))
        self.assertEqual(set(self.records()), {f"{entry['id']}.json" for entry in whole["entries"]})
        self.assertEqual(DECISIONS.load(self.ledger), whole)

    def test_every_fixture_loads_the_same_from_one_file_and_from_many(self):
        self.assertGreaterEqual(len(fixtures()), 3)
        for name, file in fixtures().items():
            with self.subTest(fixture=name):
                self.same_both_ways(json.loads(file.read_text(encoding="utf-8")))

    def test_the_recorded_order_and_a_number_kept_free_survive(self):
        ledger = json.loads(base.FIXTURE.read_text(encoding="utf-8"))
        ledger["entries"].reverse()
        ledger["nextId"] = 40
        self.same_both_ways(ledger)
        self.assertEqual(self.add("Next?"), "D40")
        self.assertEqual([e["id"] for e in DECISIONS.load(self.ledger)["entries"]],
                         ["D6", "D5", "D4", "D3", "D2", "D1", "D40"])

    def test_a_fault_names_the_record_that_holds_it(self):
        self.use_fixture()
        self.lay_out()
        record = self.ledger.with_suffix("") / "D3.json"
        entry = json.loads(record.read_text())
        record.write_text(json.dumps(dict(entry, status="done")))
        self.refused(self.run_cli("summary"), str(record), "status", "from Git")
        record.write_text("{")
        self.refused(self.run_cli("summary"), str(record), "not valid JSON", "from Git")


class Saving(RecordsTest):
    def setUp(self):
        super().setUp()
        self.setUp_ledger()

    def setUp_ledger(self):
        self.add("First?", blocks=["demo/build"])
        self.add("Second?")
        self.add("Keep the cache for a day.", kind="decided")
        self.ok("shown", "--all", "--where", "reply 1")
        self.lay_out()

    def stopped_after_the_ruling(self, *unwritten):
        """D1 answered, then D2 answered superseding D1 and D3, with the records named left as they were before."""
        folder = self.ledger.with_suffix("")
        self.ok("answer", "D1", "--ruling", "D1a")
        before = {name: (folder / name).read_bytes() for name in unwritten}
        self.ok("answer", "D2", "--ruling", "D2a", "--supersedes", "D1", "--supersedes", "D3")
        for name, data in before.items():
            (folder / name).write_bytes(data)

    def superseded(self):
        return {e["id"]: (e["supersededBy"] or {}).get("by") for e in DECISIONS.load(self.ledger)["entries"]}

    def test_a_save_that_stopped_after_the_ruling_still_supersedes(self):
        for unwritten in (("D1.json", "D3.json"), ("D3.json",)):
            with self.subTest(unwritten=unwritten):
                self.fresh(f"left-{len(unwritten)}")
                self.setUp_ledger()
                self.stopped_after_the_ruling(*unwritten)
                self.assertEqual(self.superseded(), {"D1": "D2", "D2": None, "D3": "D2"})
                self.assertEqual(DECISIONS.load(self.ledger)["entries"][2]["status"], "superseded")
                # the next save writes what the stopped one did not
                self.assertEqual(self.changed("consequence", "D2", "--kind", "none", "--what", "Only a name."),
                                 sorted(("D2.json", *unwritten)))
                self.ok("check")

    def test_a_list_left_naming_another_number_closes_nothing(self):
        self.ok("answer", "D1", "--ruling", "D1a")
        self.ok("answer", "D2", "--ruling", "D2a", "--supersedes", "D3")
        file = self.ledger.with_suffix("") / "D2.json"
        record = json.loads(file.read_text())
        record["ask"]["supersedes"] = ["D1"]  # as renumber leaves a record that named the decision it moved
        file.write_text(json.dumps(record))
        self.assertEqual(self.superseded(), {"D1": None, "D2": None, "D3": "D2"})

    def test_a_save_writes_only_the_records_that_changed(self):
        for args, names in ((("answer", "D1", "--ruling", "D1a"), ["D1.json"]),
                            (("edit", "D2", "--block", "demo/ship"), ["D2.json"]),
                            (("consequence", "D1", "--kind", "none", "--what", "It was only a name."), ["D1.json"]),
                            (("supersede", "D3", "--by", "D1"), ["D3.json"]),
                            (("replace", "D2", "-"), ["D2.json", "D4.json"]),
                            (("link", "Archive", "https://example.test/archive"), ["decisions.json"])):
            with self.subTest(command=args[0]):
                form = json.dumps(self.card_form("D2", why="The date moved.")).encode() if args[-1] == "-" else None
                self.assertEqual(self.changed(*args, stdin=form), names)
        self.assertEqual(json.loads(self.ledger.read_text())["schemaVersion"], 8)
        self.ok("check")

    def test_a_save_leaves_a_decision_another_writer_changed_meanwhile(self):
        mine = DECISIONS.load(self.ledger)
        self.ok("answer", "D1", "--ruling", "D1b")
        mine["entries"][1]["blocks"] = ["demo/ship"]
        DECISIONS.save(self.ledger, mine)
        saved = {e["id"]: e for e in DECISIONS.load(self.ledger)["entries"]}
        self.assertEqual((saved["D1"]["ruling"]["text"], saved["D2"]["blocks"]), ("D1b", ["demo/ship"]))

    def test_a_replacement_cut_short_is_finished_by_the_next_command(self):
        self.ok("edit", "D1", "--after", "D2")
        before = self.records()
        self.sent(self.card_form("D2", why="The date moved."), "replace", "D2")
        whole = DECISIONS.load(self.ledger)
        for name in ("D1.json", "D2.json"):  # the new ask was written, and nothing after it
            (self.ledger.with_suffix("") / name).write_bytes(before[name])
        self.assertEqual(DECISIONS.load(self.ledger), whole)
        self.assertEqual(self.changed("link", "Archive", "https://example.test/a"), ["D1.json", "D2.json", "decisions.json"])

    def test_records_are_no_more_open_than_the_ledger(self):
        self.ledger.chmod(0o600)
        self.add("Private?")
        self.assertEqual((self.ledger.with_suffix("") / "D4.json").stat().st_mode & 0o777, 0o600)

    def test_a_number_taken_meanwhile_is_not_given_twice(self):
        mine = DECISIONS.load(self.ledger)
        self.assertEqual(self.add("Theirs?"), "D4")
        before = self.files()
        mine["entries"].append(dict(copy.deepcopy(mine["entries"][1]), id="D4", question="Mine?"))
        mine["nextId"] = 5
        with self.assertRaisesRegex(DECISIONS.Refusal, "nothing was saved: .*D4.* run this command again"):
            DECISIONS.save(self.ledger, mine)
        self.assertEqual(self.files(), before)


class CheckedRecords(RecordsTest):
    """Records that each fit the schema and still contradict themselves or one another."""

    def setUp(self):
        super().setUp()
        for question in ("First?", "Second?", "Third?"):
            self.add(question)
        self.ok("shown", "--all", "--where", "reply 1")
        self.lay_out()
        self.ok("answer", "D1", "--ruling", "D1a")
        self.ok("answer", "D2", "--ruling", "D2a", "--supersedes-part", "D1", "the hour")
        self.ok("answer", "D3", "--ruling", "Neither.", "--choice", "other", "--holds", "Keep neither.")

    def file(self, ident):
        return self.ledger.with_suffix("") / f"{ident}.json"

    def test_a_ledger_with_none_of_them_passes(self):
        self.ok("check")

    def test_each_contradiction_is_reported_with_its_file(self):
        def both(record):
            for option in record["ask"]["options"][:2]:
                option["recommended"] = {"because": "It is safe."}

        def typed(record):
            record["ask"]["options"][0]["recommended"] = {"because": "It is safe."}
            record["ask"].pop("no_recommendation", None)
            record["ask"]["recommendation_as_written"] = "(b) Ship it."

        def part(record):
            record["ask"]["supersedes_part"] = [{"id": "D9", "part": "the hour"}]

        def whole(record):
            record["ask"]["supersedes"] = ["D9"]

        for ident, fault, needle in (
                ("D2", part, "D9, which has no record"), ("D2", whole, "D9, which has no record"),
                ("D2", lambda record: record["ruling"].update(choice=9), "choice 9"),
                ("D2", lambda record: record.update(holds="Something else."), "holds"),
                ("D1", both, "two options"), ("D1", typed, "recommendation_as_written")):
            with self.subTest(needle=needle):
                file = self.file(ident)
                before = file.read_text()
                record = json.loads(before)
                fault(record)
                file.write_text(json.dumps(record))
                self.refused(self.run_cli("check"), str(file), needle)
                file.write_text(before)

    def test_a_deleted_or_renamed_record_that_another_names_is_reported(self):
        for name in (None, "D01.json", "d1.json"):
            with self.subTest(name=name):
                before = self.file("D1").read_bytes()
                self.file("D1").unlink()
                if name:
                    self.file("D1").with_name(name).write_bytes(before)
                self.refused(self.run_cli("check"), str(self.file("D2")), "D1, which has no record")
                self.file("D1").write_bytes(before)
                if name:
                    self.file("D1").with_name(name).unlink()


class ConflictFiles(RecordsTest):
    """A second, different owner answer is kept as decisions/<id>.conflict.json, in the folder where a version 8
    ledger keeps its records. It is evidence beside the ledger and never one of its records."""

    SECOND = ("answer", "D1", "--source", "owner", "--where", "message 2", "--ruling")

    def start(self, version):
        """D1 answered, D2 open and the choice D3 standing, on a ledger of this version. Returns D1's conflict file."""
        self.fresh(f"version-{version}")
        self.add("First?")
        self.add("Second?")
        self.add("Keep the cache for a day.", kind="decided")
        self.ok("shown", "--all", "--where", "reply 1")
        if version == 8:
            self.ok("migrate")
        self.ok("answer", "D1", "--ruling", "D1a")
        self.assertEqual(json.loads(self.ledger.read_text())["schemaVersion"], version)
        return self.ledger.with_suffix("") / "D1.conflict.json"

    def dispute(self, words="D1b"):
        self.refused(self.run_cli(*self.SECOND, words), "conflict recorded", "supersede D1 --by")

    def disputed(self):
        return [entry["id"] for entry in json.loads(self.ok("list", "--json").out) if entry.get("conflict")]

    def test_a_second_answer_given_with_its_own_sentence_is_still_recorded(self):
        self.fresh("to-confirm")
        self.add("First?")
        self.ok("shown", "--all", "--where", "reply 1")
        self.ok("migrate")
        own = ("--choice", "other", "--holds")
        self.ok("answer", "D1", "--ruling", "Later, and in red.", *own, "The change waits.")
        done = self.run_cli("answer", "D1", "--holds", "The change waits a week.")  # a sentence alone
        self.assertEqual((done.code, "To confirm" in done.out), (0, True), done.err)
        self.assertEqual(self.disputed(), [])
        self.refused(self.run_cli(*self.SECOND, "No, ship it now.", *own, "The change ships now."), "conflict recorded")
        self.assertEqual(self.disputed(), ["D1"])
        self.assertEqual(DECISIONS.load(self.ledger)["entries"][0]["ruling"]["text"], "Later, and in red.")

    def test_a_conflict_is_recorded_and_found_at_version_7_and_at_version_8(self):
        for version in (7, 8):
            with self.subTest(version=version):
                file = self.start(version)
                before = self.everything()
                self.refused(self.run_cli(*self.SECOND, "D1a"), "answered once")  # the same words dispute nothing
                self.assertEqual((self.everything(), self.disputed()), (before, []))
                self.dispute()
                self.assertEqual(self.everything(), {**before, "decisions/D1.conflict.json": file.read_bytes()})
                self.assertEqual({key: json.loads(file.read_text())[key] for key in ("text", "where")},
                                 {"text": "D1b", "where": "message 2"})
                self.assertEqual(self.disputed(), ["D1"])
                self.assertEqual(["conflicting answers;" in line for line in self.ok("list").out.splitlines()],
                                 [False, True, False])  # D2, which is open, comes first
                ledger = DECISIONS.load(self.ledger)
                self.assertEqual([DECISIONS.has_conflict(self.ledger, entry) for entry in ledger["entries"]],
                                 [True, False, False])
                first = file.read_bytes()
                self.dispute("Neither.")  # the first conflict is the one kept
                self.assertEqual(file.read_bytes(), first)
                self.refused(self.run_cli("supersede", "D3", "--by", "D1"), "D1 has conflicting answers")
                if version == 7:
                    self.ok("answer", "D2", "--ruling", "D2a")
                    self.ok("supersede", "D1", "--by", "D2")
                else:  # the same save as the ruling
                    self.ok("answer", "D2", "--ruling", "D2a", "--supersedes", "D1")
                self.assertEqual(self.disputed(), [])
                self.assertEqual(file.read_bytes(), first)  # kept as evidence
                self.ok("check")

    def test_a_conflict_file_is_never_read_as_a_record(self):
        file = self.start(8)
        whole, records = DECISIONS.load(self.ledger), self.records()
        self.dispute()
        stray = file.with_name("D9.conflict.json")  # as one left from a decision this ledger does not hold
        stray.write_bytes(file.read_bytes())
        self.assertEqual(list(DECISIONS.record_paths(self.ledger)), ["D1", "D2", "D3"])
        self.assertNotIn(file, DECISIONS.ledger_files(self.ledger))
        self.assertEqual(DECISIONS.load(self.ledger), whole)
        self.assertEqual([entry["id"] for entry in json.loads(self.ok("list", "--json").out)], ["D2", "D1", "D3"])
        self.assertEqual(self.add("Fourth?"), "D4")  # no number is taken from a conflict file's name
        self.assertEqual(self.changed("edit", "D2", "--block", "demo/a"), ["D2.json"])
        self.assertEqual({name: data for name, data in self.records().items() if name in ("D1.json", "D3.json")},
                         {name: records[name] for name in ("D1.json", "D3.json")})
        self.ok("summary")

    def test_check_reports_no_conflict_file_as_a_stray_or_broken_record(self):
        for version in (7, 8):
            with self.subTest(version=version):
                self.start(version)
                clean = self.ok("check").out
                self.dispute()
                self.assertEqual(self.ok("check").out, clean)  # ok() allows no note on standard error either
                self.assertEqual(self.add("Fourth?"), "D4")  # beside a version 7 file it is no unfinished migration
                self.assertEqual(json.loads(self.ledger.read_text())["schemaVersion"], version)
                self.assertEqual(self.disputed(), ["D1"])

    def test_a_conflict_survives_migrate(self):
        file = self.start(7)
        self.dispute()
        kept, whole = file.read_bytes(), DECISIONS.load(self.ledger)
        self.assertIn("3 records", self.ok("migrate").out)
        self.assertEqual(json.loads(self.ledger.read_text())["schemaVersion"], 8)
        self.assertEqual(list(DECISIONS.record_paths(self.ledger)), ["D1", "D2", "D3"])
        self.assertEqual((file.read_bytes(), DECISIONS.load(self.ledger)), (kept, whole))
        self.assertEqual(self.disputed(), ["D1"])
        self.refused(self.run_cli("supersede", "D3", "--by", "D1"), "D1 has conflicting answers")
        self.ok("check")


class DamagedLedgerFile(RecordsTest):
    """What a refusal says to do about a decisions.json that cannot be read."""

    DAMAGE = {"cut off": lambda text: text[:len(text) // 2], "emptied": lambda text: "",
              "an unknown field": lambda text: text.replace("{", '{"theme": "dark",', 1)}

    def test_after_migrate_the_repair_keeps_every_record(self):
        self.add("First?")
        self.ok("migrate")
        self.add("Second?")
        self.ok("shown", "--all", "--where", "reply 1")
        self.ok("answer", "D1", "--ruling", "D1a")
        good, kept = self.ledger.read_text(encoding="utf-8"), DECISIONS.load(self.ledger)
        for name, damage in self.DAMAGE.items():
            with self.subTest(damage=name):
                self.ledger.write_text(damage(good), encoding="utf-8")
                said = self.run_cli("check")
                self.refused(said, "from a Git commit", "Do not copy decisions.json.bak over it", "before migrate")
                self.assertNotIn("holds the copy", said.err)
                self.ledger.write_text(re.search(r"write (\{.*?\}) into it", said.err)[1], encoding="utf-8")
                self.ok("check")
                self.assertEqual(DECISIONS.load(self.ledger), kept)

    def test_a_one_file_ledger_is_still_restored_from_its_backup(self):
        for question in ("First?", "Second?", "Third?"):
            self.add(question)
        good, hint = self.ledger.read_text(encoding="utf-8"), "decisions.json.bak beside it holds the copy"
        for records in ((), ("D1",)):  # none, then what a migrate that stopped part way leaves
            for name, damage in self.DAMAGE.items():
                with self.subTest(records=records, damage=name):
                    for ident in records:
                        self.ledger.with_suffix("").mkdir(exist_ok=True)
                        (self.ledger.with_suffix("") / f"{ident}.json").write_text("{}")
                    self.ledger.write_text(damage(good), encoding="utf-8")
                    self.refused(self.run_cli("check"), hint)

    def test_a_migration_stopped_part_way_in_a_new_clone_leaves_the_backup_to_restore(self):
        self.add("First?")
        self.add("Second?")
        self.ledger.with_name("decisions.json.bak").unlink()  # Git does not carry it to a clone
        (self.ledger.with_suffix("") / "D2.json.tmp").mkdir(parents=True)  # so the second record cannot be written
        self.refused(self.run_cli("migrate"), "cannot be written")
        self.ledger.write_text("", encoding="utf-8")
        self.refused(self.run_cli("check"), "decisions.json.bak beside it holds the copy")


class StoppedMigration(RecordsTest):
    """A migrate that stopped before its settings replaced decisions.json leaves records beside the one file."""

    FINISH = "decisions.py migrate --ledger"

    def setUp(self):
        super().setUp()
        for question in ("Answered?", "Shown?", "Unsent?", "Dropped?"):
            self.add(question)
        self.ok("shown", "D1", "D2", "--where", "reply 1")
        self.ok("shown", "D4", "--claim")
        self.ok("withdraw", "D4", "--reason", "No longer needed.")
        self.ok("answer", "D1", "--ruling", "D1a")

    def stop(self, scratch="decisions.json.tmp"):
        """Run migrate with a directory in the place of one scratch file, so that write fails and no later one runs."""
        blocked = self.ledger.parent / scratch
        blocked.mkdir(parents=True)
        self.refused(self.run_cli("migrate"), "cannot be written")
        blocked.rmdir()

    def test_nothing_saves_until_migrate_is_repeated(self):
        form = json.dumps(self.form("New?")).encode("utf-8")
        answer = ("answer", "D2", "--ruling", "D2a", "--source", "owner", "--where", "reply 2")
        imported = ("import", "-", "--ruling", "a", "--at", "2026-12-14T09:30:00-06:00")
        for scratch in ("decisions/D2.json.tmp", "decisions.json.tmp"):  # after the first record, and after the last
            self.stop(scratch)
            before = self.everything()
            for command in (("submit", "-"), imported, answer, ("shown", "D3", "--where", "reply 2"),
                            ("shown", "D3", "--claim"), ("edit", "D3", "--block", "demo/a")):
                with self.subTest(scratch=scratch, command=command[:2]):
                    said = self.run_cli(*command, stdin=form if "-" in command else None)
                    self.refused(said, "nothing was saved", "migration stopped part way", self.FINISH)
                    self.assertEqual(self.everything(), before)
            for command in (("list",), ("card", "D2"), ("check",), ("summary",)):
                with self.subTest(scratch=scratch, reads=command[0]):
                    said = self.run_cli(*command)
                    self.assertEqual(said.code, 0, said.err)
                    self.assertTrue(said.out)
                    self.assertIn(self.FINISH, said.err)
        self.ok("migrate")
        self.ok(*answer[:4])

    def test_a_claim_saved_beside_the_records_can_still_be_confirmed(self):
        start = self.ledger.read_bytes()
        for ident, finish in (("D3", "decisions.py migrate --merge"), ("D5", self.FINISH)):  # a recorded one, a new one
            with self.subTest(claimed=ident):
                self.fresh(ident)
                self.ledger.parent.mkdir()
                self.ledger.write_bytes(start)
                self.stop()
                records, aside = self.ledger.with_suffix(""), self.ledger.parent / "aside"
                records.rename(aside)  # so the claim saves, as from a copy of the script without this check
                if ident == "D5":
                    self.add("Later?")
                self.ok("render")
                self.ok("shown", ident, "--claim")
                aside.rename(records)
                shown = ("shown", ident, "--where", "reply 2")
                self.refused(self.run_cli(*shown), f"{ident} is claimed", "move the D*.json records out of", finish)
                records.rename(aside)
                self.ok(*shown)
                aside.rename(records)
                self.assertIn(finish, self.run_cli("list").err)
        self.ok("migrate")

    def test_repeating_migrate_gives_what_an_uninterrupted_one_gives(self):
        start = self.ledger.read_bytes()
        self.ok("migrate")
        whole = self.files()
        for scratch, left in (("decisions/D2.json.tmp", 1), ("decisions.json.tmp", 4)):
            with self.subTest(stopped_at=scratch):
                self.fresh(f"stopped-{left}")
                self.ledger.parent.mkdir()
                self.ledger.write_bytes(start)
                self.stop(scratch)
                self.assertEqual((len(self.records()), self.ledger.read_bytes()), (left, start))
                self.ok("migrate")
                self.assertEqual(self.files(), whole)

    def test_the_repair_of_a_damaged_file_after_a_stop_loses_nothing_saved(self):
        self.stop()
        saves = [self.run_cli("shown", "D3", "--claim"),
                 self.run_cli("answer", "D2", "--ruling", "D2a", "--source", "owner", "--where", "reply 2")]
        kept = DECISIONS.load(self.ledger)
        self.ledger.write_text("", encoding="utf-8")
        said = self.run_cli("check")
        self.ledger.write_text(re.search(r"write (\{.*?\}) into it", said.err)[1], encoding="utf-8")
        self.ok("check")
        self.assertEqual(DECISIONS.load(self.ledger), kept)
        self.assertEqual([save.code for save in saves], [1, 1])


class AfterAMerge(RecordsTest):
    """Two branches that each add a decision meet in one file name, and one command repairs what is left."""

    def setUp(self):
        super().setUp()
        self.ledger = self.root / "repo/.nthplusio-skills/decisions.json"
        self.ledger.parent.mkdir(parents=True)
        self.ledger.with_name("config.json").write_text(json.dumps(
            {"schema_version": 1, "sections": {"decisions": {"publication": "file"}}}))
        self.folder = self.ledger.with_suffix("")
        self.git("init", "-qb", "main", "..")
        self.add("Shared?")
        self.lay_out()
        self.commit("start")

    def git(self, *args, code=0):
        done = subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.org", "-c",
                               "commit.gpgsign=false", *args], cwd=self.ledger.parent, capture_output=True, text=True)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout

    def commit(self, message):
        self.git("add", "decisions.json", "decisions")
        self.git("commit", "-qm", message)

    def merge(self, ours, theirs):
        """Run each branch's commands on it, then merge theirs into ours. Returns the names in conflict."""
        self.git("switch", "-qc", "theirs")
        theirs()
        self.commit("theirs")
        self.git("switch", "-q", "main")
        ours()
        self.commit("ours")
        self.git("merge", "theirs", code=1)
        return self.git("diff", "--name-only", "--relative", "--diff-filter=U").split()

    def follow(self, said):
        """Run the commands a refusal names, as printed, with this skill's script for decisions.py."""
        for command in said.partition("keep both: ")[2].partition(". If both")[0].split(" && "):
            self.shell(command)

    def shell(self, command):
        command = command.replace("decisions.py", f"{shlex.quote(sys.executable)} -B {shlex.quote(str(base.SCRIPT))}", 1) \
            if command.startswith("decisions.py") else command
        subprocess.run(command, shell=True, check=True, cwd=self.work, capture_output=True)

    def questions(self):
        return {e["id"]: e["question"] for e in DECISIONS.load(self.ledger)["entries"]}

    def test_settings_changed_on_both_branches_name_a_repair_that_fits_them(self):
        names = self.merge(lambda: self.ok("link", "Ours", "https://example.test/ours"),
                           lambda: self.ok("link", "Theirs", "https://example.test/theirs"))
        self.assertEqual(names, ["decisions.json"])
        said = self.run_cli("check")
        self.refused(said, "conflict markers", "checkout --ours decisions.json", "--theirs")
        self.assertNotIn("nextId ", said.err)
        self.assertNotIn("every entry", said.err)
        self.git("checkout", "--ours", "decisions.json")
        self.ok("check")
        self.assertEqual(self.questions(), {"D1": "Shared?"})

    def test_two_added_decisions_conflict_in_one_file_and_both_are_kept(self):
        names = self.merge(lambda: self.add("Ours?"), lambda: self.add("Theirs?"))
        self.assertEqual(names, ["decisions/D2.json"])
        said = self.run_cli("check")
        self.refused(said, str(self.folder / "D2.json"), "conflict markers", "renumber D3")
        self.follow(said.err)
        self.ok("check")
        self.assertEqual(self.questions(), {"D1": "Shared?", "D2": "Ours?", "D3": "Theirs?"})
        self.assertEqual(self.add("Next?"), "D4")

    def test_a_record_saved_under_another_name_is_named_with_its_repair(self):
        self.merge(lambda: self.add("Ours?"), lambda: self.add("Theirs?"))
        self.git("checkout", "--ours", "decisions/D2.json")
        (self.folder / "D3.json").write_text(self.git("show", ":3:./decisions/D2.json"))
        repair = f"decisions.py renumber D3 --ledger {self.ledger}"
        for command in ("check", "summary"):
            self.refused(self.run_cli(command), str(self.folder / "D3.json"), str(self.folder / "D2.json"), repair)
        self.shell(repair)
        self.ok("check")
        self.assertEqual(self.questions(), {"D1": "Shared?", "D2": "Ours?", "D3": "Theirs?"})

    def test_a_record_whose_name_and_number_differ_takes_the_name(self):
        self.add("Moved?")
        self.ok("shown", "D2", "--where", "reply 1")
        self.ok("answer", "D2", "--ruling", "D2a")
        self.ok("consequence", "D2", "--kind", "work", "--what", "Move it.", "--task", "demo/move")
        (self.folder / "D2.json").rename(self.folder / "D5.json")
        self.refused(self.run_cli("check"), "D5.json", "renumber D5")
        self.ok("renumber", "D5")
        moved = DECISIONS.load(self.ledger)["entries"][1]
        self.assertEqual((moved["id"], moved["consequences"][0]["id"]), ("D5", "D5.1"))
        self.assertIn("already", self.ok("renumber", "D5").out)
        self.refused(self.run_cli("renumber", "D9"), "D9.json")

    def twice(self, question, dispute=True):
        """On a branch: add an ask, which is D2 there, answer it and, to dispute it, give a second owner answer."""
        self.add(question)
        self.ok("shown", "D2", "--where", "reply 1")
        self.ok("answer", "D2", "--ruling", "D2a")
        if dispute:
            self.refused(self.run_cli("answer", "D2", "--source", "owner", "--where", "message 2", "--ruling", "D2b"),
                         "conflict recorded")

    def misnamed(self, ours, theirs):
        """Merge two branches that each added D2, keep ours as D2 and save theirs as D3.json, still numbered D2."""
        self.merge(ours, theirs)
        self.git("checkout", "--ours", "decisions/D2.json")
        (self.folder / "D3.json").write_text(self.git("show", ":3:./decisions/D2.json"))

    def disputed(self):
        return [entry["id"] for entry in json.loads(self.ok("list", "--json").out) if entry.get("conflict")]

    def test_renumber_moves_a_second_answer_with_the_decision_it_disputes(self):
        self.misnamed(lambda: self.add("Ours?"), lambda: self.twice("Theirs?"))
        self.assertIn("D2.conflict.json is now D3.conflict.json", self.ok("renumber", "D3").out)
        self.ok("check")
        self.assertEqual(self.disputed(), ["D3"])
        self.assertFalse((self.folder / "D2.conflict.json").exists())

    def test_renumber_leaves_a_second_answer_to_the_decision_that_keeps_the_number(self):
        self.misnamed(lambda: self.twice("Ours?"), lambda: self.add("Theirs?"))
        self.ok("renumber", "D3")
        self.assertEqual(self.disputed(), ["D2"])
        self.assertFalse((self.folder / "D3.conflict.json").exists())

    def test_renumber_refuses_when_two_answered_asks_could_own_the_second_answer(self):
        self.misnamed(lambda: self.twice("Ours?", dispute=False), lambda: self.twice("Theirs?"))
        before = self.everything()
        self.refused(self.run_cli("renumber", "D3"), "nothing was changed", "D2.conflict.json",
                     "rename it D3.conflict.json")
        self.assertEqual(self.everything(), before)
        (self.folder / "D2.conflict.json").rename(self.folder / "D3.conflict.json")  # as the refusal says
        self.ok("renumber", "D3")
        self.assertEqual(self.disputed(), ["D3"])

    def test_renumber_refuses_when_a_file_has_the_second_answers_new_name(self):
        self.misnamed(lambda: self.add("Ours?"), lambda: self.twice("Theirs?"))
        (self.folder / "D3.conflict.json").write_text("{}")
        before = self.everything()
        self.refused(self.run_cli("renumber", "D3"), "nothing was changed", "D3.conflict.json", "in the way")
        self.assertEqual(self.everything(), before)

    def test_both_branches_replaced_an_ask_they_added(self):
        def branch(name):
            self.add(f"{name}?")
            self.sent(self.card_form("D2", question=f"{name}, again?"), "replace", "D2")

        for order in (("D4", "D5"), ("D5", "D4")):
            with self.subTest(order=order):
                self.assertEqual(self.merge(lambda: branch("Ours"), lambda: branch("Theirs")),
                                 ["decisions/D2.json", "decisions/D3.json"])
                for old, new in (("D2", "D4"), ("D3", "D5")):
                    self.git("checkout", "--ours", f"decisions/{old}.json")
                    (self.folder / f"{new}.json").write_text(self.git("show", f":3:./decisions/{old}.json"))
                self.assertEqual(self.run_cli("renumber", order[0]).code, 1)  # the other one is still to do
                self.assertEqual(self.run_cli("renumber", order[1]).code, 0)
                self.ok("check")
                found = {e["id"]: e for e in DECISIONS.load(self.ledger)["entries"]}
                self.assertEqual([(found[n].get("replaces"), (found[n]["supersededBy"] or {}).get("by"))
                                  for n in ("D2", "D3", "D4", "D5")],
                                 [(None, "D3"), ("D2", None), (None, "D5"), ("D4", None)])
                self.git("reset", "-q", "--hard", "HEAD~1")
                self.git("clean", "-qfd")
                self.git("branch", "-qD", "theirs")


class MergeAcrossLayouts(RecordsTest):
    """One branch moves the ledger to version 8 while another adds to the version 7 file."""

    git, merge, shell, questions = AfterAMerge.git, AfterAMerge.merge, AfterAMerge.shell, AfterAMerge.questions

    def setUp(self):
        super().setUp()
        self.ledger = self.root / "repo/.nthplusio-skills/decisions.json"
        self.ledger.parent.mkdir(parents=True)
        self.ledger.with_name("config.json").write_text(json.dumps(
            {"schema_version": 1, "sections": {"decisions": {"publication": "file"}}}))
        self.folder = self.ledger.with_suffix("")
        self.git("init", "-qb", "main", "..")
        self.add("Shared?")
        self.ok("shown", "D1", "--where", "reply 1")
        self.commit("start")

    def commit(self, message):
        self.git("add", "-A", "decisions.json", *(["decisions"] if self.folder.is_dir() else []))
        self.git("commit", "-qm", message)

    def test_the_refusal_names_the_case_and_its_steps_keep_both_sides(self):
        def moved():
            self.ok("migrate")
            self.add("Moved?")

        def added():
            self.add("Added?")
            self.add("Then?", after=["D2"])
            self.ok("answer", "D1", "--ruling", "D1a")

        for name, ours, theirs in (("ours-moved", moved, added), ("theirs-moved", added, moved)):
            with self.subTest(name):
                self.git("checkout", "-qf", "main")
                if name == "theirs-moved":
                    self.git("reset", "-q", "--hard", "HEAD~1")
                    self.git("branch", "-qD", "theirs")
                    self.git("clean", "-qfd", "decisions")
                self.assertIn("decisions.json", self.merge(ours, theirs))
                said = self.run_cli("check")
                self.refused(said, "version 8", "version 7", "migrate --merge")
                for command in said.err.partition("Run ")[2].partition(", then ")[0].split(" && "):
                    self.shell(command)
                self.ok("check")
                self.assertEqual(json.loads(self.ledger.read_text())["schemaVersion"], 8)
                found = self.questions()
                self.assertEqual(sorted(found.values()), ["Added?", "Moved?", "Shared?", "Then?"])
                by_question = {question: ident for ident, question in found.items()}
                after = DECISIONS.load(self.ledger)["entries"]
                self.assertEqual(next(e for e in after if e["question"] == "Then?")["after"], [by_question["Added?"]])
                self.assertEqual(self.add("Next?"), "D5")

    def test_a_conflict_settled_on_the_one_file_is_finished_with_migrate_merge(self):
        def moved():
            self.ok("migrate")
            self.ok("answer", "D1", "--ruling", "D1a")

        self.merge(moved, lambda: self.add("Added?"))
        self.git("checkout", "--theirs", "decisions.json")
        self.refused(self.run_cli("link", "Archive", "https://example.test/a"), "nothing was saved", "migrate --merge")
        before = self.everything()
        said = self.run_cli("migrate")
        self.refused(said, "nothing was migrated", "D1.json", "migrate --merge")
        self.assertEqual(self.everything(), before)
        self.merge_as_told(said)
        self.assertEqual(self.questions(), {"D1": "Shared?", "D2": "Added?"})
        answered = DECISIONS.load(self.ledger)["entries"][0]
        self.assertEqual((answered["status"], answered["ruling"]["text"]), ("answered", "D1a"))

    def merge_as_told(self, said):
        """Copy the migrated branch's settings where a refusal says to, and run the migrate --merge it names."""
        copy_to, command = re.search(r"to (\S+), then run decisions\.py (migrate --merge .*?), and", said.err).groups()
        Path(copy_to).write_text(self.git("show", "HEAD:./decisions.json"), encoding="utf-8")
        self.assertEqual(self.run_cli(*shlex.split(command), ledger=False).code, 0)
        self.ok("check")

    def test_migrate_keeps_a_decision_only_the_migrated_branch_added(self):
        def moved():
            self.ok("migrate")
            self.add("Moved?")
            self.add("More?")

        self.merge(moved, lambda: self.add("Added?"))
        self.git("checkout", "--theirs", "decisions.json")
        said = self.run_cli("migrate")
        self.refused(said, "nothing was migrated", "D2.json", "D3.json", "migrate --merge")
        self.merge_as_told(said)
        self.assertEqual(sorted(self.questions().values()), ["Added?", "More?", "Moved?", "Shared?"])

    def merge_command(self):
        """Run what the refusal names up to its migrate --merge, and return that command's arguments."""
        said = self.run_cli("check")
        *steps, merge = said.err.partition("Run ")[2].partition(", then ")[0].split(" && ")
        for step in steps:
            self.shell(step)
        return shlex.split(merge)[1:]

    def migrate_merge(self):
        """Run what the refusal names up to its migrate --merge, and return what that one did."""
        return self.run_cli(*self.merge_command(), ledger=False)

    def second_answers(self, ours_answered):
        """Merge a version 8 branch that added D2 with a version 7 branch whose D2 has two owner answers."""
        def moved():
            self.ok("migrate")
            self.add("Moved?")
            if ours_answered:
                self.ok("shown", "D2", "--where", "reply 2")
                self.ok("answer", "D2", "--ruling", "D2a")

        def added():
            AfterAMerge.twice(self, "Added?")

        self.merge(moved, added)

    disputed = AfterAMerge.disputed

    def test_migrate_merge_moves_a_second_answer_with_the_decision_it_renumbers(self):
        self.second_answers(ours_answered=False)
        done = self.migrate_merge()
        self.assertEqual(done.code, 0, done.err)
        self.assertIn("D2.conflict.json is now D3.conflict.json", done.out)
        self.assertEqual(self.questions()["D3"], "Added?")
        self.assertEqual(self.disputed(), ["D3"])
        self.assertFalse((self.folder / "D2.conflict.json").exists())

    def test_migrate_merge_refuses_when_two_answered_asks_could_own_the_second_answer(self):
        self.second_answers(ours_answered=True)
        command = self.merge_command()
        before = self.everything()
        self.refused(self.run_cli(*command, ledger=False), "nothing was changed", "D2.conflict.json",
                     "rename it D3.conflict.json")
        self.assertEqual(self.everything(), before)
        (self.folder / "D2.conflict.json").rename(self.folder / "D3.conflict.json")  # as the refusal says
        self.assertEqual(self.run_cli(*command, ledger=False).code, 0)
        self.assertEqual(self.disputed(), ["D3"])

    def test_a_claimed_card_on_either_side_holds_the_merge(self):
        def claim(question, claimed, migrating):
            if migrating:
                self.ok("migrate")
            self.add(question)
            if claimed:
                self.ok("shown", "D2", "--claim")

        for side in ("the version 7 file", "the records"):
            with self.subTest(claimed_in=side):
                if side == "the records":
                    self.git("merge", "--abort")
                    self.git("reset", "-q", "--hard", "HEAD~1")
                    self.git("branch", "-qD", "theirs")
                    self.git("clean", "-qfd", "decisions")
                self.merge(lambda: claim("Moved?", side == "the records", True),
                           lambda: claim("Added?", side == "the version 7 file", False))
                conflicted = self.files()
                self.refused(self.migrate_merge(), "nothing was changed", "D2 is claimed", "merge again")
                self.assertEqual(self.files(), conflicted)

    def test_a_renumbered_card_the_owner_saw_is_named_to_tell_them(self):
        def moved():
            self.ok("migrate")
            self.add("Moved?")
            self.add("More?")

        def added():
            self.add("Unseen?")
            self.add("Seen?")
            self.ok("shown", "D3", "--where", "reply 2")

        self.merge(moved, added)
        done = self.migrate_merge()
        self.assertEqual(done.code, 0, done.err)
        self.assertEqual(self.questions()["D5"], "Seen?")
        told = done.out.partition("tell the owner")[2]
        self.assertRegex(told, r"\bD3\b.*\bD5\b")
        self.assertNotRegex(told, r"\bD2\b|\bD4\b")


class Migrate(RecordsTest):
    def version(self):
        return json.loads(self.ledger.read_text(encoding="utf-8"))["schemaVersion"]

    def refuses(self, *needles):
        folder = self.ledger.with_suffix("")
        before = self.files()
        self.refused(self.run_cli("migrate"), "nothing was migrated", *needles)
        self.assertEqual(self.files(), before)
        self.assertEqual(self.version(), 7)
        return folder

    def test_every_fixture_loads_the_same_before_and_after(self):
        for name, file in fixtures().items():
            with self.subTest(fixture=name):
                self.fresh(name)
                self.write_ledger(json.loads(file.read_text(encoding="utf-8")))
                if json.loads(file.read_text())["schemaVersion"] == 1:
                    self.refused(self.run_cli("migrate"), "version 1", "then run migrate")
                    self.assertEqual(self.run_cli("edit", "D1", "--block", "release").code, 0)
                raw, whole = self.ledger.read_bytes(), DECISIONS.load(self.ledger)
                listed = json.loads(self.ok("list", "--json").out)
                self.ok("render")
                cards = self.run_cli("card", "D1", "D5").out
                self.assertIn("D5", cards)
                self.assertIn("decisions.json.bak", self.ok("migrate").out)
                self.assertEqual(DECISIONS.load(self.ledger), whole)
                self.assertEqual((json.loads(self.ok("list", "--json").out), self.run_cli("card", "D1", "D5").out), (listed, cards))
                self.assertEqual(self.ledger.with_name("decisions.json.bak").read_bytes(), raw)
                files = self.files()
                self.assertIn("already version 8", self.ok("migrate").out)
                self.assertEqual(self.files(), files)
                self.ok("edit", "D1", "--no-blocks")  # a later save keeps the backup of the whole ledger
                self.ok("link", "Archive", "https://example.test/a")
                self.assertEqual(self.ledger.with_name("decisions.json.bak").read_bytes(), raw)

    def test_migrate_turns_recommendations_and_replies_into_fields(self):
        for number in range(6):
            self.add(f"Question {number}?", options=("Ship now.", "Wait a week."), tradeoff="A week.")
        self.ok("shown", "D1", "D2", "D3", "D4", "D5", "--where", "reply 1")
        self.ok("answer", "D4", "--ruling", "D4b")
        self.ok("answer", "D5", "--ruling", "Keep both.")
        data = self.data()
        for entry, said in zip(data["entries"], ("(b) Wait. It costs least.", "Ask finance first.", "None. The cost is unknown.",
                                                 "b", "(a) Ship now. It is ready.", "B. Wait, since nothing is due.")):
            entry["recommendation"] = said
        self.write_ledger(data)
        self.ok("render")
        whole, cards = DECISIONS.load(self.ledger), {ident: self.ok("card", ident).out for ident in ("D1", "D2", "D3")}
        self.assertIn("**Recommendation:** (b) Wait. It costs least.\n", cards["D1"])
        self.ok("migrate")
        self.assertEqual({ident: self.ok("card", ident).out for ident in cards}, cards)
        self.assertEqual(DECISIONS.load(self.ledger), whole)
        records = [json.loads(self.records()[f"D{number}.json"]) for number in range(1, 7)]
        asks = [record["ask"] for record in records]
        self.assertEqual([[option.get("recommended", {}).get("because") for option in ask["options"]] for ask in asks],
                         [[None, "Wait. It costs least."], [None, None], [None, None], [None, ""],
                          ["It is ready.", None], [None, "Wait, since nothing is due."]])
        self.assertEqual([ask.get("no_recommendation") for ask in asks],
                         [None, None, "The cost is unknown.", None, None, None])
        self.assertEqual(asks[1]["recommendation_as_written"], "Ask finance first.")
        self.assertEqual(asks[0]["options"][1]["recommended"]["gives_up"], "A week.")
        self.assertEqual([("recommendation_as_written" in ask) for ask in asks], [True, True, False, True, False, True])
        self.assertEqual([(record["ruling"].get("choice"), record.get("holds")) for record in records[3:5]],
                         [(1, "Wait a week."), (None, None)])
        files = self.files()  # its options have no then, and the approval form takes two options without one
        self.sent(self.card_form("D6", why="It is asked again."), "edit", "D6")
        self.ok("check")
        self.assertEqual([name for name, data in self.files().items() if files[name] != data], ["D6.json"])

    def test_migrate_chooses_only_where_an_old_reply_just_picks_and_counts_the_rest(self):
        replies = ("D1b", "b: no. c: yes.", "a, no - b", "Keep both.")
        for number in range(len(replies)):
            self.add(f"Question {number}?", options=("Ship now.", "Wait a week."))
        self.add("Still open?")
        self.ok("shown", "--all", "--where", "reply 1")
        for number, words in enumerate(replies, 1):
            self.ok("answer", f"D{number}", "--ruling", words)
        card = self.ok("card", "D5").out
        self.assertIn("3 rulings left without a choice", self.ok("migrate").out)
        self.assertEqual([json.loads(self.records()[f"D{number}.json"])["ruling"].get("choice") for number in range(1, 5)],
                         [1, None, None, None])
        self.assertEqual(self.ok("card", "D5").out, card)

    def test_only_migrate_moves_a_ledger(self):
        for number in range(3):
            self.add(f"Question {number}?")
        self.ok("shown", "--all", "--where", "reply 1")
        moved = json.dumps(self.card_form("D3", why="It moved.")).encode()
        for command in (("edit", "D1", "--block", "demo/a"), ("answer", "D1", "--ruling", "D1a"),
                        ("consequence", "D1", "--kind", "none", "--what", "Nothing follows."),
                        ("answer", "D2", "--ruling", "D2a"), ("supersede", "D1", "--by", "D2"),
                        ("replace", "D3", "-"), ("render",), ("check",), ("notes", "D1")):
            with self.subTest(command=command[0]):
                self.ok(*command, stdin=moved if command[-1] == "-" else None)
                self.assertEqual((self.version(), self.records()), (7, {}))
        self.assertEqual(list(self.data()), ["schemaVersion", "published", "notesPublished", "links", "nextId", "entries"])
        self.ok("migrate")
        self.assertEqual((self.version(), sorted(self.records())), (8, ["D1.json", "D2.json", "D3.json", "D4.json"]))

    def test_a_claimed_card_holds_the_migration(self):
        self.add("Sent?")
        self.add("Dropped?")
        self.ok("shown", "D1", "D2", "--claim")
        self.ok("withdraw", "D2", "--reason", "No longer needed.")
        self.refuses("D1 is claimed")
        self.ok("shown", "D1", "--where", "reply 1")
        self.ok("migrate")  # a closed decision's claim waits on nobody

    def test_a_shown_card_that_would_print_other_text_holds_the_migration(self):
        self.add("First?")
        self.add("Second?")
        self.ok("shown", "D2", "--where", "reply 1")
        before = self.ledger.read_bytes()
        joined = DECISIONS.joined
        self.addCleanup(setattr, DECISIONS, "joined", joined)

        def altered(settings, records):
            ledger = joined(settings, records)
            ledger["entries"][1]["why"] += " Soon."
            return ledger

        DECISIONS.joined = altered
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.work)  # outside any repository, as the commands run
        args = DECISIONS.build_parser().parse_args(["migrate", "--ledger", str(self.ledger)])
        with self.assertRaisesRegex(DECISIONS.Refusal, "the card of D2, .* would print other text"):
            args.func(args)
        self.assertEqual((self.ledger.read_bytes(), self.records()), (before, {}))

    def test_an_installed_copy_that_cannot_read_records_holds_the_migration(self):
        repo = self.root / "repo"
        self.ledger = repo / ".nthplusio-skills/decisions.json"
        (repo / ".git").mkdir(parents=True)
        self.add("Kept?")
        shared = self.root / "shared/some-skill"
        for skill in (repo / ".agents/skills/some-skill", shared):
            (skill / "scripts").mkdir(parents=True)
            (skill / "assets").mkdir()
            (skill / "assets/decisions.schema.json").write_text("{}")
            (skill / "scripts/decisions.py").write_text("SCHEMA_VERSION = 7\n")
        (repo / ".claude").mkdir()
        (repo / ".claude/skills").symlink_to(self.root / "shared", target_is_directory=True)
        self.refuses(str(repo / ".agents/skills/some-skill/scripts/decisions.py"),
                     str(repo / ".claude/skills/some-skill/scripts/decisions.py"))
        for skill in (repo / ".agents/skills/some-skill", shared):
            base.shutil.copyfile(base.SCRIPT, skill / "scripts/decisions.py")
        self.ok("migrate")

    def test_a_record_the_ledger_does_not_know_holds_the_migration(self):
        self.add("Kept?")
        self.ledger.with_suffix("").mkdir()
        (self.ledger.with_suffix("") / "D8.json").write_text("{}")
        self.refuses("D8.json")

    def test_records_without_their_settings_are_not_an_empty_ledger(self):
        self.add("Kept?")
        self.ok("migrate")
        self.ledger.unlink()
        self.refused(self.run_cli("list"), "decisions.json is missing", "from Git")

    def test_nine_hundred_decisions_load_from_records_in_under_a_second(self):
        ledger = json.loads(base.FIXTURE.read_text(encoding="utf-8"))
        shapes, ledger["entries"] = ledger["entries"], []
        for number in range(1, 901):
            entry = copy.deepcopy(shapes[number % len(shapes)])
            ident, old = f"D{number}", entry["id"]
            entry.update(id=ident, after=[])
            for item in entry["consequences"] or []:
                item["id"] = ident + item["id"][len(old):]
            entry["why"] += " " + "The reports depend on it. " * 5
            ledger["entries"].append(entry)
        ledger["nextId"] = 901
        self.write_ledger(ledger)
        for number in range(1, 821):
            file = self.ledger.with_suffix("") / f"D{number}.md"
            file.parent.mkdir(exist_ok=True)
            file.write_text(f"# D{number} notes\n" + "Evidence line.\n" * 60)
        whole = DECISIONS.load(self.ledger)
        self.ok("migrate")
        took = []
        for _ in range(5):  # the best CPU time, so that a busy machine's waits and pauses do not count against the loader
            start = time.process_time()
            found = DECISIONS.load(self.ledger)
            took.append(time.process_time() - start)
        self.assertEqual(found, whole)
        self.assertEqual(len(self.records()), 900)
        self.assertLess(min(took), 1)


if __name__ == "__main__":
    unittest.main()
