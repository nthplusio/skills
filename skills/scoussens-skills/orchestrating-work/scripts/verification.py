"""What an independent check's pass covers, and advice on when a check is worth running. It reads the run and changes
nothing. A task that waits on a check starts only while its pass is current; the advice never refuses a launch.
references/verification.md explains both."""

from datetime import datetime

import coordination
from goal import EVIDENCE
import quality

BATCH = 5  # unchecked changes that end the wait for a group; a first guess, to be replaced by measured runs

LABELS = dict(zip(EVIDENCE, ("type-check-only", "unit-test-verified", "live-ui-verified")))  # weakest first


def level(run, criterion):
    """The weakest evidence that passes one criterion: what the owner approved for a run criterion, what plan.json
    states for a task's. Where neither says, something must run it, unless the owner asked only for a build throughout."""
    if criterion["scope"] == "run":
        return criterion.get("evidence", "tested")
    if stated := run.tasks.get(criterion["scope"], {}).get("evidence"):
        return stated
    wanted = [level(run, c) for c in quality.active(run.quality, {"run"})] if run.quality else []
    return "built" if wanted and set(wanted) == {"built"} else "tested"


def needs(run, name):
    """{what a check answers for: the weakest evidence that passes it}. A check of part of the run answers for its
    tasks; only one that covers all the work, or is assigned a run criterion by its fit, answers for the run's."""
    task, mine = run.tasks.get(name, {}), covers(run, name)  # sync may have dropped a running check
    if run.quality and (proves := (task.get("fit") or {}).get("proves")):
        return {c["id"]: level(run, c) for c in quality.active(run.quality) if c["id"] in proves}
    out = {n: level(run, {"scope": n}) for n in sorted(mine)
           if n in run.tasks and not coordination.is_monitor(run.tasks[n])}
    live = {n for n, row in run.rows.items() if n in run.tasks and row["type"] != "verifier" and row["status"] != "pruned"
            and not run.superseded(n) and not coordination.is_monitor(run.tasks[n])}
    if run.quality and not task.get("verifies") and live <= mine:
        out.update((c["id"], level(run, c)) for c in quality.active(run.quality, {"run"}))
    return out


def short(needed, label):
    """Of these needs, the ones a verifier's label does not reach, as {label needed: [what needs it]}. No label reaches none."""
    ranks = list(LABELS.values())
    out = {}
    for what, wanted in needed.items():
        if label is None or ranks.index(LABELS[wanted]) > ranks.index(label):
            out.setdefault(LABELS[wanted], []).append(what)
    return out


def said(gaps):
    return "; ".join(f"{', '.join(names)} {'needs' if len(names) == 1 else 'need'} {label}" for label, names in gaps.items())


def covers(run, name):
    """The work a check answers for: the task it verifies and everything its dependsOn stands for, including the work
    covered by any check listed there."""
    found, seen, queue = set(), {name}, [name]
    while queue:
        task = run.tasks.get(queue.pop(), {})
        wanted = ([task["verifies"]] if task.get("verifies") else []) + (task.get("dependsOn") or [])
        for leaf in {leaf for item in wanted for leaf in run.leaves(item) if leaf in run.rows} - seen:
            seen.add(leaf)
            queue.append(leaf) if run.rows[leaf]["type"] == "verifier" else found.add(leaf)
    return found


def groups(run, names):
    return {run.tasks[name]["group"] for name in names if run.tasks.get(name, {}).get("group")}


def landed(row):
    return row["status"] == "handed-off" and row["resultStatus"] == "success" and row["verification"] != "verifier-failed"


