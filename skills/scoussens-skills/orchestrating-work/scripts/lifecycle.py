#!/usr/bin/env python3
"""Worker lifecycle and authority for an orchestrated run: seats, grants, reconciliation epochs, host
observations, operations with receipts, wake routes, cross-run capacity and truthful counts.

This module decides; it never acts. run.py reads the run's records, calls these functions and saves the
result. The lead performs every effect with the host's own tools and records what the host showed.

One sidecar per run workspace, lifecycle.json, holds what state.json does not:

  epoch         the reconciliation epoch: a new one starts on each entry, and only observations made in the
                current epoch count as fresh
  ownership     the ownership revision and the writers a transfer fenced out
  grants        authority from an authenticated principal: who, which action, on what, until when, from which
                message. A prohibition is a grant with effect deny, and it wins
  quoted        instructions that reached the lead as evidence (a relay, handoff, summary, note or copy). They
                are kept, labelled with their source, and never authorize anything
  observations  what the host showed of the workers, with source, time, scope, completeness and freshness limit
  archiveReceipts  the observation that confirmed each archive without a recorded intent
  operations    each external effect the lead intends: an ID, action, target and grant before it runs, and the
                observed receipt after. An interrupted operation turns uncertain and holds until a fresh
                observation settles it
  classified    workers the host shows that no record holds, as related, unrelated or unknown
  exceptions    attempts the lead keeps on a model other than the one recorded, with the reason
  retained      finished workers kept open on purpose, with the reason and the conditions (task:, decision:,
                follow-up:) they wait for; once every one clears, the lead looks at the worker again

Only the Python standard library is used, and nothing here calls Git or a host.
"""

from __future__ import annotations

import hashlib
import json
import shlex
from datetime import datetime, timedelta, timezone
from pathlib import Path

SIDECAR = "lifecycle.json"
VERSION = 1

# A seat class, the settings key that names its model and effort, and when to choose it.
SEATS = {
    "mechanical": ("mechanical", "repetitive work a check can confirm"),
    "standard": ("general", "bounded work with a clear outcome"),
    "judgment": ("judgment", "open choices inside an agreed outcome"),
    "verifier": ("verifier", "an independent check of another agent's result"),
    "sublead": ("sublead", "an independently owned effort larger than one context window"),
}
# Seat keys before run state version 10, and their names now. A plan written before then still names them.
RENAMED_SEATS = {"worker": "general", "worker_judgment": "judgment", "worker_mechanical": "mechanical"}
AUTHORITATIVE = ("owner-direct", "host-rule")  # channels that can carry authority
EVIDENCE_ONLY = ("relay", "handoff", "summary", "note", "copied")  # channels that never can
# Actions that need a grant: determination never stands in for one.
GUARDED = ("publish", "spend", "disclose", "delete", "change-access", "archive", "push", "open-pr", "transfer",
           "monitor", "launch")
OPEN_STATES = ("working", "idle", "blocked")  # a worker the host shows in one of these is not closed
WAKE_COLLECT = ("report", "wait")
WAKE_COMPLETION = ("each", "together")


class LifecycleError(Exception):
    """A refusal: the message says what to do instead."""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def moment(text):
    return datetime.fromisoformat(text)


def short_id(prefix, *parts):
    """A stable ID from what identifies the record, so recording it twice finds the first."""
    return prefix + "-" + hashlib.sha256("\0".join(map(str, parts)).encode()).hexdigest()[:10]


# --------------------------------------------------------------------------
# The sidecar
# --------------------------------------------------------------------------

def empty():
    return {"schemaVersion": VERSION, "epoch": {"id": 0, "startedAt": None, "by": None, "needsEntry": False},
            "ownership": {"revision": 1, "fenced": []}, "grants": [], "quoted": [], "observations": [],
            "operations": [], "classified": {}, "exceptions": [], "retained": []}


def load(workspace):
    """The run's sidecar. A run that never had one gets an empty record; a sidecar that cannot be read is a
    recovery fault, never a reason to start over, since starting over would forget grants and operations."""
    path = Path(workspace) / SIDECAR
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if path.with_name(path.name + ".bak").exists():
            raise LifecycleError(f"missing {path}; recover the verified generation before continuing")
        return empty()
    except (OSError, ValueError) as err:
        raise LifecycleError(f"{path} cannot be read ({err}); restore the verified generation. "
                             "Missing or broken lifecycle records never authorize starting them again")
    if not isinstance(data, dict) or data.get("schemaVersion") != VERSION:
        raise LifecycleError(f"{path} has unsupported schemaVersion "
                             f"{data.get('schemaVersion') if isinstance(data, dict) else None}; "
                             "use the matching runtime and whole-generation recovery")
    base = empty()
    for key, value in base.items():
        data.setdefault(key, value)
    return data


def save(workspace, data):
    import persistence
    persistence.atomic_write(Path(workspace) / SIDECAR, persistence.encode(data))
    persistence.saved(workspace)


# --------------------------------------------------------------------------
# Seats
# --------------------------------------------------------------------------

def model_profile(settings):
    limited = settings.get("modelLimits", {})
    if "primary" not in limited:
        return "primary"
    return "blocked" if "backup" in limited else "backup"


def active_seats(settings):
    profile = model_profile(settings)
    if profile == "blocked":
        return {}
    return settings.get("backup_seats" if profile == "backup" else "seats", {})


def resolve_seat(task, settings):
    """Launch parameters for a task from the run's frozen seat settings: seat class, settings key, model,
    effort and why. A task names its seat class (or a settings key) in `seat` and may say why in
    `seatReason`. A task with only `model`, as plans written before seats have, keeps that model, and the
    reason says so. A task whose `model` disagrees with its seat is refused: one of the two is wrong."""
    seats = (settings or {}).get("seats") or {}
    seat = RENAMED_SEATS.get(task.get("seat"), task.get("seat"))
    if seat is None:
        model = task.get("model")
        if not isinstance(model, str) or not model:
            raise LifecycleError(f"{task.get('name')} names neither a seat nor a model; set seat to one of "
                                 f"{', '.join(SEATS)}")
        key = next((k for k, v in seats.items() if v == model), None)
        name = next((c for c, (k, _) in SEATS.items() if k == key), key)
        return split({"seat": name, "key": key, "model": model,
                      "reason": task.get("seatReason") or "the plan names this model directly"})
    by_key = {key: cls for cls, (key, _) in SEATS.items()}
    if seat in SEATS:
        cls, key = seat, SEATS[seat][0]
    elif seat in seats:
        cls, key = by_key.get(seat, seat), seat
    else:
        raise LifecycleError(f"{task.get('name')} has seat {seat}, which is neither a seat class "
                             f"({', '.join(SEATS)}) nor a key in the run's seat settings")
    model = seats.get(key)
    if not isinstance(model, str) or not model:
        raise LifecycleError(f"the run's seat settings give no model for {key}; set seats.{key} and run sync "
                             "--refresh-settings")
    if task.get("model") not in (None, model):
        raise LifecycleError(f"{task.get('name')} names seat {seat}, which is {model}, and model "
                             f"{task['model']}; drop model or change the seat")
    reason = task.get("seatReason") or (SEATS[cls][1] if cls in SEATS else f"settings seat {key}")
    selected = active_seats(settings).get(key)
    if not selected:
        return {"seat": cls, "key": key, "model": None, "modelName": None, "effort": None, "reason": reason}
    return split({"seat": cls, "key": key, "model": selected, "reason": reason})


