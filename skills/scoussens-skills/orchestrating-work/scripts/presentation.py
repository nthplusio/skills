"""Private delivery claims under the recorder lock. Only decisions.py writes the public ledger."""

from contextlib import redirect_stdout
from io import StringIO

import amp_cards
import decisions
import intake
import persistence as store
import quality
import repo_plan
import routing
from persistence import Refusal


def revision(entry):
    return intake.digest({key: entry[key] for key in decisions.SHOWN_FIELDS})


def refresh(run, proof):
    permission = proof["permission"]
    if proof["host"] == intake.LEDGER:
        entry = quality.entry(run.ledger, permission["decision"])
        if not intake.takes_leads_word(run):
            fault = intake.adapter_fault(run)
            raise Refusal("This ruling rests on the lead's word, which this run does not take. "
                          + (f"{fault}." if fault else "Link the owner's original."))
        if not entry or not entry["ruling"]:
            raise Refusal("Restore the ledger's ruling or ask for a new decision.")
        return intake.ledger_proof(run, entry, proof["author"], proof["conversation"], proof["part"], proof["source"])
    if "ampStamp" in permission:
        key = permission["decision"]
        entry = quality.entry(run.ledger, key)
        if (not entry or proof["conversation"] != run.lead["handle"]
                or proof["ownershipRevision"] != run.lead["ownershipRevision"]):
            raise Refusal("Restore the original owner's card or ask for a new decision.")
        verify_reply(run, entry, proof)
        if proof["host"] == intake.CLAUDE:  # A local file is cheap to read again, even for a recorded view.
            return amp_cards.proof(run, intake.claude_snapshot(run), proof["source"], proof["author"], decision=key,
                                   recorded=permission)
        if intake.recorded_view.get():
            if run.lead.get("ampReplies", {}).get(proof["source"]) != permission["ampStamp"]:
                raise Refusal("Run resume and reconcile the original answer.")
            if run.lead.get("cursors", {}).get("lead", {}).get("gap"):
                raise intake.LeadGap("The record of the lead's messages is incomplete, so recorded answers can't be "
                                     "rechecked. Run intake-sync --role lead.")
            return proof
        return amp_cards.proof(run, intake.amp_snapshot(run), proof["source"], proof["author"], decision=key,
                               recorded=permission)
    if proof["host"] in intake.LOOKUP and permission.get("purpose") == "budget":
        raise Refusal(intake.LAUNCH_CARD)
    return intake.observe(run, proof["source"], proof["conversation"], proof["part"], proof["author"],
                          member=permission["scope"])


def current_permission(run, proof):
    """Recheck the original owner message before another member relies on it."""
    try:
        fresh = refresh(run, proof)
    except Refusal:
        return False
    return intake.same(proof, fresh)


def queue(run, scoped, ids, ready, held):
    goal = getattr(run, "goal", {})
    claims = getattr(run, "lead", {}).get("presentations", [])
    entries = {e["id"]: e for e in (run.ledger or {}).get("entries", [])}
    # A card since replaced or withdrawn waits for no receipt.
    over = {key for key, e in entries.items() if e["status"] in ("superseded", "withdrawn")}
    pending = [c for c in claims if c["state"] == "claimed" and c["decision"] not in over]
    reconcile = [c for c in pending if c["goal"] == goal.get("id") and c["run"] == run.workspace.name]
    occupied = {c["decision"] for c in pending}
    cards = {key: revision(e) for key, e in scoped.items() if e["status"] in decisions.ACTIVE}
    # Claims can hold a place in the conversation, never add a candidate to the current plan.
    delivered = set()
    for c in claims:
        key = c["decision"]
        entry = entries.get(key)
        if c["state"] != "delivered" or not entry or entry["status"] not in decisions.ACTIVE or revision(entry) != c["card"]:
            continue
        occupied.add(key)
        if c["goal"] == goal.get("id"):
            delivered.add(key)
            if not decisions.delivered(entry) and c["run"] == run.workspace.name:
                reconcile.append(c)
    replies = [p for p in goal.get("pendingReplies", {}).values() if p["run"] == run.workspace.name]
    opened = {e["id"] for e in run.asks}
    deferred, active, presented = [], [], {}
    candidate = None
    for summary in run.asks:
        key = summary["id"]
        if key not in ids and key not in delivered:
            continue
        ask = entries[key]
        if decisions.delivered(ask):
            presented[key] = ask["shown"]["where"]
            proof = goal.get("deferrals", {}).get(key)
            if proof and proof["permission"].get("card") == revision(ask) and current_permission(run, proof):
                deferred.append(key)
            else:
                active.append(key)
        elif key in delivered:
            active.append(key)
        elif not candidate and key not in occupied and key not in held and not opened.intersection(ask["after"]):
            candidate = key
    active.extend(c["decision"] for c in pending if c["goal"] == goal.get("id") and c["kind"] == "ask")
    parallel = goal.get("parallel", {}).get("permission", {})
    permitted = parallel.get("enabled") is True and parallel.get("scope") == "goal" and current_permission(run, goal["parallel"])
    can_ask = not (run.pause or run.withdrawn() or goal.get("pendingReplies")) and (not active or permitted)
    return {"cardDigests": cards, "reconcileCards": reconcile, "pendingReplies": replies, "deferred": deferred,
            "activeQuestions": sorted(set(active)), "parallel": permitted,
            "askNext": candidate if can_ask and candidate in ready else None,
            "disclose": [i for i, e in scoped.items() if decisions.in_force(e) == "choice" and not decisions.delivered(e) and i not in occupied
                         and i not in held],
            "presentedAt": presented}


