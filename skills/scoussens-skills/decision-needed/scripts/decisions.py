#!/usr/bin/env python3
"""Keep a ledger of the decisions an agent needs from its owner, and say how many are open in one line.

Usage:
  decisions.py add --question TEXT --recommendation TEXT --why TEXT --now TEXT (--option TEXT... | --step TEXT...
                   [--if-wait TEXT]) [--example TEXT] [--tradeoff TEXT] [--block NAME]... [--after ID]... [--at TIME]
                   [DETERMINATION] [--ledger PATH]
  decisions.py add --kind decided --question TEXT --why TEXT [--at TIME] [DETERMINATION] [--ledger PATH]
    where DETERMINATION is --level LEVEL --row ROW --policy-version N [--criterion ID]... [--evidence TEXT]...
  decisions.py import --question TEXT (--ruling TEXT | --ruling-file FILE | --withdrawn REASON) --at TIME
                   [--kind ask|decided] [--id ID] [--where TEXT] [--ledger PATH]
  decisions.py card (ID... | --unshown) [--ledger PATH]
  decisions.py notes ID [--ledger PATH]
  decisions.py shown (ID... | --all) --where TEXT [--at TIME] [--ledger PATH]
  decisions.py answer ID (--ruling TEXT | --ruling-file FILE) [--at TIME] [--where TEXT] [--ledger PATH]
  decisions.py veto ID (--ruling TEXT | --ruling-file FILE) [--at TIME] [--where TEXT] [--ledger PATH]
  decisions.py withdraw ID --reason TEXT [--at TIME] [--ledger PATH]
  decisions.py edit ID [--question TEXT] [--recommendation TEXT] [--why TEXT] [--now TEXT] [--example TEXT]
                   [--tradeoff TEXT] [--if-wait TEXT] [--option TEXT]... [--no-options] [--step TEXT]... [--no-steps]
                   [--block NAME]... [--no-blocks] [--after ID]... [--no-after] [--ledger PATH]
  decisions.py publish (URL | --clear) [--ledger PATH]
  decisions.py publish-notes (URL | --clear) [--ledger PATH]
  decisions.py link LABEL (URL | --remove) [--ledger PATH]
  decisions.py render [--notes] [--out FILE] [--ledger PATH]
  decisions.py list [--status STATUS]... [--unshown] [--not-shown-in WHERE] [--json] [--ledger PATH]
  decisions.py check [--ledger PATH]
  decisions.py summary [--ledger PATH]

The ledger is one JSON file, described by ../assets/decisions.schema.json, which this script reads to check the
file every time it loads or saves it. With no --ledger it is .nthplusio-skills/decisions.json at the root of the
Git repository the command runs in; outside Git, or for a confidential boundary kept apart from the repository's,
pass the ledger's own path. A ledger that does not exist yet holds no decisions. A save writes a scratch file, keeps
the previous file as <ledger>.bak and replaces. No file it writes is more open than the ledger: chmod the ledger
once, and its backup, notes and rendered pages keep the same permissions.

An entry is an `ask` (the owner must answer; status open, answered or withdrawn) or a `decided` choice (the agent
made it and the owner may veto it; status standing or vetoed). Ids are D1, D2 and so on, and are never reused.
An entry routed by orchestrating-work's determination policy holds a `determination`: the level, row and policy
version that put it with the owner (an ask) or the lead (a decided entry), the criteria it affects and the evidence
it rests on; determination.py assess prints the flags. `veto` names the criteria whose work the veto invalidates,
and leaves every other entry as it was. `blocks` lists what waits on an ask, each string stored exactly as given;
every run and skill in the repository shares the one ledger, so a task of an orchestrated run is written
<rootSlug>/<task>. `after` lists the open asks
the owner should answer before this one, because their answer may settle or change it.

Open asks have one priority order, which `card`, `list`, `render`, `summary` and every script that imports this
one use. First come the asks whose answer lets a task start now, then those with more tasks waiting on the answer,
then those that let more tasks start, then those with more blocks, then the oldest, then the lowest id. An ask
named in another's `after` is placed before it. The task counts come from the decision-weights.json that
orchestrating-work's recorder keeps in each run's workspace, .orchestrate/<run>/ beside the ledger's directory;
without one, a block counts only as a block. With more than one ask open, each card carries a Priority line that
gives its place and the counts behind it.

An entry holds only what the owner reads in order to decide, as fields: the question, the recommendation, why it
is asked, where things stand now, an optional example, the options (or the steps of an action only the owner can
take, with what happens if they wait) and the tradeoff. A choice made without asking holds the choice and why.
`card` prints the card built from those fields, the same way every time; show the owner that text. `add` and
`edit` refuse a field over its word cap and a card over the whole card's cap, naming the field to cut. Everything
else about a decision, such as evidence, what was ruled out and what each answer sets in motion, goes in its notes
file, decisions/<id>.md beside decisions.json, which `notes ID` creates and names. The card names that file in one
line; the rendered page links it and never prints it.

`summary` prints the one line an agent puts in a reply:
  Decisions: 3 open, 1 blocking (D2 blocks final-check); 4 decided without you, 1 not yet shown. Details: <URL or path>
and, with nothing open, `Decisions: none open; 4 decided without you, 1 not yet shown. Details: <URL or path>`.
It is `Decisions: none open.` alone only when nothing is open and no choice stands. An edit that changes a field
of the card clears `shown`, so the changed card is shown again; an edit to `blocks` or `after` does not. `shown` needs
--where, the place the owner saw the cards. `list --not-shown-in WHERE` keeps the open asks and
standing choices whose last showing's `where` does not contain WHERE, such as the id of a new thread, though the
card may have been shown in another one; a card last shown on the page that is still the published address is
not kept, since that page is the owner's document in every thread. `answer` refuses an ask whose current
card is not recorded as shown: the owner would be ruling on a card they did not see.

`render` writes the owner's page: each open ask's card in priority order, one line per standing choice, and one
table row per ruling. The page published for the owner is that file and nothing else: it is replaced whole after each change and
never edited, and its last line says so; with an address published, `render` names it in one `note:` line on
stderr. The page names a decision's notes by a link only when the ledger says where notes are published
(`publish-notes`): an address holding {id} is one file per decision, and any other is the one page `render --notes`
writes from every notes file. Without it the page gives the file's path as text, since a link to a file opens
nothing on a published page. `link` puts a named link, such as an archive of older decisions, at the top of the
page. `import` records a decision closed before the ledger held it, such as one
on a page kept by hand, as one row: what was decided and the owner's words, with --id when the owner already
knows it by a number. A ledger of schemaVersion 4, from before `determination`, 3, from before `after`, or 2,
from before links and a notes address, is read and rewritten on the first save.
A ledger written before cards had fields (schemaVersion 1) is still read. Its entries are marked `legacy`,
and the first save rewrites the file in today's shape and moves each earlier card, as the owner saw it, into that
entry's notes file. `check` names the open legacy asks; give each its fields with `edit`.

Another script imports the functions load, counts, summary_line, open_asks, ranked, invalidated, default_path,
card_lines, notes_path, shown_from_root, notes_shown, linked, one_line, render and Refusal. Importing this file does nothing else. A refusal prints one line starting `error: ` on stderr, says
what to do next and exits 1. Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "assets" / "decisions.schema.json"
SCHEMA_VERSION = 5
OLDER_VERSIONS = (1, 2, 3, 4)  # shapes this script still reads; the first save rewrites one as SCHEMA_VERSION
FIELD_ORDER = ("$schema", "schemaVersion", "published", "notesPublished", "links", "nextId", "entries")
LEDGER_NAME = "decisions.json"
DEFAULT_LEDGER = Path(".nthplusio-skills") / LEDGER_NAME
RENDERED_NAME = "decisions.md"
NOTES_PAGE_NAME = "decisions-notes.md"  # every notes file as one page, for a host that publishes pages, not files
EACH = "{id}"  # in the address of published notes, the place a decision's id takes
RUNS_DIR = ".orchestrate"  # beside the ledger's directory: one workspace per orchestrated run
WEIGHTS_NAME = "decision-weights.json"  # in a run's workspace: what its recorder says of each unfinished task
LINKS_MOST, LINK_WORDS = 5, 8  # how many named links the page carries, and the most words in a label
NAMED = 3  # how many blocked names the summary line spells out before it counts the rest
NAME_WIDTH = 40
ACTIVE = ("open", "standing")  # the statuses that still wait on the owner or may still be vetoed
STATUSES = ("open", "answered", "withdrawn", "standing", "vetoed")
TEXT_FIELDS = ("question", "recommendation", "why", "now", "example", "tradeoff", "ifWait")
LIST_FIELDS = ("options", "steps")
# An edit to one of these changes what the owner was shown, so the card must be shown again.
SHOWN_FIELDS = TEXT_FIELDS + LIST_FIELDS
FLAGS = {"question": "--question", "recommendation": "--recommendation", "why": "--why", "now": "--now",
         "example": "--example", "tradeoff": "--tradeoff", "ifWait": "--if-wait", "options": "--option",
         "steps": "--step"}
# The most words each field of a card holds. A card is read in a minute; what the owner does not need in order to
# choose goes in the entry's notes file.
CAPS = {"question": 30, "recommendation": 35, "why": 40, "now": 40, "example": 60, "tradeoff": 40, "ifWait": 40}
ITEM_CAPS = {"options": (4, 30), "steps": (5, 40)}  # how many, and the most words in each
CARD_CAP, CARD_CAP_WITH_EXAMPLE = 170, 210
EARLIER_CARD = "## Card as first shown"  # the heading a notes file keeps a version 1 card under
# The last line of the rendered page. The page is never edited: it is written again from the ledger.
PAGE_NOTE = ("_Rendered from the decisions ledger and replaced whole after each change. An edit made on this page "
             "is lost._")
NOTES_PAGE_NOTE = ("_Rendered from the notes file of each decision and replaced whole after each change. An edit made "
                   "on this page is lost._")
TEMPLATE_LINE = "The owner's page does not show this file."  # opens a notes file; the notes page leaves it out
LETTERED = re.compile(r"^\(([a-z])\)\s*(?=\S)")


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
            policy = entry["determination"]
            if policy and policy["actor"] == "lead":
                allowed = {"low": {"difficult-method"}, "balanced": {"difficult-method", "minor-one"},
                           "high": {"difficult-method", "minor-one", "minor-several", "material-one"}}
                if policy["row"] not in allowed[policy["level"]] or policy["policyVersion"] != 1:
                    found.append((("entries", index, "determination"), "this choice requires the owner"))
                elif policy["row"] != "difficult-method" and not policy["evidence"]:
                    found.append((("entries", index, "determination"), "reversibility needs evidence"))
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
    return {"schemaVersion": SCHEMA_VERSION, "published": None, "notesPublished": None, "links": [], "nextId": 1,
            "entries": []}


# A merge is repaired in the file itself: the .bak beside it is local and holds only this side's last save.
MERGE_REPAIR = ("this is what a Git merge of two branches that each added decisions leaves, so keep every entry from "
                "both sides{markers}, give each entry that repeats an id the next free number above the highest id "
                "and rename its notes file to match, set nextId one above the highest id, then run check until "
                "it prints ok; see After a merge in decision-needed's references/ledger.md")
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
    if type(version) is int and version in OLDER_VERSIONS:
        ledger = upgraded(ledger)
    elif not (type(version) is int and version == SCHEMA_VERSION):
        raise Refusal(f"{path} has schemaVersion {show(version)}, and this script reads {SCHEMA_VERSION}; use the "
                      "decisions.py from the decision-needed that wrote the file, or restore a ledger it reads")
    found = ledger_problems(ledger)
    if found:
        more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
        hint = MERGE_REPAIR.format(markers="") if looks_merged(ledger) else restore_hint(path)
        raise Refusal(f"{path}: {found[0]}{more}; {hint}")
    return ledger


def words(text):
    return len(text.split())


TITLE = re.compile(r"\s*\*\*(?:D[1-9][0-9]*\.?\s+)?(.+?)\*\*\s*", re.S)


def without_title(old):
    """A version 1 entry's card without a first bold line that only repeats its question, since the card built
    today opens with the question already. Text that is not a card comes back empty."""
    card, question = old.get("card"), old.get("question")
    if not isinstance(card, str):
        return ""
    match = TITLE.match(card)
    if match and isinstance(question, str) and \
            one_line(match.group(1)).rstrip(".?!").casefold() == one_line(question).rstrip(".?!").casefold():
        return card[match.end():]
    return card


def carried(old):
    """Whether a version 1 choice made without asking has a card short enough to become its `why`."""
    card = without_title(old)
    return old.get("kind") == "decided" and bool(card.strip()) \
        and words(card) <= CAPS["why"] and not old.get("options") and not str(old.get("recommendation") or "").strip()


def upgraded(ledger):
    """An older ledger in today's shape, in memory only. Version 4 lacked only each entry's `determination`, which
    is null on an entry routed before it was recorded. Version 3 also lacked each entry's `after`. Version 2
    also lacked the page's links and the address of published notes. Version 1 also held a free-form card and
    none of the fields a card is now built from, so each entry is marked legacy; a short card of a choice made
    without asking becomes its `why`. Nothing is written here: the first save moves the other cards to their
    notes files."""
    entries = ledger.get("entries")
    out = dict(ledger, schemaVersion=SCHEMA_VERSION)
    out.setdefault("notesPublished", None)
    out.setdefault("links", [])
    if not isinstance(entries, list):
        return out
    if ledger.get("schemaVersion") != 1:
        out["entries"] = [{"after": [], "determination": None, **entry} if isinstance(entry, dict) else entry
                          for entry in entries]
        return out
    out["entries"] = []
    for old in entries:
        if not isinstance(old, dict):
            out["entries"].append(old)
            continue
        keep, ask = carried(old), old.get("kind") == "ask"
        entry = {key: value for key, value in old.items() if key != "card"}
        entry.update(why=one_line(without_title(old)) if keep else "", now="", example="", tradeoff="", ifWait="", steps=[],
                     after=[], determination=None, legacy=not keep)
        if isinstance(old.get("options"), list):
            entry["options"] = [LETTERED.sub("", option) if isinstance(option, str) else option
                                for option in old["options"]] if ask else []
        out["entries"].append(entry)
    return out


def notes_path(path, ident):
    """The notes file of one decision, in a directory beside the ledger that takes the ledger file's name without
    its suffix: decisions/<id>.md for decisions.json."""
    path = Path(path)
    return path.with_name(path.stem) / f"{ident}.md"


def earlier_cards(path):
    """{id: card} for each card an older file at path holds that today's shape does not carry, which only a
    version 1 file has; None when the file is already in today's shape."""
    try:
        old = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(old, dict) or old.get("schemaVersion") not in OLDER_VERSIONS:
        return None
    entries = old.get("entries") if isinstance(old.get("entries"), list) else []
    return {e["id"]: e["card"] for e in entries
            if isinstance(e, dict) and isinstance(e.get("id"), str) and re.fullmatch(r"D[1-9][0-9]*", e["id"])
            and isinstance(e.get("card"), str) and e["card"].strip() and not carried(e)}


