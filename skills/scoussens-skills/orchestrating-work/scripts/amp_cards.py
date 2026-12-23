"""Derive card replies from the lead export, independently of the request inbox and its start date."""

from datetime import datetime, timezone
import hashlib
import json
import re

import decisions
import intake
import repo_plan
from persistence import Refusal


CONFIRM = "Ask the owner for a fresh direct reply like D7a after showing the current card, without other instructions."
HEADING = re.compile(r"^\*\*(D[1-9][0-9]*)\. ", re.M)
LETTER = r"(?:option\s+)?(?:\(([a-d])\)|([a-d]))"
CHOICE = re.compile(r"D?([1-9][0-9]*)\s*(?:[:=.-]\s*)?" + LETTER, re.I)
BUTTON_CHOICE = re.compile(r"(?<!\w)" + CHOICE.pattern + r"(?!\w)", re.I)
SEPARATOR = re.compile(r"(?:\s*[,;.]\s*(?:and\s+)?|\s+(?:and\s+)?)", re.I)
LIMIT = "Worker start limit for goal "
REVIEW = "Confirm these earlier design decisions for goal "
BUTTONS = "\n<suggested-replies>\n"
END_BUTTONS = "\n</suggested-replies>"
DIVIDER = re.compile(r"(?:- *){3,}|(?:\* *){3,}|(?:_ *){3,}|\+{3,}")
TABLE_RULE = re.compile(r"(?=.*\|)\|? *:?-+:? *(?:\| *:?-+:? *)*\|?")
IMAGE = re.compile(r"!\[[^\[\]<>`\\]*\]\([^()<>`\s\\]+\)")
GALLERIES = (":::gallery side-by-side", ":::gallery grid", ":::gallery carousel")
CARD_LINE = re.compile(r"""(?:
    [^<>`\[\]~|\\$]                  # plain text, emphasis and list markers
    | `[^`]+`                        # inline code, including task names
    | (?<!!)\[                       # never an inline image
      (?: [^\[\]`<>\\]*\](?![:(])    # literal brackets or a task box
        | (?:[^\[\]`<>\\]|`[^`]+`(?!`))*\]\(  # link label with complete code spans
          [^()<>`\s]+ (?:[ ]+ (?:"[^"<>`]*"|'[^'<>`]*'|\([^()<>`]*\)))? \)
      )
    | \$[0-9] | \\["\\nt\[\]]         # prices, quoted earlier answers and escaped brackets
)*""", re.X)


def unedited(message, thread):
    """Only known, independently visible delivery updates can account for protocol increments."""
    blocks, meta = message["content"], message.get("meta", {})
    version = message.get("protocolMessageVersion")
    if (type(version) is not int or blocks[0].get("hidden") or blocks[0].get("type") != "text"
            or meta.get("fromWebOrApp", True) is not True or (not meta.get("sentAt") and not meta.get("fromWebOrApp"))):
        return False
    if version == 0:
        return len(blocks) == 1
    if version != 1 or not meta.get("sentAt"):
        return False
    if len(blocks) == 1:
        return all(meta.get(k) is True for k in ("quickReply", "steer", "quickReplyPending", "quickReplyAfterDelivery"))
    hook = blocks[1]
    return (len(blocks) == 2 and hook.get("hidden") is True and hook.get("type") == "text"
            and intake.text(hook.get("text")) and hook["text"].startswith(f"You lead orchestrated work as {thread}, with ")
            and f" --handle {thread} --hook Amp" in hook["text"] and "run.py resume --root " in hook["text"])


