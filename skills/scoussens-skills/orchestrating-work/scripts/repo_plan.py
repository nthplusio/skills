"""Repository-facing plan. Keep host, authority and private evidence in the run workspace."""

from hashlib import sha256
from pathlib import Path
import re

from decisions import LEDGER_NAME, delivered, in_force, in_records, notes_path, record_path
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


def sections(text, required):
    parts = re.split(r"^## (.+?) *$", text, flags=re.M)
    doc = {heading: body.strip() for heading, body in zip(parts[1::2], parts[2::2])}
    if len(doc) != len(parts[1::2]) or not all(doc.get(key) for key in required):
        raise ValueError("missing, empty or repeated consolidation section")
    return doc


def result_links(text, marker, heading, entries, ledger, *, cancelled=False):
    """Match the consolidation contract against the generated plan's decision rows, not the whole ledger."""
    text = text.replace("\r\n", "\n")
    if [line for line in text.splitlines() if "<!-- orchestration-" in line] != [marker]:
        raise ValueError("expected one result marker")
    doc = sections(text, (heading, "Criteria and evidence", "Delivery", "Follow-ups", "Decisions"))
    if not entries and doc["Decisions"] == "- None recorded.":
        return set()
    pending = {e["id"]: e for e in entries}
    links = set()
    for row in doc["Decisions"].splitlines():
        if not row.strip() or row == f"[Decision ledger](../../{ledger})":
            continue
        detail, _, summary = row.partition(" · ")
        match = re.fullmatch(r"- (D[1-9][0-9]*): (\w+) (.+)", detail)
        if not match or not summary.strip() or "](" in summary:
            raise ValueError("expected a scoped decision with a disposition and plain-text summary")
        ident, status, disposition = match.groups()
        entry = pending.pop(ident, None)
        if not entry or entry["status"] != status or (
                status == "open" and not (cancelled and doc[heading].startswith("Cancelled:"))):
            raise ValueError("decision differs from the committed scope or ledger")
        if disposition == "local":
            continue
        link = re.fullmatch(r"ADR \[[^\]]+\]\(\.\./((?:adr|decisions)/[^/()\s]+\.md)\)", disposition)
        force = in_force(entry)
        answered = force == "ruling" and (entry.get("ruling") or {}).get("text", "").strip()
        if not link or not (answered or force == "choice" and delivered(entry)):
            raise ValueError("only a current answer or shown standing choice can support a linked ADR")
        links.add(f"docs/{link[1]}")
    if pending or not entries:
        raise ValueError("result must retain the committed plan's decisions")
    return links


def check_adr(text):
    text = text.replace("\r\n", "\n")
    doc = sections(text, ("Context", "Consequences"))
    statuses = re.findall(r"^Status: *(.*)$", text, re.M)
    if "Status" in doc:
        statuses.append(doc["Status"])
    if statuses != ["Accepted"] or not (doc.get("Decision") or doc.get("Choice")):
        raise ValueError("expected an accepted ADR with a decision or choice")


def plan_path(run):
    return f"docs/plans/{run.plan['rootSlug']}.md"


class Records:
    """The plan and the exact companions required for this run's closeout."""

    def __init__(self, run, closing):
        self.root = Path(run.meta["root"])
        self.plan = plan_path(run)
        self.entries = decisions(run)
        self.ids = [e["id"] for e in self.entries]
        # A ruling issued after review can require evidence without adding a row to the reviewed plan.
        if closing and closing not in self.ids:
            self.ids.append(closing)
        self.files = [self.plan]
        self.ledger = None
        self.rulings = set()  # at version 8, the record of each decision here
        self.notes = set()
        if self.ids:
            self.ledger = run.ledger_file.relative_to(self.root).as_posix()
            self.files.append(self.ledger)
            if run.ledger_file.name != LEDGER_NAME:
                self.files.append(".nthplusio-skills/config.json")
            if in_records(run.ledger_file):
                self.rulings = {record_path(run.ledger_file, ident).relative_to(self.root).as_posix() for ident in self.ids}
                self.files.extend(sorted(self.rulings))
            for ident in self.ids:
                note = notes_path(run.ledger_file, ident)
                if note.exists():
                    self.notes.add(note.relative_to(self.root).as_posix())
            self.files.extend(sorted(self.notes))
        self.current = self.read(self.plan) if (self.root / self.plan).exists() else None
        # A plan consolidated before the rename keeps its outcome marker and heading until it is next consolidated.
        lines = (self.current or b"").splitlines()
        self.marker, heading = next(
            ((marker, name) for name in ("Result", "Outcome")
             if (marker := f"<!-- orchestration-{name.lower()}: {run.plan['rootSlug']} -->").encode() in lines), (None, None))
        self.consolidated = self.marker is not None
        self.adrs = set()
        cancelled = getattr(run, "goal", {}).get("status") == "cancelled"
        # A result marker alone still protects a legacy plan from regeneration.
        if self.consolidated and (closing or cancelled or (run.quality or {}).get("checks")):
            self.adrs = result_links(self.current.decode(), self.marker, heading, self.entries, self.ledger,
                                     cancelled=cancelled)
            for name in sorted(self.adrs):
                check_adr(self.read(name).decode())
                self.files.append(name)

    def read(self, name):
        path = self.root / name
        if path.resolve() != path:
            raise ValueError(f"{name} must not cross a symlink")
        return path.read_bytes()


def inspect(run, git, write=False, revision="HEAD"):
    root = Path(run.meta["root"])
    slug = run.plan["rootSlug"]
    path = root / plan_path(run)
    result = {"path": plan_path(run), "state": "blocked"}
    try:
        if path.resolve() != path or path.is_symlink():
            raise ValueError("the repository plan path must not cross a symlink")
        if run.ledger_fault or run.quality_fault:
            raise ValueError(run.ledger_fault or run.quality_fault)
        records = Records(run, run.limits and run.limits["decision"])
        current = records.current
        if current is not None and not records.consolidated:
            header, _, body = current.partition(b"\n")
            if header != f"<!-- orchestration-plan: {slug} {sha256(body).hexdigest()} -->".encode():
                raise ValueError("preserve the existing plan or human edits; reconcile manually before refreshing")
        target = current if records.consolidated else render(run, records.entries)
        prior = set(re.findall(rb"^- (D[1-9][0-9]*):", current or b"", re.M))
        if prior - {i.encode() for i in records.ids} or (records.consolidated and len(prior) != len(records.entries)):
            raise ValueError("a decision disappeared; restore the ledger or retain its ID in plan.decisionIds")
        if write and current != target:
            persistence.atomic_write(path, target, backup=False)
            current = path.read_bytes()
        state = "missing" if current is None else "current" if current == target else "stale"
        if records.consolidated:
            state = "consolidated"
        committed = current == target and all(
            git(root, "show", f"{revision}:./{name}") == records.read(name).decode("utf-8", "surrogateescape")
            for name in records.files)
        return {**result, "state": state, "files": records.files, "decisionIds": records.ids, "committed": committed}
    except (OSError, ValueError) as err:
        return {**result, "reason": str(err)}
