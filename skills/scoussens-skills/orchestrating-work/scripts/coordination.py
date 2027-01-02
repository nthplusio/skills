"""Pure work evaluation and turn verdict. The recorder supplies one snapshot per run, with observed inputs."""

from datetime import datetime, timedelta
from hashlib import sha256
import json
import shlex


# A new action must have a wake rule. Publication depends on which cards or blocks changed in this run.
WAKES = {
    "uncollected-command": False, "ledger-fault": False, "queue-fault": False, "quality-fault": False,
    "member-fault": False, "publication": None, "freeze": True, "add-checks": True, "restore-checks": True,
    "observe": True, "effect": True, "classify": True, "reconcile": True, "reservation": True,
    "resend": True, "lead-task": True, "stalled-worker": True, "unverified-worker": True,
    "uninspected-worker": True, "stale-worker": True, "unverified-wake": True, "plan-fix": True,
    "follow-up": True, "ruling-follow-up": True, "link-ruling": True, "stale-citation": True, "retained-capacity": True, "close-worker": True, "ask-closure": True,
    "integrate": True, "locate": True, "launch": True, "reuse": True, "plan": True, "reassess": True,
    "review-decisions": True, "present": True, "evidence": True, "report": True, "diagnose": True,
    "finding": True, "legacy-review": True,
    "directive": True, "intake": True, "confirm-reading": True,
}


def digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def is_monitor(task):
    return task and task["name"] == "monitor" and task.get("support") == "verification"


def watch_list(snapshot):
    """A new handle or attempt needs a new acknowledgement, not a new monitor."""
    out = snapshot["view"]
    tasks = snapshot["tasks"]
    monitor = next((row for row in snapshot["running"] if is_monitor(tasks[row["name"]][0])), None)
    children = []
    for row in snapshot["running"]:
        if row is monitor or row["handleTerm"] != "delegate":
            continue
        task = row["name"]
        key = [snapshot["scope"], out["runId"], task, tasks[task][1], row["agentId"], row["since"]]
        children.append({"task": task, "attempt": tasks[task][1], "handle": row["agentId"],
                         "id": digest(key)[:24]})
    host = out.get("lifecycle", {})
    watch = {"lead": out["writer"], "run": out["runId"], "epoch": host.get("epoch"),
             "handle": monitor["agentId"] if monitor else None, "since": monitor["since"] if monitor else None,
             "children": children, "minutes": out["inspecting"]["everyMinutes"] or 15}
    watch["receipt"] = "watch:" + digest(watch)[:24]
    return watch


def monitor_alerts(watch, observations, delivered):
    """One event per assignment. Reconstruct delivered IDs from the destination after a restart."""
    alerts = []
    for child in watch["children"]:
        key = child["id"]
        if key in delivered or key not in observations:
            continue
        seen = observations[key]
        if seen.get("handle") != child["handle"] or seen.get("report") != "absent":
            continue
        state = seen["state"]
        if state == "error":
            reason = "error"
        elif state == "idle":
            reason = "finished without reporting"
        elif state in ("blocked", "unreachable") or (
                state == "working" and seen.get("minutesWithoutProgress", 0) >= watch["minutes"]):
            reason = "stalled"
        else:
            continue
        alerts.append({**child, "reason": reason, "lead": watch["lead"]})
    return alerts


def action(scope, operation, subject, what, do, inputs, *, kind="actionable-work", **fields):
    """Keep the legacy refusal kind; type and subject identify the particular transition within it."""
    wakes = WAKES[operation]
    if wakes is None:
        wakes = fields.pop("relevant")
    key = [scope["goal"], scope["run"], operation, subject]
    return {**scope, "id": digest(key)[:24], "type": operation, "subject": subject, "kind": kind,
            "actor": "lead", "inputDigest": digest(inputs), "what": what, "do": do, "wakes": wakes, **fields}


def rank(actions):
    first = {"effect", "link-ruling", "reconcile", "reservation", "classify", "resend", "unverified-worker",
             "stalled-worker", "uninspected-worker", "stale-worker", "ledger-fault", "quality-fault", "member-fault"}
    repairs = {"add-checks", "restore-checks", "freeze", "publication", "review-decisions", "queue-fault"}
    last = {"launch", "reuse", "report"}

    def priority(item):
        op = item["type"]
        if op == "observe":  # settling a reservation or a worker needs current host facts
            return -1
        if op in first:
            return 0
        if item.get("repairsChecks"):
            return 1
        return 2 if op in repairs else 4 if op in last else 3

    return sorted({item["id"]: item for item in actions}.values(), key=priority)


def completion(out, holding):
    """Proof and worker cleanup are independent. Neither a pause nor a report erases either answer."""
    host = out.get("lifecycle")
    if not host:
        return {}
    retired = out["withdrawn"] or out["delivery"] in ("cancelled", "accepted-with-limits")
    queue = out["decisionQueue"]
    proof = (not retired and out["allPassed"] and out["quality"].get("allCovered") and not queue.get("fault")
             and not queue["reviewRequired"] and not queue["open"] and not queue["disclose"] and not queue["toConfirm"]
             and not queue.get("reconcileCards") and not queue.get("pendingReplies")
             and not out["awaitingDecision"] and not out["toIntegrate"] and not out["unlocated"]
             and not any(item["gatesGoal"] for item in out["obligations"]["followUps"])
             and not host["observationGap"] and not host["discrepancies"] and not host["modelUnverified"]
             and not out["pendingEffects"] and not out.get("directiveGaps") and not out.get("intake")
             and out["planning"]["acceptsGoal"])
    closed = ((out["settled"] or retired) and not out["running"] and not out["reserved"] and not holding
              and not host["counts"]["openWorkers"] and (retired or not host["observationGap"])
              and not host["discrepancies"] and not out["pendingEffects"] and not out["unmatchedWorkers"])
    return {"goalAccepted": bool(proof), "closeout": bool(closed)}