def visible_card(message):
    """Return card Markdown, an empty string for silent tool turns, or None to break the batch."""
    state = message.get("state", {})
    if not isinstance(state, dict) or state.get("type") != "complete" or state.get("stopReason") == "cancelled":
        return None
    blocks = [b for b in message["content"] if b.get("type") == "text"]
    if any(info.get("hidden") or info.get("collapsed") or info.get("visible", True) is not True
           for info in (message, message.get("meta", {}), state, *blocks)):
        return None
    if any(not isinstance(b.get("text"), str) for b in blocks):
        return None
    body = "\n".join(b["text"] for b in blocks if intake.text(b["text"]))
    if not body:
        return ""
    if not HEADING.search(body):
        return None
    prose, marker, buttons = body.partition(BUTTONS)
    if marker:
        buttons, end, rest = buttons.partition(END_BUTTONS)
        if not end or rest.strip() or HEADING.search(buttons):
            return None
    lines = prose.split("\n")
    button_start = len(lines)
    if marker:
        lines.extend(buttons.split("\n"))
    if DIVIDER.fullmatch(prose.lstrip().partition("\n")[0].rstrip()):
        return None  # An opening divider can start front matter.
    table = in_card = False
    gallery_images = None
    for i, line in enumerate(lines):
        if not line.isprintable():
            return None
        # Amp may hide gallery prose and image labels. Neither may carry any part of a decision.
        if gallery_images is not None:
            if i >= button_start:
                return None
            if line == ":::" and gallery_images:
                gallery_images = None
            elif IMAGE.fullmatch(line):
                gallery_images += 1
            elif line.strip():
                return None
            continue
        if line in GALLERIES or IMAGE.fullmatch(line):
            if in_card or table or i >= button_start:
                return None
            if line in GALLERIES:
                gallery_images = 0
            continue
        if line.startswith("   ") or line.lstrip().startswith(":::"):
            return None
        if HEADING.match(line):
            in_card = True
        elif line.startswith("- **Holding up:** "):
            in_card = False
        # A header and its alignment row establish a table. Still check the contents of every cell.
        if "|" not in line:
            table = False
        elif not table:
            table = i + 1 < len(lines) and TABLE_RULE.fullmatch(lines[i + 1].strip()) is not None
        if line.lstrip().startswith("---") and not (table or DIVIDER.fullmatch(line.strip())):
            return None
        cells = line.split("|") if table else [line]
        if not all(CARD_LINE.fullmatch(cell) for cell in cells):
            return None
    return body if gallery_images is None else None


def timeline(messages, ids, owner, thread):
    """Keep only visible card text and eligible originals in memory. Never inspect thinking or tool payloads."""
    cards, replies = [], {}
    history = hashlib.sha256()
    start = 0
    for message in messages:
        ref, meta = message.get("protocolMessageID"), message.get("meta", {})
        blocks = message.get("content")
        if (message.get("role") == "user" and isinstance(blocks, list) and blocks
                and all(isinstance(c, dict) and c.get("type") == "tool_result" for c in blocks)):
            continue
        if (not intake.text(ref) or ids[ref] != 1 or not intake.original_message(message)
                or not isinstance(blocks, list) or not blocks or not all(isinstance(c, dict) for c in blocks)
                or any(info.get(k) is not None for info in (message, meta) for k in ("editedAt", "deletedAt"))
                or any(info.get(k) for info in (message, meta) for k in ("edited", "isEdited", "deleted", "truncated", "quoted"))
                or any(k in info for info in (message, meta) for k in
                       ("fromPersonalAccessToken", "fromPersonalAccessTokenID", "fromExternalPlatform"))):
            start = len(cards)
            continue
        at = message.get("createdAt")
        try:
            intake.moment(at)
        except Refusal:
            start = len(cards)
            continue
        if message.get("role") == "assistant":
            body = visible_card(message)
            if body is None:
                start = len(cards)
            elif body:
                cards.append((ref, at, body))
                history.update(intake.digest(cards[-1]).encode())
            continue
        if message.get("role") == "user" and meta.get("fromUserID") == owner and unedited(message, thread):
            words = blocks[0].get("text")
            if intake.text(words) and not words.startswith(("[orchestrating-work:watchdog]", "Orchestration watchdog:")):
                replies[ref] = {"at": at, "text": words, "count": len(cards), "start": start,
                                "stamp": intake.digest([history.hexdigest(), start, owner, at, words])}
        start = len(cards)
    return {"cards": cards, "replies": replies}


