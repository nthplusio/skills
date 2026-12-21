"""The outcome breakdown in plan.json: what the rest of the goal needs, tied to the criteria it serves.

Each entry of plan.outcomes is one outcome, numbered O1, O2, ... in order. Its `tasks` are the plan's tasks that
deliver it, ordered by their own dependsOn; its `after` names what its design waits on while it has no tasks yet.
From these and the run's state, `evaluate` says where each outcome stands (done, current, upcoming or remaining),
what blocks it, and what the lead must plan now. run.py reads it; nothing here writes."""

import hashlib
import json
import re
from collections import Counter

DECISION = re.compile(r"D[1-9][0-9]*")
PROGRESS = "task:"  # prefix of a task's progress in the decision review's inputs
PLAN_IT = ("Design it now, while workers run: split it into tasks in plan.json, order them with dependsOn, list them "
           "in its tasks and sync. If its design truly waits on a decision or a task, name that in its after.")


def items(plan):
    return [{"id": f"O{i}", **item} for i, item in enumerate(plan.get("outcomes", []), 1)]


def assign_keys(meta, plan):
    """Bind labels at sync, never at read time. Match only exact, unique subjects across edits."""
    prior = meta.get("planKeys", {})
    if prior.get("revision") == meta["planDigest"]:
        return
    revision = meta["planDigest"]
    keys = {"revision": revision, "labels": {}, "subjects": {}, "references": {}, "ambiguous": []}
    for prefix, subjects in (("A", plan.get("decisionAreas", [])), ("O", [i["outcome"] for i in items(plan)])):
        previous = {}
        for key, text in prior.get("subjects", {}).items():
            if key.startswith(prefix):
                previous.setdefault(text, []).append(key)
        counts = Counter(subjects)
        for index, text in enumerate(subjects, 1):
            label = f"{prefix}{index}"
            matches = previous.get(text, [])
            if counts[text] == 1 and len(matches) == 1:
                key = matches[0]
            else:
                seed = [meta["runId"], meta["startedAt"], meta["revision"], revision, label]
                key = prefix + "-" + hashlib.sha256(json.dumps(seed).encode()).hexdigest()[:20]
                if counts[text] > 1 or len(matches) > 1:
                    keys["ambiguous"].append(label)
            keys["labels"][label] = key
            keys["subjects"][key] = text
    reopen = set(keys["ambiguous"])
    for item in items(plan):
        keys["references"][keys["labels"][item["id"]]] = [keys["labels"].get(ref, ref) for ref in item["criteria"]]
        if item["id"] in reopen:
            reopen.update(item["criteria"])
    if not prior:
        keys["original"] = {"revision": revision, "labels": dict(keys["labels"]), "references": keys["references"]}
        review = meta.get("decisionReview")
        if review and "coverage" in review:
            review["coverage"] = {keys["labels"].get(k, k): v for k, v in review["coverage"].items()
                                  if k not in reopen and (not k.startswith("A") or k in keys["labels"])}
    else:
        keys["original"] = prior["original"]
    meta["planKeys"] = keys


def check(plan, active_ids=None):
    """The errors in plan.outcomes, for check_plan. Task names are checked against plan.tasks, decision IDs only
    for their form: the ledger is read when the run is."""
    names = {t["name"] for t in plan["tasks"]}
    known = {f"A{i}" for i, _ in enumerate(plan.get("decisionAreas", []), 1)}
    if active_ids is None:
        active_ids = {f"R{i}" for i, _ in enumerate(plan.get("acceptanceCriteria", []), 1)}
    known.update(active_ids)
    errors = []
    for index, item in enumerate(plan.get("outcomes", []), 1):
        ident = f"plan.outcomes O{index}"
        for ref in item["criteria"]:
            if ref not in known:
                errors.append(f"{ident}: {ref} is not active; use a current criterion or decision area from "
                              f"{', '.join(sorted(known)) or 'the amended plan'}")
        for key in ("tasks", "after"):
            for ref in item.get(key, []):
                if ref not in names and not (key == "after" and DECISION.fullmatch(ref)):
                    what = "a task" if key == "tasks" else "a task or a decision ID such as D7"
                    errors.append(f"{ident}: {key} names {ref}, which is not {what}")
        if item.get("tasks") and item.get("after"):
            errors.append(f"{ident}: order planned tasks with their dependsOn; after is for an outcome not yet "
                          "broken into tasks")
    return errors


def decision_ids(plan):
    return {ref for item in items(plan) for ref in item.get("after", []) if DECISION.fullmatch(ref)}


def progress(run, digest):
    """Track results separately from integration, including partial results and each replacement's handoff."""
    names = {name for item in items(run.plan) for name in item.get("tasks", []) + item.get("after", [])
             if name in run.tasks}
    if run.settings.get("seatPlan"):
        names.update(name for name, task in run.tasks.items() if task["type"] != "verifier")
    result = {}
    for name in sorted(names):
        evidence = []
        for leaf in run.leaves(name):
            row = run.rows[leaf]
            if row["finishedAt"]:
                evidence.append((leaf, row["finishedAt"], row["handoffPath"], row["verification"],
                                 run.cleared(leaf), row["integration"]))
        result[PROGRESS + name] = digest(evidence) if evidence else "open"
    return result


