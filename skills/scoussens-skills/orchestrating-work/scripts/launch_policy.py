"""Owner limits belong to a goal, independently of the obsolete dispatch setting."""

import json

import directives
import persistence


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


def budget(run):
    goal = getattr(run, "goal", {})
    history = goal.get("launchPolicy", [])
    if not history:
        return None
    policy = history[-1]
    if policy.get("scope") != goal["id"]:
        raise persistence.Refusal("launch policy has the wrong scope; reconcile the goal's owner ruling")
    runs, faults = persistence.runs_of(persistence.records_of(run.workspace), {goal["id"]})
    if faults:
        raise persistence.Refusal(faults[0])
    used = reserved = 0
    for workspace in runs:
        try:
            tasks = json.loads((workspace / "state.json").read_bytes())["tasks"]
            for row in tasks:
                if row["attempts"] != len(row["history"]):
                    raise ValueError("incomplete history")
                used += row["attempts"]
                reserved += int(bool(row["reserved"]))
        except (OSError, ValueError, KeyError, TypeError) as err:
            raise persistence.Refusal(f"cannot verify consumed owner budget at {workspace}: {err}") from err
    limit = policy["ceiling"]
    hold = None
    entry = next((e for e in (run.ledger or {}).get("entries", []) if e["id"] == policy.get("decision")), None)
    if policy.get("clarify"):
        hold = f"Confirm the former launch limit with the owner once for goal {goal['id']} before relaxing it."
    elif not entry or entry.get("supersededBy") or entry.get("ruling") != policy["ruling"]:
        hold = f"Reconcile the missing or replaced launch ruling {policy['decision']} for goal {goal['id']}."
    else:
        try:
            authorization(run, policy["decision"], limit, policy)
        except persistence.Refusal as err:
            hold = f"Reconcile launch ruling {policy['decision']} for goal {goal['id']}: {err}"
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
    entry = next((e for e in (run.ledger or {}).get("entries", []) if e["id"] == decision), None)
    if not entry or entry["status"] != "answered" or entry.get("supersededBy") or not entry.get("ruling"):
        raise persistence.Refusal("cite a current answered owner decision with the explicit ceiling or release")
    if ceiling is not None and ceiling < 0:
        raise persistence.Refusal("the ceiling cannot be negative")
    history = goal.setdefault("launchPolicy", [])
    if any(e.get("decision") == decision for e in history):
        if history[-1].get("decision") == decision and history[-1]["ceiling"] == ceiling:
            authorization(run, decision, ceiling, history[-1])
            return {"ok": True, "unchanged": True}
        raise persistence.Refusal("a change to this ceiling requires a new ruling")
    proof = authorization(run, decision, ceiling)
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