def save(path, ledger):
    """Check the ledger, write it to a scratch file, keep the previous file as <path>.bak and replace. When the
    file on disk is version 1, first move each card it holds into that entry's notes file, so nothing the owner
    was shown is lost; a notes file that exists keeps its text and gains the card at its end."""
    found = ledger_problems(ledger)
    if found:
        raise Refusal(f"nothing was saved: {found[0]}, which decisions.py would refuse to read back; correct the "
                      "value you passed, or report this as a fault in decisions.py")
    path = Path(path)
    moved = earlier_cards(path)
    for ident, card in (moved or {}).items():
        target = notes_path(path, ident)
        try:
            before = target.read_text(encoding="utf-8")
        except FileNotFoundError:
            before = f"# {ident} notes\n\nThe owner's page does not show this file.\n"
        except (OSError, UnicodeDecodeError) as err:
            raise Refusal(f"nothing was saved: {target} holds notes that cannot be read ({err}), and the card "
                          f"{ident} had before cards were built from fields belongs at its end; move that file "
                          "aside and run the command again")
        if EARLIER_CARD not in before:  # a save that stopped part way has already moved this one
            text = (f"{before.rstrip()}\n\n{EARLIER_CARD}\n\nThis decision was recorded before cards were built "
                    f"from fields. Its card, as the owner saw it:\n\n{card.rstrip()}\n")
            write_atomically(target, text.encode("utf-8"), keep_previous=False, like=path)
    ledger = {**{key: ledger[key] for key in FIELD_ORDER if key in ledger}, **ledger}  # one order in every file
    data = (json.dumps(ledger, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    write_atomically(path, data, keep_previous=True)
    if moved is not None:
        cards = f"{len(moved)} earlier card(s) are in {notes_path(path, 'D1').parent}, and " if moved else ""
        print(f"note: {path} was rewritten in today's shape; {cards}{path.name}.bak holds the file as it was",
              file=sys.stderr)


def file_mode(path):
    """The permission bits of the file at path; None when there is none."""
    try:
        return stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        return None


def write_with_mode(path, data, mode):
    """data at path, which takes mode before any byte is written, even when it was there before; mode None leaves
    a new file the default permissions and an existing file its own."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o666 if mode is None else mode)
    with os.fdopen(fd, "wb") as out:
        if mode is not None:
            os.chmod(path, mode)
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def write_atomically(path, data, keep_previous, like=None):
    """Write data to a scratch file, keep the previous file as <path>.bak when asked and replace. Nothing written
    is more open than the file it replaces or, for a new file, than like, the ledger it sits beside: a ledger
    kept private, as one inside a confidential boundary, stays private, and so do its backup, notes and pages."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = file_mode(path)
    if mode is None and like is not None:
        mode = file_mode(like)
    scratch = path.with_name(path.name + ".tmp")
    try:
        write_with_mode(scratch, data, mode)
        if keep_previous and path.exists():
            write_with_mode(path.with_name(path.name + ".bak"), path.read_bytes(), mode)
        os.replace(scratch, path)
        if os.name == "posix":
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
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


def invalidated(ledger):
    """{criterion: [ids of the vetoed entries that affected it]}, from each vetoed entry's determination: work
    resting on these criteria is invalid until checked again. Every other entry, and the evidence it holds, is
    untouched by a veto."""
    out = {}
    for entry in ledger["entries"]:
        if entry["status"] == "vetoed" and entry["determination"]:
            for criterion in entry["determination"]["criteria"]:
                out.setdefault(criterion, []).append(entry["id"])
    return out


def open_asks(ledger, path=None):
    """The asks still waiting on the owner, in priority order, as {"id", "question", "blocks"}; blocks is a copy
    of the list as stored. An ask with an empty list holds nothing up. path is the ledger's own path, which says
    where the runs' task counts are."""
    return [{"id": item["id"], "question": item["entry"]["question"], "blocks": list(item["entry"]["blocks"])}
            for item in ranked(ledger, path)]


def run_weights(path):
    """What the runs beside the ledger say of their unfinished tasks, as {"<rootSlug>/<task>": {"ready": whether
    only an owner decision could keep it from starting now, "behind": the unfinished tasks that wait on it, each
    as <rootSlug>/<task>}}. Each run's recorder keeps the file; one that is missing or does not fit adds nothing."""
    out = {}
    if path is None:
        return out
    try:
        files = sorted((Path(path).resolve().parent.parent / RUNS_DIR).glob(f"*/{WEIGHTS_NAME}"))
    except OSError:
        return out
    for file in files:
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        slug, tasks = (data.get("rootSlug"), data.get("tasks")) if isinstance(data, dict) else (None, None)
        if not isinstance(slug, str) or not isinstance(tasks, dict):
            continue
        for name, weight in tasks.items():
            behind = weight.get("behind") if isinstance(weight, dict) else None
            if isinstance(behind, list):
                out[f"{slug}/{name}"] = {"ready": weight.get("ready") is True,
                                         "behind": [f"{slug}/{other}" for other in behind if isinstance(other, str)]}
    return out


def several(count, one):
    return f"{count} {one}" if count == 1 else f"{count} {one}s"


def ranked(ledger, path=None):
    """The open asks in the order their owner should take them, each as {"id", "rank" (from 1), "of", "frees",
    "stalled", "blocks", "first", "before", "reason", "entry"}. The order is derived the same way every time:

    1. asks whose answer lets a task start now, before those whose answer does not;
    2. more tasks waiting on the answer, directly or behind a blocked task (`stalled`);
    3. more tasks the answer lets start now (`frees`): tasks it blocks that are ready and that no other open ask
       blocks;
    4. more distinct blocks;
    5. the earlier `added`, then the lower id.

    Then each ask is placed after every open ask its `after` names (`first`), which moves those ahead of it;
    `before` lists the open asks that name this one. The task counts are the recorder's, from run_weights; a block
    no run knows counts only in step 4. reason is the sentence a Priority line gives."""
    entries = [entry for entry in ledger["entries"] if entry["status"] == "open"]
    weights = run_weights(path) if entries else {}
    holders = {}
    for entry in entries:
        for name in set(entry["blocks"]):
            holders[name] = holders.get(name, 0) + 1
    facts = {}
    for entry in entries:
        mine = [name for name in dict.fromkeys(entry["blocks"]) if name in weights]
        stalled = set(mine) | {other for name in mine for other in weights[name]["behind"]}
        facts[entry["id"]] = {"frees": sum(1 for name in mine if weights[name]["ready"] and holders[name] == 1),
                              "stalled": len(stalled), "blocks": len(set(entry["blocks"]))}

    def key(entry):
        fact = facts[entry["id"]]
        return (fact["frees"] == 0, -fact["stalled"], -fact["frees"], -fact["blocks"], parse_moment(entry["added"]),
                int(entry["id"][1:]))

    by_id = {entry["id"]: entry for entry in entries}
    first = {entry["id"]: [ident for ident in dict.fromkeys(entry["after"]) if ident in by_id and ident != entry["id"]]
             for entry in entries}
    order, placed = [], set()

    def place(entry, trail):
        if entry["id"] in placed or entry["id"] in trail:  # the trail ends a circle a hand edit left
            return
        for other in sorted((by_id[ident] for ident in first[entry["id"]]), key=key):
            place(other, trail | {entry["id"]})
        placed.add(entry["id"])
        order.append(entry)

    for entry in sorted(entries, key=key):
        place(entry, frozenset())
    out = []
    for index, entry in enumerate(order):
        fact = facts[entry["id"]]
        before = [other["id"] for other in order if entry["id"] in first[other["id"]]]
        frees, rest = fact["frees"], fact["stalled"] - fact["frees"]
        if frees:
            reason = f"{several(frees, 'task')} can start once you answer" + \
                (f", and {rest} more wait{'s' if rest == 1 else ''} behind" if rest else "")
        elif fact["stalled"]:
            reason = f"{several(rest, 'task')} wait{'s' if rest == 1 else ''} on it, none able to start yet"
        else:
            reason = f"holds up {several(fact['blocks'], 'thing')}" if fact["blocks"] else "holds nothing up"
        if before:
            reason = f"{', '.join(before)} wait{'s' if len(before) == 1 else ''} on this answer; {reason}"
        out.append({"id": entry["id"], "rank": index + 1, "of": len(order), **fact, "first": first[entry["id"]],
                    "before": before, "reason": reason, "entry": entry})
    return out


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
        named = [f"{ask['id']} blocks {one_line(name, NAME_WIDTH)}" for ask in open_asks(ledger, path)
                 for name in ask["blocks"]]
        rest = f", and {len(named) - NAMED} more" if len(named) > NAMED else ""
        what = f" ({', '.join(named[:NAMED])}{rest})" if named else ""
        head = f"{c['open']} open, {c['blocking']} blocking{what}"
    else:
        head = "none open"
    where = one_line(ledger["published"] or str(path))
    return f"Decisions: {head}; {c['decided']} decided without you, {c['unshown']} not yet shown. Details: {where}"


# --------------------------------------------------------------------------
# The card and decisions.md, for a person
# --------------------------------------------------------------------------

def entry_problems(entry):
    """Why an entry is not a card its owner can rule from in a minute, each as one sentence that says what to
    pass. A legacy entry, recorded before cards had fields, is not judged."""
    if entry["legacy"]:
        return []
    out, ask = [], entry["kind"] == "ask"
    notes = "keep what the owner needs in order to choose and put the rest in the entry's notes file (decisions.py notes <id>)"
    if ask:
        if not entry["question"].rstrip().endswith(("?", "\uff1f")):
            out.append("the --question of an ask ends with a question mark, so it reads as the thing to answer")
        needs = {"recommendation": "the option you recommend, spelled out, or why you cannot recommend one",
                 "why": "what made this a question and who raised it", "now": "where things stand today"}
        out += [f"an ask needs {FLAGS[name]}: {what}" for name, what in needs.items() if not entry[name].strip()]
        if entry["options"] and entry["steps"]:
            out.append("pass --option for a choice or --step for an action only the owner can take, not both")
        elif not entry["steps"] and len(entry["options"]) < 2:
            out.append("an ask needs at least two --option, each a real alternative with its consequence, or --step "
                       "for each step of an action only the owner can take")
        if entry["ifWait"].strip() and not entry["steps"]:
            out.append("--if-wait goes with --step; for a choice, say what waiting costs as an option")
        if any(LETTERED.match(option) for option in entry["options"]):
            out.append("write each --option without its letter; the card letters them (a), (b) in order")
    else:
        if not entry["why"].strip():
            out.append("a choice made without asking needs --why: who chose and why, in a sentence")
        extra = [FLAGS[name] for name in ("recommendation", "now", "example", "tradeoff", "ifWait", "options", "steps")
                 if entry[name]]
        if extra:
            out.append(f"a choice made without asking takes --question and --why, not {', '.join(extra)}; when the "
                       "owner has to choose, record it as an ask")
    for name, cap in CAPS.items():
        if words(entry[name]) > cap:
            out.append(f"{FLAGS[name]} is {words(entry[name])} words and a card gives it {cap}; {notes}")
    for name, (most, cap) in ITEM_CAPS.items():
        if len(entry[name]) > most:
            out.append(f"{len(entry[name])} {FLAGS[name]} were passed and a card holds {most}; merge or drop the "
                       "ones the owner would not pick")
        out += [f"{FLAGS[name]} {index + 1} is {words(item)} words and a card gives each {cap}; {notes}"
                for index, item in enumerate(entry[name]) if words(item) > cap]
    total = sum(words(entry[name]) for name in TEXT_FIELDS) + sum(words(item) for name in LIST_FIELDS for item in entry[name])
    cap = CARD_CAP_WITH_EXAMPLE if entry["example"].strip() else CARD_CAP
    if ask and total > cap and not out:
        out.append(f"the card is {total} words and a card{' with an example' if entry['example'].strip() else ''} "
                   f"holds {cap}; {notes}")
    return out


def after_problems(ledger, entry):
    """Why an entry's `after` cannot stand, each as one sentence that says what to pass. ledger holds the entry
    or, for one being added, does not yet."""
    if not entry["after"]:
        return []
    if entry["kind"] != "ask":
        return ["a choice made without asking waits on no answer, so it takes no --after"]
    by_id = {other["id"]: other for other in ledger["entries"]}
    out = []
    for ident in entry["after"]:
        other = by_id.get(ident)
        if ident == entry["id"]:
            out.append(f"--after {ident} names the ask itself; name the ask whose answer may change this one")
        elif other is None:
            out.append(f"--after {ident} names no entry in the ledger; list the open asks with list --status open")
        elif other["kind"] != "ask" or other["status"] != "open":
            out.append(f"--after {ident} names an entry that is {other['status']}, and only an open ask can come "
                       "first; leave it out")
        else:
            seen, queue = set(), [ident]
            while queue:  # does the named ask already wait, directly or not, on this one?
                at = queue.pop()
                if at == entry["id"]:
                    out.append(f"--after {ident} would make a circle, since {ident} already waits on "
                               f"{entry['id']}; drop one of the two")
                    break
                if at not in seen and at in by_id:
                    seen.add(at)
                    queue += by_id[at]["after"]
    return out


def card_lines(entry, detail=None, heading=None, place=None):
    """One entry as the Markdown its owner reads, built from its fields the same way every time. detail names the
    entry's notes file when it has one. heading is the Markdown heading marks for a page, such as `###`; without
    it the first line is bold, for a reply. place is the entry's item from ranked, for an open ask: with more
    than one ask open the card says where it stands among them and why, and which asks to answer first."""
    ident, question = entry["id"], one_line(entry["question"])
    if entry["kind"] == "decided":
        stop = "" if question.endswith((".", "?", "!")) else "."  # so the choice and its why read as two sentences
        why = f" {one_line(entry['why'])}" if entry["why"].strip() else ""
        more = f" Detail: {detail}" if detail else ""
        return [f"- **{ident}.** {question}{stop}{why}{more}"]
    out = [f"{heading} {ident}. {question}" if heading else f"**{ident}. {question}**", ""]
    if entry["recommendation"].strip():
        out += [f"**Recommendation:** {one_line(entry['recommendation'])}", ""]
    for label, name in (("Why it's asked", "why"), ("Now", "now"), ("Example", "example")):
        if entry[name].strip():
            out.append(f"- **{label}:** {one_line(entry[name])}")
    if entry["options"]:
        out.append("- **Options:**")
        out += [f"  - ({chr(ord('a') + index)}) {one_line(option)}" for index, option in enumerate(entry["options"])]
    if entry["steps"]:
        out.append("- **What you do:**")
        out += [f"  {index + 1}. {one_line(step)}" for index, step in enumerate(entry["steps"])]
    for label, name in (("If you wait", "ifWait"), ("Tradeoff", "tradeoff")):
        if entry[name].strip():
            out.append(f"- **{label}:** {one_line(entry[name])}")
    out.append("- **Holding up:** " + (", ".join(f"`{one_line(name)}`" for name in entry["blocks"]) or "nothing yet"))
    if place and place["of"] > 1:
        out.append(f"- **Priority:** {place['rank']} of {place['of']}. {place['reason'][0].upper()}{place['reason'][1:]}.")
    if place and place["first"]:
        out.append(f"- **Answer first:** {', '.join(place['first'])}")
    if detail:
        out.append(f"- **{'Card as first shown' if entry['legacy'] else 'Detail'}:** {detail}")
    return out


def linked(label, address):
    """A Markdown link whose label and address cannot end it early."""
    label = label.replace("[", "(").replace("]", ")")
    return f"[{label}]({address.replace('(', '%28').replace(')', '%29')})"


def notes_shown(ledger, path, entry):
    """How a card or the page names an entry's notes file: None when it has none; a link when the ledger says
    where notes are published; otherwise the file's path as text, since a link to a file opens nothing on a
    published page. path is the ledger's own path."""
    if path is None:
        return None
    target = notes_path(path, entry["id"])
    if not target.is_file():
        return None
    if ledger["notesPublished"]:
        return linked(f"{entry['id']} notes", ledger["notesPublished"].replace(EACH, entry["id"]))
    return f"`{shown_from_root(target, path)}`"


def shown_from_root(target, path):
    """target as its reader finds it: from the root of the repository that holds the ledger, or as given when the
    ledger is in none."""
    try:
        root = default_path(Path(path).resolve().parent).parent.parent
        return Path(target).resolve().relative_to(root).as_posix()
    except (Refusal, ValueError):
        return str(target)


def cell(text, width):
    return one_line(text, width).replace("|", "\\|")


def render(ledger, path=None):
    """The ledger as the owner's page: each open ask's card, in the priority order ranked gives; one line for each
    choice made without them that still stands; and one table row per ruling, newest first. A notes file is
    named as notes_shown names it, never printed. path is the ledger's own path, which says where the notes
    files are."""
    entries = ledger["entries"]
    c = counts(ledger)
    out = ["# Decisions", ""]
    if not entries:
        also = ["See also: " + ", ".join(linked(one_line(link["label"]), link["url"]) for link in ledger["links"])
                + ".", ""] if ledger["links"] else []
        return "\n".join(out + ["No decisions recorded.", ""] + also + [PAGE_NOTE, ""])
    out += [f"{c['open']} open ({c['blocking']} blocking), {c['decided']} decided without you, "
            f"{c['unshown']} not yet shown.", ""]
    if ledger["published"]:
        out += [f"Published at {ledger['published']}.", ""]
    if ledger["links"]:
        out += ["See also: " + ", ".join(linked(one_line(link["label"]), link["url"]) for link in ledger["links"])
                + ".", ""]

    def detail(entry):
        return notes_shown(ledger, path, entry)

    def moment(entry):
        stamp = (entry["ruling"] or entry["withdrawn"])["at"]
        return (parse_moment(stamp), int(entry["id"][1:]))

    waiting = ranked(ledger, path)
    standing = [e for e in entries if e["status"] == "standing"]
    closed = sorted((e for e in entries if e["status"] in ("answered", "vetoed", "withdrawn")), key=moment, reverse=True)
    if waiting:
        out += ["## Waiting on you", ""]
        if len(waiting) > 1:
            out += ["In priority order: first the answers that let work start now, then those more work waits on, "
                    "then the oldest.", ""]
        for item in waiting:
            out += card_lines(item["entry"], detail(item["entry"]), heading="###", place=item) + [""]
    if standing:
        out += ["## Decided without you", "", "Each stands unless you veto it.", ""]
        for entry in standing:
            out += card_lines(entry, detail(entry))
        out.append("")
    if closed:
        out += ["## Rulings", "", "| | Decision | Ruling | When |", "| --- | --- | --- | --- |"]
        for entry in closed:
            if entry["status"] == "withdrawn":
                ruling, when = f"Withdrawn: {cell(entry['withdrawn']['reason'], 160)}", entry["withdrawn"]["at"]
            else:
                word = "Answered" if entry["status"] == "answered" else "Vetoed"
                ruling, when = f"{word}: \u201c{cell(entry['ruling']['text'], 160)}\u201d", entry["ruling"]["at"]
            link = f" ({detail(entry)})" if detail(entry) else ""
            # the decision is given whole: add and import already hold it to its word cap
            out.append(f"| {entry['id']} | {cell(entry['question'], None)}{link} | {ruling} | {when[:10]} |")
        out.append("")
    return "\n".join(out + [PAGE_NOTE, ""])


def notes_page(ledger, path):
    """Every notes file as one page, in the order of the ids, for a host that publishes a page and cannot serve
    the files. Each file's headings go one level down, under a heading with the decision's id and question."""
    out = ["# Decision notes", "",
           "What each decision rests on: its evidence, what was ruled out and what each answer sets in motion."
           + (f" The decisions are at {ledger['published']}." if ledger["published"] else ""), ""]
    held = 0
    for entry in ledger["entries"]:
        target = notes_path(path, entry["id"])
        try:
            text = target.read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError) as err:
            raise Refusal(f"{target} holds notes that cannot be read ({getattr(err, 'strerror', None) or err}); "
                          "save it as UTF-8 text, or move it aside, and run render --notes again")
        held += 1
        body, fenced = [], False
        for line in text.splitlines():
            if line.lstrip().startswith(("```", "~~~")):
                fenced = not fenced
            elif not fenced and (re.match(rf"# {entry['id']} notes\b", line) or line.startswith(TEMPLATE_LINE)):
                continue  # the file's own title, which the heading above replaces, and the line every file opens with
            elif not fenced and re.match(r"#{1,5} ", line):
                line = "#" + line
            body.append(line.rstrip())
        out += [f"## {entry['id']}. {one_line(entry['question'])}", "", "\n".join(body).strip("\n"), ""]
    if not held:
        out += ["No decision has notes.", ""]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out + [NOTES_PAGE_NOTE, ""]))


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


