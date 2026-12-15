#!/usr/bin/env python3
"""Keep a ledger of the decisions an agent needs from its owner, and say how many are open in one line.

Usage:
  decisions.py add --question TEXT (--card TEXT | --card-file FILE) [--kind ask|decided] [--recommendation TEXT]
                   [--option TEXT]... [--block NAME]... [--at TIME] [--ledger PATH]
  decisions.py shown (ID... | --all) --where TEXT [--at TIME] [--ledger PATH]
  decisions.py answer ID (--ruling TEXT | --ruling-file FILE) [--at TIME] [--where TEXT] [--ledger PATH]
  decisions.py veto ID (--ruling TEXT | --ruling-file FILE) [--at TIME] [--where TEXT] [--ledger PATH]
  decisions.py withdraw ID --reason TEXT [--at TIME] [--ledger PATH]
  decisions.py edit ID [--question TEXT] [--recommendation TEXT] [--option TEXT]... [--no-options]
                   [--card TEXT | --card-file FILE] [--block NAME]... [--no-blocks] [--ledger PATH]
  decisions.py publish (URL | --clear) [--ledger PATH]
  decisions.py render [--out FILE] [--ledger PATH]
  decisions.py list [--status STATUS]... [--unshown] [--not-shown-in WHERE] [--json] [--ledger PATH]
  decisions.py check [--ledger PATH]
  decisions.py summary [--ledger PATH]

The ledger is one JSON file, described by ../assets/decisions.schema.json, which this script reads to check the
file every time it loads or saves it. With no --ledger it is .nthplusio-skills/decisions.json at the root of the
Git repository the command runs in. A ledger that does not exist yet holds no decisions. A save writes a scratch
file, keeps the previous file as <ledger>.bak and replaces.

An entry is an `ask` (the owner must answer; status open, answered or withdrawn) or a `decided` choice (the agent
made it and the owner may veto it; status standing or vetoed). Ids are D1, D2 and so on, and are never reused.
`blocks` lists what waits on an ask, each string stored exactly as given; every run and skill in the repository
shares the one ledger, so a task of an orchestrated run is written <rootSlug>/<task>. A card and a ruling are
stored exactly as given, so pass long ones with --card-file and --ruling-file (`-` reads standard input).

`summary` prints the one line an agent puts in a reply:
  Decisions: 3 open, 1 blocking (D2 blocks final-check); 4 decided without you, 1 not yet shown. Details: <URL or path>
and, with nothing open, `Decisions: none open; 4 decided without you, 1 not yet shown. Details: <URL or path>`.
It is `Decisions: none open.` alone only when nothing is open and no choice stands. An edit that changes the
question, options, recommendation or card clears `shown`, so the changed card is shown again; an edit to `blocks`
does not. `shown` needs --where, the place the owner saw the cards. `list --not-shown-in WHERE` keeps the open asks and
standing choices whose last showing's `where` does not contain WHERE, such as the id of a new thread, though the
card may have been shown in another one; a card last shown on the page that is still the published address is
not kept, since that page is the owner's document in every thread. `answer` refuses an ask whose current
card is not recorded as shown: the owner would be ruling on a card they did not see.

Another script imports the functions load, counts, summary_line, open_asks, default_path and Refusal. Importing
this file does nothing else. A refusal prints one line starting `error: ` on stderr, says what to do next and
exits 1. Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "assets" / "decisions.schema.json"
SCHEMA_VERSION = 1
LEDGER_NAME = "decisions.json"
DEFAULT_LEDGER = Path(".nthplusio-skills") / LEDGER_NAME
RENDERED_NAME = "decisions.md"
NAMED = 3  # how many blocked names the summary line spells out before it counts the rest
NAME_WIDTH = 40
ACTIVE = ("open", "standing")  # the statuses that still wait on the owner or may still be vetoed
STATUSES = ("open", "answered", "withdrawn", "standing", "vetoed")
# An edit to one of these changes what the owner was shown, so the card must be shown again.
SHOWN_FIELDS = ("question", "recommendation", "options", "card")


class Refusal(Exception):
    """A request this script will not carry out; the message says what to do next."""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


MOMENT = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})\Z")


def parse_moment(text):
    """A time with its offset, such as 2026-12-14T09:30:00-06:00 or ...Z, as a datetime; None for anything else.
    The pattern is checked first so Python 3.9 and later agree on what they accept."""
    found = MOMENT.match(text) if isinstance(text, str) else None
    if not found:
        return None
    head, fraction, offset = found.groups()
    try:
        return datetime.fromisoformat(f"{head}.{(fraction or '').ljust(6, '0')[:6]}{'+00:00' if offset == 'Z' else offset}")
    except ValueError:
        return None


# --------------------------------------------------------------------------
# The shape: assets/decisions.schema.json, read by a JSON Schema interpreter
# small enough to hold the keywords that file uses and no others
# --------------------------------------------------------------------------

KEYWORDS = {"$schema", "$defs", "$ref", "title", "description", "errorMessage", "type", "const", "enum", "pattern",
            "format", "minimum", "maxItems", "required", "properties", "additionalProperties", "items", "allOf",
            "if", "then", "else"}
TYPE_NAMES = {"object": "an object", "array": "a list", "string": "a string", "boolean": "true or false",
              "null": "null", "integer": "a whole number"}


@functools.lru_cache(maxsize=None)
def schema():
    try:
        return json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise Refusal(f"this skill's assets/{SCHEMA_FILE.name} cannot be read ({err}); install the skill again")


def is_type(value, name):
    if name == "integer":
        return type(value) is int
    return isinstance(value, {"object": dict, "array": list, "string": str, "boolean": bool,
                              "null": type(None)}[name])


def same(a, b):
    return type(a) is type(b) and a == b


def show(value):
    return value if isinstance(value, str) else json.dumps(value)


def problems(value, rule, path=()):
    """Every way value breaks rule, as (path, message) pairs. errorMessage, where a rule has one, replaces the
    message for that rule's own type, value, pattern, size and range."""
    unknown = rule.keys() - KEYWORDS
    if unknown:
        raise Refusal(f"this skill's assets/{SCHEMA_FILE.name} uses the keyword {sorted(unknown)[0]}, which "
                      "decisions.py does not read; install the skill again")
    found = []
    if "$ref" in rule:
        target = schema()
        for part in filter(None, rule["$ref"].partition("#")[2].split("/")):
            target = target[part]
        found += problems(value, target, path)
    own = []
    kinds = rule.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        if not any(is_type(value, kind) for kind in kinds):
            own.append("must be " + " or ".join(TYPE_NAMES[kind] for kind in kinds))
    if "const" in rule and not same(value, rule["const"]):
        own.append(f"must be {show(rule['const'])}")
    if "enum" in rule and not any(same(value, option) for option in rule["enum"]):
        own.append("must be one of " + ", ".join(show(option) for option in rule["enum"]))
    if isinstance(value, str):
        if "pattern" in rule and not re.search(rule["pattern"], value):
            own.append(f"must match the pattern {rule['pattern']}")
        if rule.get("format") == "date-time" and parse_moment(value) is None:
            own.append("must be a time with its offset, such as 2026-12-14T09:30:00-06:00")
    if type(value) is int and value < rule.get("minimum", value):
        own.append(f"must be {rule['minimum']} or more")
    if isinstance(value, list) and len(value) > rule.get("maxItems", len(value)):
        own.append(f"must hold at most {rule['maxItems']} item(s)")
    if own:
        found.append((path, rule.get("errorMessage") or own[0]))
    if isinstance(value, dict):
        known, extra = rule.get("properties", {}), rule.get("additionalProperties")
        for key in rule.get("required", []):
            if key not in value:
                found.append((path + (key,), "is required"))
        for key in value:
            if key in known:
                found += problems(value[key], known[key], path + (key,))
            elif extra is False:
                found.append((path + (key,), "is not a known field"))
    if isinstance(value, list) and "items" in rule:
        for index, item in enumerate(value):
            found += problems(item, rule["items"], path + (index,))
    for part in rule.get("allOf", []):
        found += problems(value, part, path)
    if "if" in rule:
        branch = "else" if problems(value, rule["if"], path) else "then"
        if branch in rule:
            found += problems(value, rule[branch], path)
    return found


