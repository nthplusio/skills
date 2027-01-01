"""May this task start now? The one place that decides, for next, reserve, dispatch and effect.

  view = read(run)                               read the shared facts once, other runs' files included
  refusal, terms = view.check(task, stage, ...)  one task at one stage, on a new worker or a named one
  view.sort()                                    every unfinished task by what it waits on, with its checks
  view.batch(last)                               new workers that fit together, from the sorted tasks

A refusal is the first rule that fails: its `kind`, a `message` that says what to do, and details. Without one, `terms`
holds what the launch goes ahead under: title, model, paths, brief and any claim or receipt. A check changes nothing in
the view, so asking again, or in another order, gives the same answer. A writer opens its own view under the lock.

lifecycle.py says what the host showed, planning.py ranks the seats and launch_policy.py holds the owner's ceiling.
run.py records the outcome and words the lead's next step."""

import re
import shlex
from fnmatch import fnmatchcase
from functools import lru_cache

import binding
import directives
import intake
import launch_policy
import lifecycle
import persistence
import planning
import quality
import resources

CLI = binding.invocation()["run"]


# --------------------------------------------------------------------------
# Paths two tasks may both write
# --------------------------------------------------------------------------

def segments(glob):
    """A glob as path segments for the overlap test: `./`, a leading `/` and doubled slashes dropped,
    letters folded to one case so a case-insensitive disk is covered, and any segment holding `**`
    taken as `**`, which spans zero or more segments."""
    glob = glob.strip().replace("\\", "/").lower()
    return tuple("**" if "**" in part else part for part in glob.split("/") if part and part != ".")


@lru_cache(maxsize=None)
def names_overlap(a, b):
    """Whether one file name can match both segment globs, where `*` is any run and `?` one character."""
    if not a and not b:
        return True
    if a[:1] == "*":
        return names_overlap(a[1:], b) or (bool(b) and names_overlap(a, b[1:]))
    if b[:1] == "*":
        return names_overlap(a, b[1:]) or (bool(a) and names_overlap(a[1:], b))
    if not a or not b:
        return False
    return (a[0] == b[0] or "?" in (a[0], b[0])) and names_overlap(a[1:], b[1:])


@lru_cache(maxsize=None)
def globs_overlap(a, b):
    """Whether one path can match both globs, given as segments."""
    if not a and not b:
        return True
    if a[:1] == ("**",):
        return globs_overlap(a[1:], b) or (bool(b) and globs_overlap(a, b[1:]))
    if b[:1] == ("**",):
        return globs_overlap(a, b[1:]) or (bool(a) and globs_overlap(a[1:], b))
    if not a or not b:
        return False
    return names_overlap(a[0], b[0]) and globs_overlap(a[1:], b[1:])


@lru_cache(maxsize=None)
def glob_covers(outer, inner):
    """Whether every path inner matches, outer matches too. It may answer no for a pair that is, which
    only keeps a clash it could have cleared."""
    if not outer and not inner:
        return True
    if outer[:1] == ("**",):
        return glob_covers(outer[1:], inner) or (bool(inner) and glob_covers(outer, inner[1:]))
    if not outer or not inner or inner[0] == "**":
        return False
    first, part = outer[0], inner[0]
    fits = first == part or first == "*" or ("*" not in part and "?" not in part and fnmatchcase(part, first))
    return fits and glob_covers(outer[1:], inner[1:])


def path_clash(mine, theirs):
    """The glob of `mine` that may write a path `theirs` may write too, or None. Each is (pathsAllowed,
    pathsForbidden); a shared area that either side forbids is not a clash."""
    forbidden = [segments(glob) for glob in mine[1] + theirs[1]]
    for glob in mine[0]:
        a = segments(glob)
        for other in theirs[0]:
            b = segments(other)
            if globs_overlap(a, b) and not any(glob_covers(f, a) or glob_covers(f, b) for f in forbidden):
                return glob
    return None


# --------------------------------------------------------------------------
# The rules, in order
# --------------------------------------------------------------------------

def slots(snapshot, handle=None, row=None, stop=""):
    """Return the batch size or the gate that prevents even one launch. A reservation already
    consumes a slot and a start against an explicit launch ceiling. Reuse saves only the slot."""
    def blocked(kind, message):
        return 0, {"kind": kind, "message": message}

    reserved = row and row["reserved"]
    budget = snapshot.get("launchBudget")
    remaining = budget.get("remaining") if budget else None
    if budget:
        if why := budget["reservationHold" if reserved else "reason"]:
            return blocked("launch-budget", why)
        if reserved and remaining is not None:
            remaining += 1
    limit, pool = snapshot["limits"]["concurrent"], snapshot["pool"]
    busy = snapshot["busy"] - int(bool(reserved))
    if busy >= limit:
        return blocked("concurrent", f"{limit} tasks are already running or reserved, the configured limit; "
                       f"{stop}run next first")
    if snapshot["inventory"] and pool["unreadable"]:
        return blocked("capacity-unknown", "cannot confirm capacity; restore unreadable runs before launching")
    holding = [h for h in snapshot["holding"] if h != handle]
    elsewhere = snapshot["elsewhere"]
    free = limit - busy - len(holding) - elsewhere
    if free <= 0 and elsewhere:
        others = ", ".join(f"{where} ({n})" for where, n in pool["byRun"].items() if where != snapshot["here"] and n)
        return blocked("shared-capacity", f"runs under this root share one pool of {limit} worker slots, and other "
                       f"runs hold {elsewhere} of them ({others}) besides this run's {busy + len(holding)}; "
                       f"{stop}close finished workers there, or wait for their tasks to finish")
    if free <= 0:
        name = row["name"] if row else "this task"
        return blocked("open-workers", f"the run may have {limit} workers open at once: {busy} task(s) are running "
                       f"or reserved, and {', '.join(holding)} finished and is still open, which holds a slot; {stop}"
                       "close each agent next lists under toClose and record it with close, or, to give "
                       f"{name} to one of them, reserve it with --reuse <that handle>")
    if snapshot["hoursLeft"] == 0:
        return blocked("hours", f"the run has used its {snapshot['limits']['hours']}-hour budget; {stop}ask the "
                       "owner before raising limits.hours and running sync --refresh-settings")
    return (min(free, remaining) if remaining is not None else free), None


