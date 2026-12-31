"""Derive card replies from the lead conversation, independently of the request inbox and its start date.

Amp's export and Claude Code's session file both arrive as Amp-shaped messages. Saved receipts keep the Amp field names."""

from datetime import datetime, timedelta, timezone
import hashlib
from html import unescape
import json
import re

import decisions
import intake
import repo_plan
from persistence import Refusal


CONFIRM = ("Show the current card and ask for a fresh direct reply without other instructions. "
           "Ask for the card number and letter, such as D7a. For a launch limit, show a new launch card "
           "and offer the exact option as a ready-made reply, including its number, letter and goal ID.")
REQUIREMENT_FORM = ("Ask 'Change requirement R1 in run <workspace> for goal <goal-id>?' with the options 'Keep: ' and the current "
                    "sentences, then 'Change to: ' and the new ones or 'Retire all of R1.' To add one, ask 'Add a requirement "
                    "to run <workspace> for goal <goal-id>?' with 'Add: ' and its text, and 'Add nothing.' Submit it on the "
                    "approval form with no then.")
HEADING = re.compile(r"^\*\*(D[1-9][0-9]*)\. ", re.M)
DECIDED = re.compile(r"^- \*\*(D[1-9][0-9]*)\.\*\* .*$", re.M)  # the one line of a choice made without asking
FIELD = re.compile(r"\W*(?:Recommendation|Options|Holding up|Why it's asked|Now|Example):", re.I)
DISPLAY = re.compile(r"\W*(D[1-9][0-9]*)(?![a-z0-9])", re.I)
# A lettered choice inside a sentence. Past (d), a word before it makes it a plural, as in "file(s)".
INLINE_LETTER = r"(?:\([a-d]\)|(?<!\w)\([e-z]\))"
# Without fields, keep the source cues for cut-off titles and ambiguous inline offers.
PARTIAL = re.compile(r"""
    (?: ^(?:[^\w\n\[]|_)* | (?:\*\*|__|>) [\t ]* (?=D\d+\.) )
    (D[1-9][0-9]*)(?![a-z0-9])
    (?= [\t ]*(?: \. | [:–—-](?:[\t ]|$) | $ )   # separator or cut-off title
      | [^\n]*""" + INLINE_LETTER + r"""[^\n]*""" + INLINE_LETTER + r"""   # multiple inline choices
    )
""", re.I | re.X)
FORMATTING = str.maketrans("", "", "*_#`[]\\")
LETTER = r"(?:option\s+)?(?:\(([a-z])\)|([a-z]))"  # a card says how many of these it has
CHOICE = re.compile(r"D?([1-9][0-9]*)\s*(?:[:=.-]\s*)?" + LETTER, re.I)
BUTTON_CHOICE = re.compile(r"(?<!\w)" + CHOICE.pattern + r"(?!\w)", re.I)
DONE = re.compile(r"D([1-9][0-9]*) (?:is )?done\.?", re.I)
VETO = re.compile(r"veto D([1-9][0-9]*)\.?", re.I)
COMMAND = re.compile(r"\b(?:(?:Allow|Deny) \S+ on \S+ for goal|Revoke \S+ for goal|(?:Pause|Resume|Cancel) goal) ")
SEPARATOR = re.compile(r"(?:\s*[,;.]\s*(?:and\s+)?|\s+(?:and\s+)?)", re.I)
LIMIT = "Worker start limit for goal "
REQUIREMENT = re.compile(r"(?:Change requirement (\S+) in|Add a requirement to(?: task (\S+) in)?) run (\S+) for goal (\S+)\?")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?![a-z])")
REVIEW = "Confirm these earlier design decisions for goal "
BUTTONS = "\n<suggested-replies>\n"
END_BUTTONS = "\n</suggested-replies>"
DIVIDER = re.compile(r"(?:- *){3,}|(?:\* *){3,}|(?:_ *){3,}|\+{3,}")
TABLE_RULE = re.compile(r"(?=.*\|)\|? *:?-+:? *(?:\| *:?-+:? *)*\|?")
IMAGE = re.compile(r"!\[[^\[\]<>`\\]*\]\(")
TITLE = re.compile(r''' +(?:"[^"<>`]*"|'[^'<>`]*'|\([^()<>`]*\))\)''')
TARGET = re.compile(r"[^<>`\s\\]+")
GALLERIES = (":::gallery side-by-side", ":::gallery grid", ":::gallery carousel")
INLINE = re.compile(r"""(?:
    [^<`\[\]|\\]+                    # plain text, emphasis and list markers
    | <(?![a-zA-Z/!?])               # comparison, not an HTML opener
    | `[^`]+`(?!`)                   # a single complete inline code span
    | (?<!!)\[                       # never an inline image
      (?: [^\[\]`<>\\]*\](?![:(])    # literal brackets or a task box
        | (?P<link>(?:[^\[\]`<>\\]|`[^`]+`(?!`))*\]\()  # link label with complete code spans
      )
    | \\["\\nt\[\]]                   # quoted earlier answers and escaped brackets
)""", re.X)


def target_end(line, start, *, image=False):
    target = TARGET.match(line, start)
    if not target:
        return None
    depth = 0
    for i in range(start, target.end()):
        if line[i] == "(":
            depth += 1
        elif line[i] == ")":
            if not depth:
                return i + 1 if i > start else None
            depth -= 1
    if not depth and not image and (title := TITLE.match(line, target.end())):
        return title.end()


def image_line(line):
    match = IMAGE.match(line)
    return match and target_end(line, match.end(), image=True) == len(line)


def readable_line(line):
    pos = 0
    while pos < len(line):
        token = INLINE.match(line, pos)
        if not token:
            return False
        pos = token.end()
        if token["link"]:
            pos = target_end(line, pos)
            if pos is None:
                return False
    return True


def visibility_error(message, blocks):
    for info in (message, message.get("meta", {}), message.get("state", {}), *blocks):
        if not isinstance(info, dict):
            return "invalid visibility metadata"
        if info.get("hidden") or info.get("collapsed") or info.get("visible", True) is not True:
            return "hidden or collapsed text"
        if (any(info.get(k) is not None for k in ("editedAt", "deletedAt"))
                or any(info.get(k) for k in ("edited", "isEdited", "deleted", "truncated", "quoted"))):
            return "edited, deleted, truncated or quoted text"
        if info.get("stopReason") in ("cancelled", "truncated", "length", "max_tokens"):
            return "cancelled or truncated message"
    state = message.get("state", {})
    if (message.get("role") == "assistant" or "type" in state) and state.get("type") != "complete":
        return "incomplete message"