def refuse_card_flag(args, verb):
    if getattr(args, "card", None) is not None or getattr(args, "card_file", None) is not None:
        raise Refusal(f"{verb} no longer takes a card: pass its fields (--question, --recommendation, --why, --now, "
                      "--option or --step, --tradeoff; a choice made without asking takes --question and --why), "
                      "and put anything longer in the entry's notes file (decisions.py notes <id>); decisions.py "
                      "card <id> prints the card to show the owner")


def determination_from(args):
    """The entry's determination from --level, --row, --policy-version, --criterion and --evidence, or None when
    none was passed. The actor follows the kind: the policy put an ask with the owner and a decided entry with the
    lead. The schema checks each value when the ledger is saved."""
    together = {"--level": args.level, "--row": args.row, "--policy-version": args.policy_version}
    if all(value is None for value in together.values()) and not args.criteria and not args.evidence:
        return None
    missing = [flag for flag, value in together.items() if value is None]
    if missing:
        raise Refusal(f"a determination needs --level, --row and --policy-version together, and {', '.join(missing)} "
                      f"{'was' if len(missing) == 1 else 'were'} not passed; orchestrating-work's determination.py assess prints every flag to pass")
    return {"actor": "owner" if args.kind == "ask" else "lead", "level": args.level,
            "policyVersion": args.policy_version, "row": args.row,
            "criteria": list(dict.fromkeys(args.criteria or [])), "evidence": list(args.evidence or [])}


