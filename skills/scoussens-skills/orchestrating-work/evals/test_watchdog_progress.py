"""Exercise both hook protocols across separate invocations with controlled recorder verdicts."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_run import AMP_DRIVER, SKILL


class WatchdogProgress(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / ".orchestrate").mkdir()
        skill = self.root / "skills/scoussens-skills/orchestrating-work"
        self.hooks = skill / "assets/hooks"
        shutil.copytree(SKILL / "assets/hooks", self.hooks)
        (skill / "scripts").mkdir()
        self.recorder = skill / "scripts/run.py"
        (self.root / "driver.mjs").write_text(AMP_DRIVER)

    def verdict(self, **fields):
        output = json.dumps({"message": "Collect results", "limit": 2, **fields})
        self.recorder.write_text(f"print({output!r})\n")

    def stop(self, client, active, writer="lead"):
        event = {"hook_event_name": "Stop", "session_id": writer, "stop_hook_active": active}
        return subprocess.check_output([sys.executable, "-B", self.hooks / "stop.py", client, self.root],
                                       text=True, input=json.dumps(event))

    def amp(self, message="Start"):
        return json.loads(subprocess.check_output(["bun", self.root / "driver.mjs", self.hooks / "amp/orchestrate-resume.ts",
                                                   self.root, "lead", "done", message], text=True))

    def test_stop_only_follows_its_own_chain_and_counts_recoveries_without_progress(self):
        for client in ("claude", "codex"):
            with self.subTest(client=client):
                self.verdict(progress="a")
                self.assertFalse(self.stop(client, True))
                self.assertTrue(self.stop(client, False))
                self.assertFalse(self.stop(client, True, writer="other"))
                self.assertTrue(self.stop(client, True))
                self.verdict(progress="b")
                self.assertTrue(self.stop(client, True))
                self.assertTrue(self.stop(client, True))
                self.verdict(progress="b", message="New bookkeeping")
                self.assertFalse(self.stop(client, True))
                self.assertTrue(self.stop(client, False))
                self.verdict(progress="c", limit=0)
                self.assertFalse(self.stop(client, True))

    def test_legacy_stop_recovers_once(self):
        self.verdict()
        self.assertTrue(self.stop("codex", False))
        self.assertFalse(self.stop("codex", True))

    @unittest.skipUnless(shutil.which("bun"), "bun is not installed to load the Amp plugin")
    def test_amp_translates_streak_limit_to_whole_chain_limit(self):
        message = "Start"
        for progress, cap in (("a", 2), ("a", 2), ("b", 4), ("b", 4)):
            self.verdict(progress=progress)
            result = self.amp(message)
            self.assertEqual(result["maxContinuations"], cap)
            message = result["userMessage"]
        self.verdict(progress="b", message="New bookkeeping")
        self.assertIsNone(self.amp(message))
        self.assertEqual(self.amp()["maxContinuations"], 2)
        self.verdict(progress="c", limit=0)
        self.assertIsNone(self.amp(message))

    @unittest.skipUnless(shutil.which("bun"), "bun is not installed to load the Amp plugin")
    def test_legacy_amp_stops_on_repeated_reason(self):
        self.verdict()
        self.assertIsNone(self.amp(self.amp()["userMessage"]))