def unedited(message, thread):
    """Only known, independently visible delivery updates can account for protocol increments."""
    blocks, meta = message["content"], message.get("meta", {})
    version = message.get("protocolMessageVersion")
    if (type(version) is not int or blocks[0].get("type") != "text"
            or any(info.get("fromWebOrApp", True) is not True for info in (message, meta))):
        return False
    if version == 0:
        return len(blocks) == 1
    if version != 1 or not meta.get("sentAt"):
        return False
    if len(blocks) == 1:
        # quickReply holds the words Amp showed the owner while the lead was busy, not a flag.
        return (intake.text(meta.get("quickReply"))
                and all(meta.get(k) is True for k in ("steer", "quickReplyPending", "quickReplyAfterDelivery")))
    hook = blocks[1]
    return (len(blocks) == 2 and hook.get("hidden") is True and hook.get("type") == "text"
            and intake.text(hook.get("text")) and hook["text"].startswith(f"You lead orchestrated work as {thread}, with ")
            and f" --handle {thread} --hook Amp" in hook["text"] and "run.py resume --root " in hook["text"])


def check_tildes(lines, protected):
    """Allow a strike only when no decision line lies between or under its delimiters."""
    opened = {}
    last_protected = -1
    for i, line in enumerate(lines):
        if i in protected:
            last_protected = i
        if "~" not in line:
            continue
        plain = re.sub(r"`[^`]+`", "code", line)
        if re.match(r" *(?:(?:[-+*]|\d+[.)]) +)*~~~", plain):
            raise Refusal("possible tilde fence")
        for run in re.finditer(r"~+", plain):
            marker = run[0]
            if len(marker) > 2:  # inline runs of three or more are not strike delimiters
                continue
            delimiter = marker == "~~" or plain.strip() == marker
            if delimiter and i in protected:
                raise Refusal("possible strikethrough")
            if marker in opened and (delimiter or run.start() and not plain[run.start() - 1].isspace()):
                if opened.pop(marker) <= last_protected:
                    raise Refusal("possible strikethrough across decision text")
            elif delimiter or run.end() < len(plain) and not plain[run.end()].isspace():
                opened.setdefault(marker, i)


def check_card(body, *, choices_only=False):
    """Check the complete Markdown, both before claiming and on receipt. Never quote refused text. With choices_only
    the message is read for its lines of choices made without asking, which need no card heading."""
    if not choices_only and not HEADING.search(body):
        raise Refusal("missing or malformed card heading")
    prose, marker, buttons = body.partition(BUTTONS)
    if marker:
        buttons, end, rest = buttons.partition(END_BUTTONS)
        if not end or rest.strip() or HEADING.search(buttons):
            raise Refusal("malformed or non-final suggested replies")
    lines = prose.split("\n")
    button_start = len(lines)
    if marker:
        lines.extend(buttons.split("\n"))
    if DIVIDER.fullmatch(prose.lstrip().partition("\n")[0].rstrip()):
        raise Refusal("opening divider may start front matter")
    # A single currency sign or two prices like $5 and $10 do not delimit math.
    plain = re.sub(r"`[^`\n]+`", "code", body)
    if re.search(r"\$\$[\s\S]+?\$\$|\$(?=[^\s$])[^$]+(?<!\s)\$(?![0-9])", plain):
        raise Refusal("possible math delimiters")
    protected = set(range(button_start, len(lines)))
    table = in_card = in_list = False
    gallery_images = None
    for i, line in enumerate(lines):
        if not line.isprintable():
            raise Refusal("nonprinting characters")
        # Amp may hide gallery prose and image labels. Neither may carry any part of a decision.
        if gallery_images is not None:
            if i >= button_start:
                raise Refusal("gallery overlaps suggested replies")
            if line == ":::" and gallery_images:
                gallery_images = None
            elif image_line(line):
                gallery_images += 1
            elif line.strip():
                raise Refusal("invalid gallery contents")
            continue
        if line in GALLERIES or image_line(line):
            if in_card or table or i >= button_start:
                raise Refusal("image or gallery inside card, table or buttons")
            if line in GALLERIES:
                gallery_images = 0
            continue
        if line.lstrip().startswith((":::", ">", "```")):
            raise Refusal("unknown container, quote or code fence")
        if in_list and (HEADING.match(line) or i == button_start):
            raise Refusal("decision text may continue a list; separate it with a blank line")
        if HEADING.match(line):
            in_card = True
        if in_card or choices_only and DECIDED.match(line) or line.startswith(("- **Priority:**", "- **Answer first:**", "- **Detail:**", "- **Card as first shown:**")):
            protected.add(i)
        if line.startswith("- **Holding up:** "):
            in_card = False
        if line.startswith("   ") and (i in protected or HEADING.match(line.lstrip())):
            raise Refusal("indented decision text")
        if not line.strip():
            in_list = False
        elif i not in protected and re.match(r" *(?:[-+*]|\d+[.)]) +", line):
            in_list = True
        # A header and its alignment row establish a table. Still check the contents of every cell.
        if "|" not in line:
            table = False
        elif not table:
            table = i + 1 < len(lines) and TABLE_RULE.fullmatch(lines[i + 1].strip()) is not None
        if line.lstrip().startswith("---") and not (table or DIVIDER.fullmatch(line.strip())):
            raise Refusal("possible front matter")
        cells = line.split("|") if table else [line]
        if not all(readable_line(cell) for cell in cells):
            if re.search(r"<[a-zA-Z/!?]", line):
                reason = "HTML tag or comment"
            elif "]:" in line:
                reason = "link reference definition"
            elif "`" in line:
                reason = "incomplete code span or unsupported Markdown"
            else:
                reason = "unsupported Markdown or unbalanced link"
            raise Refusal(f"line {i + 1}: {reason}")
    if gallery_images is not None:
        raise Refusal("unclosed gallery")
    check_tildes(lines, protected)