def obstacles(run, view, keys):
    """Name what each refused card waits for, so the lead does not have to work it out from next."""
    claimed = {c["decision"] for c in run.lead.get("presentations", []) if c["state"] == "claimed"}
    sent = [key for key in keys if key in claimed or decisions.delivered(quality.entry(run.ledger, key))]
    reasons = [f"already claimed or shown: {', '.join(sent)}"] if sent else []
    if len(sent) == len(keys):
        return reasons
    reasons += [f"{key} waits for an answer to {', '.join(view['waitingOn'][key])}" for key in keys if key in view["waitingOn"]]
    if pending := run.goal.get("pendingReplies"):
        reasons.append(f"finish reply-card for {', '.join(pending)}")
    active = [] if view["parallel"] else [key for key in view["activeQuestions"] if key not in sent]
    if unsent := [key for key in active if key in claimed]:
        reasons.append(f"reconcile-card is still due for {', '.join(unsent)}")
    if shown := [key for key in active if key not in claimed]:
        reasons.append(f"still waiting for a reply to {', '.join(shown)}")
    if not reasons:
        reasons.append(f"claim {view['askNext']} first" if view["askNext"] else "check next in every run of this goal")
    return reasons


def claim(run, args):
    view = run.decision_queue()
    if run.pause or run.withdrawn() or view.get("fault"):
        raise Refusal("resolve the pause, scope or decision fault before claiming a card")
    for key in args.decision:
        if key in view["heldCards"]:
            raise Refusal(f"{key} waits for review-decisions on {', '.join(view['heldCards'][key])}")
        if key not in view["cardDigests"]:
            entry = quality.entry(run.ledger, key)
            if not entry or entry["status"] not in decisions.ACTIVE:
                raise Refusal(f"{key} is {entry['status'] if entry else 'not in the ledger'}, so it has no card to claim")
            raise Refusal(f"{key} is not linked to this run; add it to plan.decisionIds and sync first")
    allowed = set(view["disclose"]) | {view["askNext"]}
    if len(set(args.decision)) != len(args.decision):
        raise Refusal("name each card once")
    if refused := [key for key in args.decision if key not in allowed]:
        raise Refusal("claim only the next unclaimed question and unseen disclosures. "
                      f"{'; '.join(obstacles(run, view, refused))}. Inspect existing claims before resending")
    if not decisions.publication_status(run.ledger, run.ledger_file)["ready"]:
        raise Refusal("publish the current decision page before claiming a card")
    if args.role == "lead" and intake.lead_host(run):
        places = {p["id"]: p for p in decisions.ranked(run.ledger, run.ledger_file)}
        for key in args.decision:  # a claim locks the words, so refuse what no receipt could later confirm
            entry = quality.entry(run.ledger, key)
            detail = decisions.notes_shown(run.ledger, run.ledger_file, entry)
            body = "\n".join(decisions.card_lines(entry, detail, place=places.get(key)))
            try:
                if entry["kind"] == "ask":
                    amp_cards.check_card(body)
                    readable = amp_cards.matches(entry, body)
                else:
                    amp_cards.check_card(body, choices_only=True)
                    readable = amp_cards.shows_line(entry, body)
                if not readable:
                    raise Refusal("ambiguous card heading or line")
            except Refusal as error:
                raise Refusal(f"{key}: the recorder cannot read the card: {error}. Simplify the Markdown on the form "
                              f"decisions.py new --from {key} prints, save it with decisions.py edit {key} FILE, render "
                              "and publish again, then retry claim-card.") from error
    destination = run.lead["handle"]
    presenter_host = None
    if args.role != "lead":
        destination = routing.assignment(run, args.role)["handle"]
        host = intake.adapter(run)
        presenter_host = host["host"]
        owners = host["owners"].get(run.goal["id"], [])
        if (not destination or destination in run.closed_handles() or not any(
                d.get("conversation") == destination and d.get("goal") == run.goal["id"]
                and d.get("owner") in owners and d.get("canVerify") is True for d in host.get("destinations", []))):
            raise Refusal("the specialist needs an active owner conversation with verifiable delivery")
    claims = run.lead.setdefault("presentations", [])
    result = []
    for key in args.decision:
        card = view["cardDigests"][key]
        if any(c["decision"] == key and c["card"] == card and c["state"] == "delivered" for c in claims):
            raise Refusal("this card revision was already delivered; reconcile the original instead of resending")
        receipt = {"goal": run.goal["id"], "run": run.workspace.name, "decision": key, "card": card,
                   "kind": quality.entry(run.ledger, key)["kind"], "role": args.role, "destination": destination,
                   "ownershipRevision": run.lead["ownershipRevision"], "state": "claimed", "at": store.now(),
                   "ledger": intake.digest(run.ledger), "host": presenter_host}
        receipt["id"] = intake.digest([run.lead["lineage"], len(claims), receipt])[:24]
        if receipt["kind"] == "ask":
            receipt["replies"] = amp_cards.replies(quality.entry(run.ledger, key))
        claims.append(receipt)
        result.append(receipt)
    # Lock the entire batch before committing a claim. A crash here leaves the same wording claimable.
    write(run, "shown", *args.decision, "--claim", "--at", result[0]["at"])
    return result