def advise(run, name, free, findings=None):
    """Whether to run, hold or skip one check that may launch now, with the first reason that decides it. free is how
    many worker slots are open, whatever the launch budget allows."""
    mine = covers(run, name)
    live = {n: r for n, r in run.rows.items() if n in run.tasks and r["status"] != "pruned" and not run.superseded(n)}
    checks = {n: r for n, r in live.items() if r["type"] == "verifier" and n != name}
    work = {n: r for n, r in live.items() if r["type"] != "verifier" and not coordination.is_monitor(run.tasks[n])}
    group = groups(run, mine)
    members = mine | {n for n in work if run.tasks[n].get("group") in group}
    holds = run.plan_holds()
    held = {**holds["externalHolds"], **holds["leadHolds"]}

    def answer(advice, reason, waits=()):
        return {"check": name, "advice": advice, "reason": reason, "waitsFor": sorted(waits), "covers": sorted(mine)}

    def moving(n, seen=()):
        """Whether this task can finish without another check passing or someone outside acting first."""
        row = live.get(n)
        if row is None or n in seen or row["type"] == "verifier" and row["status"] != "running":
            return False
        if row["status"] == "running" or row["reserved"]:
            return True
        if n in held or run.holds(n) or (row["status"] != "pending" and not run.retry_reason(row)):
            return False
        if row["attempts"] >= run.limit(row):
            return False
        return all(moving(leaf, seen + (n,)) for leaf in run.unmet(row))

    # 1. Is the answer unknown?
    if untouched(run, run.rows[name], members, work):
        dependents = [n for n in live if name in (run.tasks[n].get("dependsOn") or []) and live[n]["status"] == "pending"]
        wider = sorted(n for n, r in checks.items() if run.final(r) and mine < covers(run, n))
        if wider and not dependents:
            return answer("reuse", f"only unrelated work changed since it passed, and {wider[0]} checks the whole later. "
                                   f"Set supersededBy to [\"{wider[0]}\"] on {name} and sync")
        others = [n for n in work if n not in members and moving(n)]
        if others:
            return answer("wait", "only unrelated work changed since it passed; repeat it once, after the last of that "
                                  "work lands", others)

    # 3. Are the known failures fixed in this version? The lead answers 2 and 4, which no record shows.
    if known := dict(unfixed(run, mine, findings or {})):
        return answer("wait", f"no fix in this version is on record for {', '.join(known)}",
                      {fix for fix in known.values() if fix and moving(fix)})

    busy = [n for n, row in checks.items() if (row["status"] == "running" or row["reserved"])
            and (covers(run, n) & mine or groups(run, covers(run, n)) & group)]
    if busy:
        return answer("wait", "a check of the same work is already running; let it finish and use its findings", busy)

    # 5. Is the group complete?
    pending = [n for n in members - mine if moving(n)]
    if not pending:
        return answer("run", "nothing related is still on its way")
    risky = sorted(n for n in mine if run.tasks[n].get("hardToUndo"))
    if risky:
        return answer("run", f"a mistake in {', '.join(risky)} is hard to undo")
    target = run.tasks[name].get("verifies")
    if target and free <= 1 and run.rows[target]["agentId"] in run.holding():
        return answer("run", f"one worker slot is left, and {target}'s worker keeps its own until this check passes")
    blocked = sorted(n for n, row in work.items() if row["status"] == "pending" and n not in held and not run.holds(n)
                     and (unmet := set(run.unmet(row))) and unmet <= {name, target})
    if blocked:
        return answer("run", f"{', '.join(blocked)} can start only after it")
    unchecked = [n for n in members if n in live and landed(live[n]) and run.tasks[n].get("pathsAllowed")
                 and not any(checked(run, v, row, n) for v, row in checks.items())]
    if len(unchecked) >= BATCH:
        return answer("run", f"{len(unchecked)} related changes already wait for a check")
    return answer("wait", "related work is still on its way; merge it and check the group once", pending)


def checked(run, name, row, task):
    """Whether a check's pass covers this task's latest attempt."""
    if row["status"] != "handed-off" or row["resultStatus"] != "success" or task not in covers(run, name):
        return False
    if task == run.tasks[name].get("verifies"):
        return row["verifiedAttempt"] == run.rows[task]["attempts"]
    return task not in run.stale(row)


def current(run, name):
    """Whether a check's pass covers the latest attempt of all the work it lists. Work outside the check never takes
    this away, and neither does a monitor, which produces nothing to check."""
    return all(landed(run.rows[task]) and checked(run, name, run.rows[name], task) for task in covers(run, name)
               if not coordination.is_monitor(run.tasks.get(task)))


def untouched(run, row, members, work):
    """Whether a passed check of merged work lost its pass only to work outside its group."""
    if not run.final(row) or row["status"] != "handed-off" or row["resultStatus"] != "success":
        return False
    late = set(run.stale(row))
    if late & members:
        return False
    if run.quality:
        brief = quality.attempt_brief(run.quality, row)
        if brief.get("criteria") and brief["criteria"] != quality.sha(
                quality.block(run.quality, run.plan, run.ledger, row["name"], brief)):
            return False
    recorder = quality.recorder()
    top = recorder.top_of(run.meta["root"])
    if top is None:
        return bool(late)
    evidence = run.evidence(row)
    if not evidence or evidence["checked"] is None or run.wrong_commit(row):
        return False
    candidate = evidence["candidate"]
    head = recorder.commit_of(top, candidate["ref"])
    if head is None or run.edited_since(top, candidate):
        return False
    changed = recorder.changed_paths(top, run.workspace, candidate["commit"], head)
    # A path no other task owns, such as a lockfile the lead edited, may affect the group.
    ours = [glob for n in members for glob in run.tasks.get(n, {}).get("pathsAllowed") or []]
    theirs = [glob for n in work.keys() - members for glob in run.tasks[n].get("pathsAllowed") or []]
    return changed is not None and bool(late or changed) and all(
        recorder.matches(theirs, path) and not recorder.matches(ours, path) for path in changed)


def unfixed(run, mine, findings):
    """Open defects in the covered work with no fix since the report, each with its fix task or None. Until triage
    names that task, only rework of the one task checked, or of a task the report names, counts as the fix."""
    proofs = {c["id"]: c for c in (run.quality or {}).get("checks", [])}
    for key, item in findings.items():
        report = item["report"]
        if not item["blocks"] or report["severity"] != "defect" or item["state"] in ("wait", "defer"):
            continue
        source, _, number = item["source"].partition("@")
        proof = proofs.get(source, {})
        source = proof.get("verifier", source)
        row = run.rows.get(source)
        about = set(report.get("tasks") or ()) or (covers(run, source) if row and row["type"] == "verifier" else {source})
        if not about & mine:
            continue
        reported = proof.get("at") or next((e["finishedAt"] for e in (row or {}).get("history", [])
                                            if str(e["attempt"]) == number), None)
        if not reported:
            continue
        fix = item["history"][-1].get("task") if item["history"] else None
        repairs = [fix] if fix else about if report.get("tasks") or len(about) == 1 else ()
        if not any(n in run.rows and landed(run.rows[n]) and datetime.fromisoformat(run.rows[n]["finishedAt"])
                   > datetime.fromisoformat(reported) for n in repairs):
            yield key, fix