def barrier(snapshot, name, reserved, handle=None, effect=None):
    """Both reconciliation and preflight must distinguish accounting from permission to start."""
    state = snapshot["reservations"][name] if reserved else None
    gate = state and state["gate"]
    for op in snapshot["operations"]:
        if op["status"] not in ("uncertain", "intended") or op["target"] not in (name, snapshot["runId"], handle):
            continue
        if gate and op["action"] == "launch" and op["target"] == name:
            pending = {"kind": "pending-effect", "operation": op["id"]}
            if not op.get("checkedAt"):
                return {**pending, "outcome": "failed", "evidence": "unchecked",
                        "message": f"Settle unchecked intent {op['id']} as failed, then reconcile {name}. Do not launch again."}
            if evidence := state.get("absent"):
                return {**pending, "outcome": "absent", "evidence": evidence,
                        "message": f"Run effect --settle {op['id']} --outcome absent --evidence {evidence} for "
                                   f"`{op['title']}`. Reconcile the earlier worker. Do not launch again."}
            if proof := state.get("settlement"):
                return {**pending, "outcome": "done", "evidence": proof["observation"], "handle": proof["handle"],
                        "message": f"Run effect --settle {op['id']} --outcome done --evidence {proof['observation']}, "
                                   f"then reconcile {proof['handle']}. Do not launch again."}
            if gate["kind"] == "launch-receipt":
                return {**pending, "message": f"Observe all workers for this entry and reconcile `{op['title']}` "
                                             f"before settling {op['id']}. Do not launch again."}
            return {**pending, "message": f"Before settling {op['id']}: {gate['message']}"}
        if op["id"] != effect:
            return {"kind": "pending-effect", "operation": op["id"],
                    "message": f"resolve the outstanding effect on {name} before launching: "
                               f"reconcile {op['id']} against the host"}
    if gate:
        return gate
    if active := snapshot.get("stillWorking", {}).get(name):
        return {"kind": "still-working", "handle": active, "message": f"{active} still works on {name}. "
                "Observe that handle inactive before retrying. Do not send work or launch again."}
    if snapshot["ended"]:
        return {"kind": "ended", "message": "this goal, this run or leadership has ended; no new launch belongs here"}
    if snapshot["pause"]:
        return {"kind": "pause", "message": snapshot["pause"]}
    if reserved:
        if authority := snapshot["authorityHolds"].get(name):
            return {"kind": "authority", "message": authority}
        if hold := (snapshot["launchBudget"] or {}).get("reservationHold"):
            return {"kind": "launch-budget", "message": hold}
    return None


