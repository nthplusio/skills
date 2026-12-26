"""Private hook health. This supervisor must work even when run.py cannot import or return."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


MANUAL = ("Orchestrating-work recovery fault: diagnostic storage unavailable. Manual-only recovery: "
          "tell the maintainer now, check .orchestrate/.diagnostics permissions and run resume. Do not retry automatically.")
ERRORS = (OSError, ValueError, KeyError, TypeError)
MODES = {"entry": [], "paths": ["--paths"], "watchdog": ["--watchdog"], "pause": ["--pause-watchdog"]}


def identity(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:24]


def folder(records, handle, create=False):
    path = Path(records)
    for component in (None, ".diagnostics", identity(handle)):
        if component:
            path /= component
        if path.is_symlink():
            raise OSError("unsafe diagnostic directory")
        if create:
            path.mkdir(mode=0o700, exist_ok=True)
    return path


def read(records, handle):
    directory = folder(records, handle)
    try:
        paths = sorted(directory.iterdir())
    except FileNotFoundError:
        return []
    faults = []
    for path in paths:
        if path.suffix != ".json":
            continue
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2048:
            raise ValueError("unsafe diagnostic file")
        fault = json.loads(path.read_bytes())
        if (not isinstance(fault, dict) or not {"operation", "scope", "reason", "release"} <= fault.keys()
                or path.stem != identity(fault["operation"], fault["scope"])
                or (fault["operation"] == "action" and not {"command", "inputs", "run", "scripts"} <= fault.keys())
                or not all(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9:_-]{1,100}", value)
                           for value in fault.values())):
            raise ValueError("invalid diagnostic")
        faults.append(fault)
    return faults


def save(records, handle, operation, scope, reason, **facts):
    directory = folder(records, handle, create=True)
    target = directory / (identity(operation, scope) + ".json")
    release = "diagnostic:repaired" if operation == "action" else "repeat-same-check"
    fault = dict(operation=operation, scope=scope, reason=reason, release=release, **facts)
    stream = tempfile.NamedTemporaryFile(dir=directory, delete=False)
    try:
        with stream:
            stream.write(json.dumps(fault).encode())
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stream.name, target)
    finally:
        Path(stream.name).unlink(missing_ok=True)
    return fault


def clear(records, handle, operation, scope):
    path = folder(records, handle) / (identity(operation, scope) + ".json")
    path.unlink(missing_ok=True)


def describe(fault):
    if fault["operation"] == "action":
        return (f"Previous recorder fault: {fault['command']} ({fault['reason']}) at {fault['scope']}. "
                "Check current gates in next. Do not repeat a blocked action.")
    return (f"Orchestrating-work recovery fault: {fault['operation']} ({fault['reason']}) at {fault['scope']}. "
            "Work is unknown. Have the maintainer repair it and repeat this check manually before retrying.")


def notices(records, handle):
    try:
        faults = read(records, handle)
        lines = [describe(fault) for fault in faults[:8]]
        if len(faults) > 8:
            lines.append(f"{len(faults) - 8} more diagnostics: inspect .orchestrate/.diagnostics/{identity(handle)}.")
        return lines
    except ERRORS:
        return [MANUAL]


def response(text, mode, protocol):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError
    if data.get("hookProtocol") == protocol:
        result = data["result"]
        if data.get("manual"):
            return None, MANUAL
        if mode in ("entry", "paths") and isinstance(result, str):
            return result, None
        if mode in ("pause", "watchdog") and result is None:
            return None, None
    elif "hookProtocol" not in data and mode == "watchdog":
        result = data  # legacy positive verdict; silence never proves a successful scan
    else:
        raise ValueError
    if (mode != "watchdog" or not isinstance(result, dict) or not isinstance(result.get("message"), str)
            or not result["message"].strip() or type(result.get("limit")) is not int or result["limit"] < 1
            or ("progress" in result and (not isinstance(result["progress"], str) or not result["progress"]))):
        raise ValueError
    return result, None


def configured(root):
    """(settings file, event, hook file) for each of this skill's hooks that Claude Code settings run."""
    project, personal = Path(root) / ".claude", Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    for path in (project / "settings.json", project / "settings.local.json", personal / "settings.json"):
        try:
            entries = [(event, " ".join([hook.get("command") or "", *(f'"{arg}"' for arg in hook.get("args") or [])]))
                       for event, groups in json.loads(path.read_text())["hooks"].items()
                       for group in groups for hook in group["hooks"]]
        except (*ERRORS, AttributeError):
            continue
        for event, command in entries:
            command = re.sub(r"\$\{?CLAUDE_PROJECT_DIR\}?", lambda _: str(root), command)
            ours = r"/(?:assets/hooks/stop|orchestrate-resume)\.py"  # the resume hook may be copied out of the skill
            named = re.search(rf"\"([^\"]*{ours})\"|'([^']*{ours})'|(\S*{ours})", command)
            if named:
                yield path, event, Path(named[1] or named[2] or named[3])


def duplicate(event, root):
    """Whether settings already run this hook, so the copy the plugin ships should not run it again."""
    # A file an update removed covers nothing.
    return bool(os.environ.get("CLAUDE_PLUGIN_ROOT")) and any(
        name == event and script.is_file() for _, name, script in configured(root))


def stale_settings(root):
    """What to tell the owner when settings name a plugin folder, which Claude Code deletes some days after an update."""
    files = sorted({str(path) for path, _, script in configured(root) if "/plugins/cache/" in script.as_posix()})
    return files and ("orchestrating-work: remove its hooks from " + " and ".join(files) + ". They name a plugin folder that "
                      "updates delete, and then Claude Code blocks every prompt here. The plugin runs these hooks itself.")


def invoke(recorder, root, handle, host, mode, protocol):
    records = Path(root) / ".orchestrate"
    operation = f"{host.replace(' ', '-')}-{mode}"
    prior = notices(records, handle) if mode == "entry" else []
    argv = [sys.executable, "-B", str(recorder), "leads", "--root", str(root), "--hook", host,
            "--hook-protocol", str(protocol), "--hook-skill", str(Path(recorder).resolve().parent.parent), *MODES[mode]]
    if handle:
        argv += ["--handle", handle]
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
                              timeout=2 if mode == "pause" else 9)
        result, warning = response(done.stdout, mode, protocol)
    except (subprocess.SubprocessError, *ERRORS) as err:
        reason = "invalid-output" if isinstance(err, (ValueError, TypeError, KeyError)) else "failed"
        if isinstance(err, subprocess.TimeoutExpired):
            reason = "timeout"
        result = None
        try:
            fault = save(records, handle, operation, "lead", reason)
            warning = ("Orchestrating-work recovery fault: the resume hook could not run the recorder. "
                       + describe(fault)) if mode == "entry" else None
        except ERRORS:
            warning = MANUAL
    else:
        try:
            if not warning:
                clear(records, handle, operation, "lead")
        except ERRORS:
            warning = MANUAL
    if mode == "entry":
        return "\n".join(dict.fromkeys([*prior, warning or "", result or ""])).strip(), warning
    return None if warning else result, warning


if __name__ == "__main__":
    recorder, root, handle, host, mode, protocol = sys.argv[1:]
    result, warning = invoke(recorder, root, handle, host, mode, int(protocol))
    if warning == MANUAL:
        sys.exit(1)
    if result:
        print(result if isinstance(result, str) else json.dumps(result))