def cmd_add(args):
    path = ledger_path(args)
    ledger = load(path)
    refuse_card_flag(args, "add")
    if args.kind == "decided" and args.blocks:
        raise Refusal("a decided entry holds nothing up, so it takes no --block; record what waits on it as an ask "
                      "with --kind ask")
    entry = {"id": f"D{ledger['nextId']}", "kind": args.kind, "question": args.question,
             "recommendation": args.recommendation or "", "why": args.why or "", "now": args.now or "",
             "example": args.example or "", "options": args.options or [], "steps": args.steps or [],
             "ifWait": args.if_wait or "", "tradeoff": args.tradeoff or "", "blocks": args.blocks or [],
             "after": list(dict.fromkeys(args.after or [])), "determination": determination_from(args),
             "legacy": False, "status": "open" if args.kind == "ask" else "standing", "ruling": None,
             "withdrawn": None, "shown": None, "added": moment_from(args)}
    found = entry_problems(entry) + after_problems(ledger, entry)
    if found:
        more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
        raise Refusal(f"nothing was added: {found[0]}{more}")
    ledger["entries"].append(entry)
    ledger["nextId"] += 1
    save(path, ledger)
    print(entry["id"])


def cmd_import(args):
    """A decision that was closed before the ledger held it, as one entry: what was decided, and the owner's
    words or the reason it was dropped. It asks for none of the fields of a card, since nobody rules on it again."""
    path = ledger_path(args)
    ledger = load(path)
    ruled = args.ruling is not None or args.ruling_file is not None
    if ruled == (args.withdrawn is not None):
        raise Refusal("import needs how the decision was closed: the owner's own words with --ruling TEXT or "
                      "--ruling-file FILE, or --withdrawn REASON for an ask that was dropped unanswered, not both "
                      "and not neither")
    if args.at is None:
        raise Refusal("import needs --at, when the owner ruled or the ask was dropped, with its offset, such as "
                      "2026-12-14T09:30:00-06:00; a decision still open or standing is recorded with add")
    if args.kind == "decided" and not ruled:
        raise Refusal("a choice made without asking is closed only by the owner's veto: pass their words with "
                      "--ruling, or record a choice that still stands with add --kind decided")
    if not args.question.strip():
        raise Refusal("import needs --question: what was decided, as one sentence")
    if words(args.question) > CAPS["question"]:
        raise Refusal(f"--question is {words(args.question)} words and a row of the page gives it "
                      f"{CAPS['question']}; say what was decided in one sentence and put the rest in the entry's "
                      "notes file (decisions.py notes <id>)")
    number = ledger["nextId"]
    if args.id is not None:
        match = re.fullmatch(r"[Dd]([1-9][0-9]*)", args.id.strip())
        if not match:
            raise Refusal(f"--id {args.id} is not an id; write the number the owner knows the decision by as D19, "
                          f"or leave --id out for the next free id, D{number}")
        number = int(match.group(1))
        if any(entry["id"] == f"D{number}" for entry in ledger["entries"]):
            raise Refusal(f"D{number} is already in the ledger, and an id is used once; leave --id out for the "
                          f"next free id, D{ledger['nextId']}")
    at = moment_from(args)
    entry = {"id": f"D{number}", "kind": args.kind, "question": args.question, "recommendation": "", "why": "",
             "now": "", "example": "", "options": [], "steps": [], "ifWait": "", "tradeoff": "", "blocks": [],
             "after": [], "determination": None, "legacy": False, "status": "withdrawn", "ruling": None, "withdrawn": None, "shown": None, "added": at}
    if ruled:
        text = text_from(args, "ruling", "ruling")
        if text is None or not text.strip():
            raise Refusal("import needs the owner's own words: pass them with --ruling TEXT or --ruling-file FILE")
        entry.update(status="answered" if args.kind == "ask" else "vetoed",
                     ruling={"text": text, "at": at, "where": args.where})
    else:
        if not args.withdrawn.strip():
            raise Refusal("--withdrawn needs the reason the ask was dropped, and what replaced it")
        entry["withdrawn"] = {"at": at, "reason": args.withdrawn}
    ledger["entries"].append(entry)
    ledger["nextId"] = max(ledger["nextId"], number + 1)
    save(path, ledger)
    print(entry["id"])