def matches(entry, body):
    # Blocks, ranking and notes can change without changing the card revision.
    body = body.partition(BUTTONS)[0]
    lines = decisions.card_lines({**entry, "status": "open"})
    expected = "\n".join(lines[:-1])
    return (not body.startswith(REVIEW) and HEADING.findall(body).count(entry["id"]) == 1
            and re.search(r"^" + re.escape(expected) + r"\n- \*\*Holding up:\*\* ", body, re.M) is not None)


def offered(body, words):
    """Amp sends a button's whole line without the bold label markers."""
    lines = body.partition(BUTTONS)[2].partition(END_BUTTONS)[0]
    return any(re.sub(r"\*\*([^*]+)\*\*", r"\1", line) == words for line in lines.split("\n"))


def quotes_option(entry, letter, suffix):
    option = decisions.one_line(entry["options"][ord(letter) - 97])
    match = re.fullmatch(r"[.:]? +(.+)", suffix)
    if not match:
        return False
    words = match[1]
    return words == option or (not entry["question"].startswith(LIMIT) and words.endswith((".", "?", "!"))
                               and option.startswith(words + " "))


def shown_before(run, timeline, reply):
    """Use both export order and host timestamps, never the time an old ledger was transcribed."""
    entries = {e["id"]: e for e in (run.ledger or {}).get("entries", []) if e["kind"] == "ask"}
    # A missing display does not prove a second question was closed. Never resolve a bare letter by omission.
    shown = {key: None for key, entry in entries.items() if entry["shown"] and entry["status"] == "open"
             and intake.moment(entry["shown"]["at"]) <= intake.moment(reply["at"])}
    batch, offers = [], set()
    for i, (ref, at, body) in enumerate(timeline["cards"][:reply["count"]]):
        if body.startswith(REVIEW):
            batch.clear()
            continue
        # An old button with a generic label cannot shadow a later, unrelated bare answer.
        if (i >= reply["start"] or BUTTON_CHOICE.match(reply["text"])) and offered(body, reply["text"]):
            offers.add(ref)
        for key in HEADING.findall(body):
            if i >= reply["start"]:
                batch.append(key)
            entry = entries.get(key)
            if not entry or not entry["shown"] or not matches(entry, body) or intake.moment(at) >= intake.moment(reply["at"]):
                shown[key] = None
            else:
                shown[key] = (entry, ref, at)
    return shown, batch, offers


def recommended(entry):
    recommendation = entry["recommendation"].strip()
    labels = [chr(97 + i) for i, option in enumerate(entry["options"]) if option.strip() == recommendation]
    if len(labels) == 1:
        return labels[0]
    if label := re.fullmatch(LETTER + r"\.?", recommendation, re.I):
        return (label[1] or label[2]).lower()
    raise Refusal("The recommendation does not name one option. " + CONFIRM)


def choices(words, shown, at, batch):
    """Parse the whole reply. No substring, trailing qualifier or caller-supplied decision can resolve ambiguity."""
    words = words.strip().removesuffix(".").strip()
    bare = re.fullmatch(LETTER, words, re.I)
    if bare or words.casefold().split() == ["all", "recommended"]:
        opened = {}
        for key, item in shown.items():
            if not bare and key not in batch:
                continue
            if not item:
                raise Refusal("Unverified card in this conversation. " + CONFIRM)
            entry = item[0]
            closed = entry.get("ruling") or entry.get("withdrawn")
            if not closed or intake.moment(closed["at"]) >= intake.moment(at):
                opened[key] = entry
        if bare:
            if len(opened) != 1 or list(opened) != batch:
                raise Refusal("A bare letter needs exactly one open card. " + CONFIRM)
            return {next(iter(opened)): (bare[1] or bare[2]).lower()}
        if not batch or len(batch) != len(opened):
            raise Refusal("No single uninterrupted batch of open cards. " + CONFIRM)
        return {k: recommended(opened[k]) for k in batch}
    both = re.fullmatch(r"d?([1-9][0-9]*)\s+and\s+d?([1-9][0-9]*)\s+both\s+([a-d])", words.lower())
    if both and both[1] != both[2]:
        return {"D" + both[1]: both[3], "D" + both[2]: both[3]}
    picks = {}
    pos = 0
    while match := CHOICE.match(words, pos):
        key = "D" + match[1]
        if key in picks:
            break
        picks[key] = (match[2] or match[3]).lower()
        if match.end() == len(words):
            return picks
        if not (separator := SEPARATOR.match(words, match.end())):
            break
        pos = separator.end()
    raise Refusal("Ambiguous or qualified answer. " + CONFIRM)


