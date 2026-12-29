"""The record that an agent other than the reviewer used a change."""
import contextlib
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ledger  # noqa: E402
import use_check  # noqa: E402
from decision_fixtures import assessment, bundle  # noqa: E402


class UseCheck(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q")
        self.base = self.commit("Start")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=Dev", "-c", "user.email=dev@example.invalid", "-c", "core.hooksPath=/dev/null",
                               *args], cwd=self.root, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, message):
        self.git("commit", "--allow-empty", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def ready(self, at, **record):
        filled = {"writer": "unknown", "checker": "openai/gpt-6.3-astra", "by": "separate-agent", "head": at,
                  "tried": ["orders largest -> 40"], **record}
        return assessment(head=at, base=self.base, use_check={k: v for k, v in filled.items() if v is not None})

    def owed(self, at, **record):
        return "; ".join(use_check.gaps(self.ready(at, **record), self.root))

    def test_the_writer_is_read_from_every_commit_body_not_only_the_last_trailer_block(self):
        self.commit("Add search\n\nCo-Authored-By: Claude Opus 5.5 (1M context) <noreply@example.invalid>\n\nMore detail.")
        head = self.commit("Fix search\n\nReviewed-by: Gemini 4 Neon\nCo-authored-by: GPT-6.3 Astra <a@example.invalid>\n"
                           "Co-authored-by: Claude Dupont <c@example.invalid>\nAmp-Thread-ID: https://example.test/T-1")
        found = use_check.writer(head, self.base, "Generated with [Claude Code](https://example.test)", self.root)
        self.assertEqual(sorted(found["models"]), ["Claude Opus 5.5", "GPT-6.3 Astra"])
        self.assertEqual(found["other"], ["Generated with [Claude Code](https://example.test)",
                                          "Co-authored-by: Claude Dupont <c@example.invalid>",
                                          "Amp-Thread-ID: https://example.test/T-1"])
        self.assertIsNone(use_check.writer("f" * 40, self.base, root=self.root))

    def test_a_recorded_writer_must_name_the_models_the_commits_name(self):
        head = self.commit("Add search\n\nCo-Authored-By: Claude Opus 5.5 <noreply@example.invalid>")
        self.assertIn("the commits name Claude Opus 5.5", self.owed(head))
        self.assertIn("the commits name Claude Opus 5.5", self.owed(head, writer="Claude Opus 5"))
        for writer in ("Claude Opus 5.5 with a person", "anthropic/claude-opus-5-5"):
            self.assertEqual(self.owed(head, writer=writer), "")
        self.assertEqual(self.owed(self.git("rev-parse", "HEAD~1")), "")

    def test_checking_with_the_writers_model_or_without_an_agent_needs_a_reason(self):
        head = self.commit("Add search")
        same = {"writer": "Claude Opus 5.5", "checker": "anthropic/claude-opus-5-5@high"}
        self.assertIn("also wrote this change", self.owed(head, **same))
        self.assertEqual(self.owed(head, **same, reason="No other model can be started"), "")
        self.assertEqual(self.owed(head, writer="Claude Opus 5.5", checker="anthropic/claude-opus-5-6"), "")
        self.assertIn("why no separate agent", self.owed(head, by="reviewer"))
        self.assertEqual(self.owed(head, by="reviewer", reason="This host starts no agents"), "")

    def test_the_record_belongs_to_the_reviewed_head_and_says_what_was_tried(self):
        head = self.commit("Add search")
        self.assertEqual(self.owed(head), "")
        self.assertIn("not the reviewed head", self.owed(head, head=self.base))
        self.assertIn("lists each thing tried", self.owed(head, tried=[]))
        self.assertIn("needs checker", self.owed(head, checker=None))
        carried = {**self.ready(head, head=self.base), "carried": {"from_head": self.base}}
        self.assertEqual(use_check.gaps(carried, self.root), [])
        self.assertEqual(use_check.gaps(assessment(use_check={"skipped": "Comment only"})), [])
        self.assertTrue(use_check.gaps(assessment(use_check={"skipped": " "})))

    def test_record_and_clearance_refuse_ready_without_it(self):
        bare = assessment()
        del bare["use_check"]
        with self.assertRaisesRegex(ValueError, "no use_check"):
            ledger.require_resolved(bare)
        path = self.root / "assessments.json"

        def record(item):
            path.write_text(json.dumps(bundle(item)))
            out = io.StringIO()
            with patch.object(sys, "argv", ["ledger.py", "record", "round-1", str(path)]), \
                    patch.object(ledger, "repo_slug", return_value="owner/repo"), \
                    patch.object(ledger, "round_known", return_value=True), patch.object(ledger, "_read", return_value=[]), \
                    patch.object(ledger, "record_assessment") as saved, contextlib.redirect_stdout(out):
                try:
                    ledger.main()
                except SystemExit as stop:
                    return str(stop), saved.called
            return "", saved.called
        self.assertEqual(record(assessment()), ("", True))
        message, saved = record(bare)
        self.assertIn("PR #17: no use_check", message)
        self.assertFalse(saved)
        blocked = {**copy.deepcopy(bare), "decisions": assessment(kind="code")["decisions"]}
        self.assertEqual(record(blocked), ("", True))

    def test_an_owner_can_waive_a_check_that_cannot_run(self):
        item = assessment(kind="evidence", owner="Owner")
        del item["use_check"]
        item["decisions"][0].update(id="use-check", waiver={"actor": "Owner", "source": "Ship it", "at": "2026-11-11T20:00:00Z",
                                                            "scope": "this head", "criterion": item["decisions"][0]["criterion"]})
        ledger.require_resolved(item)
        item["decisions"][0]["id"] = "other"
        with self.assertRaisesRegex(ValueError, "no use_check"):
            ledger.require_resolved(item)


if __name__ == "__main__":
    unittest.main()
