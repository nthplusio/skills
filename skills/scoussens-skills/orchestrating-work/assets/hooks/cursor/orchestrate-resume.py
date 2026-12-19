#!/usr/bin/env python3
"""Cursor hooks for the orchestrating-work recorder: `pre-compact` for preCompact, which can only
observe, and `post-tool-use` for postToolUse, which may add context. At a compaction it leaves a
marker in each folder `run.py leads --paths` names for this conversation's lead; the next tool result
then carries the recorder's pointer, or a recovery fault, once and the markers are removed. What the
pointer says comes from `run.py leads`; this file only moves files and passes output on.

Set ORCHESTRATE_RUN_PY when this file is not inside the installed skill."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

RUN_PY = os.environ.get("ORCHESTRATE_RUN_PY") or str(Path(__file__).resolve().parents[3] / "scripts" / "run.py")


def leads(root, handle, *extra):
    argv = [sys.executable, "-B", RUN_PY, "leads", "--root", root, "--hook", "Cursor", *extra]
    if handle:
        argv += ["--handle", handle]
    try:
        done = subprocess.run(argv, capture_output=True, text=True)
    except OSError as err:
        return fault(str(err))
    return done.stdout.strip() if done.returncode == 0 else fault(f"it exited {done.returncode}")


def fault(why):
    return (f"Orchestrating-work recovery fault: the resume hook could not run {RUN_PY} ({why}). If you lead "
            "orchestrated work, find the installed orchestrating-work skill and run its scripts/run.py resume.")


def main(stage):
    try:
        event = json.load(sys.stdin)
    except ValueError:
        event = {}
    event = event if isinstance(event, dict) else {}
    roots = event.get("workspace_roots") or ["."]
    root = roots[0] if isinstance(roots, list) and isinstance(roots[0], str) else "."
    handle = event.get("conversation_id") if isinstance(event.get("conversation_id"), str) else None
    marker = f".compacted-{re.sub(r'[^A-Za-z0-9_-]', '-', handle or 'any')}"
    out = {}
    if stage == "pre-compact":
        listed = leads(root, handle, "--paths")
        broken = listed.startswith("Orchestrating-work recovery fault")
        records = Path(root) / ".orchestrate" / "leads"  # a lead lives here, so the fault must reach it
        for workspace in ([str(records)] if broken and records.is_dir() else [] if broken else listed.splitlines()):
            try:
                (Path(workspace) / marker).write_text("compacted\n", encoding="utf-8")
            except OSError:
                pass
    else:
        found = list((Path(root) / ".orchestrate").glob(f"*/{marker}"))  # leads/ or a run's own folder
        for path in found:
            path.unlink(missing_ok=True)
        text = leads(root, handle) if found else ""
        if text:
            out = {"additional_context": text}
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "post-tool-use"))
