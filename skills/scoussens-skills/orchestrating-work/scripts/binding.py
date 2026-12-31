"""Resolve one installed skill, without importing or executing a candidate installation."""

import hashlib
import io
import json
import os
import re
import shlex
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
PROTOCOL = 2
HOOK_PROTOCOL = 2
AMP = Path(".amp/plugins/orchestrate-resume.ts")


def invocation(skill=SKILL):
    base = Path(skill).resolve()
    return {name: "python3 -B " + shlex.quote(str(base / "scripts" / f"{name}.py"))
            for name in ("run", "quality", "recover", "decisions")}


_installation = None


def fingerprint(skill):
    """Read the bytes the host actually selected. In particular, don't search a cache by mtime."""
    global _installation
    skill = Path(skill).resolve()
    scripts = skill / "scripts"

    def read(*patterns):
        return [(path, path.read_bytes()) for pattern in patterns for path in sorted(skill.glob(pattern))
                if path.is_file()]

    files = {"instructions": read("SKILL.md", "references/**/*.md"),
             "scripts": read("scripts/*.py", "assets/*.json", "config/*.json"),
             "hooks": read("assets/hooks/**/*.ts", "assets/hooks/**/*.py")}
    # Compare names and bytes even when sizes and timestamps match. The caller
    # can edit a lead's binding, so never hand out the cached dictionaries.
    previous = _installation
    if previous and previous[0] == files:
        saved = previous[1]
        return {**saved, "schemas": saved["schemas"].copy()}

    sources = dict(files["scripts"])

    def number(path, name):
        if path not in sources:
            return None
        with io.TextIOWrapper(io.BytesIO(sources[path])) as source:
            match = re.search(rf"^{name}\s*=\s*(\d+)\s*$", source.read(), re.M)
        return int(match[1]) if match else None

    def digest(group):
        h = hashlib.sha256()
        for path, data in group:
            h.update(path.relative_to(skill).as_posix().encode() + b"\0")
            h.update(hashlib.sha256(data).digest())
        return h.hexdigest()

    result = {"recorder": number(scripts / "binding.py", "PROTOCOL") or 1,
              "schemas": {name: number(scripts / f"{name}.py", "VERSION" if name == "lifecycle" else "SCHEMA_VERSION")
                          for name in ("run", "persistence", "quality", "lifecycle")},
              "instructions": digest(files["instructions"]), "scripts": digest(files["scripts"]),
              "hookProtocol": number(scripts / "binding.py", "HOOK_PROTOCOL") or 1, "hooks": digest(files["hooks"])}
    if skill == SKILL:
        _installation = files, {**result, "schemas": result["schemas"].copy()}
    return result


def installed_amp(root):
    path = Path(root) / AMP
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    match = re.search(r"const RUN_PY\s*=\s*['\"]([^'\"]+)['\"]", text)
    protocol = re.search(r"\bHOOK_PROTOCOL\s*=\s*(\d+)", text)
    target = (Path(root) / match[1]).resolve() if match else None
    observed = int(protocol[1]) if protocol else 1
    return {"runPy": match[1] if match else None, "protocol": observed,
            "ok": target == SKILL / "scripts/run.py" and observed == HOOK_PROTOCOL and target.is_file()}


def inspect(root, lead, *, skill=None, recorder=None, quality=None, hook_protocol=None, hook_skill=None):
    loaded = Path(skill or os.environ.get("ORCHESTRATE_SKILL") or SKILL).resolve()
    observed = fingerprint(SKILL)
    expected = observed if loaded == SKILL else fingerprint(loaded)
    bound = lead.get("binding") if lead else None
    issues = []
    if not (loaded / "SKILL.md").is_file():
        issues.append(f"missing skill instructions at {loaded}/SKILL.md")
    if loaded != SKILL:
        issues.append(f"loaded skill {loaded} does not match the executing helper at {SKILL}")
    if lead and not bound:
        issues.append("unbound legacy lead: preview a whole-generation migration")
    elif bound:
        for key in observed:
            if bound.get(key) != observed[key]:
                issues.append(f"{key}: expected {bound.get(key)}, observed {observed[key]}")
    readers = {}
    for name, override in (("run", recorder), ("quality", quality)):
        wanted = loaded / "scripts" / f"{name}.py"
        actual = Path(override or os.environ.get(f"ORCHESTRATE_{name.upper()}_PY") or SKILL / "scripts" / f"{name}.py").resolve()
        versions = observed if actual.parent.parent == SKILL else fingerprint(actual.parent.parent)
        readers[name] = {"path": str(actual), "versions": versions}
        if not actual.is_file() or actual != wanted or versions != expected:
            issues.append(f"{name} helper: expected {wanted} (protocol {expected['recorder']}), "
                          f"observed {actual} (protocol {versions['recorder']})")
    amp = installed_amp(root)
    hooks = []
    if amp and not amp["ok"]:
        hooks.append(f"installed plugin hook: expected protocol {HOOK_PROTOCOL} and {loaded}/scripts/run.py, "
                     f"observed {amp['protocol']} and {amp['runPy']}")
    if hook_protocol is not None or hook_skill is not None:
        if hook_protocol != HOOK_PROTOCOL or not hook_skill or Path(hook_skill).resolve() != loaded:
            hooks.append(f"entry hook: expected protocol {HOOK_PROTOCOL} and {loaded}, "
                         f"observed {hook_protocol} and {hook_skill}")
    return {"bound": bound, "expected": expected, "observed": observed, "helpers": readers,
            "amp": amp, "invocation": invocation(loaded), "mismatches": issues, "hookMismatches": hooks}


def policy_revision(meta):
    settings = meta["settings"]
    policy = {"configuration": meta["settingsRevision"], "determination": settings.get("policy"),
              "sources": settings.get("sources"), "context": settings.get("context"),
              "limits": {k: settings["limits"].get(k) for k in ("hours", "concurrent", "depth", "dispatches")},
              "seats": settings.get("seats"), "backup": settings.get("backup_seats"), "retry": settings.get("retry")}
    return hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest()