def cmd_card(args):
    path = ledger_path(args)
    ledger = load(path)
    if args.unshown == bool(args.ids):
        raise Refusal("card needs the ids of the entries to print, or --unshown for every open ask and standing "
                      "choice the owner has not seen, not both and not neither")
    chosen = [e for e in ledger["entries"] if e["status"] in ACTIVE and e["shown"] is None] if args.unshown else \
        [find(ledger, ident, path) for ident in args.ids]
    places = {item["id"]: item for item in ranked(ledger, path)}

    def detail(entry):
        return notes_shown(ledger, path, entry)

    # Open asks print in priority order whatever order the ids came in; a closed one keeps its place after them.
    asks = sorted((e for e in chosen if e["kind"] == "ask"),
                  key=lambda e: places[e["id"]]["rank"] if e["id"] in places else len(places) + 1)
    decided = [e for e in chosen if e["kind"] == "decided"]
    out = []
    for entry in asks:
        out += card_lines(entry, detail(entry), place=places.get(entry["id"])) + [""]
    if decided:
        out += ["**Decided without you**", ""] if asks or len(decided) > 1 or args.unshown else []
        for entry in decided:
            out += card_lines(entry, detail(entry))
        out.append("")
    print("\n".join(out).rstrip("\n") if out else "nothing is waiting to be shown")
    legacy = [e["id"] for e in asks if e["legacy"] and e["status"] == "open"]
    if legacy:
        print(f"note: {', '.join(legacy)} {'was' if len(legacy) == 1 else 'were'} recorded before cards had fields, "
              "so the card above is incomplete; give each its fields with edit (--recommendation, --why, --now, "
              "--option or --step, --tradeoff) before you show it", file=sys.stderr)