def write(run, *argv, **checked):
    args = decisions.build_parser().parse_args([*argv, "--ledger", str(run.ledger_file)])
    vars(args).update(checked)
    try:
        if decisions.load(run.ledger_file) != run.ledger:
            raise Refusal("the ledger changed; reconcile the original before retrying")
        with redirect_stdout(StringIO()):
            args.func(args)
        run.ledger = decisions.load(run.ledger_file)
    except decisions.Refusal as err:
        raise Refusal(str(err)) from err


def reconcile(run, args):
    claims = run.lead.get("presentations", [])
    item = next((c for c in claims if c["id"] == args.claim and c["goal"] == run.goal["id"]
                 and c["run"] == run.workspace.name), None)
    if not item:
        raise Refusal("inspect the original claim in its run")
    entry = quality.entry(run.ledger, item["decision"])
    waiting = ("claimed", "refused")  # a refused display can still be followed by one that counts
    if item["state"] not in waiting and item["receipt"] != args.receipt:
        raise Refusal("this claim already has a receipt")
    if item["state"] == "refused" and (later := [c for c in claims[claims.index(item) + 1:]
                                                 if c["decision"] == item["decision"]]):
        raise Refusal(f"{item['decision']} was claimed again; reconcile claim {later[-1]['id']}")
    if item["state"] == "absent" or (item["state"] == "delivered" and entry and decisions.delivered(entry)):
        return item
    host = ({"host": intake.LEDGER, "deliveries": [intake.listed(item, args.receipt)]} if intake.takes_leads_word(run)
            else intake.adapter(run))
    matches = [r for r in host.get("deliveries", []) if r.get("id") == args.receipt]
    timeline, shown_at = host.get("ampTimeline"), None
    readable = timeline and item["destination"] == run.lead["handle"] and entry and item["card"] == revision(entry)
    if readable and args.receipt == intake.NEVER_SENT and not matches and run.meta.get("reader"):
        matches = [intake.listed(item, args.receipt)]  # the conversation is the listing, and is checked as one below
    if not readable:
        pass  # only an adapter's delivery listing can speak for this claim
    elif any(r.get("state") == "absent" for r in matches):
        # A listing may release a claim only when the conversation shows nothing since it.
        seen = (amp_cards.displays(timeline, entry["id"], item["at"]) if entry["kind"] == "ask" else
                [ref for ref, at, _ in amp_cards.exact_lines(timeline, {entry["id"]: entry})
                 if intake.moment(at) >= intake.moment(item["at"])])
        if seen:
            shown = "card" if entry["kind"] == "ask" else "line"
            raise Refusal(f"{entry['id']}: {seen[-1]} shows the {shown}, so the claim was not absent; reconcile that message")
    elif entry["kind"] == "ask":
        if why := amp_cards.refused_display(timeline, entry, args.receipt, item["at"]):
            item.update(state="refused", receipt=args.receipt, host=host["host"], refused=why)
            intake.save(run, "refused-delivery")
            again = (f"its number now has two wordings, so change a field on the form decisions.py new --from "
                     f"{entry['id']} prints, save it with decisions.py replace {entry['id']} FILE and claim the new "
                     "number" if amp_cards.reworded(timeline, entry) else
                     "claim it again and send the exact card in a plain message")
            raise Refusal(f"{entry['id']}: {host['host']} refused delivery: {why}. No display since the claim counts, so "
                          f"it is settled as not delivered: {again}.")
        card = timeline["latest"].get(entry["id"])
        reason = timeline["refused"].get(args.receipt)
        if not card or card[0] != args.receipt:
            reason = reason or "not the latest unambiguous display"
        elif not amp_cards.matches(entry, card[2]):
            reason = "display does not match the current ledger card"
        elif intake.moment(card[1]) < intake.moment(item["at"]):
            raise Refusal(f"{entry['id']}: this display predates the claim, so the claimed card has not been sent. Send the exact "
                          "card once, then reconcile that message. An answer given before it does not count.")
        if reason:
            raise Refusal(f"{entry['id']}: {host['host']} refused delivery: {reason}. Inspect the original and "
                          f"{intake.LOOKUP[host['host']][0]}; do not resend.")
        shown_at = card[1]
    else:
        shown_at = amp_cards.line_receipt(timeline, entry, args.receipt, item["at"])
    if shown_at:
        matches = [{"id": args.receipt, "where": args.receipt, "claim": item["id"], "to": item["destination"],
                    "card": item["card"], "at": shown_at, "state": "delivered"}]
    if (item.get("host") not in (None, host["host"]) or len(matches) != 1 or not intake.text(args.receipt)
            or matches[0].get("claim") != item["id"]
            or matches[0].get("to") != item["destination"] or matches[0].get("card") != item["card"]
            or matches[0].get("state") not in ("absent", "delivered")
            or intake.moment(matches[0].get("at")) < intake.moment(item["at"])):
        raise Refusal("inspect the claimed destination for a matching delivery or confirmed absence; do not resend")
    receipt = matches[0]
    if (item.get("observedReceipt", intake.digest(receipt)) != intake.digest(receipt)
            or (item["state"] not in waiting and receipt["state"] != item["state"])):
        raise Refusal("reconcile the conflicting receipt before proceeding")
    if receipt["state"] == "absent":
        if receipt.get("complete") is not True or any(d.get("claim") == item["id"] and d.get("state") == "delivered"
                                                       for d in host.get("deliveries", [])):
            raise Refusal("only a complete destination inspection can release this claim")
    elif entry and revision(entry) == item["card"] and not decisions.replaced_ask(entry):
        # A crash after the ledger write leaves a claim, never permission to send again.
        where = receipt.get("where")
        if (not intake.text(where) or where == decisions.CLAIMED or decisions.delivered(entry) and
                (entry["shown"]["where"] != where or intake.moment(entry["shown"]["at"]) != intake.moment(receipt["at"]))):
            raise Refusal("reconcile the actual message link with the existing ledger receipt")
        if not decisions.delivered(entry):
            item.update(ledger=intake.digest(run.ledger), observedReceipt=intake.digest(receipt), host=host["host"],
                        receipt=args.receipt)
            intake.save(run, "intend-shown")
            write(run, "shown", item["decision"], "--where", where, "--at", receipt["at"], reconciled=True)
    item.update(state=receipt["state"], receipt=args.receipt, host=host["host"], observedAt=receipt["at"],
                where=receipt.get("where"))
    if "ampTimeline" in host and receipt["state"] == "delivered" and entry and entry["kind"] == "ask":
        if refused := amp_cards.refused_buttons(run, host, args.receipt):
            return {**item, "refusedButtons": refused}
    return item