def first_refusal(snapshot, assignment, handle, stage, at):
    """First refusal for this attempt, or None. A launch effect starts a new worker under
    the reserved title. A seated dispatch instead needs that worker to be present."""
    if stage not in ("reserve", "launch", "prepare", "dispatch"):
        raise ValueError(f"unknown launch stage: {stage}")
    dispatch = stage in ("prepare", "dispatch")
    stop = "stop the agent you launched and " if dispatch else ""
    row, task = assignment["row"], assignment["task"]
    name, reserved = row["name"], row["reserved"]
    data = snapshot["inventory"]  # None for plans without seats

    def refuse(kind, message, **details):
        return {"kind": kind, "message": message, **details}

    if reserved and stage == "reserve" and handle is None and snapshot["advice"][name]:
        return snapshot["advice"][name]
    if gate := barrier(snapshot, name, reserved, handle, assignment.get("launchEffect")):
        if data and gate["kind"] in ("unbound", "launch-receipt") and gate["handle"] == handle:
            binding = reserved.get("assignment", {})
            # A title retired by sync, or never reserved, holds its worker to the terms it was bound with, not to the
            # plan file as a whole: tasks added since must not strand it.
            late = gate["kind"] == "unbound" or "observation" in binding
            if binding:
                claim = {k: v for k, v in (reserved.get("claim") or {}).items() if k != "location"}
                paths = list(quality.recorder().task_paths(task or {}))
                changed = [term for term, differs in (
                    ("plan", not late and binding.get("plan") != assignment["plan"]),
                    ("seat", binding.get("seat") != (task or {}).get("seat")),
                    ("model", binding.get("model") != assignment["model"]),
                    ("proof limits", claim != (task or {}).get("fit", {})),
                    ("paths", binding.get("paths", paths) != paths)) if differs]
                if changed:
                    what = ", ".join(changed) if late else "plan, seat, proof limits"
                    return refuse("assignment", f"restore the original {what} and issued brief for {name}. Do not send "
                                  "work or launch again")
            state = snapshot["reservations"][name]
            if state.get("conflict"):
                return refuse("brief", f"reconcile conflicting inbox copies for {handle}. Do not send work again")
            moved = stage == "reserve" and binding and binding.get("plan") != assignment["plan"]
            if not (inbox := state.get("inbox")) or moved and not inbox.get("says"):
                return refuse("brief", f"retrieve {handle}'s saved brief and observe --inbox {shlex.quote(handle)} FILE "
                              "with a complete listing. Do not send work again")
            if not assignment["issued"]:
                return refuse("brief", f"restore the original full brief terms for {reserved['title']} with digest "
                              f"{inbox['digest']} issued by {gate['startedAt']}. Do not send work again")
            if handle in assignment["excluded"]:
                return refuse("independence", f"{handle} contributed to the work; choose an independent worker")
            if moved:
                if not (assignment["assigned"] and re.fullmatch(assignment["assigned"], inbox["says"])):
                    return refuse("assignment", f"restore the original issued brief for {name}: the current plan would "
                                  "brief it differently, or what it checks has a later attempt. Do not send work or "
                                  "launch again")
                assignment["plan"] = binding["plan"]  # the plan its worker was briefed under
            assignment.update(inbox=inbox, receipt=inbox["receipt"])
        if gate["kind"] == "unbound" and stage == "reserve" and gate["handle"] == handle:
            # Account for the observed worker, never authorize a launch or a message.
            if fit := task.get("fit"):
                if fit["route"] == "push" and not snapshot["push"]:
                    return refuse("worker-fit", "the authorized routes must match the task's fit")
                if snapshot["pool"]["unreadable"]:
                    return refuse("capacity-unknown", "restore unreadable runs before assigning resources")
                claims = [c for key, c in snapshot["claims"].items() if key not in assignment["claimKeys"]]
                if reason := resources.fit(snapshot["environmentFacts"], assignment, claims, snapshot["disposals"]):
                    return reason
            assignment["recovery"] = gate
            return None
        if gate["kind"] == "delivery":
            send, state = reserved["send"], snapshot["reservations"][name]
            if stage == "prepare" and state["state"] == "uncertain":
                return refuse("delivery", f"inspect delivery of {send['id']} on {send['handle']}; never resend an uncertain brief")
            if stage != "dispatch" or send["handle"] != handle:
                return gate
            if state["state"] != "observed" or state["result"] and state["result"] != assignment["evidence"]:
                return refuse("delivery", f"observe delivery of {send['id']} on {handle} with the effective model and effort; "
                              "confirm activity or match --evidence to the new result. A queued switch is not proof")
            if not assignment["issued"]:
                return refuse("brief", f"restore the original full brief terms for {send['id']} on {handle}. Do not resend")
            if handle in assignment["excluded"]:
                return refuse("independence", f"{handle} contributed to the work; choose an independent worker")
            if state.get("inbox"):
                assignment["inbox"] = state["inbox"]
            assignment["receipt"] = state["receipt"]
            return None
        if gate["kind"] == "launch-receipt" and stage == "dispatch" and gate["handle"] == handle:
            if data:
                worker = snapshot["reservations"][name]["worker"]
                fit = task.get("fit")
                if (assignment["route"] not in worker["routes"] or assignment["collect"] not in worker["collect"]
                        or fit and (fit["route"], fit["collect"]) != (assignment["route"], assignment["collect"])):
                    return refuse("worker-fit", "record only the observed seat and routes for the existing assignment")
            assignment["launchReceipt"] = gate
            return None
        return gate
    if data and reserved and stage == "dispatch":
        return refuse("delivery", "use dispatch --prepare before sending work; reconcile the original handle")
    if reserved and stage == "reserve":
        return refuse("reserved", f"{name} was reserved at {reserved['at']} as `{reserved['title']}`; "
                      "record its launch with dispatch, or release it when nothing was launched")
    if reserved and stage == "launch" and (reserved.get("send") or reserved.get("reuse")):
        return refuse("delivery", "reconcile the assigned worker instead of launching another one")
    if task is None:
        return refuse("missing-task", f"{name} is no longer in plan.json; run sync")
    if row["status"] == "running":
        return refuse("running", f"{name} is already running as {row['agentId']}; record its result with complete first")
    if assignment["unread"]:
        return refuse("resend", f"{name}'s handoff could not be read, and its agent can resend it without a launch: "
                      f"{stop}ask it to check the file with `{snapshot['cli']} handoff check <file>` and resend it, "
                      "then record the resend with complete. If its agent is gone, record complete --result error, "
                      "and the task can be run again")
    if assignment["reason"] is None:
        return refuse("passed", f"{name} finished and passed; add a new task for follow-up work")
    if row["attempts"] >= assignment["limit"]:
        return refuse("attempts", f"{name} has used its {assignment['limit']} attempts before review; "
                      "run reassess with evidence and a changed approach")
    if snapshot["qualityFault"]:
        return refuse("quality-fault", "no task starts while the run's frozen criteria cannot be read: "
                      f"{snapshot['qualityFault']}; {stop}then run next")
    if snapshot["drift"]:
        return refuse("quality-drift", "no task starts while plan.json and the frozen criteria disagree: "
                      f"{'; '.join(snapshot['drift'])}; {stop}then run next")
    if snapshot["ledgerFault"]:
        return refuse("ledger-fault", "no task starts while the decision ledger cannot be read, since it may hold "
                      f"this one: {snapshot['ledgerFault']}; {stop}repair it until `{snapshot['checkLedger']}` "
                      "prints ok, then run next")
    if task.get("supersededBy"):
        return refuse("superseded", f"{name} is superseded by {', '.join(task['supersededBy'])} in plan.json "
                      f"and never launches again; {stop}launch a replacement instead")
    if why := assignment["hold"]:
        if task.get("modelHold"):
            return refuse("model-hold", f"{name}: {why}. {snapshot['modelRecovery']}")
        return refuse("plan-hold", f"{name} is on hold in plan.json: {why}; {stop}once the gate clears, "
                      "delete its hold, run sync and then next")
    if asks := assignment["asks"]:
        which = "; ".join(f"{ask['id']} ({' '.join(ask['question'].split())})" for ask in asks)
        ids = [ask["id"] for ask in asks]
        if all(ask.get("toConfirm") for ask in asks):
            return refuse("decision", f"{name} waits on decision {which}, answered in the owner's own words and not "
                          f"yet confirmed; {stop}follow the step next gives for it first", decisions=ids)
        return refuse("decision", f"{name} waits on decision {which}, which the owner has to answer first; "
                      f"{stop}see it with `{snapshot['listDecisions']}`, and once the owner has answered it, run next",
                      decisions=ids)
    if name in snapshot["heldForReview"]:
        return refuse("decision-review", f"{name} depends on a changed decision; {stop}review-decisions before launching")
    if authority := snapshot["authorityHolds"].get(name):
        return refuse("authority", authority)
    held = assignment["integration"]
    unmet = [other for other in assignment["unmet"] if other not in held]
    if unmet:
        return refuse("dependency", f"{name} waits on {', '.join(unmet)}; {stop}run next first", tasks=unmet)
    if held:
        return refuse("integration", f"{name} checks the integrated result, and {', '.join(held)} passed but is not "
                      f"recorded as integrated; {stop.replace(' and ', ', ')}bring each into the result, record it "
                      "with integrate, then dispatch again", tasks=held)
    if hold := assignment["finalHold"]:
        return refuse("final-hold", f"{name} {hold}; {stop}run next first")

    # Receipt recovery above records the original method. Only new work needs a nonblocking route.
    fit = task.get("fit")
    if fit and fit["collect"] == "wait":
        return refuse("worker-fit", "change fit.collect to report and sync before reserving; use --collect report "
                      "for workers, including --route transfer")
    if dispatch and not assignment["lead"] and assignment["collect"] == "wait":
        return refuse("worker-fit", "use --collect report for workers, including --route transfer; --collect wait "
                      "is only for short local commands the lead runs")

    _, gate = slots(snapshot, handle, row, stop)
    if gate:
        return gate

    if handle and handle in snapshot.get("stillWorking", {}).values():
        return refuse("busy-handle", f"{handle} is still working; observe it inactive before reuse")
    if stage == "reserve" and handle and not data and handle not in snapshot["holding"]:
        return refuse("reuse", "reuse requires a known, open, inactive worker with no other reservation")
    if data and not dispatch:
        full, why = lifecycle.complete_view(data, at)
        if not full or not data["epoch"]["id"] or data["epoch"]["needsEntry"]:
            return refuse("inventory", f"resume and observe all workers before reserving: {why or 'entry required'}")
        title = assignment["title"]
        if any(w.get("title") == title for w in full["workers"]):
            return refuse("matching-title", f"the host already shows {title}; reconcile instead of launching again")
        if handle:
            worker, _, _ = lifecycle.latest_view(data, handle, at)
            if (handle not in snapshot["holding"] or not worker or lifecycle.archived_in(worker)
                    or worker.get("state") != "idle"):
                return refuse("reuse", "reuse requires a known, open, inactive worker with no other reservation")
    if dispatch:
        if data and not reserved:
            return refuse("reservation-required", "reserve this attempt before launching it")
        if handle in snapshot["siblings"]:
            return refuse("sibling-handle", "another run owns this handle")
        if handle in snapshot["bound"] and (not reserved or reserved.get("reuse") != handle):
            return refuse("busy-handle", f"record the confirmed launch on {handle} before reassigning it")
        if handle in snapshot["closed"]:
            return refuse("closed", f"{handle} is recorded as closed, so it cannot work on {name}; stop the agent "
                          "you launched if that handle is not new, and record the handle of an open agent")
        if not assignment["lead"] and handle in snapshot["running"]:
            return refuse("busy-handle", f"{handle} is already recorded for running task {snapshot['running'][handle]}, "
                          f"and one agent works on one task; pass the handle of the agent you launched for {name}")
    for other, glob, shared in assignment["conflicts"]:
        if shared:
            return refuse("path-conflict", f"{name} may write {glob}, which running task {other} also owns, in the "
                          f"same checkout; {stop}run them one after the other or narrow pathsAllowed", task=other)
    if dispatch and reserved:
        reuse = reserved.get("reuse")
        if reuse and reuse != handle:
            return refuse("wrong-handle", f"reserved for {reuse}; reconcile that handle before launching another")
        if data and not reuse and handle in snapshot["holding"]:
            return refuse("reuse-required", "reserve with --reuse before sending another assignment to this worker")
    if data:
        full, why = lifecycle.complete_view(data, at)
        if not full or data["epoch"]["needsEntry"] or (
                dispatch and lifecycle.moment(full["at"]) < lifecycle.moment(reserved["at"])):
            return refuse("inventory", f"refresh all workers and environments after reserving: {why or 'stale inventory'}")
        profile = snapshot["profile"]
        # A later worker listing may omit provider data. It cannot clear a reported limit.
        last = max((o for o in reversed(data["observations"]) if profile in o.get("profiles", {})),
                   key=lambda o: lifecycle.moment(o["at"]), default=None)
        if last and last["profiles"][profile]["state"] == "limited":
            return refuse("provider", f"record the observed {profile} usage limit with sync --model-event before sending")
        if handle:
            worker, obs, why = lifecycle.latest_view(data, handle, at, since=reserved["at"] if dispatch else None)
            if (not worker or not obs["complete"] or worker.get("state") != "idle" or worker.get("archived") is not False
                    or handle in snapshot["retained"] or handle == snapshot["writer"]):
                return refuse("reuse", f"confirm an idle, unarchived and available worker: {why or handle}")
            if dispatch and not reuse and [w["handle"] for w in full["workers"] if w.get("title") == reserved["title"]] != [handle]:
                return refuse("matching-title", "observe exactly one new worker with the reserved title")
            if lifecycle.full_model(worker) != assignment["model"]:
                return refuse("model", f"confirm {assignment['model']} on {handle} before sending work; "
                              "a queued switch is not proof. Use only an authorized acknowledgement or another worker")
            if handle in assignment["excluded"]:
                return refuse("independence", f"{handle} contributed to the work; choose an independent worker")
            env = worker.get("environment")
            if fit:
                if env != fit["environment"]:
                    return refuse("worker-fit", "observe the worker in the required environment")
            elif worker.get("scarce") or full.get("environments", {}).get(env, {}).get("scarce"):
                return refuse("worker-fit", "reserve scarce environments only for tasks that explicitly need them")
            routes = {"transfer", "shared"} | ({"push"} if snapshot["push"] else set())
            collection = {"report", "check"}
            if fit:
                routes, collection = {fit["route"]}, {fit["collect"]}
            if dispatch:
                routes, collection = {assignment["route"]}, {assignment["collect"]}
                assignment["observation"] = obs["id"]
            if not routes.intersection(worker.get("routes") or []) or not collection.intersection(worker.get("collect") or []):
                return refuse("worker-fit", "confirm the input and collection routes on the worker")
        if fit and (fit["route"] == "push" and not snapshot["push"] or dispatch and
                    (fit["route"], fit["collect"]) != (assignment["route"], assignment["collect"])):
            return refuse("worker-fit", "the authorized routes must match the task's fit")
        if stage == "prepare":
            original = reserved.get("assignment", {})
            criteria = original.get("criteria") or assignment["issued"].get("criteria")
            if criteria and criteria != assignment["criteria"]:
                return refuse("brief", "criteria or rulings changed; confirm non-delivery and release before rebriefing")
            if not assignment["brief"] or original.get("brief") and original["brief"] != assignment["brief"]:
                return refuse("brief", "recover the current issued brief for this reservation before sending")
        if fit:
            claims = [c for key, c in snapshot["claims"].items() if key not in assignment["claimKeys"]]
            if reason := resources.fit(full, assignment, claims, snapshot["disposals"]):
                return reason
    if not dispatch and not reserved and snapshot["seatFaults"]:  # A dispatch records work that already started.
        return refuse("seat-balance", "no new work starts until the run's seats pass their check: "
                      + "; ".join(snapshot["seatFaults"]), **({"party": "the owner"} if snapshot["seatsStuck"] else {}))
    return None