def cmd_notes(args):
    path = ledger_path(args)
    entry = find(load(path), args.id, path)
    target = notes_path(path, entry["id"])
    if not target.exists():
        text = (f"# {entry['id']} notes: {one_line(entry['question'])}\n\nThe owner's page does not show this file. "
                "Keep here what the owner does not need in order to choose.\n\n## Evidence\n\n\n## Ruled out\n\n\n"
                "## What each answer sets in motion\n\n")
        write_atomically(target, text.encode("utf-8"), keep_previous=False, like=path)
    print(target)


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
    criteria = (entry["determination"] or {}).get("criteria")
    print(f"{entry['id']} vetoed" + (f"; work resting on {', '.join(criteria)} is invalid until checked again"
                                     if criteria else ""))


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
    if (args.options and args.no_options) or (args.blocks and args.no_blocks) or (args.after and args.no_after):
        raise Refusal("pass --option or --no-options, --block or --no-blocks, and --after or --no-after, not both "
                      "of a pair")
    refuse_card_flag(args, "edit")
    if args.steps and args.no_steps:
        raise Refusal("pass --step or --no-steps, not both")
    changes = {"question": args.question, "recommendation": args.recommendation, "why": args.why, "now": args.now,
               "example": args.example, "tradeoff": args.tradeoff, "ifWait": args.if_wait}
    changes["options"] = [] if args.no_options else args.options
    changes["steps"] = [] if args.no_steps else args.steps
    changes["blocks"] = [] if args.no_blocks else args.blocks
    changes["after"] = [] if args.no_after else (list(dict.fromkeys(args.after)) if args.after else None)
    changes = {key: value for key, value in changes.items() if value is not None}
    if not changes:
        raise Refusal(f"nothing to edit on {entry['id']}: pass one of --question, --recommendation, --why, --now, "
                      "--example, --tradeoff, --if-wait, --option, --no-options, --step, --no-steps, --block, "
                      "--no-blocks, --after or --no-after")
    if changes.get("blocks") and entry["kind"] == "decided":
        raise Refusal(f"{entry['id']} is a choice the agent made, which holds nothing up, so it takes no --block")
    reshown = any(entry[key] != value for key, value in changes.items() if key in SHOWN_FIELDS)
    was_legacy = entry["legacy"]
    entry.update(changes)
    found = after_problems(ledger, entry) if "after" in changes else []
    if found:
        more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
        raise Refusal(f"nothing was changed: {found[0]}{more}")
    if reshown:
        entry["legacy"] = False  # an edit to the card gives the entry its fields, so it is judged as any other
        found = entry_problems(entry)
        if found:
            more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
            first = (f"{entry['id']} was recorded before cards had fields, so an edit to its card passes every "
                     f"field; " if was_legacy else "")
            raise Refusal(f"nothing was changed: {first}{found[0]}{more}")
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


