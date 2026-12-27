"""Owner limits belong to a goal, independently of the obsolete dispatch setting."""

import json

import directives
import intake
import lifecycle
import persistence
import quality


def legacy_question(meta, attention):
    settings = meta["settings"]
    old = settings["limits"].get("dispatches")
    source = settings.get("sources", {}).get("limits.dispatches", "unknown")
    changes = [e for e in attention if "limits changed" in e["message"] and "dispatches" in e["message"]]
    if not changes and (old is None or source == "default"):
        return None
    return {"run": meta["runId"], "value": old, "source": source, "context": changes,
            "premise": "The recorder no longer limits total starts by default. Was the previous limit or "
                       "increase only a workaround, or does the owner still require a ceiling?"}


def pending_rulings(goal, recorded):
    """An owner can constrain launches before the lead finishes link-ruling and budget."""
    for key, reply in goal.get("pendingReplies", {}).items():
        yield reply["observation"], f"Finish recording the reply to {key}"
    linked = set()
    for key, link in goal.get("rulings", {}).items():
        proof = link["observation"]
        linked.add(proof["id"])
        if key not in recorded:
            yield proof, f"Record launch ruling {key} with budget"
    for event in directives.obligations(goal):
        if event["id"] not in linked:
            yield event["observation"], f"Link and record the launch ruling from {event['source']}"


def current_policy(run, goal):
    """Order before rechecking authority: a disputed original cannot revive an older permission."""
    history = goal.get("launchPolicy", [])
    recorded = {p["decision"]: p for p in history if not p.get("clarify")}
    # Policies from before original observations still have the owner's ledger time.
    times = {key: intake.moment((p.get("observation") or p["ruling"])["at"]) for key, p in recorded.items()}
    pending = {}
    for proof, step in pending_rulings(goal, recorded):
        permission = proof["permission"]
        if permission.get("purpose") == "budget" and permission["scope"] == "goal":
            pending.setdefault(intake.moment(proof["at"]), []).append(step)
    latest = max([*times.values(), *pending], default=None)
    if latest is None:
        if not history:
            return None, None
        return history[0], f"Confirm the former launch limit with the owner once for goal {goal['id']} before relaxing it."

    current = sorted(key for key, at in times.items() if at == latest)
    for key in current:
        policy = recorded[key]
        entry = quality.entry(run.ledger, key)
        if not entry or entry.get("supersededBy") or entry.get("ruling") != policy["ruling"]:
            return policy, f"Reconcile the missing or replaced launch ruling {key} for goal {goal['id']}."
        try:
            authorization(run, key, policy["ceiling"], policy)
        except intake.LeadGap as err:
            return policy, str(err)
        except persistence.Refusal as err:
            return policy, f"Reconcile launch ruling {key} for goal {goal['id']}: {err}"
    if latest in pending:
        return {"scope": goal["id"], "source": "pending", "ceiling": None}, (
            f"{'. '.join(sorted(pending[latest]))} before launching for goal {goal['id']}.")
    if len({recorded[key]["ceiling"] for key in current}) > 1:
        return {"scope": goal["id"], "source": "conflict", "ceiling": None}, (
            f"Launch rulings {', '.join(current)} conflict at the same time for goal {goal['id']}. "
            "Ask the owner for a later ceiling or explicit release.")
    return recorded[current[0]], None


def budget(run):
    goal = getattr(run, "goal", {})
    policy, hold = current_policy(run, goal)
    if policy is None:
        return None
    if policy.get("scope") != goal["id"]:
        raise persistence.Refusal("launch policy has the wrong scope; reconcile the goal's owner ruling")
    runs, faults = persistence.runs_of(persistence.records_of(run.workspace), {goal["id"]})
    if faults:
        raise persistence.Refusal(faults[0])
    used = 0
    pending = set()
    for workspace in runs:
        try:
            state = lifecycle.unpack_releases(json.loads((workspace / "state.json").read_bytes()))
            allocation = lifecycle.Allocation(run.starts, workspace.name, state["run"]["runId"], state["tasks"])
            pending.update(allocation.pending)
            used += len(allocation.past)
            for row in state["tasks"]:
                if row["attempts"] != len(row["history"]):
                    raise ValueError("incomplete history")
                used += row["attempts"]
        except (OSError, ValueError, KeyError, TypeError) as err:
            raise persistence.Refusal(f"cannot verify consumed owner budget at {workspace}: {err}") from err
    reserved = len(pending)
    limit = policy["ceiling"]
    # An exact fit permits an existing reservation, never an additional start.
    remaining = None if limit is None else limit - used - reserved
    reason = hold
    if not hold and remaining is not None and remaining <= 0:
        reason = f"Owner launch ceiling {limit} for goal {goal['id']}: {used} starts and {reserved} reservations."
        if remaining < 0:
            hold = reason
    return {**policy, "used": used, "reserved": reserved, "remaining": 0 if reason else remaining,
            "reason": reason, "reservationHold": hold}


def authorization(run, decision, ceiling, policy=None):
    proof = directives.authority(run, decision, "budget", scope="goal", ceiling=ceiling)
    # Only an explicit null releases the ceiling. A missing field does not.
    permission = proof["permission"]
    if "ceiling" not in permission or type(permission["ceiling"]) is not type(ceiling):
        raise persistence.Refusal("the original must specify an integer launch ceiling or an explicit release")
    if policy is not None and proof != policy.get("observation"):
        raise persistence.Refusal("the original launch authorization changed; confirm a new ruling")
    return proof


def record(run, decision, ceiling):
    if not hasattr(run, "goal"):
        raise persistence.Refusal("import this run into its goal before setting a goal-wide ceiling")
    goal = run.goal
    entry = quality.entry(run.ledger, decision)
    if not entry or entry["status"] != "answered" or entry.get("supersededBy") or not entry.get("ruling"):
        raise persistence.Refusal("cite a current answered owner decision with the explicit ceiling or release")
    if ceiling is not None and ceiling < 0:
        raise persistence.Refusal("the ceiling cannot be negative")
    history = goal.setdefault("launchPolicy", [])
    previous = next((p for p in history if p.get("decision") == decision), None)
    if previous and previous["ceiling"] != ceiling:
        raise persistence.Refusal("a change to this ceiling requires a new ruling")
    proof = authorization(run, decision, ceiling, previous)
    if previous:
        return {"ok": True, "unchanged": True, "launchBudget": budget(run)}
    history.append({"scope": goal["id"], "ceiling": ceiling, "decision": decision, "source": "owner", "observation": proof,
                    "context": entry["question"], "ruling": entry["ruling"], "at": persistence.now()})
    goal["schemaVersion"] = persistence.SCHEMA_VERSION
    goal["revision"] += 1
    records = persistence.records_of(run.workspace)
    updated = budget(run)
    path = persistence.goal_path(records, goal["id"])
    persistence.commit(records, "budget", [(path, persistence.file_sha(path), persistence.encode(goal))])
    persistence.saved(run.workspace)
    return {"ok": True, "launchBudget": updated}