def split(seat):
    name, _, effort = seat["model"].partition("@")
    return {**seat, "modelName": name, "effort": effort or None}


# --------------------------------------------------------------------------
# Grants and authorization
# --------------------------------------------------------------------------

def record_grant(data, principal, action, target, source, at=None, until=None, scope=None, effect="allow",
                 authenticated=False):
    """Record what a principal granted or prohibited. A source on an evidence-only channel, or one the host
    could not authenticate, is quoted as source-labelled data and authorizes nothing. Returns (kind, entry)
    with kind "grant" or "quoted". Recording the same grant from the same message twice keeps one."""
    at = at or now()
    channel, ref = source.get("channel"), source.get("ref")
    if not ref:
        raise LifecycleError("a grant needs the message it came from: pass --source-ref with a link to or ID of "
                             "the owner's message")
    if effect not in ("allow", "deny"):
        raise LifecycleError("a grant's effect is allow or deny")
    if until and moment(until) <= moment(at):
        raise LifecycleError(f"--until {until} is not after {at}")
    entry = {"principal": principal, "action": action, "target": target, "scope": scope, "effect": effect,
             "validFrom": at, "validUntil": until, "revoked": None,
             "source": {"channel": channel, "ref": ref, "authenticated": bool(authenticated)}, "recordedAt": now()}
    if channel not in AUTHORITATIVE or not authenticated:
        why = ("a relayed, copied or summarized instruction is evidence, never authority"
               if channel in EVIDENCE_ONLY else
               "the host did not authenticate its source" if channel in AUTHORITATIVE else
               f"channel {channel} is not one that carries authority ({', '.join(AUTHORITATIVE)})")
        entry["id"] = short_id("q", principal, action, target, channel, ref)
        entry["why"] = why
        if not any(q["id"] == entry["id"] for q in data["quoted"]):
            data["quoted"].append(entry)
        return "quoted", entry
    proof = source.get("observation")
    if proof:
        entry["source"]["observation"] = proof
    entry["id"] = short_id("g", principal, action, target, effect, proof["id"] if proof else ref)
    known = next((g for g in data["grants"] if g["id"] == entry["id"]), None)
    if known:
        if proof and {**proof, "observedAt": None} != {**known["source"]["observation"], "observedAt": None}:
            raise LifecycleError("conflicting grant observation; inspect the original")
        return "grant", known
    data["grants"].append(entry)
    return "grant", entry


def check_revocation(grant, proof):
    """A release speaks for the issuer of one grant, not every owner or policy with the same name."""
    source = grant["source"]
    original = source.get("observation")
    channel = "host-rule" if proof["restrictions"] is not None else "owner-direct"
    if (channel != source["channel"] or proof["author"] != grant["principal"]
            or (original and proof["host"] != original["host"])):
        raise LifecycleError("only the issuer can revoke this grant through its original authority channel")
    part = proof["permission"]
    targets = {"action": grant["action"], "target": grant["target"], "recipient": grant["scope"]}
    if (part["kind"] != "revoke" or part.get("grant") != grant["id"]
            or (original and any(part[k] != original["permission"][k] for k in ("goal", "scope")))
            or any(k in part and part[k] != value for k, value in targets.items())):
        raise LifecycleError("the release must name this grant and match its scope, action, target and recipient")
    if moment(proof["at"]) < moment(original["at"] if original else grant["validFrom"]):
        raise LifecycleError("the release predates the grant it names")


def revoke(data, grant_id, source_ref, at=None, *, observation=None):
    grant = next((g for g in data["grants"] if g["id"] == grant_id), None)
    if grant is None:
        raise LifecycleError(f"{grant_id} is not a recorded grant")
    previous = grant["revoked"]
    release = {"at": at or now(), "source": source_ref}
    if observation:
        check_revocation(grant, observation)
        release["observation"] = observation
    elif grant["effect"] == "deny":
        raise LifecycleError("lifting a prohibition needs the issuer's observed release")
    if previous:
        old = previous.get("observation")
        if grant["effect"] == "allow" or (old and old["id"] == observation["id"]):
            return grant
        if old and moment(observation["at"]) <= moment(old["at"]):
            raise LifecycleError("use a newer release to replace the recorded one")
        grant.setdefault("priorRevocations", []).append(previous)
    grant["revoked"] = release
    return grant


def covers(pattern, value):
    return pattern == "*" or pattern == value or (pattern.endswith("*") and value.startswith(pattern[:-1]))


def live(grant, at):
    if grant["revoked"] and moment(grant["revoked"]["at"]) <= moment(at):
        return False
    if moment(grant["validFrom"]) > moment(at):
        return False
    return not (grant["validUntil"] and moment(grant["validUntil"]) <= moment(at))


def authorize(principal, action, target, grants, at=None, legacy=None):
    """(allowed, why, grant ID). A live prohibition that covers the action and target wins over every grant.
    principal None accepts a grant from any recorded principal. legacy is the plan's authority, which the
    owner settled at kickoff: closeWorkers, pushBranches and openPullRequest keep working for runs that
    record no grants."""
    at = at or now()
    matching = [g for g in grants if covers(g["action"], action) and covers(g["target"], target)
                and (principal is None or g["principal"] == principal)]
    for g in matching:
        if g["effect"] == "deny" and live(g, at):
            return False, f"{g['principal']} prohibited {action} on {g['target']} ({g['id']}, {g['source']['ref']})", g["id"]
    for g in matching:
        if g["effect"] == "allow" and live(g, at):
            return True, f"{g['principal']} granted {action} on {g['target']} ({g['id']})", g["id"]
    stale = [g for g in matching if g["effect"] == "allow"]
    if stale:
        g = stale[0]
        state = "was revoked" if g["revoked"] else "has expired" if g["validUntil"] else "is not valid yet"
        return False, f"grant {g['id']} for {action} on {g['target']} {state}", None
    flag = {"archive": "closeWorkers", "push": "pushBranches", "open-pr": "openPullRequest"}.get(action)
    if legacy and flag:
        value = legacy.get(flag)
        if value is True or (flag == "closeWorkers" and value is not False):
            return True, f"plan.json authority.{flag} allows it", None
    return False, f"no authenticated grant allows {action} on {target}; hold it and ask the owner", None


def archive_authority(handle, grants, at, authority, ask_owner):
    """A host allowance cannot replace required owner consent. Either issuer can prohibit cleanup."""
    if ask_owner:
        grants = [g for g in grants if g["effect"] == "deny" or g["source"]["channel"] == "owner-direct"]
    return authorize(None, "archive", handle, grants, at, None if ask_owner else authority)


def launch_denial(grants, task, at):
    """Only a live prohibition returns a refusal with a grant ID. Ordinary tasks need no positive grant."""
    allowed, why, grant = authorize(None, "launch", task, grants, at)
    return why if not allowed and grant else None


# --------------------------------------------------------------------------
# Epochs and observations
# --------------------------------------------------------------------------

