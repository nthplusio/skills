#!/usr/bin/env python3
"""Claude Code and Codex Stop hook. Bound recoveries without progress per session and turn."""

import hashlib
import json
from pathlib import Path
import re
import sys

import diagnostics

HOOK_PROTOCOL = 2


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
        if not pause and hook != "UserPromptSubmit" and (hook != "Stop" or not isinstance(active, bool)
                          or event.get("permission_mode") == "plan"):
            return
        writer = event.get("session_id")
        if not isinstance(writer, str) or not writer.strip() or len(sys.argv) != 3:
            return
        client, directory = sys.argv[1:]
        root = Path(directory)
        if client not in ("claude", "codex") or not (root / ".orchestrate").is_dir():
            return
        if diagnostics.duplicate(hook, root):
            return
        if hook == "UserPromptSubmit" and not pause:
            alerts = diagnostics.notices(root / ".orchestrate", writer)
            if alerts:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": hook, "additionalContext": "\n".join(alerts)}}))
            return
        session = hashlib.sha256(writer.encode()).hexdigest()
        marker = root / ".orchestrate" / f".watchdog-{client}-{session}"
        recorder = Path(__file__).resolve().parents[2] / "scripts" / "run.py"
        host = "Claude Code" if client == "claude" else "Codex"
        recovery, warning = diagnostics.invoke(recorder, root, writer, host, "pause" if pause else "watchdog", HOOK_PROTOCOL)
        # An active Stop might belong to a different hook. Only follow our own recovery.
        previous = marker.read_text() if active and not pause and marker.is_file() and not marker.is_symlink() else None
        marker.unlink(missing_ok=True)
        if warning:
            print(json.dumps({"systemMessage": warning}))
            return
        if not recovery:
            return
        limit = recovery["limit"]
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
    except OSError:
        print(json.dumps({"systemMessage": diagnostics.MANUAL}))
        return
    except ValueError:
        return
    if client == "claude":
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": reason}}))
    else:
        print(json.dumps({"decision": "block", "reason": reason}))


if __name__ == "__main__":
    main()
