#!/usr/bin/env python3
"""Claude Code SessionStart hook for the matcher `compact`. After a compaction it prints the
orchestrating-work recorder's pointer for the lead this session is, idle or not, or a recovery fault;
Claude Code adds that plain text to the lead's context. The policy lives in `run.py leads`; this file
only calls it, and says so when it cannot.

Set ORCHESTRATE_RUN_PY when this file is not inside the installed skill."""

import json
import os
import sys
from pathlib import Path

HOOK_PROTOCOL = 2
RUN_PY = os.environ.get("ORCHESTRATE_RUN_PY") or str(Path(__file__).resolve().parents[3] / "scripts" / "run.py")
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(RUN_PY).resolve().parent.parent / "assets/hooks")]
import diagnostics


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        event = {}
    event = event if isinstance(event, dict) else {}
    root = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or "."
    if event.get("source") in ("startup", "resume"):  # only the plugin's own hooks ask for these
        warning = diagnostics.stale_settings(root)
        if warning:
            print(json.dumps({"systemMessage": warning, "hookSpecificOutput": {
                "hookEventName": "SessionStart", "additionalContext": warning + " Offer to do it."}}))
        return 0
    if diagnostics.duplicate("SessionStart", root):
        return 0
    handle = event.get("session_id") if isinstance(event.get("session_id"), str) else None
    text, _ = diagnostics.invoke(RUN_PY, root, handle, "Claude Code", "entry", HOOK_PROTOCOL)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
