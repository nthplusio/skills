"""The record reads an orchestrated run's one generated view, status.json.

Run with python3 -B -m unittest discover -s <this directory> -v.
"""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

from test_record import EXAMPLE, SCRIPT, Scratch, check_text, run

sys.dont_write_bytecode = True


def row(name, state, worker=None, summary=None, **extra):
    """One task row as orchestrating-work's run.py writes it, with synthetic names."""
    work = {"state": state, "summary": summary or f"{name} is {state}.", "reason": f"{name} reason"}
    worker = {"id": f"T-{name}", "label": f"Worker thread {name}", "state": "active", "location": f"orch/demo/{name}",
              **(worker or {})}
    return {"id": name, "title": f"Do {name}", "worker": worker, "work": work, **extra}


def status(*tasks, **top):
    return {"schema_version": 3, "run_id": "demo-2026-12-17", "title": "Demo run", "presentation": {},
            "updated_at": "2026-12-17T14:00:00+00:00", "tasks": list(tasks), **top}


class RunView(Scratch):
    def view(self, record, *args):
        path = self.tmp / "status.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        return run(SCRIPT, "run", path, *args, cwd=self.tmp, check=False)

    def test_each_task_is_a_lane_with_the_record_s_own_state_word(self):
        done = self.view(status(
            row("a", "working", worker={"href": "https://example.org/threads/T-a"}),
            row("b", "blocked", blocker="b is stopped", next_action="The lead restarts it."),
            row("c", "waiting"), row("d", "needs_decision"), row("e", "unknown"), row("f", "ready"),
            row("g", "awaiting_acceptance"), row("h", "delivered"), row("i", "cancelled")))
        self.assertEqual(done.returncode, 0, done.stderr)
        view = json.loads(done.stdout)
        self.assertEqual([lane["state"] for lane in view["lanes"]],
                         ["Working", "Held", "Held", "Held", "Held", "Idle", "Idle", "Ended", "Ended"])
        self.assertEqual(view["lanes"][0]["worker"], "[Worker thread a](https://example.org/threads/T-a)")
        self.assertEqual(view["lanes"][0]["lane"], "1, a")
        self.assertEqual(view["counts"], {"working": 1, "blocked": 1, "waiting": 1, "needs_decision": 1,
                                          "unknown": 1, "ready": 1, "awaiting_acceptance": 1, "delivered": 1,
                                          "cancelled": 1})
        self.assertEqual(view["blockers"], [{"task": "b", "reason": "b is stopped"}])
        self.assertEqual(view["nextActions"], [{"task": "b", "action": "The lead restarts it."}])

    def test_the_latest_changes_come_through_in_the_order_the_run_gave_them(self):
        view = json.loads(self.view(status(row("a", "working"), history=["10:02 a done", "10:01 a started"])).stdout)
        self.assertEqual(view["recent"], ["10:02 a done", "10:01 a started"])
        self.assertEqual(json.loads(self.view(status(row("a", "working"))).stdout)["recent"], [])

    def test_a_row_without_work_is_held_not_working(self):
        task = row("a", "working")
        del task["work"]
        view = json.loads(self.view(status(task)).stdout)
        self.assertEqual((view["lanes"][0]["state"], view["counts"]), ("Held", {"unknown": 1}))

    def test_the_markdown_table_goes_into_a_record_that_still_passes_check(self):
        table = self.view(status(row("a", "working"), row("b", "waiting", summary="Waits | on a? yes")),
                          "--format", "markdown").stdout.strip()
        self.assertEqual(len(table.splitlines()), 4)
        self.assertIn("Waits / on a. yes", table)  # a pipe would split the cell and a question mark reads as an ask
        text = re.sub(r"\| Lane \| Worker.*?\n\n", table + "\n\n", EXAMPLE, count=1, flags=re.S)
        self.assertIn("| 2, b |", text)
        self.assertNotIn("T-lane-3", text)  # the example's own rows are gone
        self.assertEqual(check_text(text), [])

    def test_a_file_that_is_not_a_status_record_is_refused_with_the_command_that_writes_one(self):
        for record in ({"tasks": []}, status(), {"schema_version": 1, "tasks": []}, status(schema_version=2), [1], status({"id": "a"})):
            with self.subTest(record=record):
                done = self.view(record)
                if record == status():
                    self.assertEqual(json.loads(done.stdout)["lanes"], [])  # a run with no tasks is empty, not broken
                    continue
                self.assertEqual(done.returncode, 1)
                self.assertTrue(done.stderr.startswith("error: "), done.stderr)
        self.assertIn("run.py status", self.view({"tasks": []}).stderr)

    def test_a_missing_file_is_refused_in_one_line(self):
        done = run(SCRIPT, "run", self.tmp / "nope.json", cwd=self.tmp, check=False)
        self.assertEqual((done.returncode, done.stderr.count("\n")), (1, 1))


if __name__ == "__main__":
    unittest.main()