def dotted(path):
    out = ""
    for part in path:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out


def ledger_problems(ledger):
    """What makes a ledger one this script did not write, each as `field message`, the field being a path such
    as entries[2].status. The schema states the shape; the two rules it cannot state are checked here."""
    found = problems(ledger, schema())
    if not found:
        seen, top = set(), 0
        for index, entry in enumerate(ledger["entries"]):
            if entry["id"] in seen:
                found.append((("entries", index, "id"), f"repeats {entry['id']}"))
            seen.add(entry["id"])
            top = max(top, int(entry["id"][1:]))
        if ledger["nextId"] <= top:
            found.append((("nextId",), f"is {ledger['nextId']}, but D{top} is in use; it must be above every id, "
                                       "so no id is used twice"))
    first = {}  # one fault per path: a value that breaks two rules is named once, by the first
    for path, message in found:
        first.setdefault(path, message)
    return [f"{dotted(path) or 'the file'} {message}" for path, message in first.items()]


def looks_merged(ledger):
    """Whether the ledger shows what a Git merge leaves, a repeated id or a nextId not above every id, read from
    whatever entries have an id even when other faults keep the shape from fitting."""
    entries = ledger.get("entries")
    ids = [int(e["id"][1:]) for e in (entries if isinstance(entries, list) else [])
           if isinstance(e, dict) and isinstance(e.get("id"), str) and re.fullmatch(r"D[1-9][0-9]*", e["id"])]
    next_id = ledger.get("nextId")
    return len(ids) != len(set(ids)) or (type(next_id) is int and bool(ids) and next_id <= max(ids))


