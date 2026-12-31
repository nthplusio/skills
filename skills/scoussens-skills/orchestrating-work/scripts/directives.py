"""Goal obligations. Keep source links private and leave the shared decision ledger to its writer."""

import amp_cards
import decisions
import intake
import presentation
import quality
import routing
from persistence import Refusal


def require_active(goal, proof):
    if proof["permission"]["kind"] != "ruling" and not any(d["id"] == proof["id"] for d in obligations(goal)):
        raise Refusal("record the current authenticated instruction before using it as a ruling")


def link_unobserved(run, args, entry):
    """A design ruling in a run with no reader: the ledger's answer or veto, on the lead's word."""
    if not entry or entry.get("supersededBy") or entry["status"] not in ("answered", "vetoed"):
        raise Refusal("link a current answered ask or a vetoed choice")
    if entry["ruling"]["where"] not in (None, args.source_ref):
        raise Refusal(f"cite the ruling's own --source-ref, {entry['ruling']['where']}")
    return intake.ledger_proof(run, entry, args.principal, args.conversation, args.part, args.source_ref)


def link(run, args):
    amp_cards.reject_replaced(run.ledger, [args.decision])
    entry = quality.entry(run.ledger, args.decision)
    if intake.takes_leads_word(run) and args.purpose == "design":
        return keep(run, args.decision, link_unobserved(run, args, entry))
    if run.meta.get("reader") is False and args.purpose == "design" and (fault := intake.adapter_fault(run)):
        raise Refusal(f"{fault}, so this run takes nothing on the lead's word")
    if not entry or decisions.in_force(entry) != "ruling":
        raise Refusal("link a current answered ask; record an unsolicited ruling on a direction form with its original time and words")
    ruling = entry["ruling"]
    host = intake.adapter(run)
    if "ampTimeline" in host and entry["shown"] and args.conversation in (None, run.lead["handle"]):
        proof = amp_cards.proof(run, host, args.source_ref, args.principal, decision=args.decision, part=args.part)
    else:
        proof = intake.observe(run, args.source_ref, args.conversation, args.part, args.principal,
                               words=ruling["text"], host=host)
        if ruling["where"] != args.source_ref or intake.moment(ruling["at"]) != intake.moment(proof["at"]):
            raise Refusal("the ruling does not cite the original message and time")
    if proof["permission"]["kind"] not in ("ruling", "directive", "correction", "request"):
        raise Refusal("the source is not a ruling")
    if "card" in proof["permission"] or any(c["decision"] == args.decision for c in run.lead.get("presentations", [])):
        presentation.verify_reply(run, entry, proof)
    intake.require(proof, purpose=args.purpose)
    require_active(run.goal, proof)
    intake.remember(run, proof)
    return keep(run, args.decision, proof)


def keep(run, decision, proof):
    receipt = {"decision": decision, "ruling": quality.fingerprint(run.ledger, decision), "observation": proof}
    links = run.goal.setdefault("rulings", {})
    old = links.setdefault(decision, receipt)
    if old["observation"]["host"] == intake.LEDGER != proof["host"]:
        old.update(receipt)  # an observed original replaces the lead's word; the hold's mark stays
    if old["ruling"] != receipt["ruling"] or not intake.same(old["observation"], proof):
        raise Refusal("the decision already cites another source; reconcile it before using the ruling")
    return old


def unlinked(run, decision, purpose):
    lacks = "is not linked to this goal" if intake.takes_leads_word(run) else "needs a current original observation"
    return f"{decision} {lacks}; use link-ruling --purpose {purpose}"