def address_from(text, what):
    """An address as given, without the spaces around it; a Refusal when it is empty or holds a space."""
    text = text.strip()
    if not text or re.search(r"\s", text):
        raise Refusal(f"{what} is one address with no spaces in it, such as https://example.test/page")
    return text


def cmd_publish_notes(args):
    path = ledger_path(args)
    ledger = load(path)
    if args.clear == (args.url is not None):
        raise Refusal("publish-notes needs the address where the owner can open the notes, or --clear to forget "
                      f"it, not both and not neither; an address holding {EACH} is one file per decision, and any "
                      "other is the one page render --notes writes")
    ledger["notesPublished"] = None if args.clear else address_from(args.url, "the address of the notes")
    save(path, ledger)
    print("notes published: " + (ledger["notesPublished"] or "none"))


def cmd_link(args):
    path = ledger_path(args)
    ledger = load(path)
    label = one_line(args.label)
    if args.remove == (args.url is not None):
        raise Refusal("link needs the address its label opens, or --remove to take the link off the page, not both "
                      "and not neither")
    at = next((n for n, link in enumerate(ledger["links"]) if link["label"].casefold() == label.casefold()), None)
    if args.remove:
        if at is None:
            have = ", ".join(link["label"] for link in ledger["links"]) or "none"
            raise Refusal(f"{path} holds no link labelled {label}; its links are: {have}")
        del ledger["links"][at]
    else:
        if not label or words(label) > LINK_WORDS:
            raise Refusal(f"a link's label is one to {LINK_WORDS} words that name what it opens, such as "
                          "\"Decisions 1 to 59, archive\"; the page holds decisions, so anything longer belongs in a "
                          "reply or a notes file")
        link = {"label": label, "url": address_from(args.url, "a link's address")}
        if at is not None:
            ledger["links"][at] = link
        elif len(ledger["links"]) >= LINKS_MOST:
            raise Refusal(f"the page carries at most {LINKS_MOST} links, and it has them; take one off with "
                          "link LABEL --remove first")
        else:
            ledger["links"].append(link)
    save(path, ledger)
    print("links: " + (", ".join(link["label"] for link in ledger["links"]) or "none"))


def cmd_render(args):
    path = ledger_path(args)
    ledger = load(path)
    address = ledger["notesPublished"]
    if args.notes:
        out = Path(args.out) if args.out else path.with_name(NOTES_PAGE_NAME)
        write_atomically(out, notes_page(ledger, path).encode("utf-8"), keep_previous=False, like=path)
        print(out)
        if address and EACH not in address:
            print(f"note: replace the whole content of {one_line(address)} with this file; that page is never "
                  "edited by hand", file=sys.stderr)
        elif not address:
            print("note: publish this file where the owner can open it and record its address with publish-notes "
                  "<URL>, so the decisions page links each decision's notes", file=sys.stderr)
        return
    out = Path(args.out) if args.out else path.with_name(RENDERED_NAME)
    write_atomically(out, render(ledger, path).encode("utf-8"), keep_previous=False, like=path)
    print(out)
    if ledger["published"]:  # said where the file is written, since that is when the page falls behind
        noted = sum(1 for entry in ledger["entries"] if notes_path(path, entry["id"]).is_file())
        unlinked = (f"; {noted} decision(s) have notes the page names by path only, which the owner cannot open: "
                    "publish them (render --notes writes them as one page) and record the address with "
                    "publish-notes" if noted and not address else "")
        print(f"note: replace the whole content of {one_line(ledger['published'])} with this file, or with "
              "tracking-projects' overview when that is the page published there; that page is never edited by "
              f"hand{unlinked}", file=sys.stderr)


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
    places = {item["id"]: item for item in ranked(ledger, path)}
    # The open asks come first, in priority order; the rest keep the order they were recorded in.
    entries.sort(key=lambda e: places[e["id"]]["rank"] if e["id"] in places else len(places) + 1)
    if args.json:
        print(json.dumps(entries, indent=2, ensure_ascii=False))
        return
    for e in entries:
        place = places.get(e["id"])
        priority = f" priority {place['rank']} of {place['of']};" if place and place["of"] > 1 else ""
        blocks = f" blocks {', '.join(one_line(b, NAME_WIDTH) for b in e['blocks'])};" if e["blocks"] else ""
        shown = "" if e["shown"] or e["status"] not in ACTIVE else " not yet shown;"
        print(f"{e['id']} {e['kind']} {e['status']};{priority}{blocks}{shown} {one_line(e['question'], 100)}")