def start_epoch(data, by, at=None):
    """A fresh reconciliation epoch, on each entry. Observations from earlier epochs stop counting, and an
    operation that never got its receipt turns uncertain: it may have run."""
    at = at or now()
    data["epoch"] = {"id": data["epoch"]["id"] + 1, "startedAt": at, "by": by, "needsEntry": False}
    for op in data["operations"]:
        if op["status"] == "intended":
            op["status"] = "uncertain"
            op["note"] = f"no receipt when epoch {data['epoch']['id']} started; look it up before retrying"
    return data["epoch"]


def record_observation(data, source, workers, at=None, scope="workers", complete=True, fresh_minutes=15, pages=1):
    """What the host showed, in the current epoch. workers is a list of {handle, title, kind, model, effort,
    state, archived, parent, uniqueEvidence}. scope "workers" means every worker related to this lead was
    listed; a scope of "handle:<id>" covers one."""
    if data["epoch"]["needsEntry"] or data["epoch"]["id"] == 0:
        raise LifecycleError("no reconciliation epoch is open; run reconcile --entry first, then observe again")
    if not source:
        raise LifecycleError("an observation names its source, such as the host tool that listed the workers")
    seen = {}
    for w in workers:
        if (not isinstance(w, dict) or not isinstance(w.get("handle"), str) or not w["handle"].strip()
                or w["handle"] in seen):
            raise LifecycleError("each observed worker needs a distinct handle")
        if any(w.get(k) is not None and not isinstance(w[k], str) for k in ("model", "effort", "environment")):
            raise LifecycleError("observed model, effort and environment must be strings")
        for key in ("routes", "collect", "uniqueEvidence"):
            if key in w and (not isinstance(w[key], list) or not all(isinstance(s, str) and s.strip() for s in w[key])):
                raise LifecycleError(f"observed {key} must be a list of names")
        if "delivery" in w and not isinstance(w["delivery"], dict):
            raise LifecycleError("delivery needs a send ID and state")
        seen[w["handle"]] = {k: w.get(k) for k in ("handle", "title", "kind", "model", "effort", "state",
                                                   "archived", "parent", "environment", "delivery", "uniqueEvidence",
                                                   "queued", "scarce", "routes", "collect")}
    at = at or now()
    if pages < 1 or fresh_minutes < 1 or moment(at) > moment(now()):
        raise LifecycleError("observations require a positive page count and freshness limit, and cannot be in the future")
    obs = {"id": short_id("o", data["epoch"]["id"], at, source, scope, len(data["observations"])),
           "epoch": data["epoch"]["id"], "source": source, "at": at, "recordedAt": now(), "scope": scope,
           "complete": bool(complete), "pages": pages, "freshMinutes": fresh_minutes,
           "workers": [seen[h] for h in sorted(seen)]}
    data["observations"].append(obs)
    return obs


def observations(data, *scopes):
    """A slow listing can arrive after a newer one. Break capture-time ties by the last record."""
    current = (obs for obs in reversed(data["observations"])
               if obs["epoch"] == data["epoch"]["id"] and obs["scope"] in scopes)
    return sorted(current, key=lambda obs: moment(obs["at"]), reverse=True)


def latest_view(data, handle, at=None, since=None):
    """(the worker as the newest fresh observation of it shows it, the observation, why none counts)."""
    at = at or now()
    why = "no observation of it in this epoch"
    for obs in observations(data, "workers", f"handle:{handle}"):
        age = (moment(at) - moment(obs["at"])).total_seconds() / 60
        if age > obs["freshMinutes"]:
            why = f"the last observation of it ({obs['id']}) is {int(age)} minutes old, past its {obs['freshMinutes']}"
            break
        if since and moment(obs["at"]) < moment(since):
            why = f"the last observation of it ({obs['id']}) predates its change at {since}"
            break
        worker = next((w for w in obs["workers"] if w["handle"] == handle), None)
        if worker is None and not obs["complete"]:
            why = f"observation {obs['id']} was partial and did not list it"
            continue
        return worker, obs, None
    return None, None, why


def complete_view(data, at=None):
    """The newest fresh, complete, all-worker observation of this epoch, or (None, why)."""
    at = at or now()
    for obs in observations(data, "workers"):
        age = (moment(at) - moment(obs["at"])).total_seconds() / 60
        if age > obs["freshMinutes"]:
            return None, f"the last full observation ({obs['id']}) is {int(age)} minutes old, past its {obs['freshMinutes']}"
        if not obs["complete"]:
            return None, f"the last full observation ({obs['id']}) was partial: list every page"
        return obs, None
    return None, "no full observation of the workers in this epoch"


# --------------------------------------------------------------------------
# Operations and receipts
# --------------------------------------------------------------------------

def intend(data, action, target, grant, at=None, detail=None, commit=None, title=None):
    """Save the intent of an external effect before it runs. (operation, new). An open operation on the same
    action and target is returned instead of a second one, so a repeated intent never duplicates the effect."""
    if data["epoch"]["needsEntry"]:
        raise LifecycleError("ownership changed since the last entry; run reconcile --entry as the new writer first")
    for op in reversed(data["operations"]):
        if op["action"] == action and op["target"] == target and op["status"] in ("intended", "uncertain", "done"):
            if op["status"] == "done" and commit and op.get("commit") and commit != op["commit"]:
                continue
            if op["status"] == "done" and title and op.get("title") != title:
                continue  # This attempt or reservation has its own launch check.
            return op, False
    op = {"id": short_id("op", action, target, len(data["operations"])), "action": action, "target": target,
          "grant": grant, "detail": detail, "epoch": data["epoch"]["id"], "intendedAt": at or now(),
          "status": "intended", "receipt": None, "note": None}
    if commit:
        op["commit"] = commit
    data["operations"].append(op)
    return op, True


def launch_claim(data, task, reservation):
    """A checked launch owns its title until dispatch or confirmed absence."""
    return next((op for op in reversed(data["operations"]) if op["action"] == "launch" and op["target"] == task
                 and (op["status"] in ("intended", "uncertain") or
                      op["status"] == "done" and op.get("title") == reservation["title"])), None)


def working(worker):
    return worker.get("state") == "working" and not archived_in(worker)


def slot_title(run_id, name, attempt, retired):
    """retired counts the titles this task gave up before this one, on any attempt."""
    return f"{run_id} {name} a{attempt}" + (f" r{retired + 1}" if retired else "")


def attempt_title(run_id, row):
    return slot_title(run_id, row["name"], row["attempts"] + 1, 0)


def launch_title(run_id, row):
    return slot_title(run_id, row["name"], row["attempts"] + 1, len(row.get("releases", [])))


def pack_releases(state):
    """The state as state.json holds it. Successive titles that sync retired on the same terms share one entry, whose
    `syncs` gives each one's retirement time and plan digest. Their titles follow from their places in the list."""
    rows = []
    for row in state["tasks"]:
        packed, last = [], None
        for count, slot in enumerate(row.get("releases", [])):
            binding = slot.get("assignment", {})
            if (slot.keys() - {"claim"} != {"title", "at", "releasedAt", "unbound", "assignment"}
                    or slot["at"] != slot["releasedAt"] or binding.keys() & {"issued", "drafts"}
                    or not isinstance(binding.get("plan"), str)
                    or slot["title"] != slot_title(state["run"]["runId"], row["name"], binding.get("attempt"), count)):
                packed.append(slot)
                last = None
                continue
            terms = {k: v for k, v in slot.items() if k not in ("title", "at", "releasedAt")}
            terms["assignment"] = {k: v for k, v in binding.items() if k != "plan"}
            if terms != last:
                packed.append({**terms, "syncs": []})
                last = terms
            packed[-1]["syncs"].append(f"{slot['at']} {binding['plan']}")
        rows.append({**row, "releases": packed} if packed else row)
    return {**state, "tasks": rows}


