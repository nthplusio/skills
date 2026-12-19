#!/usr/bin/env python3
"""Claude Code SessionStart hook for the matcher `compact`. After a compaction it prints the
orchestrating-work recorder's pointer for the lead this session is, idle or not, or a recovery fault;
Claude Code adds that plain text to the lead's context. The policy lives in `run.py leads`; this file
only calls it, and says so when it cannot.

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
    argv = [sys.executable, "-B", RUN_PY, "leads", "--root", root, "--hook", "Claude Code"]
    if isinstance(event.get("session_id"), str):
        argv += ["--handle", event["session_id"]]
    try:
        done = subprocess.run(argv, capture_output=True, text=True)
        sys.stdout.write(done.stdout if done.returncode == 0 else fault(f"it exited {done.returncode}"))
    except OSError as err:
        sys.stdout.write(fault(str(err)))  # the pointer helps; it never gates a session
    return 0


def fault(why):
    return (f"Orchestrating-work recovery fault: the resume hook could not run {RUN_PY} ({why}). If you lead "
            "orchestrated work, find the installed orchestrating-work skill and run its scripts/run.py resume.\n")


if __name__ == "__main__":
    sys.exit(main())