def evaluate(snapshot, now):
    """Derive obligations from current facts. A timer or a hook's permissions never change this list."""
    out, scope = snapshot["view"], snapshot["scope"]
    status = completion(out, snapshot["holding"])
    window = out["inspecting"]["everyMinutes"]
    held = out["externalHolds"]
    actions, gates, notes, workers = [], [], [], []
    steps = snapshot["steps"]

    def need(operation, subject, what, do, inputs=None, **fields):
        if inputs is None:
            inputs = snapshot["tasks"].get(subject, subject)
        actions.append(action(scope, operation, subject, what, do, inputs, **fields))

    for item in out.get("directiveGaps", []):
        if item["waiting"]:
            gates.append({"kind": "external", "what": f"Owner clarification for {item['source']}: {item['step']}",
                          "party": "the owner", "recovery": f"Resolve {item['id']} after the owner clarifies it."})
        else:
            need("directive", item["id"], f"Unverified instruction from {item['source']}", item["step"], item)
    for item in out.get("intake", []):
        if item.get("waiting"):
            gates.append({"kind": "external", "subject": item["id"], "what": item["what"],
                          "party": item["waiting"], "recovery": item["do"]})
        else:
            need("intake", item["id"], item["what"], f"{item['what']}. {item['do']}", item)
    ledger = out["decisions"]
    broken = ledger and ledger["fault"]
    if broken:
        need("ledger-fault", "ledger", "the decision ledger cannot be read",
             f"Repair the decision ledger, which no task may start without: {ledger['fault']}. Once "
             f"`{snapshot['ledgerCheck']}` prints ok, run `{snapshot['next']}` again.")
    quality = out.get("quality") or {}
    issues = quality.get("issues", [])
    for issue in issues:
        scopes = issue["scopes"]
        sources = [quality.get("criteriaDigest"), {name: snapshot["checks"].get(name) for name in scopes}]
        if issue["kind"] == "unreadable":
            need("quality-fault", "quality", "the frozen record cannot be read", issue["message"])
        elif issue["kind"] == "missing-checks":
            need("add-checks", "batch", "new tasks lack observable checks", issue["message"], sources, scopes=scopes)
        elif issue["kind"] == "additive":
            if len(issues) == 1 and not (broken and snapshot["seated"]):
                need("freeze", "batch", issue["message"],
                     f"Freeze the checks for {', '.join(scopes)} together: `{snapshot['freeze']}`. Then run next.",
                     sources, scopes=scopes)
        elif scopes[0] not in out["awaitingDecision"]:
            need("restore-checks", scopes[0], issue["message"],
                 f"Restore the frozen checks for {scopes[0]} and sync. For an intended change, obtain a ruling "
                 "through decision-needed, run quality.py amend, then match plan.json to it and sync.",
                 sources, scopes=scopes, criteria=issue["criteria"])
    obligations = out["obligations"]
    for name, advice in obligations["fixes"].items():
        need("plan-fix", name, f"{name} failed and needs a fix plan", advice)
    pending = {condition for record in obligations["retained"] for condition in record["pending"]}
    referrals = []
    for ident, step in snapshot["unlinked"].items():
        need("link-ruling", ident, f"the owner's ruling {ident} is not linked to this goal", step,
             kind="pending-closure")
    for ident, step in snapshot["unfollowed"].items():
        need("ruling-follow-up", ident, f"nothing on record follows the ruling {ident}", step, kind="owed-follow-up")
    for item in obligations["followUps"]:
        if item["id"] in snapshot["unfollowed"]:
            continue  # the same step, asked once
        tasks = ", ".join(item["tasks"])
        if item["state"] == "actionable":
            proof = item["stage"] == "awaiting-proof"
            why = (f"{', '.join(item['unplanned'])} missing from plan.json" if item["unplanned"] else
                   f"{tasks} finished without settling it")
            need("follow-up", item["id"], f"{item['id']} ({'implemented, awaiting proof' if proof else 'work to do'}) is owed: "
                 f"{why}: {item['what']}", f"Follow-up {item['id']} ({item['what']}): {snapshot['followUps'][item['id']]}",
                 [item["tasks"], item["stage"], item["unplanned"]],
                 kind="owed-follow-up")
        elif item["state"] == "blocked":
            gates.append({"kind": "owner", "what": f"follow-up {item['id']} on {tasks} waits on the owner's answer",
                          "asks": item["asks"]})
        elif item["state"] == "referred" and f"follow-up:{item['id']}" in pending:
            referrals.append({**item, "recovery": snapshot["referrals"][item["id"]]})
            gates.append({"kind": "external", "what": f"{item['id']} waits on {item['party']}: {item['what']}"})
        else:
            notes.append(f"Outstanding follow-up {item['id']} ({item['stage']}, {item['state']}): {item['what']}")
    for item in out["awaitingResend"]:
        need("resend", item["task"], f"{item['task']} needs a corrected handoff",
             steps["resend"][item["task"]])
    reservation_effects = set()
    for item in out["reserved"]:
        reason = out["preflight"][item["task"]]["fresh"]
        if "operation" in reason:
            if reason["kind"] == "pending-effect":
                reservation_effects.add(reason["operation"])
            started = reason["kind"] == "launch-receipt" or reason.get("outcome") == "done"
            what = (f"{item['task']} already started on {reason['handle']}" if started else
                    f"{item['task']} needs reconciliation of {reason['operation']}")
            need("reservation", item["task"], what, reason["message"],
                 [reason["kind"], reason["operation"], reason.get("handle"), reason.get("state"),
                  reason.get("outcome"), reason.get("evidence"), reason.get("blockedBy")])
            continue
        if reason["kind"] != "reserved":
            hold = reason["message"]
            step = "Inspect the reservation and release only after confirming no launch."
            if snapshot["seated"]:
                step = ("Confirm non-delivery on the original handle before release." if item.get("reuse") else
                        "If no brief was sent, adopt any unused acknowledgement worker and release the slot.")
            need("reservation", item["task"], f"{item['task']} remains reserved",
                 f"Hold {item['task']}: {hold.rstrip('.')}. {step}", [item["title"], hold])
            continue
        if snapshot["seated"]:
            target = item.get("reuse") or item["title"]
            need("reservation", item["task"], f"{item['task']} is reserved for {target}",
                 f"Confirm the effective model, effort and report route of {item['task']}'s idle worker, {target}, without "
                 "task work. Observe and run next before dispatch --prepare --collect report, including for --route transfer.",
                 [target, item.get("claim")])
            continue
        need("reservation", item["task"], f"{item['task']} is reserved " +
             (f"for {item['reuse']}" if item.get("reuse") else "with no handle on record"),
             steps["reservation"][item["task"]])
    running = snapshot["running"]
    for row in running:
        if row["handleTerm"] == "lead":
            need("lead-task", row["name"], f"{row['name']} is recorded as your own work",
                 f"Do {row['name']} yourself now and record it with complete; nothing else will.")
    for item in out["stalled"]:
        need("stalled-worker", item["task"], f"{item['task']}: its {item['handleKind']} {item['agentId']} was {item['state']} when "
             f"you inspected it at {item['at']}", steps["stalled-worker"][item["task"]], kind="stalled-worker")

    stalled = {item["task"] for item in out["stalled"]}
    live = [r for r in running if r["handleTerm"] != "lead" and r["name"] not in stalled]
    watch = watch_list(snapshot)
    soonest = None
    for row in live:
        delegate, seen = row["handleTerm"] == "delegate", row["inspected"]
        check = obligations.get("workerChecks", {}).get(row["name"])
        if check:
            need("unverified-worker", row["name"], check["what"], f"{check['what']}. {check['do']}", kind="unverified-worker")
            continue
        age = (now - datetime.fromisoformat(seen["at"])).total_seconds() / 60 if seen else None
        if row["agentId"] == watch["handle"]:
            if not watch["children"]:
                continue
            task = snapshot["tasks"][row["name"]][0]
            if (not delegate or row["gap"] or task.get("model") != out["activeSeats"].get("mechanical")
                    or task.get("seat") not in ("mechanical", "worker_mechanical")):
                need("unverified-worker", row["name"], "the monitor needs the active mechanical seat and a report route",
                     "Check the monitor's effective seat and route. Reconcile the existing monitor before replacement.",
                     kind="unverified-worker")
            elif (not seen or seen["state"] not in ("working", "scheduled") or not 0 <= age < watch["minutes"]
                  or seen.get("note") != watch["receipt"] or out["monitoring"].get("paused")):
                need("unverified-wake", row["name"], "the monitor has not confirmed the current watch list recently",
                     "Check monitoring authority. Send collection.watch to the monitor on change. Confirm its receipt "
                     f"and live state, then inspect --task monitor --state <scheduled|working> --note {watch['receipt']}. "
                     "Use scheduled when it ended its turn with its next check set.",
                     watch, kind="unverified-wake")
            else:
                watch["confirmedAt"] = seen["at"]
            continue
        gap = row["gap"]
        workers.append({"task": row["name"], "agentId": row["agentId"], "handleKind": row["handleKind"],
                        "collect": row["collect"], "completion": row["completion"],
                        "inspected": seen["at"] if seen else None, "minutesSinceSeen": int(age) if seen else None,
                        "reports": gap is None})
        if delegate:
            how = " (inspecting.how names it)" if out["inspecting"]["how"] else ""
            who = f"its {row['handleKind']} {row['agentId']}"
            unseen = int((now - datetime.fromisoformat(row["since"])).total_seconds() / 60) if seen is None else int(age)
            silent = f"Inspect {row['name']}: nothing has shown {who} at work " + (f"for {unseen} minutes." if unseen else "yet.")
            look = (f"Read its state with the harness's own tool{how}, then record what you saw with `{snapshot['inspect']} "
                    f"--task {row['name']} --state <working|idle|blocked|unreachable>`. "
                    "Until then, do not tell the owner it is running.")
            if seen is None:
                need("uninspected-worker", row["name"], f"{row['name']}: nobody has seen {who} at work",
                     f"{silent} {look}", kind="uninspected-worker")
            elif window and age >= window:
                need("stale-worker", row["name"],
                     f"{row['name']}: last seen at work {int(age)} minutes ago, past the {window} minute check",
                     f"{silent} It may have ended its turn without reporting, and then nothing comes. {look}",
                     kind="stale-worker")
            elif window:
                inspected = datetime.fromisoformat(seen["at"])
                soonest = min(soonest, inspected) if soonest else inspected
        if gap:
            need("unverified-wake", row["name"], f"{row['name']}: {gap}",
                 f"Inspect {row['name']}'s {row['handleKind']} {row['agentId']} and recover the original result. "
                 "Use an owner-authorized scheduled check if needed. "
                 "For new assignments use --collect report with a live monitor.", kind="unverified-wake")
    if watch.get("confirmedAt"):
        watched = {child["handle"] for child in watch["children"]}
        for worker in workers:
            if worker["agentId"] in watched:
                worker["monitor"] = watch["handle"]
    deadline = None
    if soonest and window:
        deadline = (soonest + timedelta(minutes=window)).isoformat(timespec="seconds")
    together = sorted(r["name"] for r in live if r["completion"] == "together")
    if len(together) > 1:
        notes.append(f"{', '.join(together)} report together: nothing reaches you until the last has finished.")
    for item in out["overdue"]:
        notes.append(f"{item['task']} has run {item['hours']} hours, past limits.task_hours; check its progress.")

    host = out.get("lifecycle", {})
    if host.get("observationGap"):
        need("observe", "inventory", "the run's workers have not been observed since you entered it",
             "Observe all worker pages for this entry, then reconcile and run next again.")
    recorded = set()
    for receipt in host.get("actions", []):
        if receipt["do"] == "record-close":
            recorded.update(receipt["handles"])
            need("reconcile", receipt["evidence"], f"Already archived: {', '.join(receipt['handles'])}",
                 f"Record the receipt with `{receipt['command']}`. Do not archive again.", receipt["handles"])
    for op in out.get("pendingEffects", []):
        if op in reservation_effects:
            continue
        if snapshot["effects"][op][2] == "archive" and snapshot["effects"][op][1] in recorded:
            continue
        need("effect", op, f"effect {op} has no receipt",
             f"Inspect the actual destination for {op}, reconcile and settle the receipt before any retry.",
             snapshot["effects"][op])
    for handle in out.get("unmatchedWorkers", []):
        need("classify", handle, f"{handle} is not matched to a recorded worker",
             f"Check the origin of {handle}. Classify it or adopt it with evidence before considering closure.")
    for issue in host.get("discrepancies", []):
        if issue["kind"] == "unrecorded-launch" or issue.get("task") in obligations.get("workerChecks", {}):
            continue
        handle = issue["handle"]
        need("reconcile", handle, f"{handle}: {issue['kind']}",
             issue["why"] if issue["kind"] == "detached-launch" else
             f"Inspect {handle} on the host, preserve any result, then reconcile before replacement.", issue["kind"])
    for kept in obligations["retained"]:
        if kept["handle"] in recorded:
            continue
        if kept.get("reconsider"):
            need("retained-capacity", kept["handle"], f"{kept['handle']} is retained until {', '.join(kept['pending'])}",
                 kept["reconsider"], kept["pending"], kind="retained-capacity")
        for condition in kept["pending"]:
            kind, _, ident = condition.partition(":")
            if kind == "decision" and ident in (ledger or {}).get("priority", []):
                gates.append({"kind": "owner", "what": f"{kept['handle']} is kept open until {condition}",
                              "asks": [ident]})
    closing = [item for item in out["toClose"]
               if item["agentId"] not in recorded and item["agentId"] not in snapshot["effectTargets"]]
    tracked = "lifecycle" in out

    def asks_first(item):
        return item["agentId"] in out["closureApprovals"] if tracked else item["askOwner"]

    def ask(items):
        """One question to the owner that covers closing every item."""
        why = [reason for reason, some in (
            ("authority says to ask before you close a worker", any(not item.get("adopted") for item in items)),
            ("the run did not dispatch an adopted agent, so nothing here shows its work is saved",
             any(item.get("adopted") for item in items))) if some]
        held = f" {snapshot['retireHold']}" if tracked and not out["storage"].get("current") else ""
        blocks = " ".join(f"--block {shlex.quote(item['closureBlock'])}" for item in items)
        return (f"Ask the owner, in one decision-needed card, whether you may close "
                f"{', '.join(item['agentId'] for item in items)}: {'; '.join(why)}. Say what each one did "
                f"and where its work is. Use `{blocks}`. Link the ID in plan.decisionIds, sync, review "
                f"and use claim-card before presenting it once.{held}")

    def close(items):
        if tracked:
            return (f"Retain the evidence of {', '.join(item['agentId'] for item in items)}, then `{snapshot['reconcile']}`. "
                    "Batch pending approvals. " +
                    ("For a new archive confirm uniqueEvidence: [] first, then use effect --intend archive, "
                     "--check, observe and --settle. Never infer closure from idle."
                     if out["storage"].get("current") else snapshot["retireHold"]))
        return " ".join(f"Close {item['agentId']} ({item['task'] or 'adopted: ' + str(item['adopted'])}): fetch what "
                        "closing.retain names, close it with the harness's own tool as closing.how says, then "
                        f"`{snapshot['close']} --handle-id {shlex.quote(item['agentId'])}`." for item in items)

    fresh = [item for item in closing if not item.get("retained") and not (asks_first(item) and item["closureAsks"])]
    unasked = [item for item in fresh if asks_first(item)]
    for item in closing:
        handle, first = item["agentId"], asks_first(item)
        if first and item["closureAsks"] and (tracked or not item.get("retained")):
            gates.append({"kind": "owner", "what": f"leave to close {handle}", "asks": item["closureAsks"]})
            continue
        kept = item.get("retained")
        if kept:
            what = (f"{handle} was kept until {', '.join(kept['until'])}, which has cleared" if kept["until"]
                    else f"{handle} finished and is kept open with no condition"
                         + (f" (review: {kept['review']})" if kept.get("review") else ""))
            how = (ask([item]) if first and not item["closureAsks"] else
                   "Wait for the owner's answer before closing it." if first else close([item]))
            need("close-worker", handle, what,
                 f"{what}. Close it, or keep it with `classify --as retained --until "
                 f"task:<name>|decision:<id>|follow-up:<id>` naming what it still waits for. To close it: {how}"
                 + (" A review time wakes nobody." if not kept["until"] else ""),
                 kept["until"], kind="pending-closure")
        elif tracked:
            need("close-worker", handle, f"{handle} finished and is still open",
                 f"{ask(unasked)} Once the owner agrees: {close(unasked)}" if first else
                 close([other for other in fresh if not asks_first(other)]),
                 [first, out["storage"].get("current")], kind="pending-closure")
        elif not first:
            need("close-worker", handle, f"{handle} finished and is still open", close([item]), kind="pending-closure")
    if unasked and not tracked:
        handles = sorted(item["agentId"] for item in unasked)
        need("ask-closure", "batch", f"closing {', '.join(item['agentId'] for item in unasked)} takes the owner's leave",
             ask(unasked), handles, kind="pending-closure")
    for name in out["toIntegrate"]:
        need("integrate", name, f"{name} passed and is not integrated", steps["integrate"][name],
             kind="pending-integration")
    for name in out["unlocated"]:
        need("locate", name, f"{name} passed with no branch outside your checkout",
             f"Find where {name}'s work is: it reported success with no branch outside your checkout. "
             "Bring it over, then integrate it.", kind="pending-integration")
    # A check advised to wait is offered only when nothing else can move the run.
    advice = {item["check"]: item for item in out.get("verification", []) if item["advice"] != "run"}
    postponed = []

    def offer(operation, name, what, do, inputs, **fields):
        if item := advice.get(name):
            do = f"Advice: {item['advice']}, because {item['reason']}. To run it anyway: {do}"
            if item["advice"] == "wait":
                postponed.append((operation, name, what, do, inputs, fields))
                return
        need(operation, name, what, do, inputs, **fields)

    for name in sorted(out["launchable"], key=lambda name: not is_monitor(snapshot["tasks"][name][0])):
        if name not in held:
            offer("launch", name, f"{name} can launch now",
                  steps["launch"][name],
                  [snapshot["tasks"][name], quality.get("criteriaDigest"), out["free"], out.get("activeSeats")])
    candidates = out["ready"] + [item["task"] for item in out["retry"]]
    for name in candidates:
        preflight = out.get("preflight", {}).get(name)
        if not preflight or not preflight["fresh"]:
            continue
        reason = preflight["fresh"]
        kind, why = reason["kind"], reason["message"]
        reuse = [h for h, refusal in preflight["reuse"].items() if refusal is None]
        if reuse:
            offer("reuse", name, f"{name} can reuse {', '.join(reuse)}",
                  f"Give {name} to {reuse[0]} before closing it: "
                  f"reserve `{snapshot['reserve']} --task {name} --reuse {shlex.quote(reuse[0])}` "
                  "and observe the seat again before dispatch --prepare --collect report. Do not launch another.",
                  [snapshot["tasks"][name], quality.get("criteriaDigest"), reuse], handles=reuse)
        elif kind == "still-working":
            need("reconcile", name, f"{name} still has an active worker", why, reason)
        elif kind == "matching-title":
            need("reconcile", name, f"{name}: {why}", f"Inspect the worker titled for {name}, collect any result, then reconcile.")
        elif kind == "inventory" and not host.get("observationGap"):
            need("observe", "inventory", why, "Observe all worker pages and reconcile before reserving.")
        elif kind == "capacity-unknown":
            need("member-fault", "capacity", why, "Recover the unreadable run before allocating a shared slot.")
        elif kind == "seat-balance":
            if any(item.get("subject") == "seats" for item in actions + gates):  # One hold covers the whole run.
                continue
            if "party" in reason:
                gates.append({"kind": "external", "subject": "seats", "what": why, "party": reason["party"],
                              "recovery": "Ask the owner whether to raise the lead's own model. Once the lead has switched, "
                                          "record its actual model in plan.leadModel and sync."})
            else:
                need("diagnose", "seats", "the seats in plan.json hold every new launch",
                     f"{why}. Lower or correct the seats of tasks still to launch in plan.json, then sync. Raising the "
                     "lead's own model is the owner's decision.", why)
        elif kind == "authority":
            if why in snapshot["linking"]:  # the lead's own link-ruling clears it, asked below
                continue
            gates.append({"kind": "external", "what": why, "party": "the owner or host", "recovery": why})
        elif kind in ("environment", "provider") or (kind == "storage" and reason["candidates"]):
            need("reconcile", name, f"{name}: {why}", f"{name}: {why}", reason)
        elif kind in ("worker-fit", "storage"):
            gates.append({"kind": "external", "what": why, "party": "environment owner", "recovery": why})
        elif kind in ("shared-capacity", "launch-budget"):
            shared = kind == "shared-capacity"
            gates.append({"kind": "capacity" if shared else "budget", "subject": name, "condition": f"{name}: {why}",
                          "party": "the leads holding those slots" if shared else "the owner",
                          "recovery": "Run next after a named slot is released." if shared else why})
    for item in out["planning"]["actionable"]:  # design, checks and fixes the breakdown owes, however full the pool
        need("plan", f"{snapshot['plan']}:{item['id']}", item["what"],
             f"{item['what']}. {item['do']}", criteria=item["criteria"])
    for item in out["exhausted"]:
        need("reassess", item["task"], f"{item['task']} needs review after {item['attempts']} attempt(s)",
             f"{steps['reassess'][item['task']]} When determination requires the owner, block "
             f"{snapshot['prefix'] or '<rootSlug>/'}{item['task']}.")
    publication = (ledger or {}).get("publication")
    stale = publication and not publication["ready"]
    queue = out["decisionQueue"]
    active = out.get("delivery", "open") == "open"
    for key, item in snapshot["citations"].items() if active else ():  # a delivered goal rests on nothing now
        need("stale-citation", key, item["why"], item["do"], item["of"], kind="pending-closure")
    cards = ([queue["askNext"]] if queue.get("askNext") else []) + queue.get("disclose", [])
    relevant = False
    if stale:
        relevant = bool(cards or queue.get("changed") or any(snapshot["prefix"] and snapshot["prefix"] + name
                        in publication["pendingBlocks"] for name in snapshot["tasks"]))
        need("publication", "page", "the decision page is not current",
             f"Before showing cards, waiting or ending the turn, use decision-needed: {publication['action']}",
             publication["revision"], kind="pending-closure", relevant=relevant)
    for reply in queue.get("pendingReplies", []):
        proof = reply["observation"]
        need("reconcile", proof["id"], f"finish recording the reply to {reply['decision']}",
             f"Run reply-card again with the original {proof['source']} from {proof['conversation']}. Do not resend.", reply)
    for claim in queue.get("reconcileCards", []):
        receipt = "<host receipt>" if snapshot["reader"] else "<a link or ID of your message, or absent if never sent>"
        need("reconcile", claim["id"], f"check delivery of {claim['decision']} in {claim['destination']}",
             f"Inspect {claim['destination']} before resending. Record delivery or confirmed absence with "
             f"`{snapshot['reconcileCard']} --claim {claim['id']} --receipt {receipt}`.", claim)
    if queue.get("fault") and not broken and not quality.get("fault"):
        need("queue-fault", "decisions", "decision planning is blocked", f"Repair decision planning: {queue['fault']}")
    elif active and queue.get("reviewRequired") and not relevant and not queue.get("unresolvedDirectives"):
        if not issues or any(i["kind"] in ("conflict", "removed") for i in issues) or snapshot["repairAsk"]:
            need("review-decisions", "review", "decision planning needs review",
                 "Before asking or pausing, review the goal and affected rulings, resolve due routes, "
                 "and record every independent choice. Sync edits, then run "
                 f"`{snapshot['reviewDecisions']} --impact <what changed or why nothing remains>` "
                 "with --area ID KIND DETAIL only for decisionQueue.gaps (keep existing coverage), "
                 "--change ID DIGEST ACTION REASON per change "
                 "and --reconsider ID ACTION REASON per affected descendant in decisionQueue.reconsider. "
                 "A later review can take the changes in batches, with the reconsider items no waiting change still affects. "
                 "Run next and ask the next question in this reply.", snapshot["review"],
                 repairsChecks=snapshot["repairAsk"])
    if active and cards and not stale and not queue.get("fault"):
        receipts = "each host receipt" if snapshot["reader"] else "a link or ID of your message as --receipt"
        need("present", cards[0], f"the owner has not seen {', '.join(cards)}",
             f"Claim {', '.join(cards)} with `{snapshot['claimCard']}` before sending `{snapshot['card']}` once. "
             f"After delivery, use reconcile-card with {receipts}.", [cards, snapshot["review"]],
             repairsChecks=snapshot["repairAsk"])
    for item in queue.get("toConfirm", []) if active else []:
        ident = item["id"]
        need("confirm-reading", ident,
             f"the owner has not seen what {ident} holds" if item["holds"] else
             f"{ident} was answered in the owner's own words and has no holds sentence",
             steps["confirm-reading"][ident], item)
    for name, asks in out["awaitingDecision"].items():
        if asks := [ident for ident in asks if ident not in steps["confirm-reading"]]:
            gates.append({"kind": "owner", "what": f"{name} waits on the owner's answer", "asks": asks})
    outstanding = set(queue.get("awaitingReply", [])) - {i for gate in gates for i in gate.get("asks", [])}
    if active and outstanding:
        gates.append({"kind": "owner", "what": "outstanding design choices", "asks": sorted(outstanding)})
    for name, why in out.get("leadHolds", {}).items():
        need("diagnose", name, f"{name} has no outside gate: {why}",
             f"Schedule {name} by removing its hold, or name the outside party or event and release condition "
             "in hold.party and hold.release. Run sync before launching.")
    for name, why in held.items():
        task = snapshot["tasks"][name][0]
        party = "model provider" if task.get("modelHold") else task["hold"]["party"].strip()
        gates.append({"kind": "external", "subject": name, "party": party, "what": f"{name} is held: {why}",
                      "recovery": snapshot["holdRecovery"] if task.get("modelHold") else
                      f"Once confirmed, remove the hold on {name} in plan.json and run sync."})
    for key in quality.get("findingBlockers", []):
        item = quality["findings"][key]
        state = item["state"]
        if state in ("wait", "defer"):
            hold = item["history"][-1]
            gates.append({**scope, "kind": "external", "subject": key, "party": hold["party"],
                          "what": f"{key} waits for {hold['dependency']} from {hold['party']}: {hold['trigger']}",
                          "recovery": f"Review {key} with quality.py triage when {hold['trigger']}."})
            continue
        if state in ("fix", "investigate") and item["history"][-1]["task"] not in quality["completedTasks"]:
            continue  # the ordinary task actions and gates already own this work
        step = "" if quality.get("record") else f"Run `{snapshot['freeze']}` first. "
        need("finding", key, f"{key} needs review: {item['report']['claim']}",
             step + f"Triage {key} with quality.py triage. Resolve only on current independent proof with --addresses {key}.", item)
    if coverage := quality.get("legacyCoverage"):
        gates.append({**scope, **coverage, "kind": "legacy-coverage", "party": "the lead",
                      "recovery": "Before acceptance, obtain independent checks for the uncovered contributions "
                                  "in quality.legacyReviews and record them with quality.py check."})
    for key in quality.get("legacyFailures", []):
        need("legacy-review", key, f"{key} reported a failure that needs triage",
             f"Read {key}'s original handoff and import the defect with quality.py report --source {key}.",
             [quality["legacy"][key], quality["criteriaDigest"]])
    if obligations.get("evidence") and not (issues or broken):
        need("evidence", "checks", "independent evidence is still missing", obligations["evidence"],
             [quality["criteriaDigest"], quality["gaps"], obligations["evidenceCriteria"]], criteria=obligations["evidenceCriteria"])
    if postponed and not (actions or workers):
        for operation, name, what, do, inputs, fields in postponed:
            need(operation, name, what, do, inputs, **fields)
        postponed = []
    notes += [f"{name} is not needed yet: {advice[name]['reason']}." for _, name, *_ in postponed]
    paused = out.get("pause")
    retired = out.get("withdrawn") or out.get("delivery") in ("cancelled", "accepted-with-limits")
    if paused or retired:
        safe = {"observe", "effect", "reconcile", "reservation", "resend", "unverified-worker", "stalled-worker",
                "uninspected-worker", "stale-worker", "unverified-wake", "classify", "ruling-follow-up", "link-ruling"}
        if retired:
            safe.update(("close-worker", "ask-closure"))
        direct = {item["id"] for item in out.get("intake", []) if "source" in item}
        actions = [item for item in actions if item["type"] in safe
                   or (item["type"] == "intake" and item["subject"] in direct)]
        for item in actions:
            if item["type"] in ("stalled-worker", "unverified-worker", "unverified-wake"):
                item["do"] = f"Inspect {item['subject']}, preserve any result and reconcile receipts. Do not restart or launch."
            item["wakes"] = False
        gates = ([paused] if paused else []) + [gate for gate in gates if gate.get("subject") in direct]
        referrals = []
    elif snapshot["spent"] and candidates:
        pending = ", ".join(candidates)
        gates.append({"kind": "budget", "condition": f"{pending} cannot start: the explicit time budget is spent", "party": "the owner",
                      "recovery": "Ask before extending limits.hours, then run sync --refresh-settings."})
    elif not (actions or gates or workers) and not out["settled"]:
        for name in candidates + list(out["waiting"]):
            need("diagnose", name, f"{name} has no recorded path to launch",
                 f"Check the dependencies and capacity for {name}. Correct and sync the plan, record a real hold "
                 "with its party and release condition, or link the blocking owner question.")
    if not (actions or gates or workers or paused or retired) and accepted({**out, **status}) and out["sinceReport"]:
        need("report", "goal", "the run settled and the report does not cover it",
             f"Run `{snapshot['report']}`, and give the owner its summary.", snapshot["tasks"], kind="pending-closure")
    if not (actions or paused or retired):
        if watch["handle"] and not watch["children"]:
            need("lead-task", "monitor", "the monitor has no more children to watch",
                 "Dismiss the monitor, preserve its handoff and record complete before closure.")
        elif snapshot["seated"] and watch["children"] and not watch["handle"]:
            need("unverified-wake", "monitor", "no live monitor covers silent or stalled workers",
                 "Plan one read-only monitor on the mechanical seat and confirm collection.watch, or use an "
                 "owner-authorized scheduled check. A report deadline cannot wake you.", watch, kind="unverified-wake")
    if snapshot.get("faults"):
        actions, blocked = snapshot["suppress"](actions, snapshot["faults"])
        gates.extend(blocked)
    return {**status, "scope": scope, "actions": rank(actions), "gates": gates,
            "heldChecks": [name for operation, name, *_ in postponed if operation == "launch"],
            "collection": {"workers": workers, "watch": watch, "deadline": deadline, "notes": notes, "referrals": referrals,
                           "next": snapshot["next"], "holdRecovery": snapshot["holdRecovery"],
                           "reader": snapshot["reader"]}}


