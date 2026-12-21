"""Optional goal mandates, specialist proposals, and acknowledgements. Only the lead writes these records."""

import intake
import lifecycle
import persistence as store
from persistence import Refusal


INTENTS = ("explore", "design", "implement", "release")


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


def requests(run):
    """Keep one active reader for later edits to a withdrawn member's goal-wide originals."""
    withdrawn = {w["run"] for w in run.goal.get("withdrawn", [])}
    successor = next((name for name in run.goal["members"] if name not in withdrawn), None)
    for item in run.lead.get("intake", {}).values():
        if item["goal"] != run.goal["id"]:
            continue
        owner = successor if item["scope"] == "goal" and item["run"] in withdrawn else item["run"]
        if owner == run.workspace.name:
            yield item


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
    entry = {**fields, "previous": current and current["handle"], "pending": [r["id"] for r in pending(run, {})],
             "goalRevision": run.goal["revision"], "assignedAt": store.now(),
             "routing": "direct" if args.handle_id else "unavailable: use bounded assignments and fresh briefs"}
    history.append(entry)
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


def source_range(run, conversation):
    gap = "No complete host range. Require direct forwarding and disclose the gap."
    try:
        host = intake.adapter(run)
    except Refusal:
        return {"gap": gap}
    if not conversation:
        return {"gap": gap}
    key = intake.digest([host["host"], run.goal["id"], conversation])
    cursor = run.lead.get("cursors", {}).get(key)
    ranges = [r for r in host.get("ranges", []) if r.get("conversation") == conversation and r.get("after") == cursor]
    if len(ranges) != 1 or ranges[0].get("complete") is not True:
        return {"cursor": cursor, "gap": gap}
    ids = ranges[0].get("messages")
    if (not isinstance(ids, list) or not all(map(intake.text, ids)) or len(ids) != len(set(ids)) or cursor in ids
            or (ids[-1] if ids else cursor) != ranges[0].get("through")):
        return {"cursor": cursor, "gap": gap}
    parts, answers = [], []
    for source in ids:
        matches = [m for m in host.get("messages", []) if m.get("conversation") == conversation and m.get("id") == source]
        if len(matches) != 1 or not isinstance(matches[0].get("parts"), dict):
            return {"cursor": cursor, "gap": gap}
        original = matches[0]
        for part, spec in original["parts"].items():
            if not isinstance(spec, dict) or not spec.get("goal"):
                return {"cursor": cursor, "gap": gap}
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
    return {"cursor": cursor, "through": ranges[0]["through"], "key": key, "parts": parts, "answers": answers}


def sync(run, args):
    return recover_range(run, assignment(run, args.role)["handle"])


def recover_range(run, conversation):
    page = source_range(run, conversation)
    if "gap" in page:
        return page
    recovered = [record(run, part)["id"] for part in page["parts"]]
    if page["answers"]:
        return {"cursor": page["cursor"], "requests": recovered, "pendingAnswers": page["answers"]}
    run.lead.setdefault("cursors", {})[page["key"]] = page["through"]
    return {"cursor": page["through"], "requests": recovered}


def ranges(run):
    pages = {}
    inbox = run.lead.get("intake", {})
    for role, name in run.goal.get("assignments", {}).items():
        if name != run.workspace.name:
            continue
        try:
            page = source_range(run, assignment(run, role)["handle"])
            pages[role] = {k: v for k, v in page.items() if k in ("cursor", "through", "gap")}
            if "parts" in page:
                # An existing request owns its own reconciliation. Repeating sync cannot resolve an edit.
                pages[role]["needsSync"] = any(inbox.get(part["id"], {}).get("goal") != run.goal["id"]
                                               for part in page["parts"])
        except Refusal as err:
            pages[role] = {"gap": str(err)}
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


def current(run, route, host):
    """The cursor says which messages were seen, not whether their words still match."""
    try:
        old = route.get("answer") or route.get("observation")
        if not old:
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
    elif args.disposition != "amend" or args.link != answer["id"] or not any(
            d["kind"] in ("directive", "correction") and d.get("id") == answer["id"]
            and intake.same(d["observation"], answer) for d in run.goal.get("directives", [])):
        raise Refusal("record the owner's new directive and amend with its ID, or cite an explicit no-change ruling")
    intake.remember(run, answer)
    result.update(answer=answer, sourceDigest=source_digest(source, request["part"]))


def route(run, args):
    request = next((r for r in requests(run) if r["id"] == args.request), None)
    if not request or not intake.text(args.reason):
        raise Refusal("cite a local proposal and explain the disposition")
    routes = run.goal.setdefault("routes", {})
    previous = routes.get(args.request)
    result = {"request": args.request, "disposition": args.disposition, "role": args.role, "reason": args.reason,
              "link": args.link, "ownershipRevision": run.lead["ownershipRevision"], "to": request["conversation"]}
    if previous and all(previous[k] == v for k, v in result.items()):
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
        instruction = any(d.get("id") == args.request and d["kind"] in ("directive", "correction")
                          for d in run.goal.get("directives", []))
        if (request["intent"] == "implement" or proof["permission"]["kind"] in ("directive", "correction")) and not instruction:
            raise Refusal("record the authenticated work directive before routing implementation")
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
    todo = [{"id": f"range:{role}", "what": f"Unread messages for {role} through {page['through']}",
             "do": f"Run intake-sync --role {role} to recover missed requests before routing."}
            for role, page in pages.items() if page.get("needsSync")]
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
    p = write("route", route)
    p.add_argument("--request", required=True)
    p.add_argument("--disposition", choices=("clarify", "attach", "amend", "new-goal", "decline"), required=True)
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
