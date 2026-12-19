"""The outcome breakdown in plan.json: what the rest of the goal needs, tied to the criteria it serves.

Each entry of plan.outcomes is one outcome, numbered O1, O2, ... in order. Its `tasks` are the plan's tasks that
deliver it, ordered by their own dependsOn; its `after` names what its design waits on while it has no tasks yet.
From these and the run's state, `evaluate` says where each outcome stands (done, current, upcoming or remaining),
what blocks it, and what the lead must plan now. run.py reads it; nothing here writes."""

import re

FIELD = "outcomes"
KEYS = ("outcome", "criteria", "tasks", "after")
DECISION = re.compile(r"D[1-9][0-9]*")
PROGRESS = "task:"  # prefix of a task's progress in the decision review's inputs
PLAN_IT = ("Design it now, while workers run: split it into tasks in plan.json, order them with dependsOn, list them "
           "in its tasks and sync. If its design truly waits on a decision or a task, name that in its after.")


def items(plan):
    return [{"id": f"O{i}", **item} for i, item in enumerate(plan.get(FIELD) or [], 1)]


def criteria_ids(plan):
    """The criteria an outcome may serve: R1, R2, ... from acceptanceCriteria and A1, A2, ... from decisionAreas."""
    return ({f"R{i}" for i in range(1, len(plan.get("acceptanceCriteria") or []) + 1)}
            | {f"A{i}" for i in range(1, len(plan.get("decisionAreas") or []) + 1)})


def check(plan):
    """The errors in plan.outcomes, for check_plan. Task names are checked against plan.tasks, decision IDs only
    for their form: the ledger is read when the run is."""
    value = plan.get(FIELD)
    if value is None:
        return []
    if not isinstance(value, list):
        return ["plan.outcomes must be a list"]
    names = {t.get("name") for t in plan.get("tasks") or [] if isinstance(t, dict)}
    known = criteria_ids(plan)
    errors = []
    for index, item in enumerate(value, 1):
        ident = f"plan.outcomes O{index}"
        if not isinstance(item, dict):
            errors.append(f"{ident} must be an object with outcome and criteria")
            continue
        for key in sorted(item.keys() - set(KEYS)):
            errors.append(f"{ident}: {key} is not an outcome field; use {', '.join(KEYS)}")
        if not isinstance(item.get("outcome"), str) or not item["outcome"].strip():
            errors.append(f"{ident}: outcome must say, in a line, what the result will have")
        criteria = item.get("criteria")
        if not isinstance(criteria, list) or not criteria:
            errors.append(f"{ident}: criteria must list the criteria it serves, such as R1 or A2")
        else:
            for ref in criteria:
                if ref not in known:
                    errors.append(f"{ident}: criteria names {ref}, which is no criterion: use R1, R2, ... for "
                                  "acceptanceCriteria and A1, A2, ... for decisionAreas")
        for key in ("tasks", "after"):
            refs = item.get(key, [])
            if not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
                errors.append(f"{ident}: {key} must be a list of names")
                continue
            for ref in refs:
                if ref not in names and not (key == "after" and DECISION.fullmatch(ref)):
                    what = "a task" if key == "tasks" else "a task or a decision ID such as D7"
                    errors.append(f"{ident}: {key} names {ref}, which is not {what}")
        if item.get("tasks") and item.get("after"):
            errors.append(f"{ident}: order planned tasks with their dependsOn; after is for an outcome not yet "
                          "broken into tasks")
    return errors


def references(plan):
    """For each outcome, the tasks and decisions whose change affects it."""
    return {item["id"]: set(item.get("tasks", [])) | set(item.get("after", [])) for item in items(plan)}


def decision_ids(plan):
    return {ref for item in items(plan) for ref in item.get("after", []) if DECISION.fullmatch(ref)}


def progress(run):
    """What the decision review records of each task an outcome names: whether it has passing, integrated
    evidence. A launch is not progress; a pass, an integration or a rework is."""
    names = {name for refs in references(run.plan).values() for name in refs if name in run.tasks}
    return {PROGRESS + name: "cleared" if not run.uncleared(name) else "open" for name in sorted(names)}


def reopened(plan, moved):
    """The criteria of every outcome that names something in moved, a set of task names and decision IDs."""
    return {ref for item in items(plan) if moved.intersection(set(item.get("tasks", [])) | set(item.get("after", [])))
            for ref in item["criteria"]}


def broken_down(plan):
    return {ref for item in items(plan) for ref in item["criteria"]}


def checked(run):
    """The tasks some planned check covers: a verifier's target and everything a final check waits on."""
    out = set()
    for name, task in run.tasks.items():
        if task["type"] != "verifier" or run.superseded(name):
            continue
        for wanted in ([task["verifies"]] if task.get("verifies") else []) + list(task.get("dependsOn") or []):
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
                        faults.append(f"{ident}: after names {ref}, which is not in the decision ledger")
                    elif ref in opened:
                        blockers.append(ref)
                else:
                    blockers += [leaf for leaf in run.uncleared(ref) if leaf not in blockers]
            state = "blocked" if blockers else "unplanned"
            if state == "unplanned":
                actionable.append({"what": f"{ident} ({criteria}) has no tasks and nothing in its way: "
                                           f"{' '.join(item['outcome'].split())}", "do": PLAN_IT})
        if unchecked:
            actionable.append({"what": f"{ident} ({criteria}): no check covers {', '.join(unchecked)}",
                               "do": "Add them to the final check's dependsOn or give them a verifier, then sync, "
                                     "so their result is checked before the goal is accepted."})
        outcomes.append({"id": ident, "outcome": item["outcome"], "criteria": item["criteria"], "horizon": horizon,
                         "state": state, "tasks": tasks, "blockers": blockers, "unchecked": unchecked})
    for fault in faults:
        actionable.append({"what": f"the outcome breakdown is inconsistent: {fault}",
                           "do": "Correct plan.outcomes or the ledger, then sync."})
    return {"outcomes": outcomes, "blockers": {o["id"]: o["blockers"] for o in outcomes if o["blockers"]},
            "actionable": actionable, "fault": "; ".join(faults) or None,
            "acceptsGoal": not faults and all(o["horizon"] == "done" and not o["unchecked"] for o in outcomes)}
