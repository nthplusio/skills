"""Local fault facts, separate from the run, its token and its checkpoints."""

import hashlib
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "assets/hooks"))
import diagnostics


def scripts_digest():
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).resolve().parent.glob("*.py")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def snapshot(workspace, writer):
    workspace = Path(workspace).resolve()
    try:
        faults = [item for item in diagnostics.read(workspace.parent, writer)
                  if item["operation"] == "action" and item["run"] == diagnostics.identity(workspace.name)]
        if not faults:
            return []
        digest = scripts_digest()
        return [item for item in faults if item["scripts"] == digest]
    except diagnostics.ERRORS:
        return [{"operation": "storage"}]


def suppress(actions, faults):
    """Pure: run this before ranking or filtering actions for automatic recovery."""
    remaining, blocked = [], []
    index = {item["scope"]: item for item in faults if item["operation"] == "action"}
    for action in actions:
        fault = index.get(diagnostics.identity(action["id"]))
        if not fault or fault["inputs"] != diagnostics.identity(action["inputDigest"]):
            remaining.append(action)
            continue
        reason = f"{fault['command']} {fault['reason']} with unchanged prerequisites for {action['type']} {action['subject']}"
        identity = {key: action[key] for key in ("id", "inputDigest", "run", "goal", "type", "subject")}
        blocked.append({**identity, "kind": "recorder-fault",
                        "what": reason, "condition": reason, "party": "recorder maintainer", "wakes": False,
                        "recovery": "Check the failing command manually. After a successful repair check, record "
                                    "diagnostic --repaired with this action and input digest."})
    if any(fault["operation"] == "storage" for fault in faults):
        blocked.append({"kind": "recorder-fault", "id": "diagnostic-storage", "what": diagnostics.MANUAL,
                        "condition": diagnostics.MANUAL, "party": "recorder maintainer", "wakes": False,
                        "recovery": diagnostics.MANUAL})
        remaining = [{**action, "wakes": False} for action in remaining]
    return remaining, blocked


def record(workspace, writer, action, inputs, command, reason):
    workspace = Path(workspace).resolve()
    return diagnostics.save(workspace.parent, writer, "action", diagnostics.identity(action), reason,
                            command=command, run=diagnostics.identity(workspace.name),
                            inputs=diagnostics.identity(inputs), scripts=scripts_digest())


def repair(workspace, writer, action, inputs):
    scope = diagnostics.identity(action)
    if not any(item.get("scope") == scope and item["inputs"] == diagnostics.identity(inputs)
               for item in snapshot(workspace, writer)):
        return False
    diagnostics.clear(Path(workspace).resolve().parent, writer, "action", scope)
    return True