# --------------------------------------------------------------------------
# Reading and saving the file
# --------------------------------------------------------------------------

def empty():
    return {"schemaVersion": SCHEMA_VERSION, "published": None, "nextId": 1, "entries": []}


# A merge is repaired in the file itself: the .bak beside it is local and holds only this side's last save.
MERGE_REPAIR = ("this is what a Git merge of two branches that each added decisions leaves, so keep every entry from "
                "both sides{markers}, give each entry that repeats an id the next free number above the highest id "
                "and change that id in its card, set nextId one above the highest id, then run check until it "
                "prints ok; see After a merge in decision-needed's references/ledger.md")
CONFLICT = re.compile(r"^(<<<<<<<|=======|>>>>>>>)( |$)", re.M)


def restore_hint(path):
    backup = Path(str(path) + ".bak")
    where = f"{backup.name} beside it holds the copy from before the last save" if backup.exists() else \
        "restore the copy from before it was edited"
    return f"only decisions.py writes this file, so {where}"


def load(path):
    """The ledger at path, as a dict. A file that does not exist holds no decisions. A file that is not a ledger
    this script reads raises Refusal, naming the path of the fault."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return empty()
    except UnicodeDecodeError as err:
        raise Refusal(f"{path} is not UTF-8 text ({err}); {restore_hint(path)}")
    except OSError as err:
        raise Refusal(f"{path} cannot be read ({err.strerror or err}); pass the ledger's own path with --ledger")
    try:
        ledger = json.loads(text)
    except ValueError as err:
        if CONFLICT.search(text):
            raise Refusal(f"{path} holds Git's conflict markers; "
                          + MERGE_REPAIR.format(markers=" and delete the marker lines"))
        raise Refusal(f"{path} is not valid JSON ({err}); {restore_hint(path)}")
    if not isinstance(ledger, dict):
        raise Refusal(f"{path} is not a ledger: it must hold one JSON object; {restore_hint(path)}")
    version = ledger.get("schemaVersion", SCHEMA_VERSION)
    if not (type(version) is int and version == SCHEMA_VERSION):
        raise Refusal(f"{path} has schemaVersion {show(version)}, and this script reads {SCHEMA_VERSION}; use the "
                      "decisions.py from the decision-needed that wrote the file, or restore a ledger it reads")
    found = ledger_problems(ledger)
    if found:
        more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
        hint = MERGE_REPAIR.format(markers="") if looks_merged(ledger) else restore_hint(path)
        raise Refusal(f"{path}: {found[0]}{more}; {hint}")
    return ledger


def save(path, ledger):
    """Check the ledger, write it to a scratch file, keep the previous file as <path>.bak and replace."""
    found = ledger_problems(ledger)
    if found:
        raise Refusal(f"nothing was saved: {found[0]}, which decisions.py would refuse to read back; correct the "
                      "value you passed, or report this as a fault in decisions.py")
    path = Path(path)
    data = (json.dumps(ledger, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    write_atomically(path, data, keep_previous=True)


def write_atomically(path, data, keep_previous):
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(path.name + ".tmp")
    try:
        scratch.write_bytes(data)
        if keep_previous and path.exists():
            shutil.copyfile(path, path.with_name(path.name + ".bak"))
        os.replace(scratch, path)
    except OSError:
        try:
            scratch.unlink()
        except OSError:
            pass
        raise


def default_path(start=None):
    """.nthplusio-skills/decisions.json at the root of the Git repository that holds start (the working
    directory when none is given). The root is the nearest directory with a .git entry, and the search stops
    below any directory GIT_CEILING_DIRECTORIES names, as Git's does."""
    here = Path(start).resolve() if start else Path.cwd().resolve()
    ceilings = {Path(item).resolve() for item in os.environ.get("GIT_CEILING_DIRECTORIES", "").split(os.pathsep) if item}
    for directory in (here, *here.parents):
        if (directory / ".git").exists():
            return directory / DEFAULT_LEDGER
        if directory.parent in ceilings:
            break
    raise Refusal(f"{here} is not inside a Git repository, so there is no default ledger; pass the ledger's own "
                  "path with --ledger")