def unpack_releases(state):
    """Restore, in place, every retired title that pack_releases saved. Whoever reads state.json itself needs this
    before counting titles or matching workers to them."""
    for row in state["tasks"]:
        slots = []
        for entry in row.get("releases", []):
            if "syncs" not in entry:
                slots.append(entry)
                continue
            terms = {k: v for k, v in entry.items() if k != "syncs"}
            binding = terms["assignment"]
            for at, plan in map(str.split, entry["syncs"]):
                title = slot_title(state["run"]["runId"], row["name"], binding["attempt"], len(slots))
                slots.append({**terms, "title": title, "at": at, "releasedAt": at, "assignment": {**binding, "plan": plan}})
        if slots:
            row["releases"] = slots
    return state


class StartIndex:
    """Join the goal's durable listings to reservation generations, never to the latest page alone.
    A title can hold a slot. Only the owning run can bind the worker to an assignment."""

    def __init__(self, members):
        self.observations = sorted((obs for data in members.values() for obs in data["observations"]),
                                   key=lambda obs: (moment(obs["at"]), moment(obs["recordedAt"])))
        self.launches = {(name, op["title"]): op["status"] for name, data in members.items()
                         for op in data["operations"] if op["action"] == "launch" and op.get("title")}
        self.active = {}
        self.by_handle = {}
        self.inboxes = {}
        self.results = {}
        self.last_working = {}
        for obs in self.observations:
            for worker in obs["workers"]:
                handle, title = worker["handle"], worker.get("title")
                if result := result_ref(worker):
                    # First sighting across the goal, including partial and late listings.
                    self.results.setdefault((handle, result), (moment(obs["at"]), worker))
                if inbox := worker.get("inbox"):
                    self.inboxes.setdefault(handle, []).append((moment(obs["at"]), {**inbox, "receipt": obs["id"]}))
                if not working(worker):
                    if obs["complete"] and (worker.get("state") == "idle" or archived_in(worker)):
                        self.last_working.pop(handle, None)
                    continue
                self.last_working[handle] = moment(obs["at"])
                self.by_handle.setdefault(handle, []).append(obs)
                if isinstance(title, str):
                    self.active.setdefault(title, {}).setdefault(handle, obs)

    def new_result(self, worker, send):
        """A later receipt cannot move an old reply to a different send."""
        result = result_ref(worker)
        if not result or worker.get("state") != "idle":
            return None
        at, first = self.results[worker["handle"], result]
        if at <= moment(send["at"]):
            return None
        for sighting in (first, worker):
            delivery = sighting["delivery"]
            if delivery.get("id") is None and sighting.get("inbox", {}).get("brief") == send["brief"]:
                continue
            if delivery.get("id") != send["id"] or delivery.get("state") != "received":
                return None
        return result

    def handles(self, slot):
        handles = set(self.active.get(slot["title"], ()))
        handle = (slot.get("send") or {}).get("handle") or slot.get("reuse")
        if handle and any(moment(o["at"]) >= moment(slot["at"]) for o in self.by_handle.get(handle, ())):
            handles.add(handle)
        return handles


class Allocation:
    """Capacity belongs to handles. A task can show only one next receipt, but own many starts.
    A reservation without a handle owns a provisional slot until a worker binds to it."""

    def __init__(self, index, workspace, run_id, rows):
        self.pending = {}  # handle or (workspace, title) -> (task, original reservation)
        self.active = {}   # handle -> (task, recorded attempt)
        self.slots = {}    # task -> next reservation to reconcile, never a capacity count
        self.still_working = {}
        self.past = set()  # starts displaced before dispatch, no longer occupying their original slot
        first_binding = {}
        recorded = {}
        for row in rows:
            slot = row["reserved"]
            if slot and (handle := slot.get("send", {}).get("handle") or slot.get("reuse")):
                first_binding.setdefault(handle, (moment(slot["at"]), slot["title"]))
            for entry in row["history"]:
                handle = entry["agentId"]
                started = moment(entry["startedAt"])
                if handle not in first_binding or started < first_binding[handle][0]:
                    first_binding[handle] = started, entry.get("reservation", {}).get("title")
                if handle not in recorded or started > moment(recorded[handle][1]["startedAt"]):
                    recorded[handle] = row, entry
        for handle, (row, entry) in recorded.items():
            latest = entry is row["history"][-1]
            finished = entry.get("finishedAt") or (latest and row.get("finishedAt"))
            last = index.last_working.get(handle)
            if latest and row["status"] == "running":
                self.active[handle] = row["name"], entry
            elif finished and last and last > moment(finished):
                self.active[handle] = row["name"], entry
                self.still_working[row["name"]] = handle

        for row in rows:
            name, reserved = row["name"], row["reserved"]
            title = launch_title(run_id, row)
            if not reserved and row["status"] not in ("running", "pruned") and title in index.active:
                first = next(iter(index.active[title].values()))
                reserved = {"title": title, "at": first["at"], "unbound": True, "claim": row.get("offer", {}).get("fit")}
            candidates = list(row.get("releases", []))
            for entry in row["history"]:
                if binding := entry.get("reservation"):
                    candidates.append({**binding, "claim": entry.get("claim")})
            if reserved:
                candidates.append(reserved)
            for slot in candidates:
                handles = index.handles(slot)
                bound = slot.get("send", {}).get("handle") or slot.get("reuse")
                if slot is reserved and bound:
                    handles.add(bound)
                for handle in handles:
                    # The first binding pays for that title. Earlier work under another
                    # title still costs a start even when this handle has since been reused.
                    if handle in first_binding and (obs := index.active.get(slot["title"], {}).get(handle)):
                        at, original = first_binding[handle]
                        if original and original != slot["title"] and moment(obs["at"]) < at:
                            self.past.add(handle)
                    # Reuse keeps the original host title. A later binding owns subsequent work.
                    if handle in recorded:
                        prior = recorded[handle][1]
                        if (bound != handle or moment(prior["startedAt"]) >= moment(slot["at"])
                                or prior.get("reservation", {}).get("title") == slot["title"]):
                            continue
                    if handle not in self.pending or moment(slot["at"]) >= moment(self.pending[handle][1]["at"]):
                        self.pending[handle] = name, slot
                if slot is reserved and not any(h in self.pending for h in handles):
                    self.pending[workspace, slot["title"]] = name, slot

        self.handles = {key for key in self.pending if isinstance(key, str)}
        for handle in self.handles & self.active.keys():
            # A reused worker still showing the old title belongs to the later reservation.
            name, _ = self.active.pop(handle)
            if self.still_working.get(name) == handle:
                del self.still_working[name]

        # Reconcile workers before empty reservations. Prefer the current send over a retired title.
        tasks = {r["name"]: r for r in rows}
        for key, (name, slot) in list(self.pending.items()):
            row = tasks[name]
            base = attempt_title(run_id, row)
            if slot["title"] != base and not slot["title"].startswith(base + " r"):
                # A replacement consumed this attempt. Explicit inactivity frees the
                # displaced worker's capacity, never its charge against the owner limit.
                if isinstance(key, str) and key not in index.last_working:
                    self.past.add(key)
                    self.handles.remove(key)
                    del self.pending[key]
                continue
            if row["status"] in ("running", "pruned"):
                continue
            if name not in self.slots or isinstance(key, str) and slot is row["reserved"]:
                self.slots[name] = slot
        for handle, (name, _) in self.detached().items():
            self.still_working[name] = handle
        # A confirmed absent replacement no longer needs a provisional slot beside the original.
        for name, slot in self.slots.items():
            current = tasks[name]["reserved"]
            if current and current is not slot:
                key = workspace, current["title"]
                if index.launches.get(key) == "absent":
                    self.pending.pop(key, None)

    def detached(self):
        return {key: (name, slot) for key, (name, slot) in self.pending.items()
                if isinstance(key, str) and self.slots.get(name) is not slot}


