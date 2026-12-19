#!/usr/bin/env python3
"""Claude Code and Codex Stop hook. Only the first normal stop can request recovery."""

import json
from pathlib import Path
import re
import subprocess
import sys


def main():
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict) or event.get("agent_id"):
            return
        hook = event.get("hook_event_name")
        prompt = event.get("prompt")
        pause = hook == "Interrupt" or (hook == "UserPromptSubmit" and isinstance(prompt, str) and re.match(
            r"^\s*(?:please\s+)?(?:pause|stop|cancel)(?:\s+(?:this|the))?(?:\s+(?:run|orchestration|watchdog))?(?:[.,!]|\s*$)",
            prompt, re.I))
        if not pause and (hook != "Stop" or event.get("stop_hook_active") is not False
                          or event.get("permission_mode") == "plan"):
            return
        writer = event.get("session_id")
        if not isinstance(writer, str) or not writer.strip() or len(sys.argv) != 3:
            return
        client, directory = sys.argv[1:]
        root = Path(directory)
        if not (root / ".orchestrate").is_dir():
            return
        recorder = Path(__file__).resolve().parents[2] / "scripts" / "run.py"
        result = subprocess.run([sys.executable, "-B", str(recorder), "leads", "--root", str(root),
                                 "--handle", writer, "--pause-watchdog" if pause else "--watchdog"],
                                capture_output=True, text=True, timeout=2 if pause else 10)
        if pause or result.returncode or not result.stdout.strip():
            return
        recovery = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return
    if isinstance(recovery, dict) and isinstance(recovery.get("message"), str):
        reason = recovery["message"] + "\nThis is the only automatic continuation for this turn."
        if client == "claude":
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": reason}}))
        elif client == "codex":
            print(json.dumps({"decision": "block", "reason": reason}))


if __name__ == "__main__":
    main()