# --------------------------------------------------------------------------
# What a reader of the ledger needs
# --------------------------------------------------------------------------

def counts(ledger):
    """How many entries are in each state. `blocking` counts open asks that hold something up; `decided` counts
    the standing choices; `unshown` counts the open asks and standing choices whose card the owner has not seen."""
    entries = ledger["entries"]

    def of(status):
        return sum(1 for entry in entries if entry["status"] == status)

    return {"total": len(entries), "open": of("open"), "answered": of("answered"), "withdrawn": of("withdrawn"),
            "decided": of("standing"), "vetoed": of("vetoed"),
            "blocking": sum(1 for entry in entries if entry["status"] == "open" and entry["blocks"]),
            "unshown": sum(1 for entry in entries if entry["status"] in ACTIVE and entry["shown"] is None)}


def open_asks(ledger):
    """The asks still waiting on the owner, as {"id", "question", "blocks"}; blocks is a copy of the list as
    stored. An ask with an empty list holds nothing up."""
    return [{"id": entry["id"], "question": entry["question"], "blocks": list(entry["blocks"])}
            for entry in ledger["entries"] if entry["status"] == "open"]


def one_line(text, width=None):
    text = " ".join(text.split())
    return text if width is None or len(text) <= width else text[:width - 1] + "…"


def summary_line(ledger, path):
    """The one line an agent gives its owner instead of repeating cards. path is the ledger's own path, named
    as the place of the details when no published URL is recorded."""
    c = counts(ledger)
    if c["open"] == 0 and c["decided"] == 0:  # with nothing open or standing, nothing can wait to be shown
        return "Decisions: none open."
    if c["open"]:
        named = [f"{ask['id']} blocks {one_line(name, NAME_WIDTH)}" for ask in open_asks(ledger) for name in ask["blocks"]]
        rest = f", and {len(named) - NAMED} more" if len(named) > NAMED else ""
        what = f" ({', '.join(named[:NAMED])}{rest})" if named else ""
        head = f"{c['open']} open, {c['blocking']} blocking{what}"
    else:
        head = "none open"
    where = one_line(ledger["published"] or str(path))
    return f"Decisions: {head}; {c['decided']} decided without you, {c['unshown']} not yet shown. Details: {where}"


# --------------------------------------------------------------------------
# decisions.md, for a person
# --------------------------------------------------------------------------