def authority(run, decision, purpose, **fields):
    link = getattr(run, "goal", {}).get("rulings", {}).get(decision)
    if not link or link["ruling"] != quality.fingerprint(run.ledger, decision):
        card = f". {amp_cards.REQUIREMENT_FORM}" if purpose == "amend" and intake.lead_host(run) else ""
        raise Refusal(unlinked(run, decision, purpose) + card)
    old = link["observation"]
    if purpose == "amend" and "ampStamp" in old["permission"] and old["permission"].get("purpose") != purpose:
        raise Refusal(f"{decision} does not approve a change to a requirement. {amp_cards.REQUIREMENT_FORM}")
    fresh = presentation.refresh(run, old)
    if not intake.same(old, fresh):
        raise Refusal("the ruling's source changed; reconcile before acting")
    intake.require(fresh, purpose=purpose, **fields)
    require_active(run.goal, fresh)
    return old


def design(run, decision):
    entry = quality.entry(run.ledger, decision)
    if entry and decisions.in_force(entry) == "ruling":
        applied = any(a.get("decision") == decision and not a.get("void")
                      for a in (run.quality or {}).get("amendments", []))
        terms = getattr(run, "goal", {}).get("rulings", {}).get(decision, {}).get("observation", {}).get("permission", {})
        if not applied and "ampStamp" in terms and terms.get("purpose") == "amend":
            if terms["scope"] == run.workspace.name:
                raise Refusal(f"apply the change {decision} approved with quality.py amend, update plan.json and sync")
            authority(run, decision, "amend")
            return
        for policy in getattr(run, "goal", {}).get("launchPolicy", []):
            if not applied and policy.get("decision") == decision and (policy.get("observation") or {}).get("host") in intake.LOOKUP:
                authority(run, decision, "budget", scope="goal", ceiling=policy["ceiling"])
                return
        authority(run, decision, "amend" if applied else "design")


def citations(run, task):
    """An import names the original even before the first successful link-ruling or brief."""
    for event in obligations(getattr(run, "goal", {})):
        saved = disposition(run, event["id"])
        if saved.get("kind") == "verify" and not current_disposition(run, event):
            scopes, _ = quality.task_scopes(run.plan, task["name"])
            criteria = (run.quality or {}).get("criteria", [])
            if any(c["id"] == saved["criterion"] and c["scope"] in scopes for c in criteria):
                raise Refusal(f"Reconcile {event['id']} with resolve-directive before issuing a brief.")
    request = task.get("request")
    routes = getattr(run, "goal", {}).get("routes", {})
    inbox = getattr(run, "lead", {}).get("intake", {})
    parts = set()
    for key, route in routes.items():
        item = inbox.get(key, {})
        if (item.get("direct") and not item.get("replaced") and item.get("run") == run.workspace.name
                and route["disposition"] == "attach" and route["link"] == task["name"]):
            if not routing.effective_route(run.workspace.parent, run.lead, run.goal, item, {run.workspace.name: run.tasks}):
                raise Refusal(f"reattach or hold request {key} before issuing a brief")
            if route.get("observation"):
                parts.add(route["observation"]["id"])
    if not request:
        return set()
    route = routes.get(request, {})
    if route.get("internal"):
        if route["link"] != task["name"] or not routing.internal_current(run, route):
            raise Refusal("refresh the internal assignment's original before issuing a brief")
        return set()
    proof = route.get("observation")
    if (not proof or route["disposition"] != "attach" or route["link"] != task["name"]
            or inbox[request]["run"] != run.workspace.name
            or not routing.current(run, route, host := intake.adapter(run))):
        raise Refusal(f"verify and attach the current request {request} before issuing a brief")
    parts.add(proof["id"])
    required = {e["id"] for e in (run.ledger or {}).get("entries", [])
                if decisions.in_force(e) == "ruling" and e["ruling"]["where"] == proof["source"]}
    rulings = run.goal.get("rulings", {})
    # A combined answer can be only partly recorded. Check every selection before issuing work.
    for key in amp_cards.attached_choices(run, host, proof):
        if key not in rulings:
            raise Refusal(f"record the attached answer with reply-card --part {key} before issuing a brief")
        required.add(key)
    for key, link in rulings.items():
        observation = link["observation"]
        cited = observation["id"] in parts or amp_cards.same_original(proof, observation, key)
        if cited and not quality.entry(run.ledger, key):
            raise Refusal(f"restore the linked request's missing ruling {key}")
        if key in required and not cited:
            raise Refusal(f"{key} cites a different source part; reconcile the ruling")
    return required


