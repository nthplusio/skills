#!/usr/bin/env python3
"""Claude Code SessionStart hook for the matcher `compact`. After a compaction it prints the
orchestrating-work recorder's pointer to each unsettled run this session leads; Claude Code adds
that plain text to the lead's context. The policy lives in `run.py leads`; this file only calls it.

Set ORCHESTRATE_RUN_PY when this file is not inside the installed skill."""

import json
import os
import subprocess
import sys
from pathlib import Path

RUN_PY = os.environ.get("ORCHESTRATE_RUN_PY") or str(Path(__file__).resolve().parents[3] / "scripts" / "run.py")


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        event = {}
    event = event if isinstance(event, dict) else {}
    root = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or "."
    argv = [sys.executable, "-B", RUN_PY, "leads", "--root", root]
    if isinstance(event.get("session_id"), str):
        argv += ["--handle", event["session_id"]]
    try:
        sys.stdout.write(subprocess.run(argv, capture_output=True, text=True).stdout)
    except OSError:
        pass  # the pointer helps; it never gates a session
    return 0


if __name__ == "__main__":
    sys.exit(main())
