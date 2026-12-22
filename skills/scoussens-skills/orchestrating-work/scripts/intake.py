"""Lead-only intake. The trusted host adapter supplies a local snapshot, never a worker's attachment."""

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

import lifecycle
import persistence as store
from persistence import Refusal


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def text(value):
    return isinstance(value, str) and bool(value.strip())


def moment(value):
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if at.tzinfo and at <= datetime.now(timezone.utc):
            return at
    except (ValueError, AttributeError, TypeError):
        pass
    raise Refusal("host observation needs an original timestamp with offset, not in the future")


def amp_control(words, goal, member):
    """The whole owner message supplies the scope. Recorder arguments never fill in missing terms."""
    if words == f"Cancel goal {goal}":
        return {"kind": "cancel", "goal": goal, "scope": "goal"}
    match = re.fullmatch(r"(?:(Allow|Deny) (\S+) on (\S+)|Revoke (\S+)) for goal (\S+)"
                         r"(?: run (\S+))?(?: to (\S+))?(?: until (\S+))?", words)
    if not match:
        return None
    effect, action, target, grant, named, scope, recipient, until = match.groups()
    if named != goal or scope not in (None, member):
        return None
    if grant:
        if recipient or until:
            return None
        return {"kind": "revoke", "goal": goal, "scope": scope or "goal", "grant": grant}
    if action not in (*lifecycle.GUARDED, "*") or (action == "transfer") != bool(recipient):
        return None
    if until:
        try:
            if not datetime.fromisoformat(until.replace("Z", "+00:00")).tzinfo:
                return None
        except ValueError:
            return None
    return {"kind": "grant", "goal": goal, "scope": scope or "goal", "effect": effect.lower(),
            "action": action, "target": target, "recipient": recipient, "until": until}


def amp_snapshot(run):
    """Build the private observations in the consuming process. Never save the export or reuse a previous read."""
    if not hasattr(run, "lead"):
        raise Refusal("restore the lead and goal before looking up owner messages")
    lead, goal = run.lead, run.goal["id"]
    thread, owner = os.getenv("AMP_CURRENT_THREAD_ID"), os.getenv("AMP_USER_ID")
    if (not text(owner) or not text(thread) or thread != lead["handle"] or thread != run.meta["writer"]
            or lead["status"] != "active" or run.goal["lead"] != lead["id"] or run.workspace.name not in run.goal["members"]
            or not text(lead.get("lineage")) or type(lead.get("ownershipRevision")) is not int
            or lead["ownershipRevision"] < 1):
        raise Refusal("original host observation requires the active lead in its own authenticated Amp thread")
    owners = {p["principal"] for p in lead["principals"] if p["host"] == "Amp" and p["goal"] == goal}
    if owners and owner not in owners:
        raise Refusal("the current Amp account does not own this goal")
    try:
        result = subprocess.run(["amp", "threads", "export", thread], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                check=True, timeout=30)
        export = json.loads(result.stdout)
        if (not isinstance(export, dict) or export.get("id") != thread or export.get("creatorUserID") != owner
                or export.get("truncated", False) is not False or export.get("complete", True) is not True
                or export.get("hasMore", False) is not False or not isinstance(export.get("meta", {}), dict)
                or export.get("meta", {}).get("deleted")
                or not isinstance(export.get("messages"), list) or not all(isinstance(m, dict) for m in export["messages"])):
            raise ValueError
    except (OSError, subprocess.SubprocessError, ValueError):
        raise Refusal("cannot verify the Amp owner or full lead thread export; restore access and retry amp-sources") from None
    created, observed = moment(run.goal["createdAt"]), datetime.now(timezone.utc)
    ids = Counter(m["protocolMessageID"] for m in export["messages"] if text(m.get("protocolMessageID")))
    messages = []
    for message in export["messages"]:
        ref, version = message.get("protocolMessageID"), message.get("protocolMessageVersion")
        meta, content = message.get("meta"), message.get("content")
        if (message.get("role") != "user" or not text(ref) or ids[ref] != 1 or type(version) is not int or version != 0
                or message.get("editedAt") is not None or message.get("deleted") or message.get("truncated")
                or not isinstance(meta, dict) or meta.get("fromUserID") != owner or meta.get("fromWebOrApp") is not True
                or any(meta.get(key) is not None for key in ("fromExecutorThreadID", "threadSend", "fromToolUseID"))
                or not isinstance(content, list) or not all(isinstance(c, dict) for c in content)):
            continue
        visible = [c for c in content if c.get("hidden") is not True]
        if len(visible) != 1 or visible[0].get("type") != "text" or not text(visible[0].get("text")):
            continue
        words = visible[0]["text"]
        if not (part := amp_control(words, goal, run.workspace.name)):
            continue
        try:
            at = moment(message.get("createdAt"))
        except Refusal:
            continue
        if not created <= at <= observed:
            continue
        messages.append({"conversation": thread, "id": ref, "author": owner, "revision": str(version),
                         "at": message["createdAt"], "observedAt": observed.isoformat(), "text": words, "parts": {"1": part}})
    return {"host": "Amp", "lead": lead["id"], "lineage": lead["lineage"], "ownershipRevision": lead["ownershipRevision"],
            "owners": {goal: [owner]}, "messages": messages}