def design_holds(run):
    held = {}
    for task in run.tasks.values():
        try:
            required = citations(run, task)
            for key in required:
                design(run, key)
            brief = (run.quality or {}).get("briefs", {}).get(task["name"])
            if brief and required.difference(brief.get("decisions", [])):
                held[task["name"]] = "Regenerate the brief with the linked request's required decisions."
        except Refusal as err:
            held[task["name"]] = str(err)
    for entry in (run.ledger or {}).get("entries", []):
        if decisions.in_force(entry) != "ruling":
            continue
        tasks = [block[len(run.prefix):] for block in entry["blocks"] if run.prefix and block.startswith(run.prefix)]
        if tasks:
            try:
                design(run, entry["id"])
            except Refusal as err:
                held.update(dict.fromkeys(tasks, str(err)))
    return held


def instructions(goal):
    return {d["id"]: d for d in goal.get("directives", []) if d["kind"] in ("directive", "correction") and d.get("observation")}


def replacements(goal):
    return {d["supersedes"]: d for d in goal.get("directives", []) if "supersedes" in d}


def obligations(goal):
    replaced = replacements(goal)
    return [d for key, d in instructions(goal).items() if key not in replaced]


def reconcile(run, event, host):
    """Only a distinct owner message can replace earlier work. Keep the earlier facts for later edits."""
    proof = event["observation"]
    if "supersedes" not in proof["permission"]:
        return
    key = proof["permission"]["supersedes"]
    prior = intake.text(key) and instructions(run.goal).get(key)
    if not prior or prior["scope"] != event["scope"]:
        raise Refusal("cite the earlier directive in the same goal and scope")
    old = prior["observation"]
    source = routing.source_message(old, host)
    if ((proof["conversation"], proof["source"]) == (old["conversation"], old["source"])
            or intake.moment(proof["at"]) < intake.moment(source.get("at", old["at"]))):
        raise Refusal("record the owner's fresh instruction after the disputed original")
    intake.require(proof, sourceRevision=source.get("revision", old["revision"]))
    event.update(supersedes=key, sourceDigest=routing.source_digest(source, old["part"]))


def rewound(event, host):
    """Whether the owner took this instruction back by rewinding the lead conversation past it."""
    old = event["observation"]
    return old["host"] == host["host"] and old["source"] in host.get("rewound", ())


def require_current(run, event, host):
    old = event["observation"]
    # Other members also classify this instruction, but only its original scope can grant authority.
    fresh = intake.observe(run, old["source"], old["conversation"], old["part"], old["author"],
                           host=host, member=event["scope"])
    if not intake.same(old, fresh):
        raise Refusal("the directive's original changed; reconcile before acting")


def disposition(run, request):
    return run.goal.get("dispositions", {}).get(request, {}).get(run.workspace.name, {})


def current_disposition(run, event):
    """A stored link counts only if resolving it now would produce the same binding."""
    saved = disposition(run, event["id"])
    if saved.get("kind") != "verify":
        return saved
    try:
        expected = verification_link(run, event, saved["criterion"], saved.get("amendment"))
        if saved.get("guard"):
            guard_criterion(run, saved["guard"])
    except Refusal:
        return {}
    return saved if expected.items() <= saved.items() else {}


def inputs(run):
    """Retain pre-upgrade inputs verbatim. An unaffected member keeps its original review and proof."""
    result = []
    goal = getattr(run, "goal", {})
    replaced = replacements(goal)
    for event in goal.get("directives", []):
        if event["kind"] not in ("directive", "correction") or event.get("id") in replaced:
            continue
        if not event.get("observation"):
            result.append(event)
            continue
        resolution = disposition(run, event["id"])
        if resolution.get("kind") in ("unaffected", "transfer"):
            continue
        if event["scope"] in ("goal", run.workspace.name) or resolution:
            result.append([event["id"], event["revision"], current_disposition(run, event)])
    return result


