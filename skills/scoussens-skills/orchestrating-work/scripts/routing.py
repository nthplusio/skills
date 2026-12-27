"""Optional goal mandates, specialist proposals, and acknowledgements. Only the lead writes these records."""

from copy import deepcopy
import hashlib
import json
import os
import re
from shlex import quote
from types import SimpleNamespace

import intake
import lifecycle
import persistence as store
from persistence import Refusal


INTENTS = ("explore", "design", "implement", "release")
LEAD_ACTIONS = ("record-ruling", "approve", "merge", "push", "publish", "archive")


def check(plan, settings):
    errors = []
    roles = {}
    for item in plan.get("mandates", []):
        if item["role"] in roles or item["role"] == "lead":
            errors.append(f"duplicate or reserved role: {item['role']}")
        roles[item["role"]] = item
        try:
            lifecycle.resolve_seat({**item, "name": item["role"]}, settings)
        except lifecycle.LifecycleError as err:
            errors.append(str(err))
    for task in plan["tasks"]:
        if task.get("mandate") and task["mandate"] not in roles:
            errors.append(f"{task['name']}: name an existing mandate")
    return errors


def reader(run, name):
    """Keep one active reader for a withdrawn member's conversations and goal-wide originals."""
    withdrawn = {w["run"] for w in run.goal.get("withdrawn", [])}
    if name in withdrawn:
        return next((member for member in run.goal["members"] if member not in withdrawn), None)
    return name


def requests(run):
    for item in run.lead.get("intake", {}).values():
        if item.get("direct") or item["goal"] != run.goal["id"]:
            continue
        owner = reader(run, item["run"]) if item["scope"] == "goal" else item["run"]
        if owner == run.workspace.name:
            yield item


def lead_reader(records, lead, goals):
    """One inbox, even if several goals share this conversation or all of them have settled."""
    goal = max(goals, key=lambda g: (g["status"] == "open", g["createdAt"], g["id"]))
    withdrawn = {w["run"] for w in goal.get("withdrawn", [])}
    member = next((name for name in goal["members"] if name not in withdrawn), goal["members"][0])
    return SimpleNamespace(lead=lead, goal=goal, workspace=records / member,
                           meta={"writer": lead["handle"], "root": str(records.parent)})


def open_reader(records, lead, goals):
    """Only a scoped stop needs the recorder's next-view receipt check to decide whether work can start."""
    reader = lead_reader(records, lead, goals)
    if reader.goal["status"] == "open":
        return reader
    stops = [g for g in goals if g["status"] == "accepted-with-limits"]
    for goal in sorted(stops, key=lambda g: (g["createdAt"], g["id"]), reverse=True):
        import run
        reader = lead_reader(records, lead, [goal])
        token = intake.recorded_view.set(True)
        try:
            reader.goal = run.Run(reader.workspace).goal
        except run.Refusal as err:
            raise Refusal(str(err)) from err
        finally:
            intake.recorded_view.reset(token)
        if reader.goal["status"] == "open":
            return reader


def direct_items(lead):
    """The current lead's own conversation. After a transfer, the new lead cannot read the old one's originals."""
    return [r for r in lead.get("intake", {}).values() if r.get("direct") and not r.get("replaced")
            and r["conversation"] == lead["handle"]]


def lead_range(run, host):
    """An incomplete range never introduces an owner or advances the event cursor."""
    lead = run.lead
    conversation = lead["handle"]
    if "through" not in host:
        return None
    messages = [m for m in host.get("messages", []) if m.get("conversation") == conversation]
    if "prompts" in host:
        if len(set(host["prompts"])) != len(host["prompts"]):
            raise intake.IncompleteRange("ambiguous prompt identity")
        cursor = lead.setdefault("cursors", {}).setdefault("lead", {})
        known = {r["source"] for r in direct_items(lead)}
        if "untracked" not in cursor:
            # Coverage includes relays and wakes, but only an original can start the inbox.
            earlier = sum(m["id"] not in known for m in messages[:-1])
            cursor.update(start=messages[-1]["id"] if earlier else None, untracked=earlier)
        if start := cursor.get("start"):
            if start not in host["prompts"]:
                raise Refusal("restore the original intake boundary")
            current = set(host["prompts"][host["prompts"].index(start):])
            messages = [m for m in messages if m["id"] in current or m["id"] in known]
    parts = []
    for message in messages:
        if intake.message_origin(message) != "original":
            continue
        if not isinstance(message.get("parts"), dict) or not message["parts"] or message.get("truncated"):
            raise Refusal("incomplete owner message")
        for part, spec in message["parts"].items():
            if not isinstance(spec, dict) or not intake.text(spec.get("goal")):
                raise Refusal("incomplete owner message part")
            owners = host["owners"].get(spec["goal"])
            if not isinstance(owners, list):
                raise Refusal("missing owner lookup")
            unverified = "prompts" in host and message["author"] is None
            if not unverified and message.get("author") not in owners:
                continue
            target = run
            if spec.get("goal") != run.goal["id"]:
                goals, _ = store.goals_of(store.records_of(run.workspace), lead["id"])
                matching = [g for g in goals if g["id"] == spec.get("goal")]
                if not matching:
                    continue
                target = lead_reader(store.records_of(run.workspace), lead, matching)
            if unverified:
                fields = {"host": host["host"], "conversation": conversation, "source": message["id"], "part": part,
                          "author": None, "revision": message["revision"], "at": message["at"],
                          "digest": hashlib.sha256(message["text"].encode()).hexdigest(),
                          "ownershipRevision": lead["ownershipRevision"]}
            else:
                proof = intake.observe(target, message.get("id"), conversation, part, message["author"], host=host,
                                       member=spec.get("scope"))
                fields = {key: proof[key] for key in ("host", "conversation", "source", "part", "author", "revision",
                                                      "at", "digest", "ownershipRevision")}
            fields["edited"] = bool(spec.get("edited") or message.get("edited"))
            # If the same original gains a byline later, keep the already routed request ID.
            key = intake.digest({**fields, "author": owners[0]} if unverified else fields)[:24]
            parts.append({**fields, "id": key, "direct": True, "goal": None, "run": None, "scope": spec["scope"],
                          "intent": spec["kind"]})
            if host["host"] == "Amp" and not unverified:
                parts[-1]["projection"] = proof
    return {"through": host["through"], "parts": parts}