def adapter(run):
    """Only the lead's adapter sets this environment. No command accepts a path or a claim of authorship."""
    if "ORCHESTRATE_OBSERVATIONS" not in os.environ and os.getenv("AMP_CURRENT_THREAD_ID"):
        return amp_snapshot(run)
    path = Path(os.getenv("ORCHESTRATE_OBSERVATIONS", ""))
    try:
        if not path.is_absolute() or not path.is_file() or Path(run.meta["root"]).resolve() in path.resolve().parents:
            raise ValueError
        host = json.loads(path.read_bytes())
        if (not isinstance(host, dict) or not text(host.get("host")) or host.get("lead") != run.lead["id"]
                or host.get("lineage") != run.lead["lineage"]
                or host.get("ownershipRevision") != run.lead["ownershipRevision"]
                or not isinstance(host.get("owners"), dict)
                or not isinstance(host["owners"].get(run.goal["id"], []), list)):
            raise ValueError
        for key in ("messages", "rules", "ranges", "deliveries", "destinations"):
            if not isinstance(host.get(key, []), list) or not all(isinstance(m, dict) for m in host.get(key, [])):
                raise ValueError
    except (OSError, ValueError, TypeError):
        raise Refusal("original host observation unavailable for this ownership revision; retain the proposal "
                      "with intake and ask once for confirmation through a verifiable channel")
    if host["host"].casefold() == "amp":
        # Keep specialist evidence, but never let a saved control outlive its original.
        fresh = amp_snapshot(run)
        host["messages"] = [m for m in host.get("messages", []) if isinstance(m.get("parts"), dict)
                            and not any(isinstance(p, dict) and p.get("kind") in ("grant", "revoke", "cancel")
                                        for p in m["parts"].values())] + fresh["messages"]
        host["owners"].update(fresh["owners"])
    return host


def identity(host, conversation, source, part):
    if not all(map(text, (host, conversation, source, part))):
        raise Refusal("missing stable source identity; inspect the original before routing")
    return digest([host, conversation, source, part])[:24]


def observe(run, source, conversation, part, principal, *, rule=False, words=None, host=None, member=None):
    if host is None:
        host = adapter(run)
    conversation = "host-rule" if rule else conversation or run.lead["handle"]
    key = identity(host["host"], conversation, source, part)
    matches = [m for m in host.get("rules" if rule else "messages", []) if m.get("id") == source
               and (rule or m.get("conversation") == conversation)]
    if len(matches) != 1:
        if host["host"] == "Amp":
            raise Refusal("run intake.py amp-sources <workspace> in the lead thread; use --source-ref with the "
                          "unedited owner's message ID and --principal with its author. For missing scope, ask for "
                          "one direct confirmation in the form in references/amp.md")
        raise Refusal("need one matching original host observation; reconcile missing or conflicting sources")
    original = matches[0]
    if not text(original.get("revision")) or not text(original.get("text")):
        raise Refusal("the original host observation needs exact words and a stable revision")
    if words is not None and original["text"] != words:
        raise Refusal("the words differ from the observed original; reconcile the edit")
    observed = moment(original.get("observedAt"))
    if moment(original.get("at")) > observed:
        raise Refusal("the observation predates the original")
    if not text(principal) or original.get("author") != principal:
        raise Refusal("the principal is not the observed author")
    if not rule and principal not in host["owners"].get(run.goal["id"], []):
        raise Refusal("the observed author does not own this goal")
    parts = original.get("parts")
    permission = parts.get(part) if isinstance(parts, dict) else None
    if member and member != "goal" and member not in run.goal["members"]:
        raise Refusal("the observed source belongs to another goal")
    if (not isinstance(permission, dict) or not text(permission.get("kind")) or permission.get("goal") != run.goal["id"]
            or permission.get("scope") not in ("goal", member or run.workspace.name)):
        raise Refusal("the observed source part does not authorize this goal or run")
    if rule and (original.get("active") is not True or not text(original.get("restrictions"))
                 or original.get("requiresOwner") is not False or permission.get("action") not in ("archive", "launch")):
        raise Refusal("revoked or restricted host rule; a rule cannot supply owner consent")
    return {"id": key, "host": host["host"], "conversation": conversation, "source": source, "part": part,
            "author": principal, "at": original["at"], "observedAt": original["observedAt"],
            "revision": original["revision"], "digest": hashlib.sha256(original["text"].encode()).hexdigest(),
            "ownershipRevision": run.lead["ownershipRevision"], "permission": permission,
            "restrictions": original.get("restrictions") if rule else None}