def check_message(message, ids, blocks, owner):
    ref = message.get("protocolMessageID")
    if not intake.text(ref) or ids[ref] != 1:
        raise Refusal("missing or duplicate message ID")
    if intake.message_origin(message, owner) != "original":
        raise Refusal("not an original lead conversation message")
    content = message.get("content")
    if (not isinstance(content, list) or not content or not all(isinstance(c, dict) and intake.text(c.get("type")) for c in content)
            or any(not isinstance(b.get("text"), str) for b in blocks)):
        raise Refusal("incomplete message body")
    if error := visibility_error(message, blocks):
        raise Refusal(error)
    intake.moment(message.get("createdAt"))


def display_text(line):
    """Keep visible labels, not link destinations. This projection can veto a card, never prove one."""
    line = re.sub(r"\]\[[^\[\]]*\](?!\()", "]", line)
    parts, start = [], 0
    while (link := line.find("](", start)) >= 0:
        parts.append(line[start:link])
        start = target_end(line, link + 2) or link + 2
    parts.append(line[start:])
    return unescape("".join(parts)).translate(FORMATTING).strip()


def possible_headings(body):
    pending = None
    for line in body.splitlines():
        text = display_text(line)
        # A field belongs to the most recent title, even across a consultation note or blank lines.
        if title := DISPLAY.match(text):
            pending = title[1].upper()
        elif pending and FIELD.match(text):
            yield pending
            pending = None
        # A standalone link or bold status label can look like a cut-off title after flattening.
        for match in PARTIAL.finditer(line):
            if (match[0].lstrip().startswith((">", '"', "“", "'"))
                    and CHOICE.fullmatch(line[match.start():].strip("> \"“”'."))):
                continue
            key = match[1].upper()
            if key == pending:
                pending = None
            yield key


def wordings(body, keys):
    """Compare recognized displays only. Scheduling, notes and button labels are not choices."""
    key = None
    options = None
    for line in body.partition(BUTTONS)[0].splitlines():
        text = display_text(line)
        title = DISPLAY.match(text)
        end = re.match(r"\W*Holding up:", text, re.I)
        if key in keys and (title or end):
            if options is not None or end:
                yield key, (question, options)
            key = None
        if title:
            key = title[1].upper()
            question = text[title.end():].lstrip(".: ")
            if heading := HEADING.match(line):
                question = line[heading.end():].removesuffix("**")
            options = [] if re.search(INLINE_LETTER + ".*" + INLINE_LETTER, question, re.I) else None
        elif key in keys and re.match(r"\W*Options:", text, re.I):
            options = [line]
        elif key in keys and options is not None:
            options.append(line)
    if key in keys and options is not None:
        yield key, (question, options)


def timeline(messages, ids, owner, thread, silent_calls=()):
    """Snapshot the last possible display per ID at each answer. A refusal replaces evidence, too."""
    cards, replies, latest, prior, refused = [], {}, {}, {}, {}
    said = {}  # every message of the lead's, with its choice lines and why they cannot be read
    first, conflicts = {}, set()
    history = hashlib.sha256()
    # Older receipts counted some newly readable displays as breaks, even before unrelated answers.
    old_history = hashlib.sha256()
    old_count = old_start = 0
    boundaries = []
    start = 0
    for message in messages:
        ref, at = message.get("protocolMessageID"), message.get("createdAt")
        role, content = message.get("role"), message.get("content")
        blocks = content if isinstance(content, list) else [content]
        if (role == "user" and blocks and all(isinstance(c, dict) and c.get("type") == "tool_result" for c in blocks)):
            continue
        if role == "user" and ref in silent_calls:
            # Do not change the historical stamp or expose the hidden words as an original.
            version = message.get("protocolMessageVersion")
            clean = (type(version) is int and (version == 0 or len(blocks) == 2 and unedited(message, thread))
                     and not visibility_error(message, [{**b, "hidden": False} for b in blocks]))
            boundaries.append((len(cards), ref, "silent" if clean else "hidden or edited"))
            continue
        # Only assistant text can replace a display. Never search thinking or tool payloads.
        text = [b for b in blocks if isinstance(b, dict) and (b.get("type") == "text" or not b.get("type"))]
        if role == "assistant":
            body = "\n".join(b["text"] for b in text if intake.text(b.get("text")))
            raw = "\n".join([body, *(b for b in blocks if isinstance(b, str))])
            keys = list(possible_headings(raw))
            if intake.text(ref):
                lines = [(m[1], m[0]) for m in DECIDED.finditer(body.partition(BUTTONS)[0])]
                unreadable_because = None
                if lines:  # read apart from the question cards, whose evidence these lines never change
                    try:
                        check_message(message, ids, text, owner)
                        check_card(body, choices_only=True)
                    except Refusal as error:
                        unreadable_because = str(error)
                said[ref] = (at, lines, unreadable_because, keys)
        try:
            # A recognized resume pointer is context, not part of the owner's answer.
            check_message(message, ids, text if role == "assistant" else blocks[:1], owner)
            if role == "assistant":
                if not body:
                    continue
                if keys:
                    for key, wording in wordings(body, keys):
                        if first.setdefault(key, wording) != wording:
                            conflicts.add(key)
                check_card(body)
        except Refusal as error:
            if role == "assistant":
                if intake.text(ref):
                    refused[ref] = str(error)
                if keys:
                    latest.update(dict.fromkeys(keys))
                    unreadable = intake.digest(["unreadable", keys]).encode()
                    history.update(unreadable)
                    old_history.update(unreadable)
            boundaries.append((len(cards), ref, "edited or unreadable" if role == "user" else "break"))
            start = len(cards)
            old_start = old_count
            continue
        if role == "assistant":
            if body.startswith(REVIEW):
                prior[ref] = latest.copy()
                boundaries.append((len(cards) + 1, ref, "break"))
            card = (ref, at, body)
            cards.append(card)
            display = intake.digest(card).encode()
            history.update(display)
            if re.search(r"^   |~~|~(?=\S)[^~]*?(?<=\S)~", body, re.M):
                old_history.update(intake.digest(["unreadable", keys]).encode())
                old_start = old_count
                boundaries.append((len(cards), ref, "break"))
            else:
                old_history.update(display)
                old_count += 1
            # Reprinting the original cannot make two meanings for one number unambiguous.
            latest.update({key: None if key in conflicts else card for key in keys})
            continue
        if role == "user" and unedited(message, thread):
            words = blocks[0].get("text")
            if intake.text(words) and not words.startswith(("[orchestrating-work:watchdog]", "Orchestration watchdog:")):
                replies[ref] = {"at": at, "text": words, "count": len(cards), "start": start, "said": len(said),
                                "latest": latest.copy(), "boundary": len(boundaries),
                                "previousStamp": intake.digest([old_history.hexdigest(), old_start, owner, at, words]),
                                "stamp": intake.digest([history.hexdigest(), start, owner, at, words])}
        boundaries.append((len(cards), ref, "owner" if ref in replies else "edited or unreadable"))
        start = len(cards)
        old_start = old_count
    return {"cards": cards, "replies": replies, "latest": latest, "prior": prior, "refused": refused,
            "boundaries": boundaries, "said": said, "first": first, "conflicts": conflicts}