def purpose(entry, option, goal):
    if not entry["question"].startswith(LIMIT):
        return {"purpose": "design"}
    if entry["question"] != f"{LIMIT}{goal}?":
        raise Refusal("Show a launch card for the current goal. " + CONFIRM)
    if option == "Remove the worker start limit.":
        return {"purpose": "budget", "ceiling": None}
    if limit := re.fullmatch(r"Limit this goal to (0|[1-9][0-9]{0,8}) worker starts?\.", option):
        return {"purpose": "budget", "ceiling": int(limit[1])}
    raise Refusal("Show an explicit goal launch ceiling or release as in references/amp.md. " + CONFIRM)


def scoped(run):
    try:
        return {e["id"]: e for e in repo_plan.decisions(run)}
    except ValueError as err:
        raise Refusal(str(err)) from err


def confirmation(run, keys, timeline):
    """A confirmation repeats the complete design cards and earlier words, never a launch permission."""
    entries = scoped(run)
    if not keys or len(keys) != len(set(keys)):
        raise Refusal("Name each earlier design decision once.")
    lines = [f"{REVIEW}{run.goal['id']}?"]
    for key in keys:
        entry = entries.get(key)
        if (not entry or not entry["shown"] or entry["status"] != "answered" or entry.get("supersededBy")
                or not entry["options"] or entry["question"].startswith(LIMIT)
                or not any(matches(entry, body) for _, _, body in timeline["cards"])
                or any(c["decision"] == key for c in run.lead.get("presentations", []))):
            raise Refusal(f"{key}: confirm only earlier shown, answered design cards without claims.")
        lines += ["", *decisions.card_lines(entry), "Earlier answer: " + json.dumps(entry["ruling"]["text"], ensure_ascii=False)]
    return "\n".join([*lines, "", "To confirm each earlier answer, reply Confirm followed by each decision number and option letter."])


def selections(run, host, source):
    timeline = host["ampTimeline"]
    reply = timeline["replies"].get(source)
    if not reply or any(m["id"] == source and m["edited"] for m in host["messages"]
                        if m["conversation"] == run.lead["handle"]):
        raise Refusal("Cannot verify an unedited owner original. Check intake.py amp-sources. " + CONFIRM)
    shown, batch, offers = shown_before(run, timeline, reply)
    confirming = reply["text"].startswith("Confirm ")
    if offers:
        match = BUTTON_CHOICE.match(reply["text"])
        if (not match or BUTTON_CHOICE.search(reply["text"], match.end())
                or re.match(r"\s*(?:/|,|&|or\b|and\b)\s*" + LETTER + r"(?!\w)", reply["text"][match.end():], re.I)):
            raise Refusal("A button must start with one numbered choice. " + CONFIRM)
        key = "D" + match[1]
        if not shown.get(key) or shown[key][1] not in offers:
            raise Refusal("The current card did not offer this button. " + CONFIRM)
        picks = {key: (match[2] or match[3]).lower()}
    else:
        picks = choices(reply["text"].removeprefix("Confirm "), shown, reply["at"], batch)
    for key, letter in picks.items():
        if not shown.get(key) or ord(letter) - 97 >= len(shown[key][0]["options"]):
            raise Refusal("No matching current card and option before this reply. " + CONFIRM)
        if offers and not quotes_option(shown[key][0], letter, reply["text"][match.end():]):
            raise Refusal("The button must quote the selected option. " + CONFIRM)
    if confirming:
        if reply["count"] <= reply["start"]:
            raise Refusal("Show the exact amp-confirm output first.")
        _, stamp, prompt = timeline["cards"][reply["count"] - 1]
        if (prompt != confirmation(run, list(picks), timeline) or intake.moment(stamp) >= intake.moment(reply["at"])
                or any(max(intake.moment(shown[k][0]["ruling"]["at"]), intake.moment(shown[k][2]))
                       >= intake.moment(stamp) for k in picks)):
            raise Refusal("Recheck the exact amp-confirm message and ask for a fresh numbered confirmation.")
    return reply, shown, picks