def earlier_proofs(run):
    """Recheck each goal's earlier references, so next can rely on them without another export."""
    records = store.records_of(run.workspace)
    goals, _ = store.goals_of(records, run.lead["id"])
    proofs = []
    for goal in goals:
        if not (earlier := list(intake.earlier_observations(goal))):
            continue
        target = lead_reader(records, run.lead, [goal])
        try:
            host = intake.amp_snapshot(target)
        except Refusal:
            continue
        for old in earlier:
            try:
                fresh = intake.observe(target, old["source"], old["conversation"], old["part"], old["author"],
                                       host=host, member=old["permission"]["scope"])
            except Refusal:
                continue
            if intake.same(old, fresh):
                proofs.append(old)
    return proofs


def builtin_lead(run):
    """Whether this command runs in the lead's own conversation on a host the recorder reads itself."""
    return intake.builtin_claude(run) or (intake.builtin_amp() and os.getenv("AMP_CURRENT_THREAD_ID") == run.lead["handle"])


def capture(run):
    """Merge the complete lead projection into the existing intake, retaining earlier revisions for audit."""
    lead = run.lead
    if lead["status"] != "active":
        return None
    host = None
    try:
        host = intake.adapter(run)
        page = lead_range(run, host)
    except Refusal as err:
        if not (host or lead.get("cursors", {}).get("lead") or builtin_lead(run) or isinstance(err, intake.IncompleteRange)):
            return None
        lead.setdefault("cursors", {}).setdefault("lead", {})["gap"] = True
        return {"gap": "Restore the complete lead range and run intake-sync --role lead."}
    if page is None:
        return None
    if host["host"] == "Amp" and lead.get("ampReplies"):
        import amp_cards

        replies = host["ampTimeline"]["replies"]
        lead["ampReplies"] = {key: replies.get(key, {}).get("stamp") for key in lead["ampReplies"]}
        # Before the whole-option rule, even a bare letter could have an unchanged stamp.
        goals, _ = store.goals_of(store.records_of(run.workspace), lead["id"])
        for goal in goals:
            for link in goal.get("rulings", {}).values():
                proof = link["observation"]
                permission, source = proof["permission"], proof["source"]
                if "ampStamp" not in permission or not lead["ampReplies"].get(source):
                    continue
                try:
                    reply = amp_cards.recorded_reply(lead, host, source, permission)
                except Refusal:
                    lead["ampReplies"][source] = None
                    continue
                lead["ampReplies"][source] = reply["stamp"]
                if permission.get("purpose") == "budget":
                    choice = amp_cards.launch_choice(reply["text"])
                    if not choice or not choice.items() <= permission.items():
                        lead["ampReplies"][source] = None
    inbox = lead.setdefault("intake", {})
    current = {item["id"] for item in page["parts"]}
    sources = {(item["host"], item["conversation"], item["source"]) for item in page["parts"]}
    missing = []
    rewound = set(host.get("rewound", ()))
    for item in page["parts"]:
        if inbox.get(item["id"], {}).pop("rewound", None):
            del inbox[item["id"]]["replaced"]
    for old in direct_items(lead):
        if old["id"] not in current:
            if (old["host"], old["conversation"], old["source"]) in sources:
                old["replaced"] = True
            elif old["host"] == host["host"] and old["source"] in rewound:
                # The owner took the message back. It is not a gap, and it asks for nothing now.
                old.update(replaced=True, rewound=True)
            else:
                missing.append(old["id"])
    for item in page["parts"]:
        saved = inbox.setdefault(item["id"], item)
        if item["host"] == "Amp":
            if not item["author"] and saved["author"]:
                missing.append(item["id"])
            elif item["author"] and not intake.same(saved.get("projection", {}), item["projection"]):
                if not saved["author"]:
                    saved["bylineAdded"] = True
                saved.update(author=item["author"], projection=item["projection"])
        if saved.get("replaced"):
            missing.append(item["id"])
    cursor = lead.setdefault("cursors", {}).setdefault("lead", {})
    if missing:
        cursor["gap"] = True
        return {"gap": "Restore the missing lead originals and run intake-sync --role lead.", "missing": missing}
    if host["host"] == "Amp" and ((proofs := earlier_proofs(run)) or "earlierProofs" in lead):
        lead["earlierProofs"] = proofs
    cursor.update(through=page["through"], gap=False, ownershipRevision=lead["ownershipRevision"])
    return {"through": page["through"], "requests": [p["id"] for p in page["parts"]],
            "untracked": cursor.get("untracked", 0)}