def matches(entry, body):
    # Blocks, ranking and notes can change without changing the card revision.
    body = body.partition(BUTTONS)[0]
    lines = decisions.card_lines({**entry, "status": "open"})
    expected = "\n".join(lines[:-1])
    return (not body.startswith(REVIEW) and list(possible_headings(body)).count(entry["id"]) == 1
            and re.search(r"^" + re.escape(expected) + r"\n- \*\*Holding up:\*\* ", body, re.M) is not None)


def shows_line(entry, line):
    """Whether line is what decisions.py card prints for this choice. The Detail it may end with names the notes
    file, which can appear or be published after the line was sent."""
    ident = entry["id"]
    detail = rf"(?: Detail: (?:`(?:[^`]*/)?{ident}\.md`|\[{ident} notes\]\([^\s()]+\)))?"
    return any(re.fullmatch(re.escape(decisions.card_lines(as_sent)[0]) + detail, line.rstrip())
               for as_sent in (entry, {**entry, "supersededBy": None}))


def exact_lines(timeline, entries):
    """Each readable line of the lead's that words a choice as the ledger does, as (message, time, decision)."""
    for ref, (at, lines, unreadable_because, _) in timeline["said"].items():
        for key, line in lines:
            entry = entries.get(key)
            if not unreadable_because and entry and entry["kind"] == "decided" and shows_line(entry, line):
                yield ref, at, key


def line_receipt(timeline, entry, ref, since):
    """When the lead's message ref showed this choice's line, or a refusal that says why it does not count."""
    key = entry["id"]
    again = f"send what decisions.py card {key} prints in a plain message, then reconcile that one"
    if ref not in timeline["said"]:
        raise Refusal(f"{key}: {ref} is not a message of the lead's in this conversation; name the one that holds "
                      "the line")
    at, lines, unreadable_because, _ = timeline["said"][ref]
    found = [line for named, line in lines if named == key]
    if not found:
        raise Refusal(f"{key}: {ref} holds no line for {key}; name the message that does, or {again}")
    if unreadable_because:
        raise Refusal(f"{key}: the recorder cannot read {ref}: {unreadable_because}; {again}")
    if not any(shows_line(entry, line) for line in found):
        raise Refusal(f"{key}: the line in {ref} differs from the ledger's words; {again}")
    if intake.moment(at) < intake.moment(since):
        raise Refusal(f"{key}: {ref} predates the claim, so the claimed line has not been sent; {again}")
    return at


def displays(timeline, key, since):
    """The lead's messages since a claim that the reader takes to show this question, readable or not."""
    return [ref for ref, (at, _, _, keys) in timeline["said"].items()
            if key in keys and intake.moment(at) >= intake.moment(since)]


def refused_display(timeline, entry, ref, since):
    """Why message ref does not count, when no message since the claim shows this question acceptably; else None."""
    shows = displays(timeline, entry["id"], since)
    readable = {card: body for card, _, body in timeline["cards"]}
    if ref in shows and not any(card in readable and matches(entry, readable[card]) for card in shows):
        return timeline["refused"].get(ref) or "display does not match the current ledger card"


def reworded(timeline, entry):
    """Whether the conversation already words this number another way, so even the exact card cannot restore it."""
    key = entry["id"]
    card = "\n".join(decisions.card_lines({**entry, "status": "open"}))
    wording = dict(wordings(card, [key])).get(key)
    return key in timeline["conflicts"] or timeline["first"].get(key) not in (None, wording)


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


def has_letter(entry, letter):
    """Past (d), a lone letter is a choice only when the card has it, so "k" or "5 s timeouts" stays text."""
    return letter <= "d" or bool(entry) and ord(letter) - 97 < len(entry["options"])


def another_choice(words, start, shown):
    """Whether words choose again after start."""
    return any(has_letter(shown.get("D" + match[1], [None])[0], (match[2] or match[3]).lower())
               for match in BUTTON_CHOICE.finditer(words, start))


def reject_replaced(ledger, keys):
    entries = {e["id"]: e for e in (ledger or {}).get("entries", [])}
    for key in keys:
        if key in entries and decisions.replaced_ask(entries[key]):
            raise Refusal(decisions.replacement_hint(entries, entries[key]) + ". Point the owner to the current number.")


def shown_before(run, timeline, reply, latest):
    """Use both export order and host timestamps, never the time an old ledger was transcribed."""
    entries = {e["id"]: e for e in (run.ledger or {}).get("entries", []) if e["kind"] == "ask"}
    at = intake.moment(reply["at"])
    shown = {}
    offers = {ref for i, (ref, _, body) in enumerate(timeline["cards"][:reply["count"]])
              if not body.startswith(REVIEW) and (i >= reply["start"] or BUTTON_CHOICE.match(reply["text"]))
              and offered(body, reply["text"])}
    for key, card in latest.items():
        entry = entries.get(key)
        if (card and entry and decisions.delivered(entry) and matches(entry, card[2]) and intake.moment(card[1]) < at):
            shown[key] = (entry, card[0], card[1])
    return shown, offers