def result_ref(worker):
    value = (worker.get("delivery") or {}).get("result")
    return value.strip() if isinstance(value, str) else None


def delivery_state(data, index, send, at, active):
    """An idle acknowledgement or a different message never confirms this send."""
    handle, key = send["handle"], send["id"]
    gate = {"kind": "delivery", "handle": handle, "operation": key,
            "message": f"Inspect {key} on {handle} for confirmed delivery or non-delivery. Do not resend."}
    received = None
    corrected = None
    digest = None
    for obs in index.observations:
        if (obs["scope"] not in ("workers", f"handle:{handle}") or obs["id"] == send["observation"]
                or moment(obs["at"]) < moment(send["at"])):
            continue
        for worker in obs["workers"]:
            delivery = worker.get("delivery") or {}
            if worker["handle"] != handle:
                continue
            inbox = worker.get("inbox")
            confirmed = delivery.get("id") == key and delivery.get("state") == "received"
            if not (confirmed or inbox):
                continue
            for source in (inbox, delivery if confirmed else None):
                if source and "brief" in source:
                    if not source["brief"] or digest and digest != source["brief"]:
                        gate["message"] = f"Reconcile the conflicting brief digest for {key} on {handle}. Do not resend."
                        return {"state": "uncertain", "gate": gate}
                    digest = source["brief"]
            active = True  # Even an incomplete receipt contradicts non-delivery.
            result = index.new_result(worker, send)
            if (obs["complete"] and worker.get("archived") is False and effective_model(worker)
                    and (working(worker) or result)):
                if inbox and confirmed:
                    corrected = {**inbox, "receipt": obs["id"]}
                received = {"state": "observed", "gate": gate, "receipt": obs["id"], "result": result, "worker": worker}
    # An inbox can substitute for a receipt only for the exact bytes prepared. To
    # correct those bytes, the observation must tie the saved copy to this send.
    if digest and digest != send["brief"]:
        if not corrected:
            gate["message"] = f"Reconcile the conflicting brief digest for {key} on {handle} with --inbox and the receipt. Do not resend."
            return {"state": "uncertain", "gate": gate}
        received["inbox"] = corrected
    if received:
        gate["message"] = f"Record dispatch for {key} on {handle} with the prepared arguments. Do not resend."
        return received
    worker, obs, _ = latest_view(data, handle, at, since=send["at"])
    delivery = (worker or {}).get("delivery") or {}
    if (not active and worker and obs["complete"] and obs["id"] != send["observation"] and delivery.get("id") == key
            and delivery.get("state") == "absent" and worker.get("state") in ("idle", "blocked")):
        gate["message"] = f"Record confirmed non-delivery of {key} on {handle} with release --evidence {obs['id']}. Do not resend."
        return {"state": "unstarted", "gate": gate, "receipt": obs["id"]}
    return {"state": "uncertain", "gate": gate}


def effective_model(worker):
    model, _, effort = (full_model(worker) or "").partition("@")
    return (model.strip().lower() not in ("", "default", "inherit", "unknown")
            and effort in ("none", "minimal", "low", "medium", "high", "xhigh", "max", "persistent"))


def allows_model_change(data, task, attempt):
    # A dispatch exception accounts for the observed model, not a later switch.
    return any(e["task"] == task and e["attempt"] == attempt and "observed" not in e for e in data["exceptions"])


def observed_seat(worker, obs, fit):
    if not effective_model(worker) or not worker.get("routes") or not worker.get("collect"):
        return False
    env = worker.get("environment")
    if fit:
        return env == fit["environment"] and fit["route"] in worker["routes"] and fit["collect"] in worker["collect"]
    return not (worker.get("scarce") or obs.get("environments", {}).get(env, {}).get("scarce"))


def reservation_state(data, index, task, reserved, seated, at, known, fit):
    """A start is historical evidence, not permission. Entry, idle and absence cannot undo it.
    A prepared message requires its own receipt, even if the title alone would otherwise match."""
    title = reserved["title"]
    claim = launch_claim(data, task, reserved)
    send = reserved.get("send")
    settled = claim and claim["status"] == "done" and not seated
    receipt = claim["receipt"] if settled else None
    handles, proof, seat = index.handles(reserved), (receipt or {}).get("launch"), None
    bound = reserved.get("reuse")
    latest, matches = None, []
    for obs in index.observations:
        when = moment(obs["at"])
        workers = [w for w in obs["workers"] if w.get("title") == title or
                   (bound == w["handle"] and when >= moment(reserved["at"]))]
        if obs["scope"] == "workers":
            latest, matches = obs, [w["handle"] for w in workers]
        for worker in workers:
            if not working(worker):
                continue
            if (worker["handle"] in known or obs["scope"] != "workers" or not obs["complete"]
                    or len(workers) != 1 or worker.get("archived") is not False):
                continue
            # A legacy text-only receipt can only rely on evidence already recorded at settlement.
            if receipt and (not claim.get("checkedAt") or moment(obs["recordedAt"]) > moment(receipt["at"])):
                continue
            if not proof:
                proof = {"handle": worker["handle"], "observation": obs["id"], "startedAt": obs["at"]}
            if seated and worker["handle"] == proof["handle"]:
                seat = worker if observed_seat(worker, obs, fit) else None
                proof["observation"] = obs["id"]

    state = {"state": "unstarted", "claim": claim, "handles": handles, "matches": matches, "gate": None}
    if claim and claim.get("checkedAt") and claim["status"] != "done":
        full, _ = complete_view(data, at)
        checked = claim["title"]
        if (full and moment(full["at"]) >= moment(claim["checkedAt"]) and checked not in index.active
                and not any(w.get("title") == checked for w in full["workers"])):
            state["absent"] = full["id"]
    if send:
        state.update(delivery_state(data, index, send, at, bool(handles)))
        state["gate"]["state"] = state["state"]
        handles.add(send["handle"])
        return state

    if proof:
        handles.add(proof["handle"])
        if seated:
            handle = proof["handle"]
            first = index.active.get(title, {}).get(handle)
            if first:
                proof["startedAt"] = first["at"]
            for when, inbox in index.inboxes.get(handle, []):
                if when >= moment(proof["startedAt"]) and state.setdefault("inbox", inbox)["brief"] != inbox["brief"]:
                    state["conflict"] = True
    if not (settled or handles or len(matches) > 1 or matches and not seated):
        return state
    source = claim["id"] if settled else proof["observation"] if proof else title
    if (not proof or proof["handle"] in known or not latest or not latest["complete"] or seated and not seat
            or matches and matches != [proof["handle"]] or reserved.get("reuse") and reserved["reuse"] != proof["handle"]):
        details = " with the effective seat and routes" if seated else ""
        state.update(state="uncertain", gate={"kind": "launch-disputed", "operation": source,
                     "handle": (proof or {}).get("handle"),
                     "message": f"Reconcile a complete listing under `{title}`{details}. Do not send work or launch again."})
    elif reserved.get("unbound"):
        handle = proof["handle"]
        state.update(state="unbound", worker=seat, gate={"kind": "unbound", "operation": source, **proof,
                     "message": f"Bind the observed worker with reserve --task {task} --reuse {shlex.quote(handle)}. "
                                "Do not send work or launch again."})
    else:
        state.update(state="observed", worker=seat, gate={"kind": "launch-receipt", "operation": source, **proof,
                     "message": f"Record {source} with dispatch for {task} on {proof['handle']} only. "
                                "Do not send work or launch again."})
        if claim and claim.get("checkedAt") and claim.get("title") == title and claim["status"] != "done":
            full, _ = complete_view(data, at)
            if full and moment(full["at"]) >= moment(claim["checkedAt"]):
                state["settlement"] = proof
    return state


