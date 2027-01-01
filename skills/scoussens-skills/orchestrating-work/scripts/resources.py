"""Attributable resources and worker environments from complete host inventories. Never deletes files."""

from datetime import datetime


def text(value):
    return isinstance(value, str) and bool(value.strip())


def strings(value):
    return isinstance(value, list) and all(map(text, value))


def size(value):
    return type(value) is int and value >= 0


def inventory(data, obs, given, run_id):
    """Keep identity and provenance across epochs. Absence from a list is never a disposal receipt."""
    if not any(k in given for k in ("environments", "resources", "profiles")):
        return
    if not obs["complete"] or obs["scope"] != "workers":
        raise ValueError("environment, resource and provider facts require a complete inventory")
    profiles = given.get("profiles", {})
    if not isinstance(profiles, dict) or set(profiles) - {"primary", "backup"} or any(
            not isinstance(p, dict) or p.get("state") not in ("limited", "restored") or not text(p.get("evidence"))
            for p in profiles.values()):
        raise ValueError("each observed profile needs a limited or restored state and host evidence")
    obs["profiles"] = profiles
    environments, resources = {}, {}
    if not isinstance(given.get("environments", []), list) or not isinstance(given.get("resources", []), list):
        raise ValueError("environments and resources must be lists")
    for env in given.get("environments", []):
        if not isinstance(env, dict) or not text(env.get("name")) or env["name"] in environments or not all(
                strings(env.get(k)) for k in ("tools", "inputs", "routes", "collect", "proves")):
            raise ValueError("each distinct environment needs name, tools, inputs, routes, collect and proves")
        if not isinstance(env.get("locations", {}), dict) or not all(
                text(k) and size(v) for k, v in env.get("locations", {}).items()):
            raise ValueError("locations maps safe scratch locations to available bytes")
        environments[env["name"]] = env
    for item in given.get("resources", []):
        if not isinstance(item, dict) or item.get("origin") not in ("created", "adopted") or not all(
                text(item.get(k)) for k in ("owner", "source", "environment", "identity", "generation", "location")):
            raise ValueError("resource needs created/adopted provenance, owner, source, environment, identity, generation and location")
        parts = (run_id, item["environment"], item["identity"], item["generation"])
        if any("*" in p or "|" in p for p in parts):
            raise ValueError("resource identities cannot include wildcards or separators")
        target = "|".join(parts)
        if target in resources or item.get("policy") not in ("keep", "disposable") or not all(
                strings(item.get(k)) for k in ("users", "evidence")) or not size(item.get("bytes")) or not all(
                type(item.get(k)) is bool for k in ("present", "personal", "shared", "liveInput")):
            raise ValueError("distinct resources need policy, users, evidence, bytes, present, personal, shared and liveInput")
        origin = {k: item[k] for k in ("owner", "source", "origin", "location", "policy")}
        if data.setdefault("resources", {}).setdefault(target, origin) != origin:
            raise ValueError(f"{target}: cannot replace resource attribution or disposal policy")
        resources[target] = item
    obs.update(environments=environments, resources=resources)


def protected(item):
    return (item["policy"] != "disposable" or item["personal"] or item["shared"] or item["liveInput"]
            or bool(item["users"] or item["evidence"]))


def disposal(obs, target, claims, operations, since=None):
    if not obs or target not in obs.get("resources", {}) or (
            since and datetime.fromisoformat(obs["at"]) < datetime.fromisoformat(since)):
        return "observe the exact attributed resource in a fresh complete inventory"
    item = obs["resources"][target]
    if not item["present"] or protected(item):
        return "resource is absent, protected, active, shared, personal, a live input or needed for evidence"
    if any(c["environment"] == item["environment"] and (c.get("location") == item["location"]
           or c.get("bytes") and not c.get("location")
           or item["identity"] in c.get("inputs", [])) for c in claims):
        return "a running or reserved assignment uses this resource"
    for op in operations:
        if op["target"].partition("|")[2] != target.partition("|")[2]:
            continue
        if op["status"] == "done":
            return "this resource generation was already released"
        if op["sibling"] and op["status"] in ("intended", "uncertain"):
            return "another run is disposing of this generation; reconcile it first"


def fit(obs, assignment, claims, operations):
    """Select one safe location. Preserve the reservation's choice across the send boundary."""
    need = assignment["task"].get("fit")
    if not need:
        return None
    name = need["environment"]
    env = obs.get("environments", {}).get(name)
    if not env:
        return {"kind": "environment", "message": f"observe {name}, its tools, inputs and collection routes"}
    for key in ("tools", "inputs", "proves"):
        missing = sorted(set(need.get(key, [])) - set(env[key]))
        if missing:
            return {"kind": "worker-fit", "message": f"{name} lacks {key}: {', '.join(missing)}"}
    if need["route"] not in env["routes"] or need["collect"] not in env["collect"]:
        return {"kind": "worker-fit", "message": f"{name} cannot deliver inputs or collect the result as planned"}
    pending = [op for op in operations if op["status"] in ("intended", "uncertain")
               and op["target"].split("|")[1:2] == [name]]
    blocked = {op.get("location") for op in pending}
    if None in blocked or any(op["target"].split("|")[2] in need.get("inputs", []) for op in pending):
        return {"kind": "pending-effect", "message": f"reconcile resource disposal in {name} before use"}
    claim = dict(need)
    assignment["claim"] = claim
    if not need.get("bytes"):
        return None
    available = {k: v for k, v in env.get("locations", {}).items() if k not in blocked}
    slot = assignment["row"]["reserved"] or {}
    for other in claims:
        if other["environment"] != name:
            continue
        if other.get("location") in available:
            available[other["location"]] -= other["bytes"]
        elif other.get("bytes") and not other.get("location") and not slot.get("unbound"):
            # Pending claims block new work. Recover existing workers one at a time against bound claims.
            return {"kind": "environment", "message": f"bind the observed worker on {name}, or observe a released one "
                    "inactive, before allocating more space"}
    reserved = None if slot.get("unbound") else slot.get("claim")
    if blocked and (not available or reserved and reserved["location"] in blocked):
        return {"kind": "pending-effect", "message": f"reconcile resource disposal in {name} before use"}
    if reserved:
        location = reserved["location"]
    elif available:
        location = max(sorted(available), key=available.get)
    else:
        return {"kind": "environment", "message": f"inspect build outputs and safe scratch locations on {name}"}
    short = need["bytes"] - max(0, available.get(location, 0))
    if short > 0:
        if "resources" not in obs or env.get("inspectedOutputs") is not True:
            return {"kind": "environment", "message": f"inspect attributable outputs and alternate locations on {name}"}
        candidates = [t for t, item in obs["resources"].items() if item["environment"] == name
                      and item["location"] in available and item["bytes"] and not disposal(obs, t, claims, operations)]
        return {"kind": "storage", "shortfall": short, "locations": available, "candidates": candidates,
                "message": f"{name} needs {short} more {'byte' if short == 1 else 'bytes'} at {location}; "
                           "check scoped disposal before asking for space"}
    claim["location"] = location
