#!/usr/bin/env python3
"""Validate and compare agent-readiness records.

Usage:
  python3 record.py validate RECORD.json
  python3 record.py diff OLD.json NEW.json
  python3 record.py items

`validate` exits 1 and prints one line per problem. `diff` prints item status
changes by scope, regressions first, and exits 0. `items` lists the checklist
IDs this script accepts, read from references/checklist.md.
"""

import json
import os
import re
import sys

CHECKLIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", "checklist.md")
STATUSES = ("pass", "gap", "unknown", "n/a")
MECHANISMS = ("architecture", "types", "lint", "test", "hook", "permission", "setting", "script", "template", "docs")
STATES = ("planned", "approved", "done", "deferred", "dropped")
# unknown ranks with gap: losing the evidence for a gap is not progress, so gap <-> unknown is only "changed".
RANK = {"pass": 3, "n/a": 3, "unknown": 0, "gap": 0}


def checklist_ids(path=CHECKLIST):
    with open(path, encoding="utf-8") as handle:
        return re.findall(r"^- \*\*`([a-z]+\.[a-z0-9-]+)`\*\*", handle.read(), re.M)


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def text(value):
    return isinstance(value, str) and value.strip() != ""


def validate(record, ids):
    problems = []
    if not isinstance(record, dict):
        return ["record must be a JSON object"]
    if record.get("schema_version") != 1:
        problems.append("schema_version must be 1")
    if not text(record.get("revision")):
        problems.append("revision must name the commit assessed")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(record.get("assessed_at", ""))):
        problems.append("assessed_at must be a YYYY-MM-DD date")
    scopes = record.get("scopes")
    if not isinstance(scopes, list) or "repo" not in scopes or not all(text(s) for s in scopes):
        problems.append('scopes must be a list of names that includes "repo"')
        scopes = ["repo"]

    seen = set()
    items = record.get("items")
    if not isinstance(items, list) or not items:
        problems.append("items must be a non-empty list")
        items = []
    for n, item in enumerate(items):
        where = f"items[{n}]"
        if not isinstance(item, dict):
            problems.append(f"{where} must be an object")
            continue
        where = f"{where} {item.get('id')}@{item.get('scope')}"
        if not text(item.get("id")) or not text(item.get("scope")):
            problems.append(f"{where}: id and scope must be strings")
            continue
        key = (item.get("id"), item.get("scope"))
        if item.get("id") not in ids:
            problems.append(f"{where}: unknown id; run `record.py items` for the checklist IDs")
        if item.get("scope") not in scopes:
            problems.append(f"{where}: scope is not listed in scopes")
        if key in seen:
            problems.append(f"{where}: duplicate id and scope")
        seen.add(key)
        if item.get("status") not in STATUSES:
            problems.append(f"{where}: status must be one of {', '.join(STATUSES)}")
        if not text(item.get("evidence")):
            problems.append(f"{where}: evidence must cite a file, command output or setting")
    missing = [i for i in ids if (i, "repo") not in seen]
    if items and missing:
        problems.append(f"repo scope is missing items: {', '.join(missing)}")

    gaps = {(i.get("id"), i.get("scope")) for i in items if isinstance(i, dict) and i.get("status") == "gap"}
    plan = record.get("plan", [])
    if not isinstance(plan, list):
        return problems + ["plan must be a list"]
    plan_ids = set()
    for n, entry in enumerate(plan):
        where = f"plan[{n}]"
        if not isinstance(entry, dict):
            problems.append(f"{where} must be an object")
            continue
        where = f"{where} {entry.get('id')}"
        if not text(entry.get("id")) or not text(entry.get("scope")):
            problems.append(f"{where}: id and scope must be strings")
            continue
        if entry.get("id") in plan_ids:
            problems.append(f"{where}: id must be present and unique")
        plan_ids.add(entry.get("id"))
        targets = entry.get("items")
        if not isinstance(targets, list) or not targets or not all(text(t) for t in targets):
            problems.append(f"{where}: items must list the checklist IDs this fix closes")
        else:
            for target in targets:
                if (target, entry.get("scope")) not in seen:
                    problems.append(f"{where}: {target}@{entry.get('scope')} is not an assessed item")
        if not text(entry.get("fix")):
            problems.append(f"{where}: fix must say what changes")
        if entry.get("mechanism") not in MECHANISMS:
            problems.append(f"{where}: mechanism must be one of {', '.join(MECHANISMS)}")
        for flag in ("reversible", "shared"):
            if not isinstance(entry.get(flag), bool):
                problems.append(f"{where}: {flag} must be true or false")
        state = entry.get("state")
        if state not in STATES:
            problems.append(f"{where}: state must be one of {', '.join(STATES)}")
        if state == "done" and not text(entry.get("proof")):
            problems.append(f"{where}: a done fix needs proof, such as the pass, fail and pass output")
        if state in ("deferred", "dropped") and not text(entry.get("reason")):
            problems.append(f"{where}: a {state} fix needs a reason")
        gated = entry.get("shared") is True or entry.get("reversible") is False
        if gated and state == "done" and not text(entry.get("approval")):
            problems.append(f"{where}: a shared or irreversible fix needs the owner's approval recorded before it is done")
        for target in targets if isinstance(targets, list) and all(text(t) for t in targets) else []:
            gaps.discard((target, entry.get("scope")))
    if plan and gaps:
        listed = ", ".join(f"{i}@{s}" for i, s in sorted(gaps))
        problems.append(f"plan leaves gaps without a fix, deferral or drop: {listed}")
    return problems