def render(ledger):
    """The ledger as Markdown: open asks that block something, other open asks, standing choices, then the
    history of rulings, each with its card."""
    entries = ledger["entries"]
    c = counts(ledger)
    out = ["# Decisions", ""]
    if not entries:
        return "\n".join(out + ["No decisions recorded.", ""])
    out += [f"{c['open']} open ({c['blocking']} blocking), {c['decided']} decided without you, "
            f"{c['unshown']} not yet shown.", ""]
    if ledger["published"]:
        out += [f"Published at {ledger['published']}.", ""]

    def moment(entry):
        stamp = (entry["ruling"] or entry["withdrawn"])["at"]
        return (parse_moment(stamp), int(entry["id"][1:]))

    closed = sorted((e for e in entries if e["status"] in ("answered", "vetoed", "withdrawn")), key=moment)
    sections = [("Open asks that block something", [e for e in entries if e["status"] == "open" and e["blocks"]]),
                ("Other open asks", [e for e in entries if e["status"] == "open" and not e["blocks"]]),
                ("Choices made without you, still standing", [e for e in entries if e["status"] == "standing"]),
                ("History of rulings", closed)]
    for title, members in sections:
        if members:
            out += [f"## {title}", ""]
            for entry in members:
                out += render_entry(entry)
    return "\n".join(out)


def render_entry(entry):
    kind = "Ask" if entry["kind"] == "ask" else "Decided without you"
    out = [f"### {entry['id']}: {one_line(entry['question'])}", "", f"- Kind and status: {kind}, {entry['status']}"]
    if entry["blocks"]:
        out.append(f"- Blocks: {', '.join(entry['blocks'])}")
    if entry["recommendation"].strip():
        out.append(f"- Recommendation: {one_line(entry['recommendation'])}")
    if entry["options"]:
        out.append("- Options:")
        out += [f"  - {one_line(option)}" for option in entry["options"]]
    shown = entry["shown"]
    if shown:
        out.append(f"- Card last shown: {shown['at']}" + (f" in {shown['where']}" if shown["where"] else ""))
    else:
        out.append("- Card last shown: " + ("not yet" if entry["status"] in ACTIVE else "never"))
    out.append(f"- Added: {entry['added']}")
    out.append("")
    if entry["ruling"]:
        ruling = entry["ruling"]
        word = "Answered" if entry["status"] == "answered" else "Vetoed"
        out += [f"{word} {ruling['at']}" + (f" in {ruling['where']}" if ruling["where"] else "") + ", in the owner's words:", ""]
        out += [("> " + line).rstrip() for line in ruling["text"].splitlines() or [""]]
        out.append("")
    if entry["withdrawn"]:
        out += [f"Withdrawn {entry['withdrawn']['at']}: {one_line(entry['withdrawn']['reason'])}", ""]
    out += [entry["card"].rstrip("\n"), "", "---", ""]
    return out


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def ledger_path(args):
    return Path(args.ledger) if args.ledger else default_path()


def find(ledger, ident, path):
    for entry in ledger["entries"]:
        if entry["id"] == ident.strip().upper():
            return entry
    ids = [entry["id"] for entry in ledger["entries"]]
    known = ", ".join(ids[:10]) + (", and more" if len(ids) > 10 else "") if ids else "none yet"
    raise Refusal(f"{path} holds no entry {ident}; its ids are {known}; run list to see them")


def text_from(args, name, what):
    """The text given as --NAME or read from --NAME-file (`-` is standard input), exactly as given; None when
    neither was passed."""
    value, file = getattr(args, name), getattr(args, f"{name}_file")
    if value is not None and file is not None:
        raise Refusal(f"pass the {what} with --{name} or with --{name}-file, not both")
    if file is None:
        return value
    try:
        raw = sys.stdin.buffer.read() if file == "-" else Path(file).read_bytes()
        return raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as err:
        raise Refusal(f"the {what} cannot be read from {file} ({getattr(err, 'strerror', None) or err}); pass "
                      f"UTF-8 text with --{name}-file, or the text itself with --{name}")


def moment_from(args):
    if args.at is None:
        return now()
    moment = parse_moment(args.at)
    if moment is None:
        raise Refusal(f"--at {args.at} is not a time with its offset; write it like 2026-12-14T09:30:00-06:00 "
                      "or 2026-12-14T15:30:00Z")
    return moment.isoformat()