def verify_reply(run, entry, proof):
    key = entry["id"]
    amp_cards.reject_replaced(run.ledger, [key])
    card = revision(entry)
    claims = [c for c in run.lead.get("presentations", []) if c["decision"] == key]
    if any(c["state"] == "claimed" for c in claims):
        raise Refusal("reconcile-card with the actual delivery before accepting a reply")
    if (not decisions.delivered(entry) or proof["permission"].get("decision") != key or proof["permission"].get("card") != card
            or intake.moment(proof["at"]) < intake.moment(proof["permission"]["shownAt"] if "ampStamp" in proof["permission"]
                                                         else entry["shown"]["at"])
            or (claims and not any(c["state"] == "delivered" and c["card"] == card
                                   and c["goal"] == run.goal["id"]
                                   and c["where"] == proof["permission"].get("shownIn", c["where"])
                                   and c["where"] == entry["shown"]["where"] for c in claims))):
        raise Refusal("clarify the owner's reply against the current shown options in this scope")
    if proof["permission"].get("choice") == "command":
        intake.require_command_grant(run, proof)


def reply(run, args):
    try:
        host = intake.adapter(run)
    except Refusal:
        if not intake.takes_leads_word(run):
            raise
        raise Refusal("nothing here can show the owner's reply. Record their words with decisions.py answer or veto, "
                      "then run link-ruling --purpose design") from None
    if "ampTimeline" in host and args.conversation in (None, run.lead["handle"]):
        proof = amp_cards.proof(run, host, args.source_ref, args.principal, part=args.part, words=args.text)
    else:
        proof = intake.observe(run, args.source_ref, args.conversation, args.part, args.principal, words=args.text, host=host)
    kind = proof["permission"]["kind"]
    intake.remember(run, proof)
    if kind == "parallel":
        intake.require(proof, scope="goal")
        if not isinstance(proof["permission"].get("enabled"), bool):
            raise Refusal("the owner must explicitly enable or disable parallel discussions")
        previous = run.goal.get("parallel")
        if previous and intake.moment(previous["at"]) >= intake.moment(proof["at"]) and not intake.same(previous, proof):
            raise Refusal("clarify conflicting or older parallel discussion instructions")
        run.goal["parallel"] = proof
        return proof
    key = proof["permission"].get("decision")
    entry = quality.entry(run.ledger, key)
    if not entry or key not in {e["id"] for e in repo_plan.decisions(run)}:
        raise Refusal("clarify the owner's reply against the current shown options in this scope")
    verify_reply(run, entry, proof)
    if kind == "defer" and entry["status"] == "open":
        run.goal.setdefault("deferrals", {})[key] = proof
        return proof
    if kind != ("ruling" if entry["kind"] == "ask" else "veto") or entry.get("supersededBy"):
        raise Refusal("clarify whether the owner answered, deferred or vetoed this card")
    if kind == "ruling" and proof["permission"].get("purpose") not in ("design", "amend", "budget"):
        raise Refusal("the original ruling needs a purpose")
    pending = run.goal.setdefault("pendingReplies", {})
    if key in pending and not intake.same(pending[key]["observation"], proof):
        raise Refusal("reconcile the pending original reply first")
    if entry["status"] in decisions.ACTIVE:
        pending[key] = {"decision": key, "observation": proof, "ledger": intake.digest(run.ledger), "run": run.workspace.name}
        intake.save(run, "intend-reply")
        verb = ["answer", key, "--source", "owner"] if kind == "ruling" else ["veto", key]
        label = proof["permission"].get("choice")
        if kind == "ruling" and entry["options"] and decisions.in_records(run.ledger_file):
            if label:
                verb += ["--choice", label]  # the option the reply selects, as in "All recommended"
            elif decisions.words_pick(entry, args.text) is None:
                verb += ["--choice", "other"]  # no option is picked: keep the words for the owner to confirm
        write(run, *verb, "--where", proof["source"], "--at", proof["at"], "--ruling=" + args.text)
    else:
        ruling = entry.get("ruling")
        if (not ruling or ruling["where"] != proof["source"] or ruling["text"] != args.text
                or intake.moment(ruling["at"]) != intake.moment(proof["at"])):
            raise Refusal("preserve the earlier ruling; clarify a new choice instead of overwriting it")
    receipt = {"decision": key, "ruling": quality.fingerprint(run.ledger, key), "observation": proof}
    old = run.goal.setdefault("rulings", {}).setdefault(key, receipt)
    if old["ruling"] != receipt["ruling"] or not intake.same(old["observation"], proof):
        raise Refusal("reconcile the conflicting original ruling")
    pending.pop(key, None)
    return old


def commands(command, handler):
    p = command("claim-card", handler, writes=True)
    p.set_defaults(transition=claim)
    p.add_argument("--decision", action="append", required=True)
    p.add_argument("--role", default="lead")
    p = command("reconcile-card", handler, writes=True)
    p.set_defaults(transition=reconcile)
    p.add_argument("--claim", required=True)
    p.add_argument("--receipt", required=True)
    p = command("reply-card", handler, writes=True)
    p.set_defaults(transition=reply)
    for field in ("source-ref", "principal", "text"):
        p.add_argument(f"--{field}", required=True)
    p.add_argument("--conversation")
    p.add_argument("--part", default="1")