def statuses(data):
    items = data.get("items") if isinstance(data, dict) else None
    return {(i.get("id"), i.get("scope")): i.get("status") for i in items or [] if isinstance(i, dict)}


def diff(old, new):
    before, after = statuses(old), statuses(new)
    groups = {"regressed": [], "improved": [], "changed": [], "added": [], "removed": []}
    for key in sorted(set(before) | set(after)):
        label = f"{key[0]}@{key[1]}"
        if key not in before:
            groups["added"].append(f"{label}: {after[key]}")
        elif key not in after:
            groups["removed"].append(f"{label}: was {before[key]}")
        elif before[key] != after[key]:
            line = f"{label}: {before[key]} -> {after[key]}"
            delta = RANK.get(after[key], 0) - RANK.get(before[key], 0)
            groups["regressed" if delta < 0 else "improved" if delta > 0 else "changed"].append(line)
    return groups


def main(argv):
    if len(argv) >= 1 and argv[0] == "items":
        print("\n".join(checklist_ids()))
        return 0
    if len(argv) == 2 and argv[0] == "validate":
        data = None
        try:
            data = load(argv[1])
            problems = validate(data, set(checklist_ids()))
        except (OSError, ValueError) as error:
            problems = [f"cannot read {argv[1]}: {error}"]
        for problem in problems:
            print(f"✗ {problem}")
        if not problems:
            counts = {}
            for (_, scope), status in statuses(data).items():
                counts.setdefault(scope, {}).setdefault(status, 0)
                counts[scope][status] += 1
            summary = "; ".join(f"{scope}: " + ", ".join(f"{n[s]} {s}" for s in STATUSES if s in n)
                                for scope, n in counts.items())
            print(f"✓ {argv[1]} is a valid readiness record ({summary})")
        return 1 if problems else 0
    if len(argv) == 3 and argv[0] == "diff":
        try:
            old, new = load(argv[1]), load(argv[2])
        except (OSError, ValueError) as error:
            print(f"✗ cannot read a record: {error}")
            return 1
        groups = diff(old, new)
        revision = lambda r: r.get("revision") if isinstance(r, dict) else None
        print(f"revision {revision(old)} -> {revision(new)}")
        for name, lines in groups.items():
            for line in lines:
                print(f"{name}: {line}")
        if not any(groups.values()):
            print("no item changed status")
        return 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