def same(left, right):
    return {**left, "observedAt": None} == {**right, "observedAt": None}


def require(proof, **fields):
    if any(proof["permission"].get(key) != value for key, value in fields.items()):
        raise Refusal("the original observation does not authorize this action, target or scope")


def grant_source(run, args):
    if not args.authenticated or args.source_channel not in lifecycle.AUTHORITATIVE:
        raise Refusal("a quotation is not a grant. Supply the original with --source-channel owner-direct "
                      "--authenticated --source-ref <message-id> --principal <owner-id> and matching scope")
    proof = observe(run, args.source_ref, args.conversation, args.part, args.principal,
                    rule=args.source_channel == "host-rule")
    if not args.revoke:
        require(proof, kind="grant", action=args.action, target=args.target, recipient=args.recipient,
                until=args.until, effect="deny" if args.deny else "allow")
    return proof


def current_grants(run, data):
    """Verify whichever observation permits acting: the grant itself or the release of a prohibition."""
    host = None
    for grant in data["grants"]:
        denial = grant["effect"] == "deny"
        if denial and not grant["revoked"]:
            yield grant
            continue
        source = grant["source"]
        record = grant["revoked"] if denial else source
        valid = False
        if old := record.get("observation"):
            ref = record["source"] if denial else source["ref"]
            try:
                host = host or adapter(run)
                proof = observe(run, ref, old["conversation"], old["part"], grant["principal"],
                                rule=source["channel"] == "host-rule", host=host)
                if denial:
                    lifecycle.check_revocation(grant, proof)
                else:
                    require(proof, kind="grant", action=grant["action"], target=grant["target"],
                            recipient=grant["scope"], until=grant["validUntil"], effect=grant["effect"])
                valid = same(old, proof)
            except (Refusal, lifecycle.LifecycleError):
                valid = False
        if valid:
            yield grant
        elif denial:
            yield {**grant, "revoked": None}


def recorded_instruction(goal, proof, *, decline=False):
    """A withdrawn proposal may still be declined, but it no longer authorizes work."""
    import directives
    events = directives.instructions(goal).values() if decline else directives.obligations(goal)
    return any(d["id"] == proof["id"] and same(d["observation"], proof) for d in events)


def launch_holds(run, data):
    """Only hold the dependent assignment. A discussion or a quotation never authorizes production."""
    held = {}
    grants = list(current_grants(run, data))
    for name, task in run.tasks.items():
        if grants and (why := lifecycle.launch_denial(grants, name, run.at.isoformat())):
            held[name] = why
            continue
        if rule := task.get("launchRule"):
            matching = [g for g in grants if g["source"]["channel"] == "host-rule" and g["source"]["ref"] == rule]
            if not lifecycle.authorize(None, "launch", name, matching, run.at.isoformat())[0]:
                held[name] = f"Recheck the kickoff rule {rule} and its effective restrictions before launching {name}."
        if request := task.get("request"):
            route = getattr(run, "goal", {}).get("routes", {}).get(request, {})
            proof = route.get("observation", {})
            if (route.get("disposition") != "attach" or route.get("link") != name
                    or route.get("ownershipRevision") != run.lead["ownershipRevision"]
                    or proof.get("permission", {}).get("intent") != "implement"
                    or run.lead.get("intake", {}).get(request, {}).get("run") != run.workspace.name):
                held[name] = f"Verify and route implementation request {request} before launching {name}."
                continue
            if not recorded_instruction(run.goal, proof):
                held[name] = (f"The instruction for {request} is missing or superseded. Retire {name} or attach "
                              "a current implementation request and sync the plan.")
                continue
            try:
                fresh = observe(run, proof["source"], proof["conversation"], proof["part"], proof["author"])
                if not same(proof, fresh):
                    raise Refusal("the implementation request changed; reconcile it before launching")
            except Refusal as err:
                held[name] = str(err)
    return held