def assigned_worker(records, goal, member, plans, route):
    """Completion preserves an assignment. Retirement or withdrawal ends it."""
    if member not in goal["members"] or any(w["run"] == member for w in goal.get("withdrawn", [])):
        return False
    if member not in plans:
        plan = json.loads((records / member / "plan.json").read_bytes())
        plans[member] = {t["name"]: t for t in plan["tasks"]}
    task = plans[member].get(route["link"])
    return (task is not None and task["type"] == "worker" and not task.get("supersededBy")
            and task.get("request") == route.get("primary", route["request"]))


def effective_route(records, lead, goal, item, plans):
    """Return the disposition that still applies to this original, including a releasable hold."""
    if not goal or item.get("replaced") or item["goal"] != goal["id"]:
        return None
    route = goal.get("routes", {}).get(item["id"])
    if not route or route["ownershipRevision"] != lead["ownershipRevision"]:
        return None
    if route["disposition"] == "attach":
        if not assigned_worker(records, goal, item["run"], plans, route):
            return None
        if not route.get("internal") and not intake.recorded_instruction(goal, route["observation"]):
            return None
    return route


def direct_pending(records, lead, goals):
    """The same read-only predicate drives the host check and the recorder's actions."""
    by_id = {g["id"]: g for g in goals}
    plans = {}
    todo = []
    for item in direct_items(lead):
        key = item["id"]
        route = effective_route(records, lead, by_id.get(item["goal"]), item, plans)
        if route and route["disposition"] != "hold":
            continue
        label = f"{item['source']} revision {item['revision']} part {item['part']}"
        who = "Owner request" if item["author"] else "Request (author unverified)"
        entry = {"id": key, "what": f"{who} {label}", "source": item["source"], "unverified": not item["author"],
                 "revision": item["revision"], "part": item["part"], "edited": item["edited"],
                 "do": f"Classify {label} with route --role lead --request {key} --disposition "
                       "status|clarification|lead|attach|hold --reason <why>. For work, sync the worker's request and add --link <task>."}
        if route:
            entry.update(waiting="the recorded release condition", what=f"Held {label}: {route['reason']}")
        todo.append(entry)
    return todo


def assign(run, args, data):
    mandate = next((m for m in run.plan.get("mandates", []) if m["role"] == args.role), None)
    if not mandate or not intake.text(args.next_action):
        raise Refusal("cite a mandate in this plan and give the specialist's next action")
    if args.handle_id and (run.pause or args.handle_id == run.meta["writer"] or args.handle_id in run.closed_handles()):
        raise Refusal("assign an open specialist handle in an unpaused scope")
    mandate = {**mandate, "goal": run.goal["id"]}
    mandates = run.goal.setdefault("mandates", {})
    if mandates.setdefault(args.role, mandate) != mandate:
        raise Refusal("this goal already has a different mandate for that role")
    run.lead.setdefault("roles", {})[args.role] = {"role": args.role}
    active = run.goal.setdefault("assignments", {})
    if active.get(args.role, run.workspace.name) != run.workspace.name:
        raise Refusal("replace the specialist in the run that owns the assignment")
    active[args.role] = run.workspace.name
    history = data.setdefault("assignments", {}).setdefault(args.role, [])
    current = history[-1] if history else None
    fields = {"handle": args.handle_id, "ownershipRevision": run.lead["ownershipRevision"], "mandate": mandate,
              "next": args.next_action, "claims": args.claim, "evidence": args.evidence}
    if current:
        fields.update(claims=args.claim or current["claims"], evidence=args.evidence or current["evidence"])
        if all(current[k] == v for k, v in fields.items()):
            return current
        if current["handle"] and current["handle"] != args.handle_id:
            # The outgoing cursor and replacement share one journal entry.
            recover_range(run, current["handle"])
    entry = {**fields, "previous": current and current["handle"],
             "goalRevision": run.goal["revision"], "assignedAt": store.now(),
             "routing": "direct" if args.handle_id else "unavailable: use bounded assignments and fresh briefs"}
    history.append(entry)
    entry["pending"] = [r["id"] for r in pending(run, ranges(run, data))]
    return entry


