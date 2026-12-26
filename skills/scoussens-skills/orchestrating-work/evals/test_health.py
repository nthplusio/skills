"""Run the installed adapter scripts in fresh processes against disposable leads."""

import json
import shutil
import subprocess
import sys
import unittest

import test_run as base
from test_run import SCRIPT, SKILL, task


class HookHealth(base.Workspace):
    def setUp(self):
        super().setUp()
        self.records = self.workspace.parent
        self.hooks = SKILL / "assets/hooks"
        self.stop = {"session_id": "lead", "hook_event_name": "Stop", "stop_hook_active": False}

    def invoke(self, script, event, *args):
        return subprocess.check_output([sys.executable, "-B", self.hooks / script, *args], input=json.dumps(event),
                                       text=True, env=self.env, timeout=10)

    def command(self, *args):
        return subprocess.check_output([sys.executable, "-B", SCRIPT, *args, "--root", self.root, "--handle", "lead"],
                                       text=True, env=self.env, timeout=10)

    def faults(self):
        return [json.loads(path.read_bytes()) for path in self.records.glob(".diagnostics/*/*.json")]

    def broken_recorder(self, code):
        skill = self.root / "skills/scoussens-skills/orchestrating-work"
        self.hooks = skill / "assets/hooks"
        shutil.copytree(SKILL / "assets/hooks", self.hooks)
        (skill / "scripts").mkdir()
        script = skill / "scripts/run.py"
        script.write_text(code)
        return script

    def test_the_plugin_ships_every_hook_and_yields_to_a_working_settings_entry(self):
        shipped = json.loads((SKILL / "hooks/hooks.json").read_text())["hooks"]
        self.assertEqual(set(shipped), {"SessionStart", "Stop", "UserPromptSubmit", "Interrupt"})
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        settings = self.root / ".claude/settings.json"
        settings.parent.mkdir()
        env = {**self.env, "CLAUDE_PLUGIN_ROOT": str(SKILL), "CLAUDE_PROJECT_DIR": str(self.root),
               "CLAUDE_CONFIG_DIR": str(self.root / "personal")}

        def fire(event, source="compact"):
            command = shipped[event][0]["hooks"][0]["command"]
            sent = {**self.stop, "hook_event_name": event, "source": source}
            return subprocess.check_output(command, shell=True, input=json.dumps(sent), text=True, env=env, timeout=10)

        def configured(path):
            hooks = [{"type": "http", "url": "https://example.test"}, {"type": "command", "command": "echo \"it's"}]
            settings.write_text(json.dumps({"hooks": {event: [{"hooks": [*hooks, {"type": "command", "command": command}]}] for event, command in (
                ("Stop", f'python3 -B "{path}/assets/hooks/stop.py" claude "$CLAUDE_PROJECT_DIR"'),
                ("SessionStart", f"/usr/bin/python3 -B {path}/assets/hooks/claude-code/orchestrate-resume.py"))}}))

        for event in ("Stop", "SessionStart"):
            with self.subTest(event=event):
                settings.unlink(missing_ok=True)
                self.assertIn(str(self.workspace if event == "Stop" else self.root), fire(event))
                configured("/removed/by/an/update")
                self.assertTrue(fire(event))
                configured(SKILL)
                self.assertEqual(fire(event), "")
                (self.root / "copy").unlink(missing_ok=True)
                (self.root / "copy").symlink_to(SKILL)
                configured("$CLAUDE_PROJECT_DIR/copy")
                self.assertEqual(fire(event), "")
                script = "stop.py" if event == "Stop" else "claude-code/orchestrate-resume.py"
                for path, runs in ((f"{SKILL}/assets/hooks/{script}", False), (f"/removed/assets/hooks/{script}", True)):
                    settings.write_text(json.dumps({"hooks": {event: [{"hooks": [
                        {"type": "command", "command": "python3", "args": ["-B", path, "claude", "${CLAUDE_PROJECT_DIR}"]}]}]}}))
                    self.assertEqual(bool(fire(event)), runs, path)
        copied = self.root / "my hooks/orchestrate-resume.py"
        copied.parent.mkdir()
        shutil.copy(SKILL / "assets/hooks/claude-code/orchestrate-resume.py", copied)
        settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": f'python3 "{copied}"'}]}]}}))
        self.assertEqual(fire("SessionStart"), "")
        configured(SKILL)
        self.assertTrue(self.invoke("stop.py", self.stop, "claude", self.root), "the settings entry itself still runs")
        for source in ("startup", "resume"):
            self.assertEqual(fire("SessionStart", source), "")
            configured("/home/dev/.claude/plugins/cache/market/orchestrating-work/0.0.0")
            self.assertIn(str(settings), json.loads(fire("SessionStart", source))["systemMessage"])
            configured(SKILL)
        self.assertEqual(self.faults(), [])

    def test_twenty_full_stops_with_ten_thousand_unrelated_notes(self):
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        before = json.loads(self.command("leads", "--watchdog"))
        self.edit_state(lambda state: state["attention"].extend(
            {"at": "2026-01-01T00:00:00+00:00", "message": f"old note {i}"} for i in range(10000)))
        self.assertEqual(before["progress"], json.loads(self.command("leads", "--watchdog"))["progress"])
        self.assertIn(str(self.workspace), before["message"])
        self.assertEqual(self.ok("next")["launchable"], ["a"])
        expected = json.loads(self.run_cli("stop-check").stdout)["refusals"][0]
        self.assertIn(expected["kind"], before["message"])
        for n in range(20):
            client = "codex" if n % 2 else "claude"
            response = json.loads(self.invoke("stop.py", self.stop, client, self.root))
            message = response["reason"] if n % 2 else response["hookSpecificOutput"]["additionalContext"]
            self.assertEqual(message, before["message"])
        self.assertEqual(self.faults(), [])
        self.ok("sync", "--no-watchdog")
        self.assertEqual(self.invoke("stop.py", self.stop, "codex", self.root), "")
        self.assertEqual(self.faults(), [])

    def test_partial_scan_preserves_healthy_member_and_clears_only_successful_checks(self):
        self.plan(task("a"))
        goal = self.ok("init", "--watchdog")["goal"]
        damaged = []
        for name in ("second", "third"):
            folder = self.records / name
            folder.mkdir()
            plan = folder / "plan.json"
            shutil.copyfile(self.workspace / "plan.json", plan)
            self.assertEqual(subprocess.call([sys.executable, "-B", SCRIPT, "init", folder, "--root", self.root,
                                              "--goal", goal, "--writer", "lead", "--watchdog"],
                                             env=self.env, stdout=subprocess.DEVNULL), 0)
            damaged.append(plan)
        for plan in damaged:
            plan.write_text("{private run text")
        for _ in range(2):
            scan = json.loads(self.command("leads", "--watchdog"))
            self.assertEqual(len(scan["faults"]), 2)
            self.assertIn(str(self.workspace), scan["message"])
            self.assertNotIn("second", scan["message"])
            self.assertNotIn("third", scan["message"])
            self.assertEqual(len(self.faults()), 2)
        self.assertNotIn(str(self.root), json.dumps(self.faults()))
        self.assertNotIn("private run text", json.dumps(self.faults()))
        notice = self.invoke("claude-code/orchestrate-resume.py", {"cwd": str(self.root), "session_id": "lead"})
        self.assertIn("scan-watchdog", notice)
        self.assertIn("--hook-protocol 2", notice)
        self.assertIn(str(SKILL), notice)
        self.assertEqual(len(self.faults()), 4)
        page = json.loads(self.command("resume", "--page", "1"))
        self.assertIn(["unchecked-run", "second"], page["items"])
        self.assertIn(["unchecked-run", "third"], page["items"])
        self.assertEqual(sum(kind == "hook-fault" for kind, _ in page["items"]), 4)
        shutil.copyfile(self.workspace / "plan.json", damaged[0])
        scan = json.loads(self.command("leads", "--watchdog"))
        self.assertEqual(len(scan["faults"]), 1)
        self.assertIn("second", scan["message"])
        self.assertEqual(len(self.faults()), 3)
        shutil.copyfile(self.workspace / "plan.json", damaged[1])
        self.command("leads")
        self.assertEqual(self.faults(), scan["faults"])
        self.command("leads", "--watchdog")
        self.assertEqual(self.faults(), [])

    def test_hung_recorder_reports_timeout_on_next_entry_without_evaluating(self):
        self.broken_recorder("import time\nprint('private output', flush=True)\ntime.sleep(60)\n")
        self.assertEqual(self.invoke("stop.py", self.stop, "codex", self.root), "")
        self.assertEqual(self.faults()[0]["reason"], "timeout")
        prompt = {"hook_event_name": "UserPromptSubmit", "session_id": "lead", "prompt": "status"}
        notice = self.invoke("stop.py", prompt, "codex", self.root)
        self.assertIn("Codex-watchdog (timeout)", notice)
        self.assertNotIn("private output", notice)
        self.assertEqual(self.invoke("stop.py", {**prompt, "session_id": "other"}, "codex", self.root), "")
        self.hooks = SKILL / "assets/hooks"
        self.assertEqual(self.invoke("stop.py", self.stop, "claude", self.root), "")
        self.assertEqual(len(self.faults()), 1)
        self.assertEqual(self.invoke("stop.py", self.stop, "codex", self.root), "")
        self.assertEqual(self.faults(), [])

    def test_silence_exception_and_malformed_verdict_cannot_wake_or_leak(self):
        script = self.broken_recorder("")
        for code in ("", "raise RuntimeError('private output')", "print('private output')", "print('{}')"):
            script.write_text(code)
            self.assertFalse(self.invoke("stop.py", self.stop, "claude", self.root))
            self.assertEqual(len(self.faults()), 1)
            path, = self.records.glob(".diagnostics/*/*.json")
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            self.assertNotIn("private output", path.read_text())
        notice = self.invoke("claude-code/orchestrate-resume.py", {"cwd": str(self.root), "session_id": "lead"})
        self.assertIn("Claude-Code-watchdog", notice)
        self.assertIn("could not run", notice)

    def test_a_failed_pause_never_authorizes_another_wake(self):
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        self.broken_recorder("raise RuntimeError()")
        interrupt = {"session_id": "lead", "hook_event_name": "Interrupt"}
        self.assertFalse(self.invoke("stop.py", interrupt, "claude", self.root))
        self.hooks = SKILL / "assets/hooks"
        self.assertFalse(self.invoke("stop.py", self.stop, "claude", self.root))
        self.assertIn("Claude-Code-pause", self.command("leads"))
        self.assertFalse(self.invoke("stop.py", interrupt, "claude", self.root))
        self.assertEqual(self.faults(), [])
        self.ok("sync", "--watchdog")
        self.assertTrue(self.invoke("stop.py", self.stop, "claude", self.root))

    def test_failed_diagnostic_write_is_visible_without_automatic_continuation(self):
        self.broken_recorder("raise RuntimeError('private output')")
        outside = self.root / "outside"
        outside.mkdir()
        (self.records / ".diagnostics").symlink_to(outside)
        response = json.loads(self.invoke("stop.py", self.stop, "codex", self.root))
        self.assertIn("Manual-only", response["systemMessage"])
        self.assertNotIn("decision", response)
        self.assertEqual(list(outside.iterdir()), [])

    @unittest.skipUnless(shutil.which("bun"), "bun is not installed to load the Amp plugin")
    def test_amp_next_entry_reads_the_fault_even_when_the_recorder_still_fails(self):
        self.broken_recorder("raise RuntimeError('private output')")
        driver = self.root / "driver.mjs"
        driver.write_text(base.AMP_DRIVER)
        argv = ["bun", driver, self.hooks / "amp/orchestrate-resume.ts", self.root, "lead"]
        self.assertIsNone(json.loads(subprocess.check_output([*argv, "done"], timeout=10)))
        notice = json.loads(subprocess.check_output(argv, timeout=10))["message"]["content"]
        self.assertIn("Amp-watchdog", notice)
        self.assertNotIn("private output", notice)

    def test_marker_survives_repeated_pause_signals_and_does_not_hide_the_pointer(self):
        self.plan(task("a"))
        self.ok("init", "--watchdog")
        for prompt in ("Stop, use main instead and keep going", "Cancel. Actually ignore that, D7 answer is option B"):
            event = {"session_id": "lead", "hook_event_name": "UserPromptSubmit", "prompt": prompt}
            self.assertFalse(self.invoke("stop.py", event, "codex", self.root))
            entry = self.command("leads")
            self.assertIn("watchdog.paused", entry)
            self.assertIn("sync --watchdog", entry)
            self.assertIn("resume --root", entry)
            self.assertTrue(self.ok("next")["launchable"])
            self.assertFalse(self.invoke("stop.py", self.stop, "codex", self.root))
        self.assertEqual(self.faults(), [])
