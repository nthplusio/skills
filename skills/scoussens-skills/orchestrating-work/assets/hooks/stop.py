#!/usr/bin/env python3
"""Claude Code and Codex Stop hook. Bound recoveries without progress per session and turn."""

import hashlib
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
        active = event.get("stop_hook_active")
        if not pause and (hook != "Stop" or not isinstance(active, bool)
                          or event.get("permission_mode") == "plan"):
            return
        writer = event.get("session_id")
        if not isinstance(writer, str) or not writer.strip() or len(sys.argv) != 3:
            return
        client, directory = sys.argv[1:]
        root = Path(directory)
        if client not in ("claude", "codex") or not (root / ".orchestrate").is_dir():
            return
        session = hashlib.sha256(writer.encode()).hexdigest()
        marker = root / ".orchestrate" / f".watchdog-{client}-{session}"
        recorder = Path(__file__).resolve().parents[2] / "scripts" / "run.py"
        result = subprocess.run([sys.executable, "-B", str(recorder), "leads", "--root", str(root),
                                 "--handle", writer, "--pause-watchdog" if pause else "--watchdog"],
                                capture_output=True, text=True, timeout=2 if pause else 10)
        # An active Stop might belong to a different hook. Only follow our own recovery.
        previous = marker.read_text() if active and not pause and marker.is_file() and not marker.is_symlink() else None
        marker.unlink(missing_ok=True)
        if pause or result.returncode or not result.stdout.strip():
            return
        recovery = json.loads(result.stdout)
        if not isinstance(recovery, dict) or not isinstance(recovery.get("message"), str):
            return
        limit = recovery.get("limit", 1)
        if type(limit) is not int or limit < 1:
            return
        reason = recovery["message"]
        if "progress" not in recovery:
            if active:
                return
            reason += "\nThis is the only automatic continuation for this turn."
        else:
            progress = recovery["progress"]
            if not isinstance(progress, str) or not progress:
                return
            count = 0
            if active:
                if not previous:
                    return
                state = json.loads(previous)
                if not isinstance(state, dict) or not isinstance(state.get("progress"), str):
                    return
                if type(state.get("count")) is not int or state["count"] < 1:
                    return
                if state["progress"] == progress:
                    count = state["count"]
                    if count >= limit:
                        return
            with marker.open("x") as out:
                json.dump({"progress": progress, "count": count + 1}, out)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return
    if client == "claude":
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": reason}}))
    else:
        print(json.dumps({"decision": "block", "reason": reason}))


if __name__ == "__main__":
    main()