def proposal(run, host, conversation, source, part, revision, scope, intent, outcome):
    key = intake.identity(host, conversation, source, part)
    return {"id": key, "goal": run.goal["id"], "host": host, "conversation": conversation,
            "source": source, "part": part, "revision": revision, "scope": scope, "intent": intent, "outcome": outcome}


def record(run, receipt):
    key = receipt["id"]
    if not all(intake.text(receipt[k]) for k in ("revision", "scope", "outcome")) or receipt["intent"] not in INTENTS:
        raise Refusal("reconcile the missing revision, scope, intent or requested outcome")
    inbox = run.lead.setdefault("intake", {})
    if key in inbox:
        if not receipt.items() <= inbox[key].items():
            raise Refusal("conflicting payload for this source part; inspect the original before acting")
        return inbox[key]
    receipt.update(run=run.workspace.name, ownershipRevision=run.lead["ownershipRevision"], receivedAt=store.now())
    inbox[key] = receipt
    return receipt


def forward(run, args):
    return record(run, proposal(run, args.host, args.conversation, args.source_ref, args.part, args.revision,
                                args.scope, args.intent, args.outcome))


def assignment(run, role):
    history = lifecycle.load(run.workspace).get("assignments", {}).get(role, [])
    if not history or history[-1]["ownershipRevision"] != run.lead["ownershipRevision"]:
        raise Refusal("assign the role under current leadership before routing")
    return history[-1]


def conversations(run, role, data=None):
    """Old handles lose presentation rights, not their unread messages."""
    name = run.goal.get("assignments", {}).get(role)
    if not name or reader(run, name) != run.workspace.name:
        return []
    if data is None or name != run.workspace.name:
        data = lifecycle.load(run.workspace.parent / name)
    history = data.get("assignments", {}).get(role, [])
    return list(dict.fromkeys(item["handle"] for item in reversed(history)))


def source_range(run, conversation):
    prior = run.goal.get("interruptedRanges", {}).get(conversation)
    gap = {"gap": "No complete host range. Require direct forwarding and disclose the gap."}
    if prior:
        gap.update(interrupted=prior, cursor=prior["cursor"])
    try:
        host = intake.adapter(run)
    except Refusal:
        return gap
    if not conversation or (prior and prior["host"] != host["host"]):
        return gap
    key = intake.digest([host["host"], run.goal["id"], conversation])
    cursor = run.lead.get("cursors", {}).get(key)
    gap["cursor"] = cursor
    ranges = [r for r in host.get("ranges", []) if r.get("conversation") == conversation and r.get("after") == cursor]
    if not ranges and not prior:
        return gap
    known = prior["messages"] if prior else []
    expected = set(prior["requests"]) if prior else set()
    page = ranges[0] if len(ranges) == 1 else {}
    ids = page.get("messages")
    valid = (isinstance(ids, list) and all(map(intake.text, ids)) and len(ids) == len(set(ids)) and cursor not in ids
             and (ids[-1] if ids else cursor) == page.get("through"))
    outstanding = list(dict.fromkeys(known + (ids if valid else [])))
    gap["interrupted"] = {"host": host["host"], "cursor": cursor, "messages": outstanding, "requests": sorted(expected)}
    complete = valid and page.get("complete") is True and set(known) <= set(ids)
    if not complete and (not outstanding or ranges and not valid):
        return gap
    parts, answers = [], []
    for source in ids if complete else outstanding:
        matches = [m for m in host.get("messages", []) if m.get("conversation") == conversation and m.get("id") == source]
        if len(matches) != 1 or not isinstance(matches[0].get("parts"), dict):
            return gap
        original = matches[0]
        for part, spec in original["parts"].items():
            if not intake.text(part) or not isinstance(spec, dict) or not spec.get("goal"):
                return gap
            if spec["goal"] == run.goal["id"]:
                item = proposal(run, host["host"], conversation, source, part, original.get("revision"),
                                spec.get("scope"), spec.get("intent"), spec.get("outcome"))
                if intake.text(spec.get("resolves")):
                    resolved = run.goal.get("routes", {}).get(spec["resolves"], {})
                    if any(r.get("answer", {}).get("id") == item["id"]
                           for r in (resolved, *run.goal.get("routeHistory", []))):
                        continue
                    if resolved and spec.get("route") == resolved["id"] and not current(run, resolved, host):
                        answers.append(spec["resolves"])
                        continue
                route = run.goal.get("routes", {}).get(item["id"], {})
                if route.get("answer") and current(run, route, host):
                    item = run.lead["intake"][item["id"]]
                parts.append(item)
    inbox = run.lead.get("intake", {})
    seen = {p["id"] for p in parts}
    if not complete or not expected <= seen | inbox.keys():
        # Direct forwarding can account for known parts, but cannot advance an incomplete cursor.
        gap["interrupted"]["requests"] = sorted(expected | seen)
        gap["forwarded"] = all(inbox.get(key, {}).get("goal") == run.goal["id"] for key in expected | seen)
        return gap
    return {"cursor": cursor, "through": page["through"], "key": key, "parts": parts, "answers": answers}