def wrong_worker(run, recorder, name, kind, handle):
    """Why this agent may not take the task, or None: what the lead does itself, or runs on its own model."""
    task = run.tasks[name]
    lead = kind["term"] == "lead"
    if lead and task["type"] != "worker":
        return (f"{name} is a {task['type']}, and --handle-kind lead records only a worker task the "
                "lead does itself: a verifier is an independent check and a subplanner is another "
                "lead. Launch an agent for it and record that agent's kind")
    if recorder.on_lead_model(kind) and recorder.lead_bound(task) and task.get("agent") != ("lead" if lead else "helper"):
        what = "is a second-level lead" if task["type"] == "subplanner" else "changes files"
        who = "you" if lead else f"a {kind['native']}"
        return (f"{name} {what}, and {who} would run it on the lead's own model, the run's most "
                f"expensive seat; stop the agent you launched, then launch a kind that can be given its "
                f"seat {task['model']}, or, when running it on the lead's model is your choice, set "
                f"\"agent\": \"{'lead' if lead else 'helper'}\" on {name} in "
                "plan.json and run sync")
    if lead and handle != run.meta["writer"]:
        return (f"--handle-kind lead records work the lead does itself, so --handle-id must be the "
                f"run's writer, {run.meta['writer']}; for an agent you launched, pass its own kind")
    return None