def settle(data, op_id, outcome, evidence, at=None):
    """Record what the host showed after an effect. outcome done, absent (it did not happen, so it may run
    again under a new intent) or failed."""
    op = next((o for o in data["operations"] if o["id"] == op_id), None)
    if op is None:
        raise LifecycleError(f"{op_id} is not a recorded operation")
    if op["status"] == "done":
        return op
    if op["action"] == "launch" and op.get("checkedAt") and outcome == "failed":
        raise LifecycleError("inspect the reserved title; settle a checked launch as done or confirmed absent")
    if outcome not in ("done", "absent", "failed"):
        raise LifecycleError("an operation's outcome is done, absent or failed")
    op["status"] = {"done": "done", "absent": "absent", "failed": "failed"}[outcome]
    op["receipt"] = {"at": at or now(), "outcome": outcome, "evidence": evidence, "epoch": data["epoch"]["id"]}
    return op


def transfer(data, old, new, grant, checkpoint, at=None):
    """Hand the run to a new writer: a new ownership revision, the old writer fenced out, and no effect
    until the new writer opens its own epoch with reconcile --entry."""
    if new in data["ownership"]["fenced"]:
        raise LifecycleError(f"{new} was fenced out by an earlier transfer; only a new grant to a new handle "
                             "can bring the run back")
    data["ownership"] = {"revision": data["ownership"]["revision"] + 1,
                         "fenced": data["ownership"]["fenced"] + [old],
                         "last": {"from": old, "to": new, "grant": grant, "checkpoint": checkpoint, "at": at or now()}}
    data["epoch"]["needsEntry"] = True
    return data["ownership"]


def archived_in(worker):
    return bool(worker) and worker.get("archived") is True


# --------------------------------------------------------------------------
# Reconciliation
# --------------------------------------------------------------------------

def wake(records, data, at=None):
    """A seated run needs an actual report path. Only legacy runs infer one from a grant or agent kind."""
    unsafe = []
    for a in records["attempts"]:
        if not a["running"] or a["term"] == "lead":
            continue
        if "reportGap" in a:
            if a["reportGap"]:
                unsafe.append({"task": a["task"], "handle": a["handle"], "why": a["reportGap"]})
            continue
        if a.get("collect") in WAKE_COLLECT or a.get("completion") in WAKE_COMPLETION:
            continue
        ok, _, _ = authorize(None, "monitor", a["handle"], data["grants"], at)
        if not ok:
            unsafe.append({"task": a["task"], "handle": a["handle"],
                           "why": "nothing will report it finished: inspect it without blocking or ask the owner "
                                  "once for monitoring"})
    return unsafe


def archive_receipts(records, data, at):
    """Group confirmed archives by observation. An effect's receipt must also postdate its last check."""
    if data["epoch"]["needsEntry"]:
        return {}
    unavailable = {records["writer"], *records["siblingHandles"], *records["busy"]}
    known = {a["handle"]: a["at"] for a in records["adopted"] if not a["closed"]}
    for attempt in records["attempts"]:
        handle = attempt["handle"]
        if attempt["term"] != "delegate" or attempt["running"] or attempt["closed"]:
            unavailable.add(handle)
        elif handle not in known or moment(attempt["startedAt"]) > moment(known[handle]):
            known[handle] = attempt["startedAt"]
    operations = {op["target"]: op for op in data["operations"] if op["action"] == "archive"
                  and op["status"] in ("intended", "uncertain", "done")}
    batches = {}
    for handle in sorted(known.keys() - unavailable):
        worker, obs, _ = latest_view(data, handle, at, since=known[handle])
        if (not archived_in(worker) or not obs["complete"] or worker.get("state") == "working"
                or moment(obs["at"]) < moment(data["epoch"]["startedAt"])):
            continue
        op = operations.get(handle)
        if op and moment(obs["at"]) < moment(op.get("checkedAt", op["intendedAt"])):
            continue
        batches.setdefault(obs["id"], {})[handle] = op
    return batches


