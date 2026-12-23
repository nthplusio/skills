"""Repository-facing plan. Keep host, authority and private evidence in the run workspace."""

from hashlib import sha256
from pathlib import Path
import re

from decisions import LEDGER_NAME, notes_path
import persistence
import planning


def decisions(run):
    ids = set(run.plan.get("decisionIds", [])) | planning.decision_ids(run.plan)
    for route in run.plan.get("decisionRoutes", []):
        ids.update(route["after"])
    quality = run.quality or {}
    ids.update(a["decision"] for a in quality.get("amendments", []) if a.get("decision"))
    for brief in quality.get("briefs", {}).values():
        ids.update(brief.get("decisions", []))
    for check in quality.get("checks", []):
        ids.update(check.get("rulings", {}))
    entries = (run.ledger or {}).get("entries", [])
    blocks = {run.prefix + name for name in run.tasks} if run.prefix else set()
    ids.update(e["id"] for e in entries if blocks.intersection(e["blocks"]))
    replacements = {e["id"]: e["supersededBy"]["by"] for e in entries if e.get("supersededBy")}
    pending = list(ids)
    while pending:
        successor = replacements.get(pending.pop())
        if successor and successor not in ids:
            ids.add(successor)
            pending.append(successor)
    missing = ids - {e["id"] for e in entries}
    if missing:
        raise ValueError("missing ledger decisions: " + ", ".join(sorted(missing)))
    return [e for e in entries if e["id"] in ids]


def line(text):
    return " ".join(text.split()).replace("<", "&lt;")


def render(run, entries):
    plan = run.plan
    lines = [f"# {line(plan.get('summary') or plan['rootSlug'])}", "", line(plan["goal"]), "",
             "## Acceptance criteria", ""]
    lines.extend(f"- {line(c)}" for c in plan.get("acceptanceCriteria", []))
    lines += ["", "## Work", ""]
    for task in plan["tasks"]:
        name = task["name"]
        row = run.rows[name]
        status = "integrated" if run.integrated(row) else row["resultStatus"] or row["status"]
        lines.append(f"- {name} ({status}): {line(task['scopedGoal'])}")
        if task.get("dependsOn"):
            lines.append("  - Depends on: " + ", ".join(task["dependsOn"]))
        lines.extend(f"  - {line(c)}" for c in task.get("acceptance", []))
        if task.get("verify"):
            lines.append("  - Verify: " + line(task["verify"]))
        if run.integrated(row) and row["integration"]["commit"]:
            lines.append("  - Commit: " + row["integration"]["commit"])
    breakdown = planning.evaluate(run)["outcomes"]
    if breakdown:
        lines += ["", "## Outcomes", ""]
        for item in breakdown:
            waits = f" · waits on {', '.join(item['blockers'])}" if item["blockers"] else ""
            work = f" · {', '.join(item['tasks'])}" if item["tasks"] else ""
            lines.append(f"- {item['id']} · {item['horizon']} ({item['state']}) · {', '.join(item['criteria'])} · "
                         f"{line(item['outcome'])}{work}{waits}")
    lines += ["", "## Decisions", ""]
    if entries:
        for e in entries:
            replaced = f" (replaced by {e['supersededBy']['by']})" if e.get('supersededBy') else ""
            lines.append(f"- {e['id']}: {e['status']}{replaced} · {line(e['question'])}")
        ledger = run.ledger_file.relative_to(run.meta["root"]).as_posix()
        lines += ["", f"[Decision ledger](../../{ledger})"]
    else:
        lines.append("- None recorded.")
    queue = run.decision_queue()
    if queue.get("fault"):
        raise ValueError(queue["fault"])
    if queue["areas"]:
        lines += ["", "## Planning coverage", ""]
        for key, topic in queue["areas"].items():
            item = queue["coverage"].get(key)
            status = f"{item['kind']}: {line(item['detail'])}" if item else "review needed"
            lines.append(f"- {key} · {line(topic)} · {status}")
    if plan.get("decisionRoutes"):
        lines += ["", "## Conditional topics", ""]
        for route in plan["decisionRoutes"]:
            lines.append(f"- After {', '.join(route['after'])}: {line(route['topic'])}")
    body = ("\n".join(lines) + "\n").encode()
    return f"<!-- orchestration-plan: {plan['rootSlug']} {sha256(body).hexdigest()} -->\n".encode() + body


def inspect(run, git, write=False, revision="HEAD"):
    root = Path(run.meta["root"])
    slug = run.plan["rootSlug"]
    path = root / "docs" / "plans" / f"{slug}.md"
    result = {"path": str(path.relative_to(root)), "state": "blocked"}
    try:
        if path.resolve() != path or path.is_symlink():
            raise ValueError("the repository plan path must not cross a symlink")
        if run.ledger_fault or run.quality_fault:
            raise ValueError(run.ledger_fault or run.quality_fault)
        current = path.read_bytes() if path.exists() else None
        consolidated = False
        if current is not None:
            header, _, body = current.partition(b"\n")
            consolidated = f"<!-- orchestration-outcome: {slug} -->".encode() in current.splitlines()
            if not consolidated and header != f"<!-- orchestration-plan: {slug} {sha256(body).hexdigest()} -->".encode():
                raise ValueError("preserve the existing plan or human edits; reconcile manually before refreshing")
        entries = decisions(run)
        target = current if consolidated else render(run, entries)
        ids = [e["id"] for e in entries]
        # The owner closed the goal after review. Require that ruling in the ledger
        # without adding it to the plan bytes the verifier already checked.
        if run.limits and run.limits["decision"] not in ids:
            ids.append(run.limits["decision"])
        prior = set(re.findall(rb"^- (D[1-9][0-9]*):", current or b"", re.M))
        if prior - {i.encode() for i in ids} or (consolidated and len(prior) != len(ids)):
            raise ValueError("a decision disappeared; restore the ledger or retain its ID in plan.decisionIds")
        if write and current != target:
            persistence.atomic_write(path, target, backup=False)
            current = path.read_bytes()
        files = [result["path"]]
        if ids:
            files.append(run.ledger_file.relative_to(root).as_posix())
            if run.ledger_file.name != LEDGER_NAME:
                files.append(".nthplusio-skills/config.json")
            for ident in ids:
                note = notes_path(run.ledger_file, ident)
                if note.exists():
                    files.append(note.relative_to(root).as_posix())
        state = "missing" if current is None else "current" if current == target else "stale"
        if consolidated:
            state = "consolidated"
        committed = current == target and all(
            not (root / name).is_symlink() and git(root, "show", f"{revision}:./{name}") ==
            (root / name).read_bytes().decode("utf-8", "surrogateescape")
            for name in files)
        return {**result, "state": state, "files": files, "decisionIds": ids, "committed": committed}
    except (OSError, ValueError) as err:
        return {**result, "reason": str(err)}