def batch_keys(lead, host, reply):
    """Only a readable interruption can start a smaller batch. Keep every display, including retired IDs."""
    timeline = host["ampTimeline"]
    start, invalid = 0, None
    for i in range(reply["boundary"] - 1, -1, -1):
        count, ref, kind = timeline["boundaries"][i]
        if kind == "break":
            start = count
            break
        if kind == "silent":
            original = intake.digest(["Amp", lead["handle"], ref])
            if (ref not in lead.get("ampReplies", {}) and original not in lead.get("originals", {})
                    and not any(r["source"] == ref and r["conversation"] == lead["handle"] and r["host"] == "Amp"
                                for r in lead.get("intake", {}).values())):
                continue
            kind = "hidden after being visible"
        if kind == "owner":
            if not any(m["id"] == ref and m["edited"] for m in host["messages"]):
                start = count
                break
            kind = "edited"
        if not invalid:
            invalid = count, kind
    if invalid and invalid[0] > start:
        raise Refusal(f"An intervening owner message was {invalid[1]}. " + CONFIRM)
    return [key for _, _, body in timeline["cards"][start:reply["count"]] for key in HEADING.findall(body)]


def recommended(entry):
    recommendation = entry["recommendation"].strip()
    labels = [chr(97 + i) for i, option in enumerate(entry["options"]) if option.strip() == recommendation
              or recommendation.startswith(decisions.recommendation_start(i, option) + " ")]
    if len(labels) == 1:
        return labels[0]
    if label := re.fullmatch(LETTER + r"\.?", recommendation, re.I):
        return (label[1] or label[2]).lower()
    raise Refusal("The recommendation does not name one option. " + CONFIRM)


def replies(entry):
    """The shortest replies that answer this card. A card quoting a command accepts only that command."""
    key = entry["id"]
    if entry["options"]:
        whole = entry["question"].startswith(LIMIT)
        return [f"{key}{chr(97 + i)}" + (f". {decisions.one_line(option)}" if whole else "")
                for i, option in enumerate(entry["options"])]
    return [] if any(COMMAND.search(step) for step in entry["steps"]) else [f"{key} done"]


def refused_buttons(run, host, ref):
    """Try each button that names a decision, as if the owner tapped it right after this message."""
    timeline = host["ampTimeline"]
    place, card = next(((i, c) for i, c in enumerate(timeline["cards"]) if c[0] == ref), (0, (ref, None, "")))
    claimed = {c["decision"] for c in run.lead.get("presentations", []) if c["state"] == "claimed"}
    result = []
    for line in card[2].partition(BUTTONS)[2].partition(END_BUTTONS)[0].split("\n"):
        words = re.sub(r"\*\*([^*]+)\*\*", r"\1", line).strip()
        named = {key.upper() for key in re.findall(r"\bD[1-9][0-9]*(?=[a-z]?\b)", words, re.I)}
        # A card in the same message still needs its own receipt. Its reconcile-card checks the shared button.
        if not (named or intake.all_recommended(words)) or named & claimed:
            continue
        tap = {"at": (intake.moment(card[1]) + timedelta(microseconds=1)).isoformat(), "text": words, "count": place + 1,
               "start": place, "latest": timeline["latest"], "boundary": 0, "stamp": None}
        try:
            selections(run, {**host, "ampTimeline": {**timeline, "replies": {"tap": tap}}}, "tap")
        except Refusal as error:
            result.append({"button": words, "why": str(error)})
    return result


def choices(words):
    """Parse the whole reply. No substring, trailing qualifier or caller-supplied decision can resolve ambiguity."""
    words = words.strip().removesuffix(".").strip()
    both = re.fullmatch(r"d?([1-9][0-9]*)\s+and\s+d?([1-9][0-9]*)\s+both\s+([a-z])", words.lower())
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


def launch_option(words):
    if release := re.fullmatch(r"Remove the worker start limit for goal (\S+)\.", words):
        return {"goal": release[1], "ceiling": None}
    if limit := re.fullmatch(r"Limit goal (\S+) to (0|[1-9][0-9]{0,8}) worker starts?\.", words):
        return {"goal": limit[1], "ceiling": int(limit[2])}


def check_launch_card(entry, goal):
    if not entry or not entry["question"].startswith(LIMIT):
        return
    if (entry["question"] != f"{LIMIT}{goal}?" or not entry["options"]
            or not all((launch_option(decisions.one_line(o)) or {}).get("goal") == goal for o in entry["options"])):
        raise Refusal(f"{entry['id']}: show a new launch card with the question '{LIMIT}{goal}?' and options like "
                      f"'Limit goal {goal} to 5 worker starts.' and 'Remove the worker start limit for goal {goal}.'")


def launch_choice(words):
    """Keep old choices recognizable for resume, without assigning them a goal."""
    label = BUTTON_CHOICE.match(words)
    if not label:
        return None
    suffix = re.fullmatch(r"[.:]? +(.+)", words[label.end():])
    if not suffix:
        return None
    choice = {"decision": "D" + label[1], "choice": (label[2] or label[3]).lower()}
    if option := launch_option(suffix[1]):
        return {**choice, **option}
    if old := re.fullmatch(r"Remove the worker start limit\.|Limit this goal to (0|[1-9][0-9]{0,8}) worker starts?\.", suffix[1]):
        return {**choice, "ceiling": int(old[1]) if old[1] else None}


def requirement(entry):
    """Read what each option of a requirement card approves. Nothing comes from the lead's later commands."""
    match = REQUIREMENT.fullmatch(decisions.one_line(entry["question"]))
    if not match:
        return None
    changed, task, member, goal = match.groups()
    options = [decisions.one_line(o) for o in entry["options"]]
    keep = "Keep: " if changed else "Add nothing."
    kept = [o for o in options if o.startswith(keep) and (changed or o == keep)]
    old = kept[0].removeprefix(keep) if changed and kept else None
    terms = {"scope": member, "criterion": changed or task or "run", "from": old}
    effects = []
    for option in options:
        verb, _, text = option.partition(": ")
        if option in kept:
            effects.append({**terms, "purpose": "design"})
        elif verb == ("Change to" if changed else "Add") and text and text != old:
            effects.append({**terms, "purpose": "amend", "to": text})
        elif changed and option == f"Retire all of {changed}.":
            effects.append({**terms, "purpose": "amend", "to": None})
    if len(kept) != 1 or len(effects) != len(options) or len(options) < 2:
        raise Refusal(f"{entry['id']}: {REQUIREMENT_FORM}")
    return goal, effects