def reconcile(records, data, at=None):
    """Compare what the run recorded with what the host showed this epoch. Returns the discrepancies, the
    permitted next actions and truthful counts. It never closes, launches or retries anything itself, and a
    worker the host did not show is never taken as closed.

    run.lifecycle_records supplies assignment history and identity, capacity and cleanup policy. The caller
    adds the current launch controls before reconciling."""
    at = at or now()
    full, full_why = complete_view(data, at)
    observed = {w["handle"]: w for w in (full["workers"] if full else [])}
    known = {a["handle"] for a in records["attempts"]} | {a["handle"] for a in records["adopted"]} | {records["writer"]}
    known.update(records.get("siblingHandles", []))
    discrepancies, actions, holds = [], [], []

    def flag(kind, **fields):
        discrepancies.append({"kind": kind, **fields})

    # A reservation owns its observed handles even when the lead has not recorded dispatch.
    settling = set()
    for handle, (name, slot) in records["detached"].items():
        known.add(handle)
        why = (f"{handle} started under `{slot['title']}`. Restore the original plan and preserve its result. "
               "If a replacement took this attempt, observe the original inactive before retrying. Do not launch again.")
        flag("detached-launch", task=name, handle=handle, why=why)
        holds.append({"task": name, "handle": handle, "why": why})
    for item in records["reserved"]:
        state = records["controls"]["reservations"][item["task"]]
        known.update(state["handles"], state["matches"])
        if gate := records["controls"]["advice"][item["task"]]:
            if gate.get("outcome"):
                settling.add(gate["operation"])
                actions.append({"do": "settle", "op": gate["operation"], "task": item["task"],
                                "outcome": gate["outcome"], "evidence": gate["evidence"], "why": gate["message"]})
            elif gate["kind"] in ("launch-receipt", "unbound") or gate["kind"] == "delivery" and state["state"] == "observed":
                flag("unrecorded-launch", task=item["task"], handle=gate["handle"], title=item["title"])
                action = "reserve" if gate["kind"] == "unbound" else "dispatch"
                actions.append({"do": action, "task": item["task"], "handle": gate["handle"], "why": gate["message"]})
            elif gate["kind"] in ("unused", "delivery") and state["state"] == "unstarted":
                actions.append({"do": "release", "task": item["task"], "evidence": state.get("receipt"), "why": gate["message"]})
            elif gate["kind"] == "delivery" or gate.get("prepare"):
                actions.append({"do": "inspect", "task": item["task"], "handle": gate["handle"], "why": gate["message"]})
            else:
                holds.append({"task": item["task"], "why": gate["message"]})
            continue
        if item.get("reuse"):
            actions.append({"do": "inspect", "task": item["task"], "handle": item["reuse"],
                            "why": "verify delivery on the original handle; a reused agent keeps its old title"})
            continue
        if not full or moment(full["at"]) < moment(item["at"]):
            holds.append({"task": item["task"], "why": f"reserved launch unknown: {full_why or 'observe after reservation'}"})
        elif claim := state["claim"]:
            holds.append({"task": item["task"], "why": f"reconcile {claim['id']} and its reserved title before release"})
        else:
            actions.append({"do": "release", "task": item["task"],
                            "why": "a complete observation shows no agent under the reserved title"})

    # Recorded attempts against the host's view: model, liveness, closure.
    unverified, inspections = [], {}
    for a in records["attempts"]:
        if a["term"] == "lead" or a["term"] == "helper":
            continue
        worker, obs, why = latest_view(data, a["handle"], at, since=a.get("startedAt"))
        if a["running"]:
            inspections[a["task"]] = None
        if worker is None and why is None:  # a fresh complete view that does not list it
            if not a["closed"]:
                flag("missing", task=a["task"], handle=a["handle"],
                     why="a complete observation did not list it; a missing observation is not a closure")
            continue
        if worker is None:
            if a["latest"] and not a["closed"]:
                unverified.append({"task": a["task"], "handle": a["handle"], "why": why})
            continue
        if a["latest"] and a["running"]:
            if archived_in(worker):
                flag("archived", task=a["task"], handle=a["handle"], why="the host shows this running attempt archived")
                continue
            # A later direct inspection can show a restart. It cannot clear an identity or model conflict.
            direct = a.get("inspected")
            if direct and moment(direct["at"]) > moment(obs["at"]):
                inspections[a["task"]] = direct
            elif worker.get("state") in (*OPEN_STATES, "unreachable"):
                inspections[a["task"]] = {"state": worker["state"], "at": obs["at"], "note": obs["source"]}
            if not worker.get("model") or "@" not in full_model(worker):
                unverified.append({"task": a["task"], "handle": a["handle"],
                                   "why": "the host did not report its model; unobserved is not compliance"})
            elif full_model(worker) != a["model"] and not allows_model_change(data, a["task"], a["attempt"]):
                flag("model-mismatch", task=a["task"], attempt=a["attempt"], handle=a["handle"],
                     recorded=a["model"], observed=full_model(worker))
                actions.append({"do": "reassign-or-except", "task": a["task"], "handle": a["handle"],
                                "why": f"it runs on {full_model(worker)}, not the recorded {a['model']}: stop it and "
                                       "launch on the seat, or record an exception with its reason"})
        if a["closed"] and not archived_in(worker):
            flag("close-unconfirmed", task=a["task"], handle=a["handle"],
                 why="the run records it closed and the host shows it open")

    for evidence, batch in archive_receipts(records, data, at).items():
        ops = [op["id"] for op in batch.values() if op and op["status"] != "done"]
        settling.update(ops)
        if len(batch) == 1 and ops:
            actions.append({"do": "settle", "op": ops[0], "outcome": "done", "evidence": evidence,
                            "why": f"observation {evidence} shows {next(iter(batch))} archived"})
        else:
            actions.append({"do": "record-close", "handles": list(batch), "evidence": evidence,
                            "why": "record confirmed archives together without another host call"})

    # Operations: an uncertain one is settled by a fresh observation or held with its dependents.
    for op in data["operations"]:
        if op["status"] not in ("intended", "uncertain") or op["id"] in settling:
            continue
        since = op.get("checkedAt", op["intendedAt"])
        worker, obs, why = latest_view(data, op["target"], at, since=since)
        if op["action"] == "delete":
            item = (full or {}).get("resources", {}).get(op["target"])
            if item and moment(full["at"]) >= moment(since) and (not item["present"] or op["status"] == "uncertain"):
                actions.append({"do": "settle", "op": op["id"], "outcome": "absent" if item["present"] else "done",
                                "evidence": full["id"], "why": f"observation {full['id']} identifies {op['target']}"})
                continue
            why = "observe the exact resource generation before settling"
        if op["action"] == "archive" and obs is not None and obs["complete"]:
            if op["status"] == "uncertain" and worker and worker.get("archived") is False:
                actions.append({"do": "settle", "op": op["id"], "outcome": "absent",
                                "why": f"observation {obs['id']} shows {op['target']} still open; settle it as "
                                       "absent, then reconcile before considering another archive"})
                continue
        if op["status"] == "uncertain":
            holds.append({"op": op["id"], "target": op["target"],
                          "why": f"{op['action']} may have run: {why or 'look it up on the host'}"})

    # Workers the host shows that no record holds.
    unmatched = []
    for handle, w in sorted(observed.items()):
        if handle in known or archived_in(w):
            continue
        cls = data["classified"].get(handle, {}).get("class", "unknown")
        unmatched.append({"handle": handle, "title": w.get("title"), "class": cls})
        if cls == "related":
            actions.append({"do": "adopt", "handle": handle,
                            "why": "classified related: adopt it with a note saying where its work is"})

    # Closures the run allows: archive only with authority, a fresh observation and no open operation on it.
    pending_approvals = []
    open_ops = {op["target"] for op in data["operations"] if op["action"] == "archive"
                and op["status"] in ("intended", "uncertain", "done")}
    for item in records["toClose"]:
        handle = item["agentId"]
        if handle in open_ops:
            continue
        worker, obs, why = latest_view(data, handle, at)
        if archived_in(worker):
            continue
        ok, reason, grant = archive_authority(handle, data["grants"], at, records["authority"], item["askOwner"])
        if not ok and grant:
            holds.append({"handle": handle, "why": reason})
        elif not ok:
            pending_approvals.append({"handle": handle, "task": item["task"], "why": reason})
        elif worker is None:
            holds.append({"handle": handle, "why": f"closing needs a fresh observation: {why or 'not listed'}"})
        else:
            actions.append({"do": "archive", "handle": handle, "grant": grant, "uniqueEvidence": worker.get("uniqueEvidence"),
                            "why": "handoff preserved and uniqueEvidence: [] confirmed; intend, check, archive and settle"})
    if pending_approvals:
        actions.append({"do": "ask-owner", "handles": [p["handle"] for p in pending_approvals],
                        "why": "one decision-needed card for every closure that needs the owner's leave"})

    retained = set(records.get("retained", []))
    running = {a["handle"] for a in records["attempts"] if a["running"]}
    finished_open = sorted(({a["handle"] for a in records["attempts"]
                             if a["latest"] and not a["running"] and not a["closed"] and a["term"] == "delegate"
                             and not archived_in(observed.get(a["handle"]))}
                            | {a["handle"] for a in records["adopted"]
                               if not a["closed"] and not archived_in(observed.get(a["handle"]))}) - running)
    open_workers = sorted({a["handle"] for a in records["attempts"]
                           if a["term"] == "delegate" and not a["closed"] and a["latest"]
                           and not archived_in(observed.get(a["handle"]))}
                          | set(finished_open)
                          | {u["handle"] for u in unmatched if u["class"] != "unrelated"})
    counts = {"openWorkers": len(open_workers), "finishedStillOpen": len(finished_open),
              "reserved": records["pendingCount"], "pendingApprovals": len(pending_approvals),
              "retained": len(retained & set(finished_open)),
              "unknown": sum(1 for u in unmatched if u["class"] == "unknown"),
              "uncertainOperations": sum(1 for op in data["operations"] if op["status"] == "uncertain")}
    idle = {}
    for handle, worker in observed.items():
        if handle == records["writer"] or handle in records.get("siblingHandles", []):
            continue
        worker = latest_view(data, handle, at)[0]
        if not worker or archived_in(worker) or worker.get("state") != "idle":
            continue
        if handle in running:
            idle[handle] = "handoff due"
        elif handle in retained:
            idle[handle] = "retained"
        elif handle in open_ops:
            idle[handle] = "closure in progress"
        elif any(item["handle"] == handle for item in pending_approvals):
            idle[handle] = "approval needed"
        elif any(item["agentId"] == handle for item in records["toClose"]):
            idle[handle] = "closure due"
        else:
            idle[handle] = records.get("idleReasons", {}).get(handle, "unknown")
    return {"epoch": data["epoch"]["id"], "ownershipRevision": data["ownership"]["revision"],
            "idle": idle,
            "observation": {"id": full["id"], "at": full["at"], "source": full["source"]} if full else None,
            "observationGap": full_why, "discrepancies": discrepancies, "unmatched": unmatched,
            "modelUnverified": unverified, "inspections": inspections, "holds": holds, "pendingApprovals": pending_approvals,
            "actions": actions, "wake": wake(records, data, at), "counts": counts}