def control_time(event):
    return moment((event.get("observation") or event)["at"])


def pauses(run):
    """Replay the owner's order, keeping record order only for equal timestamps."""
    held = {}
    host = None
    controls = (e for e in run.goal.get("directives", []) if e["kind"] in ("pause", "resume"))
    for event in sorted(controls, key=control_time):
        scope = event.get("scope", "goal")
        if event["kind"] == "pause":
            held[scope] = event
        elif held.get(scope, {}).get("source") == event["pauseRef"]:
            held[scope] = {**held[scope], "disputedRelease": event["source"]}
            if not (old := event.get("observation")):
                continue
            try:
                host = host or adapter(run)
                fresh = observe(run, event["source"], old["conversation"], old["part"], event["principal"],
                                host=host, member=scope)
                require(fresh, kind="resume", scope=scope, pauseRef=event["pauseRef"])
            except Refusal:
                continue
            if same(old, fresh):
                held.pop(scope)
    return held


def event_for(run, args, host):
    proof = observe(run, args.source_ref, args.conversation, args.part, args.principal, words=args.text, host=host)
    require(proof, kind=args.kind, scope=args.scope)
    event = {"kind": args.kind, "source": args.source_ref, "principal": args.principal, "text": args.text,
             "scope": args.scope, "observation": proof, "id": proof["id"]}
    if args.kind == "resume":
        if not args.pause_ref:
            raise Refusal("resume requires --pause-ref naming the pause's source message")
        require(proof, pauseRef=args.pause_ref)
        current = run.pauses.get(args.scope)
        if current and current["source"] == args.pause_ref and moment(proof["at"]) < control_time(current):
            raise Refusal("the release predates the pause it names")
        event["pauseRef"] = args.pause_ref
    elif args.pause_ref:
        raise Refusal("--pause-ref belongs only to record --kind resume")
    if args.kind == "pause":
        condition = proof["permission"].get("release")
        if not text(condition):
            raise Refusal("a pause requires the observed release condition")
        event["release"] = condition
    if args.kind in ("directive", "correction"):
        event["changed"] = args.kind == "correction" or proof["permission"].get("changed") is not False
    if args.kind in ("delivery", "cancel", "release-lead") and args.scope != "goal":
        raise Refusal("this action requires goal-wide authority")
    if args.kind == "withdraw":
        event["run"] = run.workspace.name
    return event


def remember(run, proof):
    """An edit to any part of the same original requires inspection before a second use."""
    originals = run.lead.setdefault("originals", {})
    key = digest([proof[k] for k in ("host", "conversation", "source")])
    signature = {k: proof[k] for k in ("author", "revision", "digest", "at")}
    receipt = originals.setdefault(key, {**signature, "parts": {}})
    part = digest([proof["permission"], proof["restrictions"]])
    if (any(receipt[k] != v for k, v in signature.items())
            or receipt["parts"].setdefault(proof["part"], part) != part):
        raise Refusal("conflicting source revision; reconcile the edit before acting")
    if proof["conversation"] != "host-rule":
        owner = {"host": proof["host"], "principal": proof["author"], "goal": run.goal["id"],
                 "ownershipRevision": proof["ownershipRevision"]}
        if owner not in run.lead["principals"]:
            run.lead["principals"].append(owner)


def save(run, label, *, data=None):
    records = store.records_of(run.workspace)
    writes = []
    for path, record in ((store.lead_path(records, run.lead["id"]), run.lead),
                         (store.goal_path(records, run.goal["id"]), run.goal),
                         (run.workspace / lifecycle.SIDECAR, data)):
        if record is None:
            continue
        if path.exists() and json.loads(path.read_bytes()) == record:
            continue
        if record is not data:
            record["revision"] += 1
        writes.append((path, store.file_sha(path), store.encode(record)))
    if writes:
        store.commit(records, label, writes)
        run.refresh_views()
        store.saved(run.workspace)
    return bool(writes)


if __name__ == "__main__":
    import argparse
    import run as recorder

    parser = argparse.ArgumentParser(description="List scoped Amp originals without printing the owner's words.")
    parser.add_argument("command", choices=["amp-sources"])
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    try:
        snapshot = amp_snapshot(recorder.Run(args.workspace))
    except (Refusal, recorder.Refusal) as error:
        parser.error(str(error))
    print(json.dumps([{**{key: m[key] for key in ("id", "author", "revision", "at")}, "kind": m["parts"]["1"]["kind"]}
                      for m in snapshot["messages"]]))