def amended(run, terms):
    """Apply the approved words to the requirement as it stands now. None retires it."""
    record = run.quality or {"criteria": [], "scopes": []}
    target, old = terms["criterion"], terms["from"]
    if old is None:
        if target not in record["scopes"]:
            raise Refusal(f"{target} is not a frozen scope; use run or a task name freeze recorded")
        return terms["to"]
    item = next((c for c in record["criteria"] if c["id"] == target and c["status"] == "active"), None)
    if not item:
        raise Refusal(f"{target} is not an active criterion")
    text = item["text"]
    starts = {0, *(m.end() for m in SENTENCE.finditer(text))}
    ends = {len(text), *(m.start() for m in SENTENCE.finditer(text))}
    found = [i for i in starts if text.startswith(old, i) and i + len(old) in ends]
    if len(found) != 1:
        raise Refusal(f"{target} does not contain the card's Keep text once as whole sentences. Show a new requirement "
                      "card that quotes the current wording.")
    return None if terms["to"] is None else text[:found[0]] + terms["to"] + text[found[0] + len(old):]


def check_requirement_card(run, entry):
    """Refuse a card whose answer could not be applied, before the owner sees it."""
    if not entry or not entry["question"].startswith(("Change requirement ", "Add a requirement ")):
        return
    goal, effects = requirement(entry) or (None, [])
    if goal != run.goal["id"] or effects[0]["scope"] != run.workspace.name:
        raise Refusal(f"{entry['id']}: {REQUIREMENT_FORM} This is run {run.workspace.name} for goal {run.goal['id']}.")
    for terms in effects:
        if terms["purpose"] == "amend":
            amended(run, terms)


def check_amendment(run, proof, words):
    """One answer makes one change, in the owner's words, unless a newer answer covers the same sentences."""
    terms = proof["permission"]
    if "ampStamp" not in terms:
        raise Refusal(f"A saved label cannot say what the owner's words change. {REQUIREMENT_FORM}")
    key = terms["decision"]
    if terms["scope"] != run.workspace.name:
        raise Refusal(f"{key} changes a requirement in run {terms['scope']}, not this one")
    if any(a["decision"] == key for a in run.quality["amendments"]):
        raise Refusal(f"{key} already made its change. Show a new requirement card for another one.")
    if terms["from"] is not None:
        old = set(SENTENCE.split(terms["from"]))
        for other, link in run.goal["rulings"].items():
            later = link["observation"]
            if (other != key and later["permission"].get("from") is not None
                    and all(later["permission"][k] == terms[k] for k in ("scope", "criterion"))
                    and old.intersection(SENTENCE.split(later["permission"]["from"]))
                    and intake.moment(later["at"]) >= intake.moment(proof["at"])):
                raise Refusal(f"{other} answers the same part of {terms['criterion']} at the same time or later, so {key} no longer "
                              "applies. Supersede it in the ledger, or show a new requirement card.")
    text = amended(run, terms)
    if words != text:
        raise Refusal(f"{key} approves only the change on its card. Pass "
                      + ("--retire" if text is None else "--text with exactly: " + text))


def purpose(entry, words, goal, recorded_source, index):
    if not entry["question"].startswith(LIMIT):
        named, effects = requirement(entry) or (None, None)
        if not effects:
            return {"purpose": "design"}
        if named != goal["id"] or effects[index]["scope"] not in goal["members"]:
            raise Refusal(f"{entry['id']} names another goal or run. Show a new requirement card for this one.")
        return effects[index]
    choice = launch_choice(words)
    # Recheck an old policy against its original source. A link alone never qualifies.
    if choice and "goal" not in choice and recorded_source and entry["question"] == f"{LIMIT}{goal['id']}?":
        for policy in goal.get("launchPolicy", []):
            if (policy.get("decision") == entry["id"] and policy["scope"] == goal["id"]
                    and (policy.get("observation") or {}).get("source") == recorded_source
                    and policy["ceiling"] == choice["ceiling"]):
                return {"purpose": "budget", "ceiling": policy["ceiling"]}
    check_launch_card(entry, goal["id"])
    if not choice or choice.get("goal") != goal["id"]:
        raise Refusal("The owner's launch option must name this goal. " + CONFIRM)
    return {"purpose": "budget", "ceiling": choice["ceiling"]}


def scoped(run):
    try:
        return {e["id"]: e for e in repo_plan.decisions(run)}
    except ValueError as err:
        raise Refusal(str(err)) from err


def confirmation(run, keys, latest):
    """A confirmation repeats the complete design cards and earlier words, never a launch permission."""
    reject_replaced(run.ledger, keys)
    entries = scoped(run)
    if not keys or len(keys) != len(set(keys)):
        raise Refusal("Name each earlier design decision once.")
    lines = [f"{REVIEW}{run.goal['id']}?"]
    for key in keys:
        entry = entries.get(key)
        if (not entry or not decisions.delivered(entry) or decisions.in_force(entry) != "ruling"
                or not entry["options"] or entry["question"].startswith(LIMIT)
                or REQUIREMENT.fullmatch(decisions.one_line(entry["question"]))
                or not latest.get(key) or not matches(entry, latest[key][2])
                or any(c["decision"] == key for c in run.lead.get("presentations", []))):
            raise Refusal(f"{key}: confirm only earlier shown, answered design cards without claims.")
        lines += ["", *decisions.card_lines(entry), "Earlier answer: " + json.dumps(entry["ruling"]["text"], ensure_ascii=False)]
    return "\n".join([*lines, "", "To confirm each earlier answer, reply Confirm followed by each decision number and option letter."])


def recorded_choice(entry, words):
    """Read an existing ruling against its own card. Never infer a target from the display order."""
    found = re.fullmatch(LETTER, words.strip().removesuffix(".").strip(), re.I)
    if found and has_letter(entry, letter := (found[1] or found[2]).lower()):
        return letter
    if intake.all_recommended(words):
        return recommended(entry)