def sync(run, args):
    if args.role == "lead":
        if args.conversation and args.conversation != run.lead["handle"]:
            raise Refusal("only the current lead conversation supplies direct requests")
        return capture(run) or {"gap": "The adapter supplies no complete lead range."}
    if args.conversation is None:
        return recover_range(run, assignment(run, args.role)["handle"])
    if args.conversation not in conversations(run, args.role):
        raise Refusal("cite a conversation assigned to this role and goal")
    return recover_range(run, args.conversation)


def recover_range(run, conversation):
    page = source_range(run, conversation)
    if "gap" in page:
        if "interrupted" in page:
            run.goal.setdefault("interruptedRanges", {})[conversation] = page["interrupted"]
        return page
    recovered = [record(run, part)["id"] for part in page["parts"]]
    if page["answers"]:
        return {"cursor": page["cursor"], "requests": recovered, "pendingAnswers": page["answers"]}
    run.goal.get("interruptedRanges", {}).pop(conversation, None)
    run.lead.setdefault("cursors", {})[page["key"]] = page["through"]
    return {"cursor": page["through"], "requests": recovered}


def ranges(run, data=None):
    pages = {}
    inbox = run.lead.get("intake", {})
    records = store.records_of(run.workspace)
    goals, _ = store.goals_of(records, run.lead["id"])
    if goals and lead_reader(records, run.lead, goals).workspace == run.workspace.resolve():
        cursor = run.lead.get("cursors", {}).get("lead", {})
        # Claude Code's session file is cheap to read, so a message typed since resume shows up at once.
        if not intake.builtin_claude(run) and ("untracked" in cursor or builtin_lead(run)):
            page = {"through": cursor.get("through"), "untracked": cursor.get("untracked", 0),
                    "pending": direct_pending(records, run.lead, goals)}
            if cursor.get("gap", True):
                page["gap"] = "Restore the complete lead range and run intake-sync --role lead."
            pages["lead"] = page
        elif page := capture(view := lead_reader(records, deepcopy(run.lead), goals)):
            page.pop("requests", None)
            pages["lead"] = {**page, "pending": direct_pending(records, view.lead, goals)}
    for role in run.goal.get("assignments", {}):
        for index, conversation in enumerate(conversations(run, role, data)):
            historical = index or run.goal["assignments"][role] != run.workspace.name
            if historical and not conversation:
                continue
            name = f"{role}:{conversation}" if historical else role
            page = source_range(run, conversation)
            info = pages[name] = {k: v for k, v in page.items() if k in ("cursor", "through", "gap")}
            if "interrupted" in page and not page.get("forwarded"):
                info["interrupted"] = True
            if historical:
                info.update(role=role, conversation=conversation)
            if "parts" in page:
                # A conflicting part would reject the entire sync. Reconcile its request first.
                conflicts = [p["id"] for p in page["parts"] if p["id"] in inbox
                             and not p.items() <= inbox[p["id"]].items()]
                if conflicts:
                    info["conflicts"] = conflicts
                info["needsSync"] = not conflicts and any(p["id"] not in inbox for p in page["parts"])
    return pages


def source_message(request, host):
    if request["host"] != host["host"]:
        raise Refusal("inspect the request on the originating host")
    matches = [m for m in host.get("messages", []) if m.get("id") == request["source"]
               and m.get("conversation") == request["conversation"]]
    if len(matches) > 1:
        raise Refusal("reconcile conflicting observations of the original request")
    return matches[0] if matches else {}


def source_digest(message, part):
    """An owner can answer an unverifiable relay. Bind that answer to what the host actually showed."""
    parts = message.get("parts")
    return intake.digest([message.get(k) for k in ("revision", "author", "at", "text")] +
                         [parts.get(part) if isinstance(parts, dict) else None])


def superseded(run, route):
    proof = route.get("answer") or route.get("observation")
    return (proof is not None and route["disposition"] != "decline" and proof["permission"]["kind"] in ("directive", "correction")
            and not intake.recorded_instruction(run.goal, proof))


def current(run, route, host):
    """The cursor says which messages were seen, not whether their words still match."""
    try:
        old = route.get("answer") or route.get("observation")
        if not old or superseded(run, route):
            return False
        if route.get("answer"):
            request = run.lead["intake"][route["request"]]
            if source_digest(source_message(request, host), request["part"]) != route["sourceDigest"]:
                return False
        fresh = intake.observe(run, old["source"], old["conversation"], old["part"], old["author"], host=host)
        return intake.same(old, fresh)
    except Refusal:
        return False


def check_answer(request, route, source, answer):
    if (answer["source"] == request["source"] and answer["conversation"] == request["conversation"]
            or source and intake.moment(answer["at"]) < intake.moment(source.get("at"))):
        raise Refusal("cite a fresh owner answer after the original request")
    intake.require(answer, resolves=request["id"], route=route["id"], scope=request["scope"],
                   sourceRevision=source.get("revision", request["revision"]))
    permission = answer["permission"]
    if permission["kind"] not in ("directive", "correction") and not (
            permission["kind"] == "ruling" and permission.get("changed") is False):
        raise Refusal("the owner must state the new requirement or explicitly confirm no change")


