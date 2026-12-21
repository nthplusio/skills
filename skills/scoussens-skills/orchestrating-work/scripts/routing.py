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
    return [item for item in run.lead.get("intake", {}).values() if item["goal"] == run.goal["id"]]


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
    pending = [r["id"] for r in requests(run) if r["run"] == run.workspace.name
               and not run.goal.get("routes", {}).get(r["id"], {}).get("ack")]
    entry = {**fields, "previous": current and current["handle"], "pending": pending,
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
    parts = []
    for source in ids:
        matches = [m for m in host.get("messages", []) if m.get("conversation") == conversation and m.get("id") == source]
        if len(matches) != 1 or not isinstance(matches[0].get("parts"), dict):
            return {"cursor": cursor, "gap": gap}
        original = matches[0]
        for part, spec in original["parts"].items():
            if not isinstance(spec, dict) or not spec.get("goal"):
                return {"cursor": cursor, "gap": gap}
            if spec["goal"] == run.goal["id"]:
                parts.append(proposal(run, host["host"], conversation, source, part, original.get("revision"),
                                      spec.get("scope"), spec.get("intent"), spec.get("outcome")))
    return {"cursor": cursor, "through": ranges[0]["through"], "key": key, "parts": parts}


def sync(run, args):
    page = source_range(run, assignment(run, args.role)["handle"])
    if "gap" in page:
        return page
    recovered = [record(run, part)["id"] for part in page["parts"]]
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
                pages[role]["needsSync"] = any(not part.items() <= inbox.get(part["id"], {}).items()
                                               for part in page["parts"])
        except Refusal as err:
            pages[role] = {"gap": str(err)}
    return pages


def route(run, args):
    request = next((r for r in requests(run) if r["id"] == args.request), None)
    if not request or request["run"] != run.workspace.name or not intake.text(args.reason):
        raise Refusal("cite a local proposal and explain the disposition")
    routes = run.goal.setdefault("routes", {})
    previous = routes.get(args.request)
    result = {"request": args.request, "disposition": args.disposition, "role": args.role, "reason": args.reason,
              "link": args.link, "ownershipRevision": run.lead["ownershipRevision"], "to": request["conversation"]}
    if previous and all(previous[k] == v for k, v in result.items()):
        return previous
    if previous and previous["disposition"] != "clarify":
        raise Refusal("the request already has a disposition; reconcile the conflict")
    if args.role != "lead":
        assignment(run, args.role)
    if args.disposition not in ("clarify", "decline"):
        proof = intake.observe(run, request["source"], request["conversation"], request["part"], args.principal)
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
    for item in requests(run):
        if item["run"] != run.workspace.name:
            continue
        result = run.goal.get("routes", {}).get(item["id"])
        if not result:
            step = "Verify the original, then route the proposal. If verification is unavailable, clarify once."
        elif not result.get("ack"):
            step = f"Inspect delivery to {result['to']} before resending. Record the receipt with acknowledge."
        else:
            continue
        todo.append({"id": item["id"], "what": f"Pending {item['intent']} request from {item['conversation']}", "do": step})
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
    p = write("acknowledge", acknowledge)
    p.add_argument("--request", required=True)
    p.add_argument("--presenter", required=True)