def reopened(plan, moved):
    """The criteria of every outcome that names something in moved, a set of task names and decision IDs."""
    return {ref for item in items(plan) if moved.intersection(set(item.get("tasks", [])) | set(item.get("after", [])))
            for ref in item["criteria"]}


def unbroken(plan, areas, coverage):
    """Criteria that share a deliverable and the same decision prerequisites need distinct designs."""
    criteria = {key for key in areas if key.startswith("R")}
    routes = {route["topic"]: route["after"] for route in plan.get("decisionRoutes", [])}
    citations = {}
    for key in criteria.intersection(coverage):
        item = coverage[key]
        if item["kind"] in ("decision", "conditional"):
            ids = [item["detail"]] if item["kind"] == "decision" else routes[item["detail"]]
            citations.setdefault(frozenset(ids), set()).add(key)
    repeated = {key for refs in citations.values() if len(refs) > 1 for key in refs}
    producers = {t["name"] for t in plan["tasks"] if t["type"] != "verifier" and not t.get("support")}
    covered = set()
    designs = {}
    for item in items(plan):
        if producers.intersection(item.get("tasks", [])):
            covered.update(set(item["criteria"]) - repeated)
        elif item.get("tasks"):
            continue
        topic = " ".join(item["outcome"].casefold().split())
        designs.setdefault(topic, set()).update(criteria.intersection(item["criteria"]))
    for refs in designs.values():
        if len(refs) == 1:
            covered.update(refs)
    return sorted(criteria - covered)


def checked(run):
    """The tasks some planned check covers: a verifier's target and everything a final check waits on."""
    out = set()
    for name, task in run.tasks.items():
        if task["type"] != "verifier" or run.superseded(name):
            continue
        targets = [task["verifies"]] if task.get("verifies") else task.get("dependsOn", [])
        for wanted in targets:
            out.update(run.leaves(wanted))
    return out


def task_blockers(run, name):
    """What keeps an unfinished task from starting now: the tasks it waits on and the open asks that hold it.
    Empty when it can start, runs or is reserved."""
    row = run.rows[name]
    if row["status"] == "running" or row["reserved"]:
        return []
    asks = [ask["id"] for ask in run.decision_hold(row)]
    waits = run.unmet(row)
    if asks or waits:
        return waits + asks
    startable = (run.holdable(row) and not run.plan_hold(row) and not run.final_hold(row)
                 and row["attempts"] < run.limit(row))
    return [] if startable else [name]


def evaluate(run):
    entries = {e["id"] for e in (run.ledger or {}).get("entries", [])}
    opened = {ask["id"] for ask in run.asks}
    covered = checked(run)
    outcomes, actionable, faults = [], [], []
    for item in items(run.plan):
        ident, criteria = item["id"], ", ".join(item["criteria"])
        tasks = list(dict.fromkeys(leaf for name in item.get("tasks", []) for leaf in run.leaves(name)))
        blockers, unchecked = [], []
        if tasks:
            state = "planned"
            pending = [name for name in tasks if run.uncleared(name)]
            waits = {name: task_blockers(run, name) for name in pending}
            if not pending:
                horizon = "done"
            elif any(not found for found in waits.values()):
                horizon = "current"
            else:
                horizon = "upcoming"
                blockers = list(dict.fromkeys(ref for found in waits.values() for ref in found))
            unchecked = [name for name in tasks if run.tasks[name]["type"] != "verifier" and name not in covered]
        else:
            horizon = "remaining"
            for ref in item.get("after", []):
                if DECISION.fullmatch(ref):
                    if ref not in entries:
                        fault = f"{ident}: after names {ref}, which is not in the decision ledger"
                        faults.append(fault)
                        blockers.append(ref)
                        actionable.append({"id": f"{ident}:{ref}", "criteria": item["criteria"],
                                           "what": f"the outcome breakdown is inconsistent: {fault}",
                                           "do": "Correct plan.outcomes or the ledger, then sync."})
                    elif ref in opened:
                        blockers.append(ref)
                else:
                    blockers += [leaf for leaf in run.uncleared(ref) if leaf not in blockers]
            state = "blocked" if blockers else "unplanned"
            if state == "unplanned":
                actionable.append({"id": ident, "criteria": item["criteria"],
                                   "what": f"{ident} ({criteria}) has no tasks and nothing in its way: "
                                           f"{' '.join(item['outcome'].split())}", "do": PLAN_IT})
        if unchecked:
            actionable.append({"id": ident, "criteria": item["criteria"],
                               "what": f"{ident} ({criteria}): no check covers {', '.join(unchecked)}",
                               "do": "Add them to the final check's dependsOn or give them a verifier, then sync, "
                                     "so their result is checked before the goal is accepted."})
        key = run.meta.get("planKeys", {}).get("labels", {}).get(ident)
        outcomes.append({"id": ident, "key": key, "outcome": item["outcome"], "criteria": item["criteria"], "horizon": horizon,
                         "state": state, "tasks": tasks, "blockers": blockers, "unchecked": unchecked})
    return {"outcomes": outcomes, "blockers": {o["id"]: o["blockers"] for o in outcomes if o["blockers"]},
            "actionable": actionable, "fault": "; ".join(faults) or None,
            "acceptsGoal": not faults and all(o["horizon"] == "done" and not o["unchecked"] for o in outcomes)}