def answered(run, request, route, host):
    for message in host.get("messages", []):
        parts = message.get("parts")
        if not isinstance(parts, dict):
            continue
        for part, spec in parts.items():
            if not isinstance(spec, dict) or spec.get("route") != route["id"]:
                continue
            try:
                proof = intake.observe(run, message.get("id"), message.get("conversation"), part, message.get("author"), host=host)
                check_answer(request, route, source_message(request, host), proof)
            except Refusal:
                continue
            return True
    return False


def resolve(run, args, request, previous, result, host):
    if previous["disposition"] == "clarify" and not previous.get("ack"):
        raise Refusal("confirm delivery of the clarification before recording its answer")
    source = source_message(request, host)
    answer = intake.observe(run, args.answer_ref, args.conversation, args.part, args.principal, host=host)
    check_answer(request, previous, source, answer)
    if args.disposition == "decline":
        intake.require(answer, kind="ruling")
    elif args.disposition != "amend" or args.link != answer["id"] or not intake.recorded_instruction(run.goal, answer):
        raise Refusal("record the owner's new directive and amend with its ID, or cite an explicit no-change ruling")
    intake.remember(run, answer)
    result.update(answer=answer, sourceDigest=source_digest(source, request["part"]))


def internal_current(run, route):
    """An unsigned prompt can motivate internal work, never authorize an effect or ruling."""
    key = route["request"]
    item = run.lead["intake"][key]
    if (item.get("replaced") or route["ownershipRevision"] != run.lead["ownershipRevision"]
            or item["run"] != run.workspace.name):
        return False
    if intake.recorded_view.get() and not intake.builtin_claude(run):
        return not run.lead["cursors"]["lead"]["gap"]
    try:
        page = lead_range(run, intake.adapter(run))
        return bool(page and any(p["id"] == key for p in page["parts"]))
    except Refusal:
        return False


def route_direct(run, args):
    page = capture(run)
    if not page or page.get("gap") or args.request not in page["requests"]:
        raise Refusal("verify the current owner message and revision with intake-sync --role lead")
    if (args.role != "lead" or args.answer_ref or not intake.text(args.reason)
            or args.disposition not in ("status", "clarification", "lead", "hold", "attach")
            or (args.disposition == "lead") != bool(args.lead_action)):
        raise Refusal("give a reason and a disposition; only lead requires --lead-action")
    inbox = run.lead["intake"]
    first = inbox[args.request]
    group = [k for k in page["requests"] if inbox[k]["source"] == first["source"]]
    keys = group if args.whole_message else [args.request, *args.also]
    if len(set(keys)) != len(keys) or not set(keys) <= set(group):
        raise Refusal("choose distinct parts of the same current message")
    results = [route_part(run, args, inbox[key]) for key in keys]
    return results[0] if len(results) == 1 else {"routes": results}


def route_part(run, args, item):
    key = item["id"]
    routes = run.goal.setdefault("routes", {})
    previous = routes.get(key)
    result = {"request": key, "disposition": args.disposition, "reason": args.reason, "role": "lead",
              "link": args.link, "ownershipRevision": run.lead["ownershipRevision"], "to": item["conversation"]}
    if args.lead_action:
        if not item["author"] or item["edited"]:
            raise Refusal("hold for a verified unedited owner confirmation before recording lead work")
        result["action"] = args.lead_action
    if args.disposition == "attach" and args.request != key:
        result["primary"] = args.request
    records = store.records_of(run.workspace)
    goal = run.goal
    if item["goal"] and item["goal"] != run.goal["id"]:
        goals, faults = store.goals_of(records, run.lead["id"])
        goal = next((g for g in goals if g["id"] == item["goal"]), None)
        if faults or not goal:
            raise Refusal("restore the original goal before routing this part")
    plans = {run.workspace.name: run.tasks}
    prior = effective_route(records, run.lead, goal, item, plans)
    if (prior and item["run"] == run.workspace.name and result.items() <= prior.items()
            and result.get("primary") == prior.get("primary")):
        return prior
    if prior and prior["disposition"] != "hold":
        raise Refusal("this part already has a disposition; inspect the original route")
    if args.disposition in ("status", "clarification", "lead"):
        source = intake.identity(item["host"], item["conversation"], item["source"], item["part"])
        if any(d.get("id") == source and d["kind"] in ("directive", "correction")
               for d in run.goal.get("directives", [])):
            if args.lead_action != "record-ruling" or not any(
                    link["observation"]["id"] == source and link["observation"]["digest"] == item["digest"]
                    for link in run.goal.get("rulings", {}).values()):
                raise Refusal("attach or hold the recorded work directive, or link its ruling first")
    if args.lead_action:
        original = source_message(item, intake.adapter(run))
        parts = original["parts"]
        offset = parts[item["part"]].get("offset", 0)
        end = min((p["offset"] for p in parts.values() if p.get("offset", 0) > offset), default=None)
        words = original["text"][offset:end]
        marker = {"record-ruling": r"ruling|decision|D\d+[a-z]*", "approve": r"approve[d]?|approval"}.get(
            args.lead_action, args.lead_action)
        if (not re.search(rf"\b(?:{marker})\b", words, re.I)
                or re.search(r"\b(?:experiment|benchmark|prototyp|investigat|reproduc|profil|measur)\w*\b",
                             words + " " + args.reason, re.I)):
            raise Refusal("name only the lead action in the original; attach or hold new investigation")
    if args.disposition == "attach":
        if (not assigned_worker(records, run.goal, run.workspace.name, plans, result)
                or run.rows[args.link]["status"] != "pending" or run.rows[args.link].get("reserved")):
            raise Refusal("sync a pending worker task with this request ID before attaching it")
        if item["author"] is None:
            result["internal"] = True
        else:
            proof = intake.observe(run, item["source"], item["conversation"], item["part"], item["author"])
            if (item["edited"] or proof["digest"] != item["digest"] or proof["revision"] != item["revision"]
                    or not intake.recorded_instruction(run.goal, proof)):
                raise Refusal("record the unedited work directive before attaching it to a worker")
            result["observation"] = proof
    elif args.link:
        raise Refusal("only attach takes a worker link")
    if previous:
        run.goal.setdefault("routeHistory", []).append(previous)
    result["id"] = intake.digest(result)[:24]
    item.update(goal=run.goal["id"], run=run.workspace.name)
    routes[key] = result
    return result