def ruling_from(args, verb, ident):
    text = text_from(args, "ruling", "ruling")
    if text is None or not text.strip():
        raise Refusal(f"{verb} {ident} needs the owner's own words: pass them with --ruling TEXT or --ruling-file FILE")
    return {"text": text, "at": moment_from(args), "where": args.where}


def cmd_add(args):
    path = ledger_path(args)
    ledger = load(path)
    card = text_from(args, "card", "card")
    if card is None:
        raise Refusal("add needs the full card as Markdown: pass it with --card TEXT or --card-file FILE")
    if args.kind == "decided" and args.blocks:
        raise Refusal("a decided entry holds nothing up, so it takes no --block; record what waits on it as an ask "
                      "with --kind ask")
    entry = {"id": f"D{ledger['nextId']}", "kind": args.kind, "question": args.question,
             "recommendation": args.recommendation, "options": args.options or [], "card": card,
             "blocks": args.blocks or [], "status": "open" if args.kind == "ask" else "standing", "ruling": None,
             "withdrawn": None, "shown": None, "added": moment_from(args)}
    ledger["entries"].append(entry)
    ledger["nextId"] += 1
    save(path, ledger)
    print(entry["id"])


def cmd_shown(args):
    path = ledger_path(args)
    ledger = load(path)
    if args.all == bool(args.ids):
        raise Refusal("shown needs the ids of the cards you put in front of the owner, or --all for every open ask "
                      "and standing choice not yet shown, not both and not neither")
    if args.where is None or not args.where.strip():
        raise Refusal("shown needs --where with the place the owner saw the cards: a link to the reply, the "
                      "thread's link or id, or the published page's address, so list --not-shown-in can tell one "
                      "thread from another")
    chosen = [e for e in ledger["entries"] if e["status"] in ACTIVE and e["shown"] is None] if args.all else \
        [find(ledger, ident, path) for ident in args.ids]
    stamp = moment_from(args)
    for entry in chosen:
        entry["shown"] = {"at": stamp, "where": args.where}
    if chosen:
        save(path, ledger)
    print("marked shown: " + (", ".join(e["id"] for e in chosen) or "nothing was waiting"))


def cmd_answer(args):
    path = ledger_path(args)
    ledger = load(path)
    entry = find(ledger, args.id, path)
    if entry["kind"] != "ask":
        raise Refusal(f"{entry['id']} is a choice the agent made, which the owner vetoes; run veto {entry['id']} "
                      "with the owner's words")
    if entry["status"] == "answered":
        raise Refusal(f"{entry['id']} was answered on {entry['ruling']['at']} and an ask is answered once; if the "
                      "owner changed their mind, add a new ask that says what changed")
    if entry["status"] == "withdrawn":
        raise Refusal(f"{entry['id']} was withdrawn on {entry['withdrawn']['at']}; if it still needs an answer, add "
                      "a new ask")
    if entry["shown"] is None:
        raise Refusal(f"{entry['id']}'s current card is not recorded as shown, so the owner has not seen what they "
                      f"would be answering; show them the card, record it with shown {entry['id']} --where <a link to "
                      f"your reply, or this thread's link or id>, then answer")
    entry["ruling"] = ruling_from(args, "answer", entry["id"])
    entry["status"] = "answered"
    save(path, ledger)
    print(f"{entry['id']} answered")


def cmd_veto(args):
    path = ledger_path(args)
    ledger = load(path)
    entry = find(ledger, args.id, path)
    if entry["kind"] != "decided":
        raise Refusal(f"{entry['id']} is an ask, which the owner answers; run answer {entry['id']} with the owner's "
                      "words")
    if entry["status"] == "vetoed":
        raise Refusal(f"{entry['id']} was vetoed on {entry['ruling']['at']}; if the owner now wants the choice back, "
                      "add a new entry that says so")
    entry["ruling"] = ruling_from(args, "veto", entry["id"])
    entry["status"] = "vetoed"
    save(path, ledger)
    print(f"{entry['id']} vetoed")