def original_reply(lead, host, source):
    reply = host["ampTimeline"]["replies"].get(source)
    if not reply or any(m["id"] == source and m["edited"] for m in host["messages"]
                        if m["conversation"] == lead["handle"]):
        raise Refusal(f"Cannot verify an unedited owner original. Check intake.py {intake.LOOKUP[host['host']][0]}. " + CONFIRM)
    return reply


def command_display(timeline, reply):
    """An unnumbered command needs one unambiguous display, still current on replay."""
    if reply["count"] != reply["start"] + 1:
        raise Refusal("Send the command card alone immediately before the owner's reply.")
    card = timeline["cards"][reply["start"]]
    keys = HEADING.findall(card[2])
    if (len(keys) != 1 or timeline["latest"].get(keys[0]) != card
            or any(keys[0] in possible_headings(body) or reply["text"] in body
                   for _, _, body in timeline["cards"][:reply["start"]])):
        raise Refusal("The command must identify a single current card.")
    return keys[0], card[2]


def recorded_reply(lead, host, source, permission):
    """Recheck the original displays and owner turns, independent of later rulings on sibling cards."""
    reply = original_reply(lead, host, source)
    if permission.get("choice") == "command":
        key, _ = command_display(host["ampTimeline"], reply)
        if key != permission["decision"] or reply["stamp"] != permission["ampStamp"]:
            raise Refusal("The original command card or reply changed.")
        return reply
    if (permission["ampStamp"] not in (reply["stamp"], reply["previousStamp"])
            or "batch" in permission and batch_keys(lead, host, reply) != permission["batch"]):
        raise Refusal("The original batch or owner reply changed. " + CONFIRM)
    return {**reply, "stamp": permission["ampStamp"]}


def line_veto(run, timeline, reply, recorded):
    """The owner's lone "veto D1" against a choice line delivered to them here, as selections returns it. None when
    it is anything else, and the reply is then read as any other."""
    if not (veto := VETO.fullmatch(reply["text"].strip())):
        return None
    key = "D" + veto[1]
    entry = next((e for e in (run.ledger or {}).get("entries", []) if e["id"] == key), None)
    if (not entry or entry["kind"] != "decided" or entry["status"] not in ("standing", "vetoed")
            or entry.get("supersededBy") or not decisions.delivered(entry)):
        return None
    where = recorded["shownIn"] if recorded else entry["shown"]["where"]
    earlier = set(list(timeline["said"])[:reply.get("said")])
    for ref, at, _ in exact_lines(timeline, {key: entry}):
        if ref == where and ref in earlier and intake.moment(at) < intake.moment(reply["at"]):
            return reply, {key: (entry, ref, at)}, {key: "veto"}


def selections(run, host, source, *, recorded=None):
    timeline = host["ampTimeline"]
    if recorded:
        reply = recorded_reply(run.lead, host, source, recorded)
    else:
        reply = original_reply(run.lead, host, source)
    if not recorded and intake.all_recommended(reply["text"]):
        raise Refusal(intake.NUMBERED_REPLY)
    if vetoed := line_veto(run, timeline, reply, recorded):
        return vetoed
    confirming = reply["text"].startswith("Confirm ")
    latest = reply["latest"]
    if confirming:
        picks = choices(reply["text"].removeprefix("Confirm "))
        reject_replaced(run.ledger, picks)
        if reply["count"] <= reply["start"]:
            raise Refusal("Show the exact intake.py confirm output first.")
        ref, stamp, prompt = timeline["cards"][reply["count"] - 1]
        # The recap must not supply its own evidence, or allow a later display to rewrite history.
        latest = timeline["prior"].get(ref, {})
    shown, offers = shown_before(run, timeline, reply, latest)
    words = reply["text"]
    if (control := intake.owner_control(words, run.goal["id"], run.workspace.name)) and control.get("effect") == "allow":
        key, body = command_display(timeline, reply)
        if key not in shown or recorded_parts(run, source).keys() - {key}:
            raise Refusal("Show the current action card before the command.")
        entry = shown[key][0]
        quoted = rf"(?:(?:Send|Reply with) )?`{re.escape(words)}`\.?"
        if (entry["options"] or len(entry["steps"]) != 1 or "`" in words
                or not (entry["steps"][0] == words or re.fullmatch(quoted, entry["steps"][0]))
                or body != "\n".join(decisions.card_lines({**entry, "status": "open"}))):
            raise Refusal("Use one standalone step quoting the exact owner command.")
        return reply, shown, {key: "command"}
    done = DONE.fullmatch(words.strip())
    match = BUTTON_CHOICE.match(reply["text"])
    numbered = "D" + match[1] if match else None
    limit = shown.get(numbered) and shown[numbered][0]["question"].startswith(LIMIT)
    if numbered:
        reject_replaced(run.ledger, [numbered])
    named_button = offers and re.fullmatch(r"D[1-9][0-9]*[a-z](?:, D[1-9][0-9]*[a-z])*", reply["text"], re.I)
    if done:
        picks = {"D" + done[1]: "done"}
    elif named_button:
        picks = choices(reply["text"])
    elif limit or offers:
        if (not match or (not limit and another_choice(reply["text"], match.end(), shown))
                or re.match(r"\s*(?:/|,|&|or\b|and\b)\s*" + LETTER + r"(?!\w)", reply["text"][match.end():], re.I)):
            raise Refusal("A ready-made reply must start with one numbered choice. " + CONFIRM)
        picks = {numbered: (match[2] or match[3]).lower()}
    elif not confirming:
        if (recorded and (key := recorded["decision"]) in shown
                and (label := recorded_choice(shown[key][0], reply["text"]))):
            picks = {key: label}
        else:
            picks = choices(reply["text"])
    # Validate the entire answer before selecting a part. Never commit half of a stale combination.
    reject_replaced(run.ledger, picks)
    for key, letter in picks.items():
        if not shown.get(key) or not done and ord(letter) - 97 >= len(shown[key][0]["options"]):
            raise Refusal("No matching current card and option before this reply. " + CONFIRM)
        entry = shown[key][0]
        if done:
            if entry["options"] or not replies(entry):
                raise Refusal(f"{key} asks for " + ("a lettered option." if entry["options"] else "the exact command on its card."))
            continue
        if offers and shown[key][1] not in offers:
            raise Refusal("The current card did not offer this reply. " + CONFIRM)
        if (offers and not named_button) or entry["question"].startswith(LIMIT):
            if key != numbered or not quotes_option(entry, letter, reply["text"][match.end():]):
                raise Refusal("The owner must quote the selected option. " + CONFIRM)
    if confirming:
        if (prompt != confirmation(run, list(picks), latest) or intake.moment(stamp) >= intake.moment(reply["at"])
                or any(max(intake.moment(shown[k][0]["ruling"]["at"]), intake.moment(shown[k][2]))
                       >= intake.moment(stamp) for k in picks)):
            raise Refusal("Recheck the exact intake.py confirm message and ask for a fresh numbered confirmation.")
    return reply, shown, picks


