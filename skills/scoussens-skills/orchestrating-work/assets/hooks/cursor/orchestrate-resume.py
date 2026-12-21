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
import sys
from pathlib import Path

HOOK_PROTOCOL = 2
RUN_PY = os.environ.get("ORCHESTRATE_RUN_PY") or str(Path(__file__).resolve().parents[3] / "scripts" / "run.py")
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(RUN_PY).resolve().parent.parent / "assets/hooks")]
import diagnostics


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
    records = Path(root) / ".orchestrate"
    out = {}
    if stage == "pre-compact":
        listed, warning = diagnostics.invoke(RUN_PY, root, handle, "Cursor", "paths", HOOK_PROTOCOL)
        paths = [Path(item) for item in (listed or "").splitlines()]
        if not paths and diagnostics.notices(records, handle):
            paths = [records]
        for workspace in paths:
            try:
                if workspace != records and workspace.resolve().parent != records.resolve():
                    raise ValueError
                (workspace / marker).touch(exist_ok=False)
            except FileExistsError:
                continue
            except (OSError, ValueError):
                warning = diagnostics.MANUAL
        if warning:
            out = {"user_message": warning}
    else:
        found = list(records.glob(f"*/{marker}"))
        if (records / marker).exists():
            found.append(records / marker)
        for path in found:
            if not path.parent.is_symlink():
                path.unlink(missing_ok=True)
        if found:
            text, _ = diagnostics.invoke(RUN_PY, root, handle, "Cursor", "entry", HOOK_PROTOCOL)
            if text:
                out = {"additional_context": text}
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "post-tool-use"))