def cmd_withdraw(args):
    path = ledger_path(args)
    ledger = load(path)
    entry = find(ledger, args.id, path)
    if entry["kind"] != "ask":
        raise Refusal(f"{entry['id']} is a choice the agent made, not an ask; only the owner retires it, with veto")
    if entry["status"] != "open":
        raise Refusal(f"{entry['id']} is already {entry['status']}; only an open ask is withdrawn")
    entry["withdrawn"] = {"at": moment_from(args), "reason": args.reason}
    entry["status"] = "withdrawn"
    save(path, ledger)
    print(f"{entry['id']} withdrawn")


def cmd_edit(args):
    path = ledger_path(args)
    ledger = load(path)
    entry = find(ledger, args.id, path)
    if entry["status"] not in ACTIVE:
        raise Refusal(f"{entry['id']} is {entry['status']}, so it is closed and edit does not change it; add a new "
                      "entry instead")
    if (args.options and args.no_options) or (args.blocks and args.no_blocks):
        raise Refusal("pass --option or --no-options, and --block or --no-blocks, not both of a pair")
    changes = {"question": args.question, "recommendation": args.recommendation, "card": text_from(args, "card", "card")}
    changes["options"] = [] if args.no_options else args.options
    changes["blocks"] = [] if args.no_blocks else args.blocks
    changes = {key: value for key, value in changes.items() if value is not None}
    if not changes:
        raise Refusal(f"nothing to edit on {entry['id']}: pass one of --question, --recommendation, --option, "
                      "--no-options, --card, --card-file, --block or --no-blocks")
    if changes.get("blocks") and entry["kind"] == "decided":
        raise Refusal(f"{entry['id']} is a choice the agent made, which holds nothing up, so it takes no --block")
    reshown = any(entry[key] != value for key, value in changes.items() if key in SHOWN_FIELDS)
    entry.update(changes)
    if reshown:
        entry["shown"] = None
    save(path, ledger)
    print(f"{entry['id']} edited" + ("; its card is not yet shown" if reshown else ""))


def cmd_publish(args):
    path = ledger_path(args)
    ledger = load(path)
    if args.clear == (args.url is not None):
        raise Refusal("publish needs the URL or path of the page that holds the rendered ledger, or --clear to "
                      "forget it, not both and not neither")
    ledger["published"] = None if args.clear else args.url
    save(path, ledger)
    print("published: " + (ledger["published"] or "none"))


def cmd_render(args):
    path = ledger_path(args)
    out = Path(args.out) if args.out else path.with_name(RENDERED_NAME)
    write_atomically(out, render(load(path)).encode("utf-8"), keep_previous=False)
    print(out)


def cmd_list(args):
    path = ledger_path(args)
    ledger = load(path)

    def elsewhere(e):
        """An active card whose last showing does not name args.not_shown_in, such as a thread id, and was not on
        the page that is still the ledger's published address: that page is the owner's document in any thread."""
        where = (e["shown"] or {}).get("where") or ""
        on_page = bool(ledger["published"]) and where == ledger["published"]
        return e["status"] in ACTIVE and (e["shown"] is None or not (args.not_shown_in in where or on_page))

    entries = [e for e in ledger["entries"]
               if (not args.status or e["status"] in args.status) and (not args.unshown or (e["status"] in ACTIVE and e["shown"] is None))
               and (args.not_shown_in is None or elsewhere(e))]
    if args.json:
        print(json.dumps(entries, indent=2, ensure_ascii=False))
        return
    for e in entries:
        blocks = f" blocks {', '.join(one_line(b, NAME_WIDTH) for b in e['blocks'])};" if e["blocks"] else ""
        shown = "" if e["shown"] or e["status"] not in ACTIVE else " not yet shown;"
        print(f"{e['id']} {e['kind']} {e['status']};{blocks}{shown} {one_line(e['question'], 100)}")


def cmd_check(args):
    path = ledger_path(args)
    ledger = load(path)
    c = counts(ledger)
    print(f"ok: {path} holds {c['total']} entries, {c['open']} open" if path.exists() else f"ok: no ledger at {path}, "
          "so no decisions")


def cmd_summary(args):
    path = ledger_path(args)
    print(summary_line(load(path), path))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refusal(f"{message}; see {self.prog} --help")