def cmd_check(args):
    path = ledger_path(args)
    ledger = load(path)
    c = counts(ledger)
    print(f"ok: {path} holds {c['total']} entries, {c['open']} open" if path.exists() else f"ok: no ledger at {path}, "
          "so no decisions")
    legacy = [e["id"] for e in ledger["entries"] if e["status"] == "open" and e["legacy"]]
    if legacy:
        print(f"note: {', '.join(legacy)} {'was' if len(legacy) == 1 else 'were'} recorded before cards had fields; "
              "give each its fields with edit (--recommendation, --why, --now, --option or --step, --tradeoff), "
              "then show the new card")
    for entry in ledger["entries"]:  # a file edited by hand, as after a merge, can hold a card add would refuse
        found = entry_problems(entry) if entry["status"] in ACTIVE else []
        if found:
            more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
            print(f"note: {entry['id']} holds a card add would refuse: {found[0]}{more}; correct it with edit")
        found = after_problems(ledger, entry) if entry["status"] == "open" else []
        if found:  # as after an id was renumbered to repair a merge
            print(f"note: {entry['id']}: {found[0]}; correct it with edit --after or --no-after")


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
        p.add_argument("--recommendation", help=f"an ask: the option you recommend, spelled out, with its effect in "
                       f"one clause; at most {CAPS['recommendation']} words")
        p.add_argument("--why", help=f"an ask: what made this a question and who raised it. A decided entry: who "
                       f"chose and why. At most {CAPS['why']} words")
        p.add_argument("--now", help=f"where things stand today; at most {CAPS['now']} words")
        p.add_argument("--example", help=f"one real input traced through each option by its letter; at most "
                       f"{CAPS['example']} words")
        p.add_argument("--tradeoff", help=f"what the recommendation gives up and why that is acceptable; at most "
                       f"{CAPS['tradeoff']} words")
        p.add_argument("--option", "--options", dest="options", action="append",
                       help=f"one real alternative with its consequence, without a letter; repeat for each, at most "
                            f"{ITEM_CAPS['options'][0]}, each at most {ITEM_CAPS['options'][1]} words")
        p.add_argument("--step", "--steps", dest="steps", action="append",
                       help=f"for an action only the owner can take, one exact step; repeat for each, in order, at "
                            f"most {ITEM_CAPS['steps'][0]}, each at most {ITEM_CAPS['steps'][1]} words")
        p.add_argument("--if-wait", help=f"with --step: what happens if the owner waits; at most {CAPS['ifWait']} "
                       "words")
        p.add_argument("--card", help=argparse.SUPPRESS)
        p.add_argument("--card-file", help=argparse.SUPPRESS)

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
    p.add_argument("--question", required=True, help="an ask: the question, ending in a question mark and readable "
                   "on its own. A decided entry: the choice, as one sentence")
    p.add_argument("--block", "--blocks", dest="blocks", action="append",
                   help="what waits on the answer, stored exactly as given; a task of an orchestrated run is "
                        "<rootSlug>/<task>; repeat for each")
    p.add_argument("--after", action="append", metavar="ID",
                   help="an open ask the owner should answer before this one, because its answer may settle or "
                        "change this one; repeat for each")
    card_flags(p)
    p.add_argument("--level", help="the determination level that routed the choice: low, balanced or high")
    p.add_argument("--row", help="the row of the determination table that applied, as determination.py names it")
    p.add_argument("--policy-version", type=int, help="the version of the determination table that applied")
    p.add_argument("--criterion", dest="criteria", action="append", metavar="ID",
                   help="the stable id of an acceptance criterion the choice affects; repeat for each")
    p.add_argument("--evidence", action="append", metavar="TEXT",
                   help="what the routing rests on, such as why the choice can be undone; repeat for each")
    p = command("import", cmd_import)
    p.add_argument("--kind", choices=("ask", "decided"), default="ask", help="ask for a question the owner answered "
                   "or that was dropped; decided for a choice of the agent's that the owner vetoed")
    p.add_argument("--question", required=True, help=f"what was decided, as one sentence; at most "
                   f"{CAPS['question']} words")
    p.add_argument("--ruling", help="the owner's own words, stored exactly as given")
    p.add_argument("--ruling-file", help="read the owner's words from this file (- for standard input)")
    p.add_argument("--withdrawn", metavar="REASON", help="for an ask dropped unanswered: why, and what replaced it")
    p.add_argument("--at", help="required: when the owner ruled or the ask was dropped, with its offset, such as "
                   "2026-12-14T09:30:00-06:00")
    p.add_argument("--where", help="where the owner said it, such as a message or a link")
    p.add_argument("--id", help="the number the owner already knows the decision by, such as D19, when it is not "
                   "in the ledger; by default the next free id")
    p = command("card", cmd_card)
    p.add_argument("ids", nargs="*", metavar="ID")
    p.add_argument("--unshown", action="store_true", help="every open ask and standing choice not yet shown")
    p = command("notes", cmd_notes)
    p.add_argument("id")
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
    p.add_argument("--question", help=f"the question of an ask, or the choice of a decided entry; at most "
                   f"{CAPS['question']} words")
    p.add_argument("--no-options", action="store_true")
    p.add_argument("--no-steps", action="store_true")
    p.add_argument("--block", "--blocks", dest="blocks", action="append")
    p.add_argument("--no-blocks", action="store_true")
    p.add_argument("--after", action="append", metavar="ID",
                   help="an open ask the owner should answer before this one; replaces the whole list")
    p.add_argument("--no-after", action="store_true")
    card_flags(p)
    p = command("publish", cmd_publish)
    p.add_argument("url", nargs="?")
    p.add_argument("--clear", action="store_true")
    p = command("publish-notes", cmd_publish_notes)
    p.add_argument("url", nargs="?", help=f"where the owner can open the notes: with {EACH} in it, one file per "
                   f"decision; otherwise the one page render --notes writes")
    p.add_argument("--clear", action="store_true")
    p = command("link", cmd_link)
    p.add_argument("label", help=f"what the link opens, in at most {LINK_WORDS} words, such as an archive's name")
    p.add_argument("url", nargs="?")
    p.add_argument("--remove", action="store_true", help="take the link with this label off the page")
    p = command("render", cmd_render)
    p.add_argument("--notes", action="store_true", help=f"write every notes file as one page, {NOTES_PAGE_NAME}, "
                   "in place of the decisions page")
    p.add_argument("--out", help=f"write here instead of {RENDERED_NAME}, or {NOTES_PAGE_NAME}, beside the ledger")
    p = command("list", cmd_list)
    p.add_argument("--status", action="append", choices=STATUSES)
    p.add_argument("--unshown", action="store_true", help="only open asks and standing choices not yet shown")
    p.add_argument("--not-shown-in", metavar="WHERE", help="only open asks and standing choices whose last showing's "
                   "--where does not contain WHERE, such as this thread's id")
    p.add_argument("--json", action="store_true", help="print the full entries, every field included")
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
              "file with --ruling-file", file=sys.stderr)
        return 1
    except OSError as err:
        print("error: " + " ".join(f"{err.filename or ''} cannot be written or read ({err.strerror or err}); check "
                                   "the path and permissions, then repeat the command".split()), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