# --------------------------------------------------------------------------
# The view
# --------------------------------------------------------------------------

def read(run, data=None, queue=None):
    """A view of the run as it is now. data and queue are its lifecycle records and decision queue, when the caller
    has read them already."""
    recorder = quality.recorder()
    try:
        return View(run, recorder, data or lifecycle.load(run.workspace), queue or run.decision_queue())
    except recorder.Refusal as err:
        raise persistence.Refusal(str(err)) from err


class View:
    """Besides its methods: free, the workers that may start now, or 0; budget, the owner's launch ceiling; pool, the
    slots runs share; pause, why the owner stopped launches; and for each reserved task, reservations, what the host
    shows of its launch, and advice, the step that settles it."""

    def __init__(self, run, recorder, data, queue):
        self.run, self.recorder, self.data, self.at = run, recorder, data, run.at.isoformat()
        self.assignments = {}
        self.budget = launch_policy.budget(run)
        self.reservations = recorder.reservation_states(run, data)
        self.pause = run.pause and (f"the owner paused this scope in {run.pause['source']}; "
                                    "record its release before launching")
        seated = run.settings.get("seatPlan")
        limits = run.settings["limits"]
        here = str(run.workspace.resolve())
        claims, disposals, paths = {}, [], run.busy()
        self.pool = pool = recorder.shared_capacity(run, limits["concurrent"], claims, disposals, paths)
        # Reconcile also reads an edited plan, which launches nothing until sync has checked its seats.
        errors, warnings, stuck = ([], [], False) if run.plan_edited() else \
            planning.check_seats(run.plan, run.settings, lifecycle, run)
        self.facts = {
            "runId": run.meta["runId"], "operations": data["operations"], "launchBudget": self.budget,
            "stillWorking": run.still_working, "reservations": self.reservations, "inventory": data if seated else None,
            "authorityHolds": directives.design_holds(run) | intake.launch_holds(run, data), "pause": self.pause,
            "ended": run.withdrawn() or getattr(run, "goal", {}).get("status", "open") != "open" or
                     (run.tracks_closeout and run.lead["status"] != "active"),
            "here": here, "pool": pool,
            "environmentFacts": next((o for o in reversed(run.starts.observations) if o.get("environments")), {}),
            "profile": lifecycle.model_profile(run.settings), "writer": run.meta["writer"],
            "claims": claims, "disposals": disposals, "push": (run.may() or {}).get("pushBranches"),
            "retained": {h for h, r in run.retention().items() if r["pending"]},
            "elsewhere": pool["used"] - pool["byRun"].get(here, 0),
            "limits": limits, "hoursLeft": run.hours_left(),
            "seatFaults": errors + warnings if errors else [], "seatsStuck": stuck,
            "busy": len(run.allocation.active.keys() | run.allocation.pending.keys()),
            "holding": run.holding(), "paths": paths,
            "running": {h: name for h, (name, _) in run.allocation.active.items()}, "closed": run.closed_handles(),
            "bound": run.allocation.handles,
            "siblings": set() if pool["unreadable"] else recorder.sibling_handles(run, reserved_only=not seated),
            "qualityFault": run.quality_fault, "drift": quality.drift(run.quality, run.plan) if run.quality else [],
            "ledgerFault": run.ledger_fault, "heldForReview": queue.get("heldForReview", []),
            "cli": CLI, "modelRecovery": recorder.MODEL_RECOVERY,
            "checkLedger": run.decisions_cli("check"), "listDecisions": run.decisions_cli("list", "--status open")}
        self.free, _ = slots(self.facts)
        self.advice = self.facts["advice"] = {}
        for name, slot in run.slots.items():
            self.advice[name] = self._advise(name, slot)

    def check(self, name, stage="reserve", handle=None, *, kind=None, route=None, collect=None, evidence=None,
              effect=None):
        """(the first refusal or None, the terms or None) for one task. Stages, in the order a launch meets them:

        reserve   hold a slot for a new worker, or for the open worker named by handle
        launch    start a new worker under the granted operation named by effect
        prepare   send a seated worker its brief; kind, route and collect say how
        dispatch  record the worker that took the task, with evidence of delivery when it was prepared

        A refusal with no kind rejects how the agent was started, not when."""
        sending = stage in ("prepare", "dispatch")
        if sending:
            if self.run.tasks.get(name, {}).get("support") and kind["term"] != "delegate":
                return {"message": "support requires a delegate running the configured seat"}, None
            if stage == "prepare" and not self.run.settings.get("seatPlan"):
                return {"message": "dispatch --prepare requires a seated assignment"}, None
        refusal, terms = self._attempt(name, stage, handle, kind=kind, route=route, collect=collect,
                                       evidence=evidence, effect=effect)
        if not refusal and sending and (why := wrong_worker(self.run, self.recorder, name, kind, handle)):
            return {"message": why}, None
        return refusal, terms

    def sort(self):
        """Every task with an attempt still to make, under the fields next prints. preflight holds each check: `fresh`
        for a new worker, and `reuse` by the handle of an open one. ready and retry wait on no other work."""
        run = self.run
        out = {"preflight": {}, "ready": [], "retry": [], "waiting": {}, "needsIntegration": {}, "held": {},
               "exhausted": [], "awaitingDecision": {}}
        for name, row in run.rows.items():
            if row["status"] in ("pruned", "running"):
                continue
            assignment = self._assignment(name)
            reason = assignment["reason"]
            if reason is None and name not in run.slots:
                continue
            reuse = set(self.facts["holding"])
            state = self.reservations.get(name)
            if state and state["state"] == "unbound":
                reuse.add(state["gate"]["handle"])
            out["preflight"][name] = {"fresh": self.check(name)[0],
                                      "reuse": {h: self.check(name, handle=h)[0] for h in sorted(reuse)}}
            asks = [ask["id"] for ask in assignment["asks"]]
            if asks:
                out["awaitingDecision"][name] = asks
            if name in run.slots or run.superseded(name):
                continue
            stopped = asks or assignment["hold"]
            hold = assignment["finalHold"]
            if not hold and row["attempts"] >= assignment["limit"]:
                if not stopped:
                    out["exhausted"].append({"task": name, "reason": reason, "attempts": row["attempts"]})
            elif assignment["unmet"]:
                out["waiting"][name] = assignment["unmet"]
                if assignment["integration"]:
                    out["needsIntegration"][name] = assignment["integration"]
            elif stopped:
                continue
            elif hold:
                out["held"][name] = hold
            elif name in self.facts["heldForReview"]:
                out["held"][name] = "Review the changed decision before launching"
            elif row["status"] == "pending":
                out["ready"].append(name)
            else:
                out["retry"].append({"task": name, "reason": reason, "attempt": row["attempts"] + 1,
                                     "of": assignment["limit"], "suggestedModel": run.suggested_model(row)})
        return out

    def batch(self, names):
        """New workers to start together, picked from names in the order given. Each check stands alone, so the batch
        must also fit beside its own earlier picks, which have not yet claimed their paths, storage or slots.
        serialized names the task each one left out for its paths waits on; overlaps, a clash in separate checkouts."""
        launchable, serialized, overlaps = [], {}, {}
        claims = dict(self.facts["claims"])
        for name in names:
            assignment = self._assignment(name)
            clash = assignment["conflicts"]
            owner = next((other for other, _, shared in clash if shared), None) or next(
                (other for other in launchable if path_clash(assignment["paths"], self._assignment(other)["paths"])), None)
            if owner:
                serialized[name] = owner
                continue
            if clash:
                overlaps[name] = clash[0][0]
            if len(launchable) >= self.free:
                continue
            refusal, terms = self._attempt(name, "reserve", facts={**self.facts, "claims": claims})
            if refusal:
                continue
            if "claim" in terms:
                claims[self.run.workspace.name, terms["title"]] = terms["claim"]
            launchable.append(name)
        if self.run.tracks_closeout and not lifecycle.complete_view(self.data, self.at)[0]:
            launchable = []  # An imported run without seats can reserve unobserved, but next does not suggest it.
        return {"launchable": launchable, "serialized": serialized, "overlaps": overlaps}

    def _assignment(self, name, shared=True):
        """What the rules read of one task. shared says whether its worker writes in the lead's checkout."""
        if (name, shared) in self.assignments:
            return self.assignments[name, shared]
        run, facts, recorder = self.run, self.facts, self.recorder
        row, task, slot = run.rows[name], run.tasks.get(name), run.slots.get(name)
        state = self.reservations.get(name, {})
        recording = state.get("state") in ("unbound", "observed")
        binding = slot.get("assignment", {}) if slot else {}
        plan = run.meta["planDigest"]
        if recording and facts["inventory"]:
            issued = binding.get("issued", {}) if slot.get("send") else recorder.inbox_issue(run, row, slot, state)
            original = issued or binding.get("issued", {})
            if (binding.get("plan") != plan and not facts["drift"]
                    and original.get("assignmentDigest") == recorder.assignment_digest(run.plan)):
                plan = original["plan"]
        elif not facts["inventory"] and binding.get("issued"):
            issued = binding["issued"]
        else:
            issued = recorder.issued_brief(run, row)
        legacy = binding.get("brief") if recording and "issued" not in binding else None
        paths = binding["paths"] if recording and "paths" in binding else recorder.task_paths(task or {})
        independent = set((task or {}).get("fit", {}).get("independentOf", []))
        if task and task["type"] == "verifier":
            independent.update([task["verifies"]] if task.get("verifies") else
                               [r["name"] for r in run.rows.values() if r["type"] != "verifier"])
        conflicts = [(other, glob, shared and shares) for other, theirs, shares in facts["paths"]
                     if other != name and (glob := path_clash(paths, theirs))]
        assigned = None
        if recording and facts["inventory"] and task and issued and binding and binding.get("plan") != plan:
            assigned = quality.current_assignment(run, name, issued, state.get("inbox") or {})
        criteria = None
        if issued and task and facts["inventory"] and not recording and not run.ledger_fault:
            criteria = quality.sha(quality.block(run.quality, run.plan, run.ledger, name, issued))
        found = self.assignments[name, shared] = {
            "row": {**row, "reserved": slot}, "task": task,
            "claimKeys": {key for key, (_, bound) in run.allocation.pending.items() if bound is slot},
            "issued": issued, "brief": legacy or issued.get("digest"), "criteria": criteria, "plan": plan,
            "assigned": assigned,
            "title": slot["title"] if slot else lifecycle.launch_title(run.meta["runId"], row),
            "excluded": {e["agentId"] for n in independent if n in run.rows for e in run.rows[n]["history"]}
                        | lifecycle.released_handles([run.rows[n] for n in independent if n in run.rows]),
            "model": run.launch_model(row) if task and facts["inventory"] else None,
            "reason": "not started" if row["status"] == "pending" else run.retry_reason(row),
            "limit": run.limit(row), "unread": run.unread(row), "hold": run.plan_hold(row),
            "asks": run.decision_hold(row), "unmet": run.unmet(row), "integration": run.unintegrated(row),
            "finalHold": run.final_hold(row), "paths": paths, "conflicts": conflicts}
        return found

    def _attempt(self, name, stage, handle=None, *, kind=None, route=None, collect=None, evidence=None, effect=None,
                 facts=None):
        """check, without the rules on who may take the task: the advice on a reservation asks only what is left to do."""
        run, facts, recorder = self.run, facts or self.facts, self.recorder
        # The rules add what they establish to a copy, which becomes the terms.
        terms = {**self._assignment(name, not kind or recorder.shares_checkout(kind, route)), "launchEffect": effect}
        if kind:
            send = run.slots.get(name, {}).get("send", {})
            if kind["term"] != "lead" and collect is None:
                collect = send.get("collect", "report")
            terms.update(lead=kind["term"] == "lead", evidence=(evidence or "").strip(), route=route, collect=collect)
        if refusal := first_refusal(facts, terms, handle, stage, self.at):
            return refusal, None
        if stage == "dispatch" and facts["inventory"]:
            state = self.reservations[name]
            slot = terms["row"]["reserved"]
            inbox = terms.get("inbox")
            planned = {"model": send.get("model", terms["model"])}
            actual = {"model": lifecycle.full_model(state["worker"])}
            if inbox:
                planned["brief"] = send["brief"] if send else terms["issued"]["digest"]
                actual["brief"] = inbox["brief"] if send else inbox["digest"]
            if (not send and (not slot.get("reuse") or slot.get("assignment", {}).get("observation"))
                    and any(e["agentId"] == handle for e in run.adopted)):
                planned["handle"], actual["handle"] = None, handle
            changed = [k for k in planned if planned[k] != actual[k]]
            if changed:
                terms["deviation"] = {"planned": {k: planned[k] for k in changed},
                                      "actual": {k: actual[k] for k in changed}, "receipt": terms["receipt"]}
                if "brief" in changed:
                    if not run.quality or run.ledger_fault:
                        return {"message": "restore the frozen criteria and rulings before recording a corrected brief"}, None
                    terms["deviation"]["inboxReceipt"] = inbox["receipt"]
        if kind and not facts["push"]:
            if route == "push":
                return {"message": "--route push says the agent's starting work reached it on a pushed branch, and this "
                                   "run's authority does not allow pushing branches; confirm the original route or ask "
                                   "the owner"}, None
            if kind["workspace"] == "isolated" and route != "transfer":
                return {"message": f"a {kind['native']} on {run.meta['harness']} works in its own workspace and cannot "
                                   "see unpushed commits, and this run's authority does not allow pushing branches; when "
                                   "the harness's file transfer carried your unpushed work to it, record the launch with "
                                   "--route transfer. Otherwise confirm the route with the owner"}, None
        return None, terms

    def _advise(self, name, slot):
        """The gate on a reserved task, after trying its concrete recovery step just as the writer will."""
        run, data, recorder = self.run, self.facts["inventory"], self.recorder
        state = self.reservations[name]
        if run.plan_edited():
            return {"kind": "reserved", "operation": slot["title"],
                    "message": f"Restore the synced plan and reconcile {name} before changing the assignment."}
        gate = barrier(self.facts, name, slot)
        if gate and gate["kind"] == "delivery" and state["state"] == "unstarted":
            try:
                recorder.release_receipt(run, data, slot, state, state["receipt"])
            except recorder.Refusal as err:
                return {"kind": "reserved", "operation": gate["operation"], "message": f"Hold {name}: {err}. Do not resend."}
            return gate
        if gate and gate["kind"] == "unbound":
            stage, handle = "reserve", gate["handle"]
        elif gate and (gate["kind"] == "launch-receipt" or gate["kind"] == "delivery" and state["state"] == "observed"):
            stage, handle = "dispatch", gate["handle"]
        elif not gate and data and (slot.get("reuse") or state["matches"]):
            stage, handle = "prepare", slot.get("reuse") or state["matches"][0]
        elif not gate and not data:
            stage, handle = "dispatch", slot.get("reuse")
        else:
            return gate
        send = slot.get("send", {})
        fit = run.tasks.get(name, {}).get("fit", {})
        worker = state.get("worker") or {}
        if stage == "prepare":
            worker = lifecycle.latest_view(data, handle, self.at)[0] or {}
        routes = worker.get("routes") or []
        route = send.get("route") or fit.get("route") or next((r for r in ("transfer", "shared", "push") if r in routes), None)
        collect = send.get("collect", fit.get("collect"))
        if gate and gate["kind"] == "launch-receipt" and not collect:
            # Probe recovery against an observed route. The writer still records the original method.
            collect = next(iter(worker.get("collect") or []), None)
        try:
            kind = recorder.agent_kind(run, send.get("kind")) if stage != "reserve" else None
        except recorder.Refusal as err:
            reason, terms = {"message": str(err)}, None
        else:
            reason, terms = self._attempt(name, stage, handle, kind=kind, route=route, collect=collect,
                                          evidence=state.get("result"))
        if reason:
            reason = {"kind": "worker-fit", **reason}
            if not data and not gate and reason["kind"] in ("decision", "plan-hold", "superseded"):
                why = (f"open decision {', '.join(reason['decisions'])} now holds it" if reason.get("decisions")
                       else reason["message"].split(";", 1)[0])
                release = (f"{CLI} release {shlex.quote(str(run.workspace.resolve()))} --writer "
                           f"{shlex.quote(run.meta['writer'])} --seen {run.token} --task {name}")
                return {"kind": "unused", "operation": slot["title"], "blockedBy": reason,
                        "message": f"{name} is reserved, and {why}. Confirm nothing started under `{slot['title']}`, "
                                   f"then run `{release}`."}
            return {"kind": "reserved", "handle": handle, "operation": slot["title"], "blockedBy": reason,
                    "message": f"Hold {name} on {handle or slot['title']}: {reason['message'].rstrip('.')}. Recheck with next."}
        if stage == "prepare":
            return {"kind": "reserved", "handle": handle, "operation": slot["title"], "prepare": True,
                    "message": f"Confirm the idle worker {handle}, then run dispatch --prepare --collect {terms['collect']} "
                               f"for {name} before sending once."}
        if change := terms.get("deviation"):
            flags = "--reason <why the start differed>"
            if "model" in change["planned"]:
                flags += f" --model {shlex.quote(change['actual']['model'])}"
            return {**gate, "flags": flags, "message": f"Record the observed {', '.join(change['planned'])} for {name} "
                    f"on {handle} with dispatch {flags} and the received brief. Do not resend."}
        return gate