def build_parser():
    parser = Parser(description=__doc__.split("\n\n")[0], epilog="See the module docstring (decisions.py with no "
                    "arguments) for every command.", allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
    common = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    common.add_argument("--ledger", metavar="PATH", help="the ledger file; by default .nthplusio-skills/decisions.json "
                                                         "at the root of the Git repository")

    def command(name, func, **kwargs):
        p = sub.add_parser(name, parents=[common], allow_abbrev=False, **kwargs)
        p.set_defaults(func=func)
        return p

    def card_flags(p):
        p.add_argument("--card", help="the full decision card, as Markdown")
        p.add_argument("--card-file", help="read the card from this file (- for standard input)")

    def ruling_flags(p):
        p.add_argument("id")
        p.add_argument("--ruling", help="the owner's own words, stored exactly as given")
        p.add_argument("--ruling-file", help="read the owner's words from this file (- for standard input)")
        p.add_argument("--at", help="when the owner said it, with its offset; defaults to now")
        p.add_argument("--where", help="where the owner said it, such as a message or a link")

    at_help = "when it happened, with its offset, such as 2026-12-14T09:30:00-06:00; defaults to now"
    p = command("add", cmd_add)
    p.add_argument("--kind", choices=("ask", "decided"), default="ask")
    p.add_argument("--at", help=at_help)
    p.add_argument("--question", required=True, help="the decision as one standalone sentence")
    p.add_argument("--recommendation", default="")
    p.add_argument("--option", "--options", dest="options", action="append", help="one option; repeat for each")
    p.add_argument("--block", "--blocks", dest="blocks", action="append",
                   help="what waits on the answer, stored exactly as given; a task of an orchestrated run is "
                        "<rootSlug>/<task>; repeat for each")
    card_flags(p)
    p = command("shown", cmd_shown)
    p.add_argument("ids", nargs="*", metavar="ID")
    p.add_argument("--all", action="store_true")
    p.add_argument("--where", help="required: where the owner saw the cards, such as a link to the reply, the "
                   "thread's link or id, or the published page's address")
    p.add_argument("--at", help=at_help)
    ruling_flags(command("answer", cmd_answer))
    ruling_flags(command("veto", cmd_veto))
    p = command("withdraw", cmd_withdraw)
    p.add_argument("id")
    p.add_argument("--reason", required=True)
    p.add_argument("--at", help=at_help)
    p = command("edit", cmd_edit)
    p.add_argument("id")
    p.add_argument("--question")
    p.add_argument("--recommendation")
    p.add_argument("--option", "--options", dest="options", action="append")
    p.add_argument("--no-options", action="store_true")
    p.add_argument("--block", "--blocks", dest="blocks", action="append")
    p.add_argument("--no-blocks", action="store_true")
    card_flags(p)
    p = command("publish", cmd_publish)
    p.add_argument("url", nargs="?")
    p.add_argument("--clear", action="store_true")
    p = command("render", cmd_render)
    p.add_argument("--out", help=f"write here instead of {RENDERED_NAME} beside the ledger")
    p = command("list", cmd_list)
    p.add_argument("--status", action="append", choices=STATUSES)
    p.add_argument("--unshown", action="store_true", help="only open asks and standing choices not yet shown")
    p.add_argument("--not-shown-in", metavar="WHERE", help="only open asks and standing choices whose last showing's "
                   "--where does not contain WHERE, such as this thread's id")
    p.add_argument("--json", action="store_true", help="print the full entries, cards included")
    command("check", cmd_check)
    command("summary", cmd_summary)
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    if not (sys.argv[1:] if argv is None else argv):
        print(__doc__.strip())  # the --help epilog points here for every command
        return 0
    try:
        args = build_parser().parse_args(argv)
        args.func(args)
    except Refusal as refusal:
        print("error: " + " ".join(str(refusal).split()), file=sys.stderr)
        return 1
    except UnicodeEncodeError:
        print("error: the text passed is not valid UTF-8, so nothing was saved; pass UTF-8 text, or read it from a "
              "file with --card-file or --ruling-file", file=sys.stderr)
        return 1
    except OSError as err:
        print("error: " + " ".join(f"{err.filename or ''} cannot be written or read ({err.strerror or err}); check "
                                   "the path and permissions, then repeat the command".split()), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