def proof(run, host, source, principal, *, decision=None, part=None, words=None):
    import presentation

    thread, goal = run.lead["handle"], run.goal["id"]
    reply, shown, picks = selections(run, host, source)
    if principal not in host["owners"][goal] or (words is not None and words != reply["text"]):
        raise Refusal("Cannot verify an unedited owner original. Check intake.py amp-sources. " + CONFIRM)
    if part is not None:
        selected = next((k for i, k in enumerate(picks, 1) if part in (k, str(i))), None)
        if decision and selected != decision:
            raise Refusal("Use --part with the decision ID selected by the original answer.")
        decision = selected
    if decision not in picks:
        raise Refusal("The reply does not select this decision. Check the answer number with --part. " + CONFIRM)
    # Scope a new link in the issuing run. Other members can then recheck a goal-wide budget.
    if part is not None and decision not in scoped(run):
        raise Refusal("Check the decision's task blocks or plan.decisionIds in the correct run.")
    entry, ref, at = shown[decision]
    if entry.get("supersededBy") or entry["status"] not in ("open", "answered"):
        raise Refusal("Check the current decision and ask about the replacement instead.")
    label = picks[decision]
    option = entry["options"][ord(label) - 97]
    if entry["ruling"] and entry["ruling"]["text"] not in (reply["text"], option):
        try:
            same = choices(entry["ruling"]["text"], {decision: shown[decision]}, reply["at"], [decision]) == {decision: label}
        except Refusal:
            same = reply["text"].startswith("Confirm ") and entry["ruling"]["text"] not in entry["options"]
        if not same:
            raise Refusal("Reconcile the ledger's conflicting option without overwriting it. " + CONFIRM)
    permission = {"kind": "ruling", "scope": "goal", "goal": goal, "decision": decision, "choice": label,
                  "card": presentation.revision(entry), "shownIn": ref, "shownAt": at,
                  "ampStamp": reply["stamp"], **purpose(entry, option, goal)}
    # A multi-answer reply can have one request part and several distinct decision receipts.
    part = "card:" + decision
    return {"id": intake.identity("Amp", thread, source, part), "host": "Amp", "conversation": thread,
            "source": source, "part": part, "author": principal, "at": reply["at"], "revision": "0",
            "observedAt": datetime.now(timezone.utc).isoformat(), "ownershipRevision": run.lead["ownershipRevision"],
            "digest": hashlib.sha256(reply["text"].encode()).hexdigest(), "permission": permission, "restrictions": None}


def sources(run, host):
    """List source metadata only. An older original never becomes an inbox request or a grant."""
    import presentation

    owner, = host["owners"][run.goal["id"]]
    timeline = host["ampTimeline"]
    for ref, at, body in timeline["cards"]:
        for key in HEADING.findall(body):
            yield {"id": ref, "at": at, "kind": "card", "part": key}
    for source, reply in timeline["replies"].items():
        if not reply["count"]:
            continue
        try:
            _, _, picks = selections(run, host, source)
        except Refusal:
            continue
        for key in picks:
            try:
                receipt = proof(run, host, source, owner, part=key)
                entry = next(e for e in run.ledger["entries"] if e["id"] == key)
                presentation.verify_reply(run, entry, receipt)
            except Refusal:
                continue
            permission = receipt["permission"]
            yield {"id": source, "author": owner, "at": reply["at"], "kind": "ruling", "part": key,
                   "purpose": permission["purpose"], "choice": permission["choice"], "shownIn": permission["shownIn"]}