def full_model(worker):
    model = worker.get("model")
    if worker.get("queued") or (model and "@" in model and worker.get("effort") and
                                model.partition("@")[2] != worker["effort"]):
        return ""
    return f"{model}@{worker['effort']}" if model and worker.get("effort") and "@" not in model else model


# --------------------------------------------------------------------------
# Launch eligibility
# --------------------------------------------------------------------------

def launch_slots(snapshot, handle=None, row=None, stop=""):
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


def launch_barrier(snapshot, name, reserved, handle=None, effect=None):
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
                    "message": "resolve the outstanding effect on this assignment before launching: "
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


def preflight(snapshot, assignment, handle, stage, at):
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
    if gate := launch_barrier(snapshot, name, reserved, handle, assignment.get("launchEffect")):
        if data and gate["kind"] in ("unbound", "launch-receipt") and gate["handle"] == handle:
            binding = reserved.get("assignment", {})
            if binding:
                claim = {k: v for k, v in (reserved.get("claim") or {}).items() if k != "location"}
                if (binding.get("plan") != assignment["plan"] or binding.get("seat") != task.get("seat")
                        or binding.get("model") != assignment["model"] or claim != task.get("fit", {})):
                    return refuse("assignment", "restore the original plan, seat, proof limits and issued brief for "
                                  f"{name}. Do not send work or launch again")
            state = snapshot["reservations"][name]
            if state.get("conflict"):
                return refuse("brief", f"reconcile conflicting inbox copies for {handle}. Do not send work again")
            if not (inbox := state.get("inbox")):
                return refuse("brief", f"retrieve {handle}'s saved brief and observe --inbox {shlex.quote(handle)} FILE "
                              "with a complete listing. Do not send work again")
            if not assignment["issued"]:
                return refuse("brief", f"restore the original full brief terms for {reserved['title']} with digest "
                              f"{inbox['digest']} issued by {gate['startedAt']}. Do not send work again")
            if handle in assignment["excluded"]:
                return refuse("independence", f"{handle} contributed to the work; choose an independent worker")
            assignment.update(inbox=inbox, receipt=inbox["receipt"])
        if gate["kind"] == "unbound" and stage == "reserve" and gate["handle"] == handle:
            # Account for the observed worker, never authorize a launch or a message.
            if fit := task.get("fit"):
                import resources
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
        return refuse("decision", f"{name} waits on decision {which}, which the owner has to answer first; "
                      f"{stop}see it with `{snapshot['listDecisions']}`, and once the owner has answered it, run next",
                      decisions=[ask["id"] for ask in asks])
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

    _, gate = launch_slots(snapshot, handle, row, stop)
    if gate:
        return gate

    if handle and handle in snapshot.get("stillWorking", {}).values():
        return refuse("busy-handle", f"{handle} is still working; observe it inactive before reuse")
    if stage == "reserve" and handle and not data and handle not in snapshot["holding"]:
        return refuse("reuse", "reuse requires a known, open, inactive worker with no other reservation")
    if data and not dispatch:
        full, why = complete_view(data, at)
        if not full or not data["epoch"]["id"] or data["epoch"]["needsEntry"]:
            return refuse("inventory", f"resume and observe all workers before reserving: {why or 'entry required'}")
        title = assignment["title"]
        if any(w.get("title") == title for w in full["workers"]):
            return refuse("matching-title", f"the host already shows {title}; reconcile instead of launching again")
        if handle:
            worker, _, _ = latest_view(data, handle, at)
            if (handle not in snapshot["holding"] or not worker or archived_in(worker)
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
        import resources
        full, why = complete_view(data, at)
        if not full or data["epoch"]["needsEntry"] or (dispatch and moment(full["at"]) < moment(reserved["at"])):
            return refuse("inventory", f"refresh all workers and environments after reserving: {why or 'stale inventory'}")
        profile = snapshot["profile"]
        # A later worker listing may omit provider data. It cannot clear a reported limit.
        last = max((o for o in reversed(data["observations"]) if profile in o.get("profiles", {})),
                   key=lambda o: moment(o["at"]), default=None)
        if last and last["profiles"][profile]["state"] == "limited":
            return refuse("provider", f"record the observed {profile} usage limit with sync --model-event before sending")
        if handle:
            worker, obs, why = latest_view(data, handle, at, since=reserved["at"] if dispatch else None)
            if (not worker or not obs["complete"] or worker.get("state") != "idle" or worker.get("archived") is not False
                    or handle in snapshot["retained"] or handle == snapshot["writer"]):
                return refuse("reuse", f"confirm an idle, unarchived and available worker: {why or handle}")
            if dispatch and not reuse and [w["handle"] for w in full["workers"] if w.get("title") == reserved["title"]] != [handle]:
                return refuse("matching-title", "observe exactly one new worker with the reserved title")
            if full_model(worker) != assignment["model"]:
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


# --------------------------------------------------------------------------
# Capacity across runs
# --------------------------------------------------------------------------

def capacity(runs, pool):
    """One pool of worker slots for every run under a root. runs is [{runId, running: [handle], reserved:
    [task], holding: [handle]}]. Handles are counted once, and a reservation counts like a running worker."""
    handles, reservations, per_run = set(), 0, {}
    for r in runs:
        mine = set(r["running"]) | set(r["holding"])
        per_run[r["runId"]] = len(mine) + len(r["reserved"])
        handles |= mine
        reservations += len(r["reserved"])
    used = len(handles) + reservations
    return {"pool": pool, "used": used, "free": max(0, pool - used), "byRun": per_run}