def route(run, args):
    if (run.lead.get("intake", {}).get(args.request, {}).get("direct")
            or args.request not in run.lead.get("intake", {})):
        return route_direct(run, args)
    if args.disposition in ("status", "clarification", "lead", "hold") or args.also or args.whole_message or args.lead_action:
        raise Refusal("only an original in the lead conversation accepts that disposition")
    request = next((r for r in requests(run) if r["id"] == args.request), None)
    if not request or not intake.text(args.reason):
        raise Refusal("cite a local proposal and explain the disposition")
    routes = run.goal.setdefault("routes", {})
    previous = routes.get(args.request)
    result = {"request": args.request, "disposition": args.disposition, "role": args.role, "reason": args.reason,
              "link": args.link, "ownershipRevision": run.lead["ownershipRevision"], "to": request["conversation"]}
    if previous and all(previous[k] == v for k, v in result.items()):
        if superseded(run, previous):
            raise Refusal("the instruction was superseded; reconcile this route with the owner's replacement")
        answer = previous.get("answer")
        if not answer and not args.answer_ref:
            return previous
        if (answer and answer["source"] == args.answer_ref and answer["part"] == args.part
                and answer["conversation"] == (args.conversation or run.lead["handle"]) and answer["author"] == args.principal):
            return previous
    if args.role != "lead":
        assignment(run, args.role)
    if previous:
        host = intake.adapter(run)
        if previous["disposition"] != "clarify" and current(run, previous, host):
            raise Refusal("the request already has a disposition; reconcile the conflict")
        if args.answer_ref:
            resolve(run, args, request, previous, result, host)
        elif previous["disposition"] == "clarify" or args.disposition != "clarify":
            raise Refusal("cite a new owner answer with --answer-ref before changing this disposition")
        run.goal.setdefault("routeHistory", []).append(previous)
        result["previous"] = previous["id"]
    elif args.answer_ref:
        raise Refusal("cite a routed clarification or a changed original before recording an answer")
    elif args.disposition != "clarify":
        host = intake.adapter(run)
        principal = args.principal
        if args.disposition == "decline" and not principal:
            principal = source_message(request, host).get("author")
        proof = intake.observe(run, request["source"], request["conversation"], request["part"], principal, host=host)
        if proof["id"] != request["id"] or proof["revision"] != request["revision"]:
            raise Refusal("the original does not match this request's source and revision")
        intake.require(proof, intent=request["intent"], outcome=request["outcome"], scope=request["scope"])
        intake.remember(run, proof)
        instruction = intake.recorded_instruction(run.goal, proof, decline=args.disposition == "decline")
        if (request["intent"] == "implement" or proof["permission"]["kind"] in ("directive", "correction")) and not instruction:
            raise Refusal("record the current work directive before routing implementation; never reuse a superseded request")
        if args.disposition == "attach" and args.link not in run.tasks:
            raise Refusal("attach to an existing task")
        if args.disposition == "amend" and (not instruction or args.link != args.request):
            raise Refusal("record and cite the authenticated work directive before amending the goal")
        if args.disposition == "new-goal":
            goals, faults = store.goals_of(store.records_of(run.workspace), run.lead["id"])
            if faults or args.link == run.goal["id"] or args.link not in {g["id"] for g in goals if g["status"] == "open"}:
                raise Refusal("cite a distinct open goal under this leadership")
        result["observation"] = proof
    result["id"] = intake.digest(result)[:24]
    routes[args.request] = result
    return result