def attached_choices(run, host, request):
    """Only a verified card answer adds citations beyond the ledger's recorded source links."""
    if ("ampTimeline" not in host
            or request["conversation"] != run.lead["handle"] or request["permission"]["kind"] != "request"):
        return ()
    try:
        _, _, picks = selections(run, host, request["source"])
        return picks
    except Refusal:
        # Ordinary work requests are not card answers. Recorded rulings still require their own proof.
        return ()


def same_original(request, ruling, key):
    """Match the whole message, without making its distinct request and ruling parts interchangeable."""
    permission = ruling["permission"]
    return (request["permission"]["kind"] == "request"
            and request["permission"].get("edited") is False and request["revision"] == "0"
            and ruling["part"] == "card:" + key and permission.get("decision") == key
            and permission["kind"] == "ruling" and "ampStamp" in permission
            and all(request[k] == ruling[k] for k in ("host", "conversation", "source", "author", "at", "digest",
                                                       "revision", "ownershipRevision")))


def selected_part(keys, part):
    return next((k for i, k in enumerate(keys, 1) if part in (k, str(i))), None)


def recorded_parts(run, source):
    """Only a saved link identifies an earlier unnumbered answer."""
    parts = {}
    for key, link in run.goal.get("rulings", {}).items():
        old = link["observation"]
        if (old["source"] == source and old["conversation"] == run.lead["handle"]
                and "ampStamp" in old["permission"]):
            parts[key] = old["permission"]
    return parts


def proof(run, host, source, principal, *, decision=None, part=None, words=None, recorded=None):
    import presentation

    thread, goal = run.lead["handle"], run.goal["id"]
    if part is not None:
        # Older receipts without a batch have no reliable position. Require their exact decision ID.
        for key, permission in recorded_parts(run, source).items():
            if part == key or selected_part(permission.get("batch", ()), part) == key:
                recorded = permission
                part = key
                break
    reply, shown, picks = selections(run, host, source, recorded=recorded)
    if principal not in host["owners"][goal] or (words is not None and words != reply["text"]):
        raise Refusal(f"Cannot verify an unedited owner original. Check intake.py {intake.LOOKUP[host['host']][0]}. " + CONFIRM)
    if part is not None:
        reject_replaced(run.ledger, [part])
        selected = selected_part(picks, part)
        if decision and selected != decision:
            raise Refusal("Use --part with the decision ID selected by the original answer.")
        decision = selected
    if decision not in picks:
        raise Refusal("The reply does not select this decision. Check the answer number with --part. " + CONFIRM)
    # Scope a new link in the issuing run. Other members can then recheck a goal-wide budget.
    if part is not None and decision not in scoped(run):
        raise Refusal("Check the decision's task blocks or plan.decisionIds in the correct run.")
    entry, ref, at = shown[decision]
    label = picks[decision]
    if (label != "veto" and entry["status"] != "open"
            and not (entry["status"] == "answered" and decisions.ruled(entry))):
        raise Refusal("Check the current decision and ask about the replacement instead.")
    whole = label in ("command", "done", "veto")  # the reply names no lettered option
    option = reply["text"] if whole else entry["options"][ord(label) - 97]
    if entry["ruling"] and entry["ruling"]["text"] not in (reply["text"], option):
        original = entry["ruling"]["text"]
        try:
            earlier = recorded_choice(entry, original)
            same = earlier == label if earlier else choices(original) == {decision: label}
        except Refusal:
            same = reply["text"].startswith("Confirm ") and entry["ruling"]["text"] not in entry["options"]
        if not same:
            raise Refusal("Reconcile the ledger's conflicting option without overwriting it. " + CONFIRM)
    permission = {"kind": "veto" if label == "veto" else "ruling", "scope": "goal", "goal": goal,
                  "decision": decision, "choice": label, "card": presentation.revision(entry), "shownIn": ref,
                  "shownAt": at, "ampStamp": reply["stamp"]}
    if label != "veto":
        permission.update(purpose(entry, reply["text"], run.goal, source if part is None else None,
                                  0 if whole else ord(label) - 97))
    if recorded and "batch" in recorded:
        permission["batch"] = recorded["batch"]
    # A multi-answer reply can have one request part and several distinct decision receipts.
    part = "card:" + decision
    return {"id": intake.identity(host["host"], thread, source, part), "host": host["host"], "conversation": thread,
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
    entries = {e["id"]: e for e in (run.ledger or {}).get("entries", [])}
    for ref, at, key in dict.fromkeys(exact_lines(timeline, entries)):
        yield {"id": ref, "at": at, "kind": "card", "part": key}
    for source, reply in timeline["replies"].items():
        if not reply["count"] and not VETO.fullmatch(reply["text"].strip()):  # no question card, and no veto
            continue
        try:
            _, _, picks = selections(run, host, source)
        except Refusal:
            parts = recorded_parts(run, source)
            order = next((p["batch"] for p in parts.values() if "batch" in p), parts)
            picks = [key for key in order if key in parts]
        for key in picks:
            try:
                receipt = proof(run, host, source, owner, part=key)
                entry = next(e for e in run.ledger["entries"] if e["id"] == key)
                presentation.verify_reply(run, entry, receipt)
            except Refusal:
                continue
            permission = receipt["permission"]
            yield {"id": source, "author": owner, "at": reply["at"], "kind": permission["kind"], "part": key,
                   **{name: permission[name] for name in ("purpose", "choice", "shownIn") if name in permission}}
