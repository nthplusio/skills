"""A ledger kept as one record per decision (schemaVersion 8): the same ledger to every reader, in more files."""

import copy
import json
from pathlib import Path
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
        self.add("First?", blocks=["demo/build"])
        self.add("Second?")
        self.add("Keep the cache for a day.", kind="decided")
        self.ok("shown", "--all", "--where", "reply 1")
        self.lay_out()

    def test_a_save_writes_only_the_records_that_changed(self):
        for args, names in ((("answer", "D1", "--ruling", "D1a"), ["D1.json"]),
                            (("edit", "D2", "--block", "demo/ship"), ["D2.json"]),
                            (("consequence", "D1", "--kind", "none", "--what", "It was only a name."), ["D1.json"]),
                            (("supersede", "D3", "--by", "D1"), ["D3.json"]),
                            (("replace", "D2", "--why", "The date moved."), ["D2.json", "D4.json"]),
                            (("link", "Archive", "https://example.test/archive"), ["decisions.json"])):
            with self.subTest(command=args[0]):
                self.assertEqual(self.changed(*args), names)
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
        self.ok("replace", "D2", "--why", "The date moved.")
        whole = DECISIONS.load(self.ledger)
        for name in ("D1.json", "D2.json"):  # the new ask was written, and nothing after it
            (self.ledger.with_suffix("") / name).write_bytes(before[name])
        self.assertEqual(DECISIONS.load(self.ledger), whole)
        self.assertEqual(self.changed("link", "Archive", "https://example.test/a"), ["D1.json", "D2.json", "decisions.json"])

    def test_records_are_no_more_open_than_the_ledger(self):
        self.ledger.chmod(0o600)
        self.add("Private?")
        self.assertEqual((self.ledger.with_suffix("") / "D4.json").stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