def acknowledge(run, args):
    item = run.goal.get("routes", {}).get(args.request)
    if not item:
        raise Refusal("route the request first")
    if item.get("ack"):
        return item
    if item["role"] != "lead" and assignment(run, item["role"])["handle"] != args.presenter:
        raise Refusal("only the current assigned handle may present that role's response")
    if not args.presenter or (item["role"] == "lead" and args.presenter != run.lead["handle"]):
        raise Refusal("use the current presenter or report direct routing unavailable")
    host = intake.adapter(run)
    if host["host"] != run.lead["intake"][args.request]["host"]:
        raise Refusal("inspect delivery on the originating host")
    deliveries = [d for d in host.get("deliveries", []) if d.get("route") == item["id"] and d.get("to") == item["to"]
                  and d.get("presenter") == args.presenter and intake.text(d.get("id"))]
    if len(deliveries) != 1 or deliveries[0].get("state") != "delivered":
        raise Refusal("delivery is unconfirmed; inspect the destination before resending")
    item["ack"] = deliveries[0]["id"]
    return item


def pending(run, pages):
    todo = []
    for name, page in pages.items():
        if name == "lead":
            todo.extend(page["pending"])
            if page.get("gap"):
                todo.append({"id": "range:lead", "what": "Lead conversation lookup incomplete",
                             "waiting": "the host", "do": page["gap"]})
            continue
        command = f"intake-sync --role {quote(page.get('role', name))}"
        if page.get("conversation"):
            command += f" --conversation {quote(page['conversation'])}"
        if any(run.lead["intake"][key]["goal"] != run.goal["id"] for key in page.get("conflicts", [])):
            todo.append({"id": f"range:{name}", "what": f"Conflicting goal for a source part in {name}",
                         "do": "Reconcile the original goal with the host and forward new work under a fresh source."})
        elif page.get("interrupted"):
            todo.append({"id": f"range:{name}", "what": f"Incomplete source range for {name}", "waiting": "the host",
                         "do": f"Require direct forwarding or restore the complete range and run {command}."})
        elif page.get("needsSync"):
            todo.append({"id": f"range:{name}", "what": f"Unread messages for {name} through {page['through']}",
                         "do": f"Run {command} to recover missed requests before routing."})
    local = list(requests(run))
    if not local:
        return todo
    try:
        host = intake.adapter(run)
    except Refusal:
        host = None
    for item in local:
        result = run.goal.get("routes", {}).get(item["id"])
        entry = {"id": item["id"], "what": f"Pending {item['intent']} request from {item['conversation']}"}
        if not result:
            step = "Verify the original, then route the proposal. If verification is unavailable, clarify once."
        elif result["disposition"] != "clarify" and (not host or not current(run, result, host)):
            if superseded(run, result):
                entry["what"] += ": the owner superseded the instruction"
                step = (f"Use route --request {item['id']} --answer-ref with the owner's replacement for {result['id']} "
                        "or clarify once. Acknowledge the new disposition.")
            else:
                entry["what"] += ": original or answer changed or unavailable"
                step = (f"Inspect the source of {item['id']}. Restore the observation, clarify once or use route "
                        f"--answer-ref with an owner response to {result['id']}.")
        elif not result.get("ack"):
            step = f"Inspect delivery to {result['to']} before resending. Record the receipt with acknowledge."
        elif result["disposition"] == "clarify":
            entry["what"] = f"Owner clarification for {item['source']}: {result['reason']}"
            if not host or not answered(run, item, result, host):
                entry["waiting"] = "the owner"
            step = f"After the owner answers {result['id']}, use route --request {item['id']} --answer-ref <message>."
        else:
            continue
        todo.append({**entry, "do": step})
    return todo


def commands(command, handler):
    def write(name, transition):
        parser = command(name, handler, writes=True)
        parser.set_defaults(transition=transition)
        return parser

    p = write("assign-role", assign)
    p.add_argument("--role", required=True)
    p.add_argument("--handle-id")
    p.add_argument("--next-action", required=True)
    p.add_argument("--claim", action="append", default=[])
    p.add_argument("--evidence", action="append", default=[])
    p = write("intake", forward)
    for field in ("host", "conversation", "source-ref", "revision", "scope", "outcome"):
        p.add_argument(f"--{field}", required=True)
    p.add_argument("--intent", choices=INTENTS, required=True)
    p.add_argument("--part", default="1")
    p = write("intake-sync", sync)
    p.add_argument("--role", required=True)
    p.add_argument("--conversation", help="an earlier conversation of this role with outstanding requests")
    p = write("route", route)
    p.add_argument("--request", required=True)
    batch = p.add_mutually_exclusive_group()
    batch.add_argument("--also", action="append", default=[], help="another request ID from the same message; repeat")
    batch.add_argument("--whole-message", action="store_true")
    p.add_argument("--lead-action", choices=LEAD_ACTIONS)
    p.add_argument("--disposition", choices=("clarify", "attach", "amend", "new-goal", "decline",
                                            "status", "clarification", "lead", "hold"), required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--principal")
    p.add_argument("--link")
    p.add_argument("--answer-ref")
    p.add_argument("--conversation")
    p.add_argument("--part", default="1")
    p = write("acknowledge", acknowledge)
    p.add_argument("--request", required=True)
    p.add_argument("--presenter", required=True)