def accepted(out):
    return (out["settled"] and out["allPassed"] and out["acceptance"]["state"] != "not-accepted"
            and out.get("goalAccepted", True) and not out.get("withdrawn")
            and out.get("delivery") not in ("cancelled", "accepted-with-limits"))


def verdict(out, local_commands=(), wake=None, until=None, authorized_by=None, automatic=False):
    """A bounded wait is never a wake. An authorized scheduled check can cover a missing report."""
    collection, gates = out["collection"], out["gates"]
    workers, deadline = collection["workers"], collection["deadline"]
    notes, referrals = list(collection["notes"]), collection["referrals"]
    live = [item["task"] for item in workers]
    held, ledger = out["externalHolds"], out["decisions"]
    covered = set()
    if wake == "wait" and out.get("pause"):
        covered.add("unverified-wake")
    if wake == "schedule":
        covered.add("unverified-wake")
    actions = [action(out["scope"], "uncollected-command", digest(text), text,
                      "Read its result with the harness's own tool for background commands, and keep polling it "
                      "while it is the only active work: nothing wakes you when a local command ends.", text,
                      kind="uncollected-command") for text in local_commands]
    actions += [item for item in out["actions"] if item["type"] not in covered]
    manual = actions
    if automatic:
        actions = [item for item in actions if item["wakes"] and item["run"] == out["scope"]["run"]]
    local = accepted(out)
    wide = out.get("goalWide") or {"accepted": True, "blockers": []}
    finished = local and wide["accepted"] and not gates
    fault = next((g for g in gates if g["kind"] in ("pause", "recorder-fault", "budget")), None)
    if not live:
        fault = fault or next((g for g in gates if g["kind"] == "capacity"), None)

    ret, blocked, owner_gate = None, None, [g for g in gates if g["kind"] == "owner"]
    if actions:
        verdict = "continue"
        step = actions[0]["do"]
    elif fault and not (live and wake == "wait"):
        verdict = "blocked"
        blocked = {key: fault[key] for key in ("condition", "party", "recovery")}
    elif manual:
        verdict = "blocked"
        blocked = {"condition": "the remaining actions require manual entry or another run",
                   "party": "the lead", "recovery": manual[0]["do"]}
    elif live:
        verdict = "awaiting_event"
        names = ", ".join(live)
        if wake == "wait":
            ret = {"mechanism": "wait", "deadline": until,
                   "deadlineMeans": "a local command timeout cannot wake the lead"}
            step = ("Use a bounded wait only for a short local command. Inspect outstanding workers without blocking, "
                    "preserve receipts and rerun stop-check without --wake wait.")
        elif wake == "schedule":
            ret = {"mechanism": "schedule", "deadline": until, "authorizedBy": authorized_by,
                   "deadlineMeans": "the scheduled check the owner asked for fires then; it inspects the workers"}
            step = (f"End your turn once the owner-authorized check is set for {until}; reports from {names} and the "
                    "owner's messages resume you before then.")
        else:
            ret = {"mechanism": "report", "deadline": deadline,
                   "deadlineMeans": ("inspect again by then if nothing has reported; no clock resumes you at that "
                                     "time. A report, monitor alert or owner message resumes you.")}
            step = f"End your turn: a report from {names} resumes you."
            monitors = sorted({item["monitor"] for item in workers if item.get("monitor")})
            if monitors:
                ret["monitors"] = monitors
                step += f" {', '.join(monitors)} will alert you on error, stall or silent completion."
        if owner_gate:
            ret["also"] = "owner"
    elif owner_gate:
        verdict = "awaiting_owner"
        ret = {"mechanism": "owner", "deadline": None,
               "deadlineMeans": "the owner's reply resumes you; none is set"}
        summary = (ledger or {}).get("summary")
        step = ("Give the owner" + (f" the summary line ({summary})" if summary else " the open asks") +
                ", then end your turn. Record each answer in their words with " +
                ("run.py reply-card, or with " if collection["reader"] else "") +
                "decisions.py answer <id> --source owner --where <message> --ruling <their words> and then "
                "run.py link-ruling" + ("." if collection["reader"] else " --purpose design."))
    elif held or referrals or any(g["kind"] == "external" for g in gates):
        if wake == "schedule":
            verdict = "awaiting_event"
            ret = {"mechanism": "schedule", "deadline": until, "authorizedBy": authorized_by,
                   "deadlineMeans": "the scheduled check the owner asked for fires then; ask whether the hold is released"}
            step = f"End your turn once the owner-authorized check is set for {until}."
        elif referrals:
            verdict = "blocked"
            item = referrals[0]
            blocked = {"condition": f"retained for {item['id']}: {item['what']}", "party": item["party"],
                       "recovery": item["recovery"]}
        elif finding := next((g for g in gates if g["kind"] == "external" and g.get("recovery")), None):
            verdict = "blocked"
            blocked = {"condition": finding["what"], "party": finding["party"], "recovery": finding["recovery"]}
        else:
            verdict = "blocked"
            if gate := next((g for g in gates if g["kind"] == "external" and g.get("party")), None):
                blocked = {"condition": gate["what"], "party": gate["party"], "recovery": gate["recovery"]}
            else:
                why = "; ".join([f"{name}: {why}" for name, why in held.items()] +
                                [f"{g['run']}: {g['what']}" for g in gates if g.get("run") and g["kind"] == "external"])
                blocked = {"condition": f"external hold: {why}", "party": "whoever controls the gate",
                           "recovery": collection["holdRecovery"]}
    elif coverage := next((g for g in gates if g["kind"] == "legacy-coverage"), None):
        verdict = "blocked"
        blocked = {"condition": f"{coverage['run']}: {coverage['what']}", "party": coverage["party"],
                   "recovery": coverage["recovery"]}
    elif finished:
        verdict = "complete"
    elif local:
        verdict = "blocked"
        open_runs = [e["workspace"] for e in wide["runs"] if e["state"] not in ("accepted", "withdrawn")]
        blocked = {"condition": "this run is accepted, and the goal is not: " + "; ".join(wide["blockers"]),
                   "party": "you, the lead",
                   "recovery": "Run stop-check on " + (", ".join(open_runs) or "each run of the goal") +
                               " and settle what it lists; the goal is complete only once goalWide is accepted."}
    elif out["settled"] and out["allPassed"] and not out.get("goalAccepted", True):
        verdict = "blocked"
        gaps = len((out.get("quality") or {}).get("gaps") or [])
        blocked = {"condition": f"every task passed, and the goal is not accepted: {gaps} criterion gap(s) in quality, "
                                "or a ledger, inventory or effect that next still reports",
                   "party": "you, the lead",
                   "recovery": f"Run `{collection['next']}`, record independent checks of the uncovered criteria and "
                               "settle what it lists; the goal is complete only once goalAccepted is true."}
    else:
        verdict = "blocked"
        blocked = {"condition": "nothing is running or startable, and the run's checks have not all passed",
                   "party": "you, the lead", "recovery": f"Run `{collection['next']}`, read its notices and replan."}
    if verdict == "blocked":
        step = (f"Tell the owner what blocks the run, who can clear it and how: {blocked['condition']}; "
                f"{blocked['party']}; {blocked['recovery']} Then end your turn.")
    elif verdict == "complete":
        step = "Give the owner the final report; the work is delivered only as far as it says."
        notes.append("A status question, a research handoff or one worker's success does not make a run complete; "
                     "this one is, because its checks passed on the integrated result and the report covers it.")
    if until and not (live or held or referrals):
        notes.append("--wake and --until were ignored: nothing is running or held that a wait or a scheduled check could return on.")
    return {"ok": True, "verdict": verdict, "canEndTurn": verdict != "continue" and not (verdict == "awaiting_event" and wake == "wait"),
            "next": {"action": actions[0]["kind"] if actions else verdict, "do": step},
            "return": ret, "blocked": blocked, "refusals": actions, "gates": gates, "workers": workers,
            "notes": notes, "then": f"Run `{collection['next']}` after each write; the first item of its actions is the next step."}


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    import sys

    parser = argparse.ArgumentParser(description="Claim new monitor alerts from a JSON sweep on stdin.")
    parser.add_argument("--claims", type=Path, required=True, help="private directory shared by this monitor's sweeps")
    claims = parser.parse_args().claims
    try:
        sweep = json.load(sys.stdin)
        alerts = monitor_alerts(sweep["watch"], sweep["observations"], sweep["delivered"])
        claims.mkdir(mode=0o700, parents=True, exist_ok=True)
        send, reconcile = [], []
        for alert in alerts:
            try:
                with (claims / digest(alert["id"])).open("x") as claim:
                    json.dump(alert, claim)
            except FileExistsError:
                reconcile.append(alert["id"])
            else:
                send.append(alert)
        print(json.dumps({"send": send, "reconcile": reconcile}))
    except (KeyError, TypeError, ValueError, AttributeError, OSError) as error:
        sys.exit(f"error: cannot claim alerts for this monitor sweep: {error}")