def retained_text(run, change):
    """Keep the original wording through every live revision, even if a later suffix changes."""
    amendments = run.quality["amendments"]
    original = current = change["to"]
    for later in amendments[amendments.index(change) + 1:]:
        if later["criterion"] != change["criterion"] or later.get("void"):
            continue
        if (later["action"] != "change" or later["from"] != current
                or later["ruling"] != quality.fingerprint(run.ledger, later["decision"])):
            return None
        current = later["to"]
        if not current.startswith(original):
            return None
        # A new clause can follow a word or number, but 1900 becoming 19000 is a rewrite.
        suffix = current[len(original):]
        if suffix and not suffix[0].isspace() and not (
                suffix[0] in ",;:.!?" and (len(suffix) == 1 or suffix[1].isspace())):
            return None
    return current


def verification_link(run, event, criterion, amendment):
    if not run.quality:
        raise Refusal("link work only in an affected run with frozen checks")
    if amendment:
        change = next((a for a in run.quality["amendments"] if a["id"] == amendment), None)
        if (not change or change.get("void") or change["action"] not in ("change", "add")
                or change["from"] == change["to"] or change.get("source") != event["id"]
                or change["ruling"] != quality.fingerprint(run.ledger, change["decision"])):
            raise Refusal("link the current amendment authorized by this directive's ruling")
        criterion = change["criterion"]
    elif event["changed"]:
        raise Refusal("a changed result requires an amendment, not an original check or task link")
    item = next((c for c in quality.active(run.quality) if c["id"] == criterion), None)
    if not item or (amendment and item["text"] != retained_text(run, change)):
        raise Refusal("link an active current criterion")
    return {"kind": "verify", "revision": event["revision"], "criterion": criterion,
            "digest": item["digest"], "amendment": amendment}


def guard_criterion(run, ident):
    """The task criterion for the check that would catch a corrected mistake next time. Being frozen, it reaches the
    worker's brief and needs passing evidence like any other."""
    if not any(c["id"] == ident and c["scope"] != "run" for c in quality.active(run.quality)):
        raise Refusal(f"--guard {ident} is not an active task criterion, such as fix-dates.2. Give a task an acceptance "
                      "check for the new test or lint, then sync and freeze")
    return ident


def resolve(run, args):
    event = next((d for d in obligations(run.goal) if d["id"] == args.request), None)
    if not event or not intake.text(args.reason):
        raise Refusal("cite the recorded directive ID and explain how it affects this run")
    host = intake.adapter(run)
    if args.rewound:
        if not rewound(event, host):
            raise Refusal("the owner did not rewind past this instruction; classify it instead")
    else:
        require_current(run, event, host)
    resolutions = run.goal.setdefault("dispositions", {}).setdefault(args.request, {})
    name = run.workspace.name
    assigned = any(v.get("transfer") == name for v in resolutions.values())
    affected = event["scope"] in ("goal", name) or assigned
    withdrawn = {w["run"] for w in run.goal.get("withdrawn", [])}
    if name in withdrawn:
        raise Refusal("a withdrawn member cannot change the disposition")
    answer = {"revision": event["revision"], "reason": args.reason}
    if args.rewound:
        answer.update(kind="unaffected", rewound=True)
    elif args.unaffected:
        if assigned or (event["changed"] and affected and not any(
                r != name and v.get("amendment") and r not in withdrawn for r, v in resolutions.items())):
            raise Refusal("a changed result cannot be dismissed; link the responsible member's amendment first")
        receipts = [d for d in host.get("deliveries", []) if d.get("id") == args.disclosed]
        if (not intake.text(args.disclosed) or host["host"] != event["observation"]["host"] or len(receipts) != 1
                or receipts[0].get("request") != args.request or receipts[0].get("text") != args.reason
                or receipts[0].get("to") != event["principal"] or receipts[0].get("state") != "delivered"):
            raise Refusal("cite the host receipt disclosing this scoped explanation to the owner")
        answer.update(kind="unaffected", disclosed=args.disclosed)
    elif args.transfer:
        if (assigned or args.transfer == name or args.transfer not in run.goal["members"] or args.transfer in withdrawn
                or resolutions.get(args.transfer, {}).get("kind") in ("transfer", "unaffected")):
            raise Refusal("transfer to a distinct active member that owns the requirement")
        answer.update(kind="transfer", transfer=args.transfer)
    elif args.clarify:
        answer.update(kind="clarify")
    else:
        if not affected:
            raise Refusal("link work only in an affected run with frozen checks")
        answer.update(verification_link(run, event, args.criterion, args.amendment))
        if event["kind"] == "correction":
            if args.guard:
                answer["guard"] = guard_criterion(run, args.guard)
            elif intake.text(args.no_guard):
                answer["noGuard"] = args.no_guard
            else:
                raise Refusal("a correction needs a check that fails if the mistake comes back: pass --guard with the task "
                              "criterion that adds it, or --no-guard with why no check can catch it")
    resolutions[name] = answer
    return answer


def bindings(run, ids, criteria):
    links = {}
    active = {d["id"]: d for d in obligations(run.goal)}
    host = intake.adapter(run)
    for key in ids:
        item = current_disposition(run, active[key]) if key in active else {}
        if item.get("kind") != "verify" or criteria.get(item["criterion"]) != item["digest"]:
            raise Refusal(f"{key} needs a matching current criterion and disposition before verification")
        require_current(run, active[key], host)
        links[key] = item
    return links


def pending(run, summary):
    """Enumerate against current membership on every read, including runs added after the instruction."""
    todo = []
    events = instructions(run.goal)
    if not events:
        return todo
    replaced = replacements(run.goal)
    try:
        host = intake.adapter(run)
    except Refusal:
        host = None
    for key, event in events.items():
        try:
            if not host:
                raise Refusal("host observation unavailable")
            if key not in replaced and rewound(event, host):
                if not disposition(run, key).get("rewound"):
                    todo.append({"id": key, "revision": event["revision"], "source": event["source"], "waiting": False,
                                 "step": f"The owner rewound past this instruction. Stop its work, then run "
                                         f"resolve-directive --request {key} --rewound."})
                continue
            if key in replaced:
                old = event["observation"]
                source = routing.source_message(old, host)
                if routing.source_digest(source, old["part"]) != replaced[key]["sourceDigest"]:
                    raise Refusal("the disputed original changed again")
                continue
            require_current(run, event, host)
        except Refusal as err:
            todo.append({"id": key, "revision": event["revision"], "source": event["source"], "waiting": False,
                         "step": f"{err}. Restore the original or record a fresh owner instruction with supersedes "
                                 f"{key} and the disputed sourceRevision."})
            continue
        item = current_disposition(run, event)
        kind = None if item.get("rewound") else item.get("kind")  # The message is back, so classify it again.
        if kind in ("unaffected", "transfer"):
            continue
        if kind == "verify":
            criterion = item["criterion"]
            latest = next((c for c in reversed((run.quality or {}).get("checks", [])) if criterion in c["criteria"]), None)
            if (latest and latest.get("directives", {}).get(key) == item and latest["outcome"] == "pass"
                    and summary and not summary.get("fault") and criterion not in summary["gaps"]):
                continue
            step = f"Verify the current result independently with quality.py check --directive {key} --criterion {criterion}."
        elif kind == "clarify":
            step = item["reason"]
        else:
            step = f"Use resolve-directive --request {key} to classify this member and link any required amendment."
            if event["kind"] == "correction":
                step += " For affected work add --guard or --no-guard."
        todo.append({"id": key, "revision": event["revision"], "source": event["source"], "step": step,
                     "waiting": kind == "clarify"})
    return todo
