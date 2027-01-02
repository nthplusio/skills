#!/usr/bin/env python3
"""Keep a ledger of the decisions an agent needs from its owner, and say how many are open in one line.

Usage:
  decisions.py new (--template choice|approval|action|direction|decided | --from ID) [--ledger PATH]
  decisions.py submit FILE [--at TIME] [DETERMINATION] [--ledger PATH]
    where DETERMINATION is --level LEVEL --row ROW --policy-version N [--criterion ID]... [--evidence TEXT]...
  decisions.py import FILE (--ruling TEXT | --ruling-file FILE | --withdrawn REASON) --at TIME
                   [--choice LETTER|other] [--holds SENTENCE] [--id ID] [--where TEXT] [--ledger PATH]
  decisions.py card (ID... | --unshown) [--ledger PATH]
  decisions.py notes ID [--ledger PATH]
  decisions.py shown (ID... | --all) --where TEXT [--at TIME] [--ledger PATH]
  decisions.py shown ID... --claim [--at TIME] [--ledger PATH]
  decisions.py refer ID --party TEXT --where TEXT [--ledger PATH]
  decisions.py answer ID --source owner --where TEXT (--ruling TEXT | --ruling-file FILE) [--choice LETTER|other]
                   [--holds SENTENCE] [--supersedes OLD]... [--supersedes-part OLD PART]... [--at TIME] [--ledger PATH]
  decisions.py answer ID --holds SENTENCE [--ledger PATH]
  decisions.py veto ID (--ruling TEXT | --ruling-file FILE) [--at TIME] [--where TEXT] [--ledger PATH]
  decisions.py withdraw ID --reason TEXT [--at TIME] [--ledger PATH]
  decisions.py consequence ID --kind work|referral|none --what TEXT [--task NAME]... [--party TEXT] [--next TEXT]
                   [--at TIME] [--ledger PATH]
  decisions.py update CID [--what TEXT] [--task NAME]... [--no-tasks] [--party TEXT] [--next TEXT] [--ledger PATH]
  decisions.py implemented CID --evidence TEXT [--at TIME] [--ledger PATH]
  decisions.py verified CID --evidence TEXT [--at TIME] [--ledger PATH]
  decisions.py resolve CID --outcome TEXT [--at TIME] [--ledger PATH]
  decisions.py drop CID --reason TEXT [--at TIME] [--ledger PATH]
  decisions.py supersede ID --by ID [--reason TEXT] [--drop-open] [--at TIME] [--ledger PATH]
  decisions.py obligations [--json] [--ledger PATH]
  decisions.py replace ID FILE [--at TIME] [DETERMINATION] [--ledger PATH]
  decisions.py edit ID FILE [DETERMINATION] [--ledger PATH]
  decisions.py edit ID [--block NAME]... [--no-blocks] [--after ID]... [--no-after] [--ledger PATH]
  decisions.py publication [--document | --file] [--check] [--ledger PATH]
  decisions.py publish (URL [--revision HASH] | --clear) [--ledger PATH]
  decisions.py publish-notes (URL | --clear) [--ledger PATH]
  decisions.py link LABEL (URL | --remove) [--ledger PATH]
  decisions.py render [--notes] [--out FILE] [--ledger PATH]
  decisions.py find (WORDS... | --tag TAG) [--all] [--max N | --full] [--ledger PATH]
  decisions.py show ID [--max N | --full] [--ledger PATH]
  decisions.py trace ID [--max N | --full] [--ledger PATH]
  decisions.py for-task RUN/TASK [--max N | --full] [--ledger PATH]
  decisions.py link-candidates ID [--max N | --full] [--ledger PATH]
  decisions.py list [--status STATUS]... [--unshown] [--not-shown-in WHERE] [--json] [--ledger PATH]
  decisions.py check [--docs PATH] [--ledger PATH]
  decisions.py renumber ID [--ledger PATH]
  decisions.py migrate [--merge FILE FILE] [--ledger PATH]
  decisions.py summary [--ledger PATH]

The ledger is one JSON file, described by ../assets/decisions.schema.json, which this script reads to check the
file every time it loads or saves it. With no --ledger it is .nthplusio-skills/decisions.json at the root of the
Git repository the command runs in; outside Git, or for a confidential boundary kept apart from the repository's,
pass the ledger's own path. A ledger that does not exist yet holds no decisions. A save writes a scratch file, keeps
the previous file as <ledger>.bak and replaces. `migrate`, and no other command, moves a ledger to schemaVersion 8:
the file then holds only the page's settings, and each entry is a record of its own, decisions/<id>.json beside its
notes file. Every command reads and writes either layout. A save then writes only the records that changed, and keeps
no .bak: Git holds them. A new decision takes its number by creating its record, so two branches that each add one
conflict on that file, and `renumber` gives a record the number of its file name. No file it writes is more open than the ledger: chmod the ledger
once, and its backup, notes and rendered pages keep the same permissions.

An entry is an `ask` (open, answered, withdrawn or superseded) or a `decided` choice (standing, vetoed or
superseded). Ids are D1, D2 and so on, and are never reused.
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

A decision is written on a form. `new --template NAME` prints one with a hint in each field: `choice` between two or
more options, `approval` between two or more that need no `then`, `action` for steps only the owner can take, `direction` for what the owner
said unprompted, which is recorded as answered, and `decided` for a choice made without asking. `submit FILE` checks
the whole form, names every fault in one refusal and saves nothing on a fault. An option holds its `text`, `then`, what
happens if the owner picks it, and on at most one of them `recommended`, with `because` and `gives_up`; a form that flags
none gives `no_recommendation`. An option can carry a `grant`: the guarded `action` it allows, on what `target`, and
perhaps `until` when. Its text names the target, and the card prints the grant after it, so the owner's letter can give
that permission. No text names an option by its letter. `new --from ID` prints the form that holds a
decision's card; `edit ID FILE` puts it back in place of an unseen card, and `replace ID FILE` gives a shown one
the next id. A new ledger starts at version 8, whatever command first saves it. A version 8 record keeps the form as it was filled, and prints the recommendation from the flagged option's
text and because; `tags`, `supersedes_part` and an option's `in_example` or `grant` need one. A version 7 ledger stores each option
as its text followed by its then, and the recommendation as that option's letter and text, then its because. On a
version 8 ledger, words that only pick one option, such as "D4b", store it and `holds`, its text. `answer` refuses any
other words until --choice gives the letter read in them, or other. Such an answer, in the owner's own words, and a
direction are To confirm: the words are kept as given, and nothing is in force until `shown ID --where` records that the owner saw the sentence `holds`, which --holds writes. A veto of
that sentence waits for another one.

An entry holds only what the owner reads in order to decide, as fields: the question, the recommendation, why it
is asked, where things stand now, an optional example, the options (or the steps of an action only the owner can
take, with what happens if they wait) and the tradeoff. A choice made without asking holds the choice and why.
`card` prints the card built from those fields, the same way every time; show the owner that text. A card holds up
to 26 options, lettered (a) to (z). On a card with options the recommendation is built from one of them, so the two
cannot disagree: it is that option's letter and text, then its because. `submit`, `edit` and `replace` refuse a field
over its word cap and a card over the whole card's cap, which grows by 30 words for each option beyond the fourth,
and one refusal names every fault. Everything
else about a decision, such as evidence, what was ruled out and what each answer sets in motion, goes in its notes
file, decisions/<id>.md beside decisions.json, which `notes ID` creates and names. The card names that file in one
line; the rendered page links it and never prints it.

A ruling is the owner's words and nothing else. What the ruling set in motion is recorded apart from it, as the
entry's `consequences`, each with an id such as D4.1: approved `work` linked to the tasks that carry it
(`<rootSlug>/<task>`, a ticket or a pull request), a `referral` to a party outside the owner and the run with who
is responsible and the next action, or `none` when the ruling needs no follow-up. Work moves open, implemented
(evidence of the change), verified (evidence of a check that is not the change); a referral moves open, resolved
(the outcome). Either can be dropped. An answered ask stays answered while its referral is unresolved, so the owner
counts never include a follow-up, and `obligations` and the summary line show what is still owed. A later ruling
supersedes a decision in force with `supersede`, or with `answer --supersedes` in the same save as the ruling,
never by editing it. `answer --supersedes-part OLD PART` records that a ruling replaces only a named part of OLD,
which stays in force; the link is kept on the later decision. An answered ask that held tasks up and
records no consequence is flagged as missing its action link; a ruling recorded before follow-ups were tracked is not.

`summary` prints the one line an agent puts in a reply:
  Decisions: 3 open, 1 blocking (D2 blocks final-check); 4 decided without you, 1 not yet shown. Details: <URL or path>
and, with nothing open, `Decisions: none open; 4 decided without you, 1 not yet shown. Details: <URL or path>`.
It is `Decisions: none open.` alone only when nothing is open, no choice stands, no follow-up is owed and nothing is to confirm. Open
follow-ups, when there are any, follow "not yet shown": `; 2 follow-ups open (1 awaiting proof), 1 missing a task link`.
Once shown, only `blocks` and `after` can change. `replace` gives a revised open ask the next id and prints it.
Show that card before recording an answer. For a standing choice, use `supersede` with a later ruling. `shown` needs
--where, the place the owner saw the cards. `list --not-shown-in WHERE` keeps the open asks and
standing choices whose last showing's `where` does not contain WHERE, such as the id of a new thread, though the
card may have been shown in another one; a card last shown on the page that is still the published address is
not kept, since that page is the owner's document in every thread. `answer` refuses an ask whose current
card is not recorded as shown: the owner would be ruling on a card they did not see.

`shown --claim` fixes a card's wording just before it is sent, so nobody sends it twice. It proves no delivery: a
claimed card still counts as not yet shown, and `answer` refuses it until `shown --where` records where it arrived.
While the run that claimed it is open, `shown --where` refuses it too: only that run's `reconcile-card` can confirm it.

`render` writes the owner's page: each open ask's card in priority order, one line per standing choice, and one
table row per ruling. The page published for the owner is that file and nothing else: it is replaced whole after each change and
never edited, and its last line says so; with an address published, `render` names it in one `note:` line on
stderr. The page names a decision's notes by a link only when the ledger says where notes are published
(`publish-notes`): an address holding {id} is one file per decision, and any other is the one page `render --notes`
writes from every notes file. Without it the page gives the file's path as text, since a link to a file opens
nothing on a published page. `link` puts a named link, such as an archive of older decisions, at the top of the
page. `import` records a decision closed before the ledger held it, such as one
on a page kept by hand, with --id when the owner already knows it by a number. It takes a filled form, checked as
submit checks it, with its ruling or withdrawal and date in the same save. A ledger of schemaVersion 6, from before ask replacement, 5, from before either `determination` or `consequences` and
`supersededBy`, 4, from before all three, 3, from before `after`, or 2, from before links and a notes address, is
read and rewritten on the first save.
A ledger written before cards had fields (schemaVersion 1) is still read. Its entries are marked `legacy`,
and the first save rewrites the file in today's shape and moves each earlier card, as the owner saw it, into that
entry's notes file. `check` names the open legacy asks; give each its fields on the form `new --from ID` prints,
with `edit` if unseen, otherwise `replace`.

To look something up, use a lookup, not `list`, which prints every entry. Each prints at most 4,000 characters unless
--max or --full asks for more, and its last line says what it left out. `find` lists the decisions in force that
hold any of the words, or the tag, one line each: id, question and what holds. Those holding more of the words come
first, then those that hold them in the question, the answer or a tag, then the newest; --all adds the open,
to-confirm, closed and superseded ones. `show` prints a decision's ruling, links and card, and with --full its
notes file. `trace` prints what superseded it, whole or in part, and what it superseded. `for-task` prints what
blocks the task, what the run's plan.json lists and the decisions in force sharing a tag with those.
`link-candidates` prints what ID cites and the three closest by words, of the decisions that can still be
superseded.

`check --docs` reads the Markdown at or under PATH for decision ids, D4 or the pick D4b and not the follow-up D4.1,
and prints file, line and what replaced each superseded one. It exits 1 when one was superseded whole; a part is only
listed. A line that also names the replacement is history. Rendered pages, notes files and runs' records are skipped.
`answer --supersedes` and `supersede` print what still cites the old decision in the ledger's repository.

Another script imports the functions citation_reader, link_candidates, load, details, stored, split, in_records, ledger_files, record_path, entry_from, record_problems, delivered, claimed, counts, summary_line, open_asks, ranked, invalidated, follow_ups,
default_path, card_lines, recommendation_start, notes_path, shown_from_root, notes_shown, linked, one_line, render and Refusal. Importing this file does nothing else. A refusal prints one line starting `error: ` on stderr, says
what to do next and exits 1. Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import importlib.util
import json
import math
import os
import re
import shlex
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "assets" / "decisions.schema.json"
SCHEMA_VERSION = 7
OLDER_VERSIONS = (1, 2, 3, 4, 5, 6)  # shapes this script still reads; the first save rewrites one as SCHEMA_VERSION
RECORDS_VERSION = 8  # the same ledger in more files: the page's settings at its path, each entry in its own record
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
CLAIMED = "Claimed for delivery; no receipt yet"  # the `shown.where` of a claimed card; no other file repeats it
ACTIVE = ("open", "standing")  # the statuses that still wait on the owner or may still be vetoed
STATUSES = ("open", "answered", "withdrawn", "standing", "vetoed", "superseded")
TEXT_FIELDS = ("question", "recommendation", "why", "now", "example", "tradeoff", "ifWait")
LIST_FIELDS = ("options", "steps")
# These fields are fixed once the owner has seen the card.
SHOWN_FIELDS = TEXT_FIELDS + LIST_FIELDS
# What a form calls each field of a card that the entry names otherwise, or builds.
FIELD_NAMES = {"ifWait": "if_wait", "recommendation": "the recommendation", "tradeoff": "gives_up"}
# The most words each field of a card holds. A card is read in a minute; what the owner does not need in order to
# choose goes in the entry's notes file.
CAPS = {"question": 30, "recommendation": 35, "why": 40, "now": 40, "example": 60, "tradeoff": 40, "ifWait": 40}
REASON_CAP = 25  # words in the because on a recommended option, whose own words the option's cap already holds
ITEM_CAPS = {"options": (26, 30), "steps": (5, 40)}  # how many, and the most words in each
CARD_CAP, CARD_CAP_WITH_EXAMPLE = 170, 210
OPTIONS_IN_CAP = 4  # the whole card's cap holds this many options; each one more raises it by an option's words
NO_RECOMMENDATION = "None."  # opens the recommendation of a card whose options nobody can recommend among
EARLIER_CARD = "## Card as first shown"  # the heading a notes file keeps a version 1 card under
# The last line of the rendered page. The page is never edited: it is written again from the ledger.
PAGE_NOTE = ("_Rendered from the decisions ledger and replaced whole after each change. An edit made on this page "
             "is lost._")
NOTES_PAGE_NOTE = ("_Rendered from the notes file of each decision and replaced whole after each change. An edit made "
                   "on this page is lost._")
TEMPLATE_LINE = "The owner's page does not show this file."  # opens a notes file; the notes page leaves it out
LETTERED = re.compile(r"^\(([a-z])\)\s*(?=\S)")
# The forms a decision is written on: for each template, the fields its form has and those it cannot go without.
ASK_FIELDS = ("question", "why", "now", "example")
LINK_FIELDS = ("blocks", "after", "supersedes", "supersedes_part")
FORMS = {
    "choice": (*ASK_FIELDS, "options", "no_recommendation", *LINK_FIELDS),
    "approval": (*ASK_FIELDS, "options", "no_recommendation", *LINK_FIELDS),
    "action": (*ASK_FIELDS, "steps", "if_wait", "recommended", "no_recommendation", *LINK_FIELDS),
    "direction": ("words", "where", "at", "holds", "supersedes", "supersedes_part"),
    "decided": ("decided", "by", "why", "undo"),
}
NEEDED = {"choice": ("question", "why", "now", "options"), "approval": ("question", "why", "now", "options"),
          "action": ("question", "why", "now", "steps", "if_wait"), "direction": ("words", "where", "holds"),
          "decided": ("decided", "by", "why", "undo")}
RECORDS_ONLY = ("tags", "supersedes_part", "in_example", "grant")  # what a version 7 ledger has no place for
PART_CAP = 12  # words that name the part of a decision a later one replaces
HOLDS_CAP = 40  # words in the sentence --holds gives for an answer in the owner's own words
# Where a second sentence starts: an end mark, then more text. The abbreviations end no sentence.
SECOND_SENTENCE = re.compile(r"(?<!\be\.g)(?<!\bi\.e)(?<!\bvs)(?<!\betc)[.!?][\"'”’)\]]*\s+\S|[。！？]\s*\S")
# What an unfilled field of a form holds. submit reads one left as it was as not given.
HINTS = {
    "tags": "<optional: a word others would look this up by>",
    "question": f"<the question, readable on its own and ending in a question mark; at most {CAPS['question']} words>",
    "why": f"<what made this a question and who raised it; at most {CAPS['why']} words>",
    "now": f"<where things stand today; at most {CAPS['now']} words>",
    "example": f"<optional: one real input the options treat differently; at most {CAPS['example']} words>",
    "text": f"<what the owner would pick, as one sentence; with then, at most {ITEM_CAPS['options'][1]} words>",
    "then": "<what happens if they pick it>",
    "in_example": "<optional: what it does to the example>",
    "grant": {"action": "<optional: the guarded action this option allows, such as push>",
              "target": "<what it allows that on, spelled as in text>",
              "until": "<optional: when that ends, with its offset>"},
    "because": f"<on the option you recommend and no other: why, in one sentence of at most {REASON_CAP} words>",
    "gives_up": f"<optional: what that costs and why it is acceptable; at most {CAPS['tradeoff']} words>",
    "no_recommendation": "<only when you flag no option: why you cannot recommend one>",
    "steps": f"<one exact step, saying where to do it; at most {ITEM_CAPS['steps'][1]} words>",
    "if_wait": f"<what happens if the owner waits; at most {CAPS['ifWait']} words>",
    "blocks": "<optional: work that waits on the answer; <rootSlug>/<task> for a task of a run>",
    "after": "<optional: the id of an open ask to answer first>",
    "supersedes": "<optional: the id of a decision this replaces once ruled on>",
    "id": "<optional: the id of a decision this replaces only in part>",
    "part": "<that part, in a few words>",
    "words": "<the owner's own words, unchanged>",
    "where": "<a link to the owner's message>",
    "at": "<optional: when they said it, with its offset; now when left out>",
    "holds": f"<what is now true, as one sentence; at most {CAPS['question']} words>",
    "decided": f"<the choice, as one sentence; at most {CAPS['question']} words>",
    "by": "<who made it>",
    "undo": "<how to undo it>",
}
DECIDED_WHY = f"<why; at most {CAPS['why']} words with by and undo>"
HOLD_HINTS = {"text": "<the option to hold, such as Hold.>", "then": HINTS["then"], "in_example": HINTS["in_example"]}
# An option named by its letter, as (b), option b or D4b.
LETTER_NAMED = re.compile(r"(?<!\w)\((?P<alone>[a-zA-Z])\)|\b[Oo]ption (?P<told>[b-zA-HJ-Z]|a(?=[.,;:?!]|$))\b"
                          r"|(?<!\w)D[1-9][0-9]*[a-z]\b")
# What a ruling set in motion, kept apart from the ruling. A consequence id is its decision's id and a number.
CONSEQUENCE_KINDS = ("work", "referral", "none")
OPEN_STATES = ("open", "implemented")  # a consequence in one of these is still owed
CONSEQUENCE_ID = re.compile(r"^(D[1-9][0-9]*)\.([1-9][0-9]*)$")
CONSEQUENCE_CAPS = {"what": 30, "party": 12, "next": 30, "evidence": 60, "outcome": 40, "reason": 40}
CONSEQUENCE_FLAGS = {"what": "--what", "party": "--party", "next": "--next", "evidence": "--evidence",
                     "outcome": "--outcome", "reason": "--reason"}
STOCK_EVIDENCE = {"done", "works", "working", "worked", "ok", "okay", "yes", "tested", "verified", "implemented",
                  "fixed", "checked", "complete", "completed", "fine", "good", "great", "pass", "passes", "passed",
                  "n/a", "none", "all", "and", "it", "is", "the", "now"}  # claims and filler, not evidence
STAGES = {"to-do": "work to do", "awaiting-proof": "implemented, awaiting proof", "referred": "with an outside party"}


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


def routing_problem(policy):
    """Why the lead may not hold a choice routed like this, or None. The schema cannot state it."""
    if not policy or policy["actor"] != "lead":
        return None
    allowed = {"low": {"difficult-method"}, "balanced": {"difficult-method", "minor-one"},
               "high": {"difficult-method", "minor-one", "minor-several", "material-one"}}
    if policy["row"] not in allowed[policy["level"]] or policy["policyVersion"] != 1:
        return "this choice requires the owner"
    if policy["row"] != "difficult-method" and not policy["evidence"]:
        return "reversibility needs evidence"


def ledger_problems(ledger):
    """What makes a ledger one this script did not write, each as `field message`, the field being a path such
    as entries[2].status. The schema states the shape; the two rules it cannot state are checked here."""
    found = problems(ledger, schema())
    if not found:
        seen, top = set(), 0
        for index, entry in enumerate(ledger["entries"]):
            if why := routing_problem(entry["determination"]):
                found.append((("entries", index, "determination"), why))
            if entry["id"] in seen:
                found.append((("entries", index, "id"), f"repeats {entry['id']}"))
            seen.add(entry["id"])
            top = max(top, int(entry["id"][1:]))
        found += structure_problems(ledger)
        if ledger["nextId"] <= top:
            found.append((("nextId",), f"is {ledger['nextId']}, but D{top} is in use; it must be above every id, "
                                       "so no id is used twice"))
    first = {}  # one fault per path: a value that breaks two rules is named once, by the first
    for path, message in found:
        first.setdefault(path, message)
    return [f"{dotted(path) or 'the file'} {message}" for path, message in first.items()]


ALLOWED_STATES = {"work": ("open", "implemented", "verified", "dropped"), "referral": ("open", "resolved", "dropped"),
                  "none": ("resolved", "dropped")}


def message_reference(value):
    text = one_line(value or "").casefold()
    numbered = re.fullmatch(r"(?:owner )?(?:message|reply)[ #:-]+0*(\d+)", text)
    if numbered:
        return numbered[1]
    if re.fullmatch(r"https?://\S+|message-id:\S+", text):
        return text.rstrip("/")
    return None


def ruled(entry):
    """Whether a ruling or a standing choice is recorded and not replaced, confirmed or not."""
    return entry["status"] in ("answered", "standing") and not entry.get("supersededBy")


def to_confirm(entry):
    """Whether the owner answered in their own words and has not yet seen the sentence that says what now holds."""
    return ruled(entry) and bool(entry.get("reading")) and not entry["reading"]["shown"]


def in_force(entry):
    """Whose decision work may rest on: the owner's "ruling", the lead's standing "choice", or None."""
    if not ruled(entry) or to_confirm(entry):
        return None
    return {"answered": "ruling", "standing": "choice"}[entry["status"]]


def claimed(entry):
    """Whether the card is held for sending and nothing yet confirms that it arrived."""
    return bool(entry.get("shown")) and entry["shown"]["where"] == CLAIMED


def delivered(entry):
    """Whether the card was put in front of the owner. A claim fixes its wording, but proves no delivery."""
    return bool(entry.get("shown")) and not claimed(entry)


def unconfirmed(ident):
    """What to do about a claimed card. The recorder that claimed it holds the matching private record."""
    return (f"{ident} is claimed for sending and its delivery is unconfirmed. While the run that claimed it is open, use "
            "its reconcile-card. Otherwise look where the card was meant to go: if it is there, record that place with "
            f"shown {ident} --where; if it is not, send what card {ident} prints, then record where")


def open_claim(path, ident):
    """The claim that a run still open holds on this card, from the lead records beside the ledger's directory, or
    None. A record that cannot be read holds nothing here, as a run that is gone holds nothing."""
    runs = Path(path).resolve().parent.parent / RUNS_DIR
    for file in sorted(runs.glob("leads/*.json")):
        try:
            lead = json.loads(file.read_text(encoding="utf-8"))
            if lead["status"] != "active":
                continue
            for claim in lead.get("presentations", []):
                if claim["decision"] == ident and claim["state"] == "claimed" and (runs / claim["run"]).is_dir():
                    goal = json.loads((runs / "goals" / f"{claim['goal']}.json").read_text(encoding="utf-8"))
                    if goal["status"] == "open":
                        return claim
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return None


def replaced_ask(entry):
    return entry["kind"] == "ask" and entry["status"] == "superseded"


def close_replaced(ledger, old, new):
    """Close the ask old as replaced by new, and move the open asks waiting on it to the new number."""
    old.update(status="superseded", supersededBy={"by": new["id"], "at": new["added"], "reason": "Revised ask"})
    for other in ledger["entries"]:
        if other["status"] == "open" and old["id"] in other["after"]:
            other["after"] = [new["id"] if ident == old["id"] else ident for ident in other["after"]]


def finish_replacements(ledger):
    """Complete each replace whose save wrote the new ask's record and stopped before the old one's. The new ask
    holds all that the rest of the save would have written. Returns whether there was one."""
    known, found = {entry["id"]: entry for entry in ledger["entries"]}, False
    for entry in ledger["entries"]:
        old = known.get(entry.get("replaces"))
        if old and old["kind"] == "ask" and old["status"] == "open":
            close_replaced(ledger, old, entry)
            found = True
    return found


def finish_supersessions(ledger, path):
    """Complete each ruling whose save wrote its own record and stopped before the record of a decision it
    supersedes. A list that leaves out a decision its ruling did close is left alone: renumber can leave a record
    naming the number that moved."""
    closed = {}
    for entry in ledger["entries"]:
        if entry["supersededBy"]:
            closed.setdefault(entry["supersededBy"]["by"], set()).add(entry["id"])
    for later in ledger["entries"]:
        listed = ledger.details.get(later["id"], {}).get("supersedes", [])
        if later["ruling"] and closed.get(later["id"], set()) <= set(listed):
            for ident in listed:
                try:
                    superseding(ledger, path, ident, later, later["ruling"]["at"])
                except Refusal:  # already closed, or not one this ruling may close
                    pass


def structure_problems(ledger):
    """The rules about follow-ups and supersession that the schema cannot state, as (path, message) pairs, for a
    ledger that fits the schema: a consequence id belongs to its entry and is used once, a kind reaches only the
    states it can, a referral names its party and next action, and a superseding ruling is another entry."""
    found, known = [], {entry["id"]: entry for entry in ledger["entries"]}
    for index, entry in enumerate(ledger["entries"]):
        if reading := entry.get("reading"):
            if entry["status"] != "answered":
                found.append((("entries", index, "reading"), "goes only with an answered decision"))
            elif reading["shown"] and not reading["holds"]:
                found.append((("entries", index, "reading", "holds"), "is empty, and the owner was shown it"))
        advice = entry.get("consultation")
        if advice and entry["ruling"]:
            source = one_line(entry["ruling"]["where"] or "").casefold()
            party = one_line(advice["party"]).casefold()
            citation = message_reference(source)
            if not citation or citation == message_reference(advice["where"]) or re.search(
                    rf"(?<!\w){re.escape(party)}(?!\w)", source):
                found.append((("entries", index, "ruling", "where"),
                              "must cite a separate owner message by permalink, message number or message-id:<id>, "
                              "not the consultation or consulted party"))
        seen = set()
        for at, item in enumerate(entry["consequences"] or []):
            path = ("entries", index, "consequences", at)
            if item["id"].partition(".")[0] != entry["id"]:
                found.append((path + ("id",), f"is {item['id']}, which belongs to {item['id'].partition('.')[0]}, not "
                                              f"{entry['id']}; a follow-up is renumbered with its entry"))
            if item["id"] in seen:
                found.append((path + ("id",), f"repeats {item['id']}"))
            seen.add(item["id"])
            if item["state"] not in ALLOWED_STATES[item["kind"]]:
                found.append((path + ("state",), f"is {item['state']}, which a {item['kind']} follow-up never reaches"))
            if item["kind"] == "referral" and not (item["party"].strip() and item["next"].strip()):
                found.append((path, "is a referral, which names the responsible party and the next action"))
        by = (entry["supersededBy"] or {}).get("by")
        if by is not None and (by not in known or by == entry["id"]):
            found.append((("entries", index, "supersededBy", "by"), f"names {by}, which is not another entry in the ledger"))
        elif replaced_ask(entry):
            if int(by[1:]) <= int(entry["id"][1:]) or known[by].get("replaces") != entry["id"]:
                found.append((("entries", index, "supersededBy", "by"), "must name a higher numbered ask that links back"))
        elif by and replaced_ask(known[by]):
            found.append((("entries", index, "supersededBy", "by"), f"names {by}, an ask with no ruling"))
        if "replaces" in entry:
            old = known.get(entry["replaces"])
            if entry["kind"] != "ask" or not old or not replaced_ask(old) or old["supersededBy"]["by"] != entry["id"]:
                found.append((("entries", index, "replaces"), "must link two asks in both directions"))
    return found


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


class Ledger(dict):
    """A ledger read from a settings file and one record per decision: a dict like the one a single file gives,
    that also keeps what each file held, so a save writes only the files whose content changed."""

    def __init__(self, ledger, settings, held):
        super().__init__(ledger)
        self.settings, self.held = settings, held
        self.details = {ident: detail_from(record) for ident, record in held.items()}


class Option(str):
    """An option of a version 8 card: the one string every caller reads, its text followed by its then, that also
    keeps the parts it was built from."""

    parts = {}


def option_from(parts):
    """An option object as the string a version 7 ledger holds."""
    text, then = parts["text"], parts.get("then")
    said = f"{sentence(text)} {one_line(then)}" if then else text
    if grant := parts.get("grant"):  # printed, so the owner reads exactly what the letter gives
        said = (f"{sentence(said)} Allows {grant['action']} on `{grant['target']}` until "
                f"{grant.get('until', 'you revoke it')}.")
    option = Option(said)
    option.parts = {key: value for key, value in parts.items() if key != "recommended"}
    return option


def details(ledger, ident):
    """What a version 8 record says of a decision that its entry has no field for: `template`, `tags`, `options`
    (each with `text`, `then` and `in_example` where it has them), `supersedes`, `supersedes_part` (each an `id` and
    a `part`), `choice`, the position of the option the owner chose or None, and `holds`, what is true now or None.
    In a version 7 ledger each is empty or None, and an option is only its text."""
    entry = next(e for e in ledger["entries"] if e["id"] == ident)
    known = getattr(ledger, "details", {}).get(ident, {})
    if "reading" in entry:  # the entry's own sentence is the current one
        known = {**known, "holds": entry["reading"]["holds"] or None}
    return {"template": None, "tags": [], "supersedes": [], "supersedes_part": [], "choice": None, "holds": None,
            **{key: value for key, value in known.items() if key not in ("decided", "because")},
            "options": [getattr(option, "parts", None) or {"text": option} for option in entry["options"]]}


RECORD_NAME = re.compile(r"^(D[1-9][0-9]*)\.json$")
LAYOUT_FIELDS = ("nextIdFloor", "order")  # of a version 8 settings file: what the records' names alone cannot say


def number(ident):
    return int(ident[1:])


def record_path(path, ident):
    """The record of one decision in a version 8 ledger, beside its notes file: decisions/<id>.json."""
    return notes_path(path, ident).with_suffix(".json")


def record_paths(path):
    """{id: file} for each record beside the ledger, by the number in the file's name."""
    folder = record_path(path, "D1").parent
    names = [RECORD_NAME.match(name) for name in (os.listdir(folder) if folder.is_dir() else [])]
    return {found[1]: folder / found[0] for found in sorted(filter(None, names), key=lambda m: number(m[1]))}


def traced(example, options):
    """A card's example, then what each option does to it, by the option's letter."""
    each = [f"({letter(index)}) {sentence(option.parts['in_example'])}" for index, option in enumerate(options)
            if getattr(option, "parts", {}).get("in_example")]
    return " ".join([sentence(example), *each]) if each else example


def decided_why(ask):
    """The one line a standing choice gives as its why: who chose, why, and how to undo it."""
    return " ".join([*([f"Decided by {sentence(ask['by'])}"] if ask.get("by") else []), ask.get("why", ""),
                     *([f"To undo: {sentence(ask['undo'])}"] if ask.get("undo") else [])])


# A recommendation written before it was built from an option, such as "(b) Ship now", "b. Ship" or "Option b, since".
NAMES_OPTION = re.compile(r"(?:option\s+)?\(([a-z])\)[.:,]?\s*|(?:option\s+)?([a-z])(?:[.:,)](?:\s+|$)|$)|option\s+([a-z])\b\s*",
                          re.I)


def flagged(recommendation, options):
    """(the position of the option a recommendation is for, the reason after it), or None when it names none."""
    for index, option in enumerate(options):
        if recommendation.startswith(start := recommendation_start(index, option) + " "):
            return index, recommendation[len(start):]
    found = NAMES_OPTION.match(recommendation)
    index = ord(next(filter(None, found.groups())).lower()) - ord("a") if found else len(options)
    return (index, recommendation[found.end():]) if index < len(options) else None


def as_sentence(reason):
    """The reason as it follows the flagged option's sentence: it starts with a capital and ends with an end mark.
    A first word spelled with an inner capital, a digit or a dot keeps its spelling."""
    text = reason.strip()
    if not text:
        return text
    if re.fullmatch(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", first := text.split()[0].rstrip(",;:.!?")) and first.islower():
        text = text[0].upper() + text[1:]
    return text if re.search(r"[.!?。！？][\"'”’)\]]*$", text) else text.rstrip(",;:") + "."


def recommendation_of(ask, options):
    """The recommendation a card prints: the flagged option's text and why, or why none is flagged."""
    if "no_recommendation" in ask:
        return f"{NO_RECOMMENDATION} {ask['no_recommendation']}"
    for index, part in enumerate(ask.get("options", [])):
        if flag := part.get("recommended"):
            return f"{recommendation_start(index, options[index])} {as_sentence(flag['because'])}".rstrip()
    return ask.get("recommended", {}).get("because", "")


ASKED = ("question", "why", "now", "example", "options", "steps", "if_wait", "blocks", "after")  # what an entry also holds
IN_ENTRY = {"if_wait": "ifWait"}  # the one name that differs


def entry_from(record):
    """The entry a version 7 ledger would hold for a version 8 record, which every caller reads."""
    ask, ruling = record["ask"], record["ruling"]
    options = [option_from(part) for part in ask.get("options", [])]
    # A direction is named by its sentence; after a veto it has none, so its words name it.
    spoken = " ".join(ruling["words"].split()) if ruling and "reading" in record else ""
    flag = next((part["recommended"] for part in ask.get("options", []) if "recommended" in part),
                ask.get("recommended", {}))
    entry = {"id": record["id"], "kind": record["kind"],
             "question": ask.get("question") or ask.get("decided") or record.get("holds") or spoken,
             "recommendation": ask.get("recommendation_as_written", recommendation_of(ask, options)),
             "why": decided_why(ask) if "decided" in ask else ask.get("why", ""), "now": ask.get("now", ""),
             "example": traced(ask.get("example", ""), options), "options": options, "steps": ask.get("steps", []),
             "ifWait": ask.get("if_wait", ""), "tradeoff": flag.get("gives_up", ask.get("tradeoff", "")),
             "blocks": ask.get("blocks", []), "after": ask.get("after", []),
             "determination": record.get("determination"), "consequences": record["consequences"],
             "supersededBy": record.get("supersededBy"), "legacy": record.get("legacy", False),
             "status": record["status"],
             "ruling": ruling and {"text": ruling["words"], "at": ruling["at"], "where": ruling["where"]},
             "withdrawn": record.get("withdrawn"), "shown": record["shown"], "added": record["added"]}
    if "reading" in record:
        entry["reading"] = {"holds": record.get("holds", ""), **record["reading"]}
    return {**entry, **{key: record[key] for key in ("replaces", "consultation") if key in record}}


def detail_from(record):
    """What a version 8 record holds that entry_from() has no field for."""
    ask = record["ask"]
    detail = {"template": record["template"], "tags": record["tags"], "supersedes": ask.get("supersedes", []),
              "supersedes_part": ask.get("supersedes_part", []), "choice": (record["ruling"] or {}).get("choice"),
              "holds": record.get("holds")}
    for option in ask.get("options", []):
        reason = option.get("recommended", {}).get("because", "")
        if as_sentence(reason) != reason:  # the card prints it otherwise, so the form's words are kept here
            detail["because"] = reason
    return {**detail, "decided": ask} if "decided" in ask else detail


def record_from(entry, detail):
    """The version 8 record of an entry: entry_from() and detail_from() give both back unchanged."""
    ask, options = {}, [dict(getattr(option, "parts", None) or {"text": option}) for option in entry["options"]]
    if entry["kind"] == "decided":
        ask = detail.get("decided", {})
        if decided_why(ask) != entry["why"] or ask.get("decided") != entry["question"]:
            ask = {"decided": entry["question"], "why": entry["why"]}
            for name in ("now", "example", "if_wait", "tradeoff", "after"):  # as one from version 1 can hold
                if entry[IN_ENTRY.get(name, name)]:
                    ask[name] = entry[IN_ENTRY.get(name, name)]
            if entry["recommendation"]:
                ask["recommendation_as_written"] = entry["recommendation"]
    elif detail.get("template") != "direction":
        ask = {name: entry[IN_ENTRY.get(name, name)] for name in ASKED}
        added = traced(".", entry["options"])[1:]  # what traced() put after the example
        if added and entry["example"].endswith(added):
            ask["example"] = entry["example"][:-len(added)]
        ask["options"], said, gives_up = options, entry["recommendation"], entry["tradeoff"]
        if not entry["options"]:
            named = None if said.startswith(NO_RECOMMENDATION + " ") or not said else (None, said)
        else:
            named = flagged(said, entry["options"])
        if named:
            given = detail.get("because")
            because = given if given and as_sentence(given) == named[1] else named[1]
            flag = {"because": because, **({"gives_up": gives_up} if gives_up else {})}
            (ask if named[0] is None else options[named[0]])["recommended"] = flag
        else:
            ask["tradeoff"] = gives_up
            # Only an entry that had none says so; other words that flag no option are kept as written, below.
            if said.startswith(NO_RECOMMENDATION + " ") and (reason := said[len(NO_RECOMMENDATION) + 1:]):
                ask["no_recommendation"] = reason
        if said != recommendation_of(ask, entry["options"]):
            ask["recommendation_as_written"] = said
        ask = {key: value for key, value in ask.items() if value or key in ("question", "why", "now", "blocks", "after")}
    if entry["kind"] == "ask":
        ask.update(supersedes=detail.get("supersedes", []), supersedes_part=detail.get("supersedes_part", []))
    ruling = entry["ruling"] and {"words": entry["ruling"]["text"], "where": entry["ruling"]["where"],
                                  "at": entry["ruling"]["at"]}
    if ruling and detail.get("choice") is not None:
        ruling = {"choice": detail["choice"], **ruling}
    reading = entry.get("reading")
    holds = reading["holds"] if reading else detail.get("holds")
    return {"id": entry["id"], "kind": entry["kind"], "template": detail.get("template"),
            "tags": detail.get("tags", []), "status": entry["status"], "ask": ask,
            **{key: entry[key] for key in ("determination", "consultation") if entry.get(key)},
            "shown": entry["shown"], "ruling": ruling, **({"holds": holds} if holds else {}),
            **({"reading": {key: reading[key] for key in ("shown", "vetoed")}} if reading else {}),
            "consequences": entry["consequences"],
            **{key: entry[key] for key in ("supersededBy", "replaces", "withdrawn", "legacy") if entry.get(key)},
            "added": entry["added"]}


def split(settings):
    """Whether the object in the ledger's own file is the settings of a version 8 ledger."""
    return same(settings.get("schemaVersion"), RECORDS_VERSION)


def in_records(path):
    """Whether the ledger at path is version 8, one record per decision."""
    try:
        settings = json.loads(Path(path).read_bytes())
    except (OSError, ValueError):
        return False
    return isinstance(settings, dict) and split(settings)


def ledger_files(path):
    """Every file that holds the ledger at path: the file itself and, at version 8, each record. A decision's
    notes file is not part of the ledger."""
    return [Path(path), *(record_paths(path).values() if in_records(path) else [])]


def joined(settings, records):
    """The ledger that a version 8 settings file and its records, {id: record}, hold, in the shape one file gives:
    the entries in number order, except those the settings list in the order they were recorded."""
    ledger = {key: value for key, value in settings.items() if key not in LAYOUT_FIELDS}
    place = {ident: at for at, ident in enumerate(settings.get("order", []))}
    ids = sorted(records, key=lambda ident: (place.get(ident, len(place)), number(ident)))
    ledger.update(schemaVersion=SCHEMA_VERSION, entries=[entry_from(records[ident]) for ident in ids],
                  nextId=max([settings.get("nextIdFloor", 1), *(number(ident) + 1 for ident in records)]))
    return ledger


def divided(ledger, layout=None):
    """The version 8 settings and {id: record} that joined() makes this ledger from. layout holds the settings a
    ledger already in separate files was read from, whose LAYOUT_FIELDS no save changes. A ledger from one file has
    no details, so an answer whose words name an option gains the choice and what holds."""
    known = getattr(ledger, "details", None)
    records = {entry["id"]: record_from(entry, settled(entry) if known is None else known.get(entry["id"], {}))
               for entry in ledger["entries"]}
    if layout is None:
        ids, layout = list(records), {}
        if ledger["nextId"] > max(map(number, ids), default=0) + 1:
            layout["nextIdFloor"] = ledger["nextId"]
        if ids != sorted(ids, key=number):
            layout["order"] = ids
    settings = {key: value for key, value in ledger.items() if key not in ("nextId", "entries")}
    settings.update({key: layout[key] for key in LAYOUT_FIELDS if key in layout}, schemaVersion=RECORDS_VERSION)
    return settings, records


# A reply that is only picks, such as "1a, D2b and 3 (c)" or "1 and D2 both b", where a number needs no D.
PICKS_ONLY = re.compile(r"(?:D?[1-9][0-9]*\s*[:=.-]?\s*(?:\([a-z]\)|[a-z])(?![\w'’])[.,;]?\s*(?:and\s+)?)+", re.I)
EACH_PICK = re.compile(r"D?([1-9][0-9]*)\s*[:=.-]?\s*\(?([a-z])\)?", re.I)
BOTH = re.compile(r"D?([1-9][0-9]*)\s+and\s+D?([1-9][0-9]*)\s+both\s+\(?([a-z])\)?[.!]?", re.I)
# A reply that picks one option: its letter, with only a courtesy around it or the option's own text after it.
ONE_PICK = re.compile(r"(?:(?:yes|ok|okay|confirm|go with)[,:]?\s+)?(?:D?(?P<number>[1-9][0-9]*)\s*[:=.-]?\s*)?"
                      r"(?:option\s+)?(?:\((?P<bracketed>[a-z])\)|(?P<bare>[a-z])(?![\w'’]))[.):]?(?P<rest>.*)", re.I)
COURTESY = re.compile(r"(?:[,;]?\s*(?:please|thanks|thank you))?[.!]*", re.I)


def quotes(option, said):
    """Whether said is the option's own text, whole or up to the end of one of its sentences."""
    texts = [one_line(option), one_line(getattr(option, "parts", {}).get("text", option))]
    return any(said.rstrip(".") == text.rstrip(".") or said.endswith((".", "!")) and text.startswith(said + " ")
               for text in texts)


def choice_named(ident, words, options):
    """The position of the option a reply to the card ident picks, when the reply does nothing but pick it, or None.
    A reply that rejects an option, names a second one or adds anything is for the lead to read."""
    said = one_line(words)
    for index, option in enumerate(options):
        if said in (one_line(option), one_line(getattr(option, "parts", {}).get("text", option))):
            return index
    own, named = str(number(ident)), set()
    if found := BOTH.fullmatch(said):
        named = {found[3]} if own in (found[1], found[2]) else set()
    elif PICKS_ONLY.fullmatch(said):
        named = {letter_said for ident_said, letter_said in EACH_PICK.findall(said) if ident_said == own}
    elif (found := ONE_PICK.fullmatch(said)) and found["number"] in (None, own):
        picked, rest = found["bracketed"] or found["bare"], found["rest"].strip()
        index = ord(picked.lower()) - ord("a")
        if COURTESY.fullmatch(rest) or index < len(options) and quotes(options[index], rest):
            named = {picked}
    positions = {ord(one.lower()) - ord("a") for one in named}
    return positions.pop() if len(positions) == 1 and max(positions) < len(options) else None


def words_pick(entry, words):
    """The position of the option an answer's words pick by themselves, "All recommended" included, or None."""
    said = words.strip().removesuffix(".").casefold().split()
    if said == ["all", "recommended"] and not entry["recommendation"].startswith(NO_RECOMMENDATION + " "):
        named = flagged(entry["recommendation"], entry["options"])
        return named and named[0]
    return choice_named(entry["id"], words, entry["options"])


def settled(entry):
    """The details an answer's own words give: the option they pick and its text, which is what holds."""
    index = choice_named(entry["id"], entry["ruling"]["text"], entry["options"]) \
        if entry["status"] == "answered" else None
    return {} if index is None else chosen(entry, index)


def chosen(entry, index):
    option = entry["options"][index]
    return {"choice": index, "holds": getattr(option, "parts", {}).get("text", option)}


def encoded(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def ordered(ledger):
    return {**{key: ledger[key] for key in FIELD_ORDER if key in ledger}, **ledger}  # one order in every file


def holds_unrecorded(file, records):
    """Whether file is a one-file ledger with a decision that has no record, as a migrate that stopped part way
    leaves beside its records."""
    try:
        return any(entry["id"] not in records for entry in json.loads(file.read_bytes())["entries"])
    except (OSError, ValueError, LookupError, TypeError):
        return False


def restore_hint(path):
    if RECORD_NAME.match(path.name):
        return "only decisions.py writes this file, so restore it from Git"
    backup = Path(str(path) + ".bak")
    records = record_paths(path)
    if records and not holds_unrecorded(backup, records):  # version 8, whose .bak no save renews
        settings = json.dumps({"schemaVersion": RECORDS_VERSION, "published": None, "notesPublished": None, "links": []})
        keep = f" Do not copy {backup.name} over it: that is the ledger from before migrate." if backup.exists() else ""
        return (f"only decisions.py writes this file. The decisions are in the records in {record_path(path, 'D1').parent}, "
                f"so keep them and replace only {path.name}: restore it from a Git commit where it reads "
                f'"schemaVersion": {RECORDS_VERSION}, or, with none, write {settings} into it and set the page\'s '
                f"addresses again with link, publish and publish-notes.{keep} Then run check")
    where = f"{backup.name} beside it holds the copy from before the last save" if backup.exists() else \
        "restore the copy from before it was edited"
    return f"only decisions.py writes this file, so {where}"


def record_conflict(path, ident):
    """What to do about a record that holds Git's conflict markers. Two branches that each took one number leave
    this, because a number is taken by creating its file."""
    folder, file = shlex.quote(str(record_path(path, ident).parent)), f"{ident}.json"
    free = f"D{max(map(number, record_paths(path))) + 1}"
    return (f"if two branches each added {ident}, keep both: git -C {folder} checkout --ours {file} && git -C {folder} "
            f"show :3:./{file} > {folder}/{free}.json && {renumber_command(path, free)}. If both changed one decision, "
            f"keep the side that holds with git -C {folder} checkout --ours {file}, or --theirs. See After a merge in "
            "decision-needed's references/ledger.md")


def renumber_command(path, ident):
    return f"decisions.py renumber {ident} --ledger {shlex.quote(str(path))}"


def misnamed(path, records):
    """Each record that says it is another decision than its file name does, with the command that repairs it, or
    None. Two records that claim one number are always such a case, since two files cannot share a name."""
    found = []
    for ident, entry in records.items():
        if entry.get("id") != ident:
            file, other = record_path(path, ident), entry.get("id")
            also = f", which {record_path(path, other)} holds too" if other in records else ""
            found.append(f"{file} says it is {show(other)}{also}; run {renumber_command(path, ident)}")
    return ". ".join(found) + (". A decision's number is the name of its file: the script takes a number by creating "
                               "the file" if found else "")


def file_repair(path, text):
    """What to do about a ledger file that holds Git's conflict markers. A version 8 one holds no decision."""
    if not re.search(rf'"schemaVersion":\s*{RECORDS_VERSION}\b', text):
        return MERGE_REPAIR.format(markers=" and delete the marker lines")
    if '"entries"' in text:
        return mixed_repair(path)
    folder = shlex.quote(str(path.parent))
    return (f"each decision of this ledger is in its own record, so {path.name} holds only the page's settings: keep one "
            f"side with git -C {folder} checkout --ours {path.name}, or --theirs, add back with link, publish or "
            "publish-notes what only the other side had, keep the higher nextIdFloor, then run check")


def mixed_repair(path):
    """What to do when one side of a merge moved the ledger to version 8 and the other added to the one file."""
    folder, name = shlex.quote(str(path.parent)), shlex.quote("./" + path.name)
    sides = [shlex.quote(str(path.parent / f"merge-{stage}.json")) for stage in (2, 3)]
    steps = [f"git -C {folder} show :{stage}:{name} > {side}" for stage, side in zip((2, 3), sides)]
    steps.append(f"decisions.py migrate --merge {' '.join(sides)} --ledger {shlex.quote(str(path))}")
    return (f"one side of this merge moved the ledger to version {RECORDS_VERSION} and the other added to the version "
            f"{SCHEMA_VERSION} file, so keep the records and add to them what only that file holds. Run "
            f"{' && '.join(steps)}, then delete both merge files, run check and commit {path.name} with the records")


def read_object(path, conflict=None):
    """The JSON object in one of the ledger's files; None when there is no file. conflict gives the repair for a
    file that holds Git's conflict markers."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except UnicodeDecodeError as err:
        raise Refusal(f"{path} is not UTF-8 text ({err}); {restore_hint(path)}")
    except OSError as err:
        raise Refusal(f"{path} cannot be read ({err.strerror or err}); pass the ledger's own path with --ledger")
    try:
        found = json.loads(text)
    except ValueError as err:
        if CONFLICT.search(text):
            raise Refusal(f"{path} holds Git's conflict markers; " + (conflict() if conflict else file_repair(path, text)))
        raise Refusal(f"{path} is not valid JSON ({err}); {restore_hint(path)}")
    if not isinstance(found, dict):
        raise Refusal(f"{path} is not a ledger: it must hold one JSON object; {restore_hint(path)}")
    return found


def read_records(path):
    """{id in the file's name: record} for a version 8 ledger."""
    return {ident: read_object(file, functools.partial(record_conflict, path, ident))
            for ident, file in record_paths(path).items()}


def stored(path, settings=None):
    """What the ledger at path holds, as one dict whichever layout its files are in, before load() upgrades an
    older shape and checks the rest; None when there is no ledger. settings stands for the ledger's own file."""
    path = Path(path)
    settings = read_object(path) if settings is None else settings
    if settings is None or not split(settings):
        return settings
    fault = next((f"{key} belongs in the records" for key in ("entries", "nextId") if key in settings), None)
    layout = {key: settings[key] for key in LAYOUT_FIELDS if key in settings}
    for where, message in problems(layout, schema()["$defs"]["layout"]):
        fault = fault or f"{dotted(where)} {message}"
    if fault:
        raise Refusal(f"{path} has schemaVersion {RECORDS_VERSION}, but {fault}; {restore_hint(path)}")
    records = read_records(path)
    if fault := misnamed(path, records):
        raise Refusal(fault)
    for ident, record in records.items():
        if found := record_problems(record):
            file = record_path(path, ident)
            raise Refusal(f"{file}: {listed_first(found)}; {restore_hint(file)}")
    return Ledger(joined(settings, records), *json.loads(json.dumps([settings, records])))  # a copy no caller changes


def record_problems(record):
    return [f"{dotted(where)} {message}" for where, message in problems(record, {"$ref": "#/$defs/record"})]


def listed_first(found):
    return found[0] + (f" (and {len(found) - 1} more)" if len(found) > 1 else "")


def load(path, settings=None):
    """The ledger at path, as a dict. A file that does not exist holds no decisions, and whatever first saves to it
    creates a version 8 ledger; only migrate moves one that exists. A file that is not a ledger
    this script reads raises Refusal, naming the path of the fault. A version 8 ledger, one record per decision,
    reads as the same dict a version 7 file gives, so no caller needs to know which it has. settings, version 8
    ones not yet written to path, are read in place of that file."""
    path = Path(path)
    ledger = stored(path, settings)
    if ledger is None:
        if left := next(iter(record_paths(path).values()), None):
            raise Refusal(f"{path} is missing, but the ledger's records, such as {left}, are here; restore {path.name} "
                          "from Git")
        return Ledger(empty(), {}, {})  # a new ledger keeps one record per decision, whatever first saves it
    version = ledger.get("schemaVersion", SCHEMA_VERSION)
    if type(version) is int and version in OLDER_VERSIONS:
        ledger = upgraded(ledger)
    elif not (type(version) is int and version == SCHEMA_VERSION):
        raise Refusal(f"{path} has schemaVersion {show(version)}, and this script reads {SCHEMA_VERSION} and "
                      f"{RECORDS_VERSION}; use the decisions.py from the decision-needed that wrote the file, or "
                      "restore a ledger it reads")
    found = ledger_problems(ledger)
    if found and isinstance(ledger, Ledger) and not problems(ledger, schema()) and finish_replacements(ledger):
        found = ledger_problems(ledger)
    if found:
        more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
        at = re.match(r"entries\[(\d+)\]\.?", found[0]) if isinstance(ledger, Ledger) else None
        if at:
            file = record_path(path, ledger["entries"][int(at[1])]["id"])
            raise Refusal(f"{file}: {found[0][at.end():]}{more}; {restore_hint(file)}")
        hint = MERGE_REPAIR.format(markers="") if looks_merged(ledger) else restore_hint(path)
        raise Refusal(f"{path}: {found[0]}{more}; {hint}")
    if isinstance(ledger, Ledger):
        finish_supersessions(ledger, path)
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


def with_consequences(entry):
    """An entry from before follow-ups were recorded, with the two fields that now hold them. A ruling already
    made has `consequences` null, which says it was recorded before they were tracked, so it is never flagged as
    missing its action link; an entry still open or standing starts with none."""
    ruled = entry.get("status") in ("answered", "vetoed")
    return {"consequences": None if ruled else [], "supersededBy": None, **entry}


def upgraded(ledger):
    """An older ledger in today's shape, in memory only. Version 5 came in two shapes: one added each entry's
    `determination`, the other its `consequences` and `supersededBy`; each gains the fields it lacks. Version 4
    lacked all three. A missing `determination` is null on an entry routed before it was recorded. Version 3 also
    lacked each entry's `after`. Version 2
    also lacked the page's links and the address of published notes. Version 1 also held a free-form card and
    none of the fields a card is now built from, so each entry is marked legacy; a short card of a choice made
    without asking becomes its `why`. Nothing is written here: the first save moves the other cards to their
    notes files."""
    entries = ledger.get("entries")
    out = dict(ledger, schemaVersion=SCHEMA_VERSION)
    if ledger["schemaVersion"] == 6:
        return out  # replacement links are optional; no earlier entry needs one
    out.setdefault("notesPublished", None)
    out.setdefault("links", [])
    if not isinstance(entries, list):
        return out
    if ledger.get("schemaVersion") != 1:
        out["entries"] = [with_consequences({"after": [], "determination": None, **entry})
                          if isinstance(entry, dict) else entry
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
        entry = with_consequences(entry)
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


def write_changed(path, ledger):
    """Write the files of a version 8 ledger whose content differs from what was read, and no other. A later
    decision is written before an earlier one it replaces or supersedes, so a write that stops part way never
    leaves a decision closed by one that is not there."""
    settings, records = divided(ledger, ledger.settings)
    changed = [record for ident, record in records.items() if ledger.held.get(ident) != record]
    for record in changed:
        if found := record_problems(record):
            raise Refusal(f"nothing was saved: {record['id']}'s {listed_first(found)}; report this as a fault in "
                          "decisions.py")
    if not path.exists():  # a new ledger's settings go first, since records without them are refused
        write_atomically(path, encoded(ordered(settings)), keep_previous=False)
    for record in sorted(changed, key=lambda r: (r["id"] in ledger.held, bool(r.get("supersededBy")))):
        file = record_path(path, record["id"])
        if record["id"] in ledger.held:
            write_atomically(file, encoded(record), keep_previous=False, like=path)
            continue
        try:
            create(file, encoded(record), like=path)
        except FileExistsError:
            raise Refusal(f"nothing was saved: another command took {record['id']} while this one ran, and {file} holds "
                          "its decision; run this command again")
    if settings != ledger.settings:
        write_atomically(path, encoded(ordered(settings)), keep_previous=False)


def lay_out(path, ledger):
    """Write a whole ledger as version 8. Until the settings replace the file at path, that file still holds the
    whole ledger, so a write that stops part way changes nothing. It is kept as <path>.bak, which no later save of a
    version 8 ledger touches, before the first record: a record beside no such copy then means the move finished."""
    settings, records = divided(ledger)
    if path.exists():
        write_atomically(path.with_name(path.name + ".bak"), path.read_bytes(), keep_previous=False, like=path)
    for ident, record in records.items():
        write_atomically(record_path(path, ident), encoded(record), keep_previous=False, like=path)
    write_atomically(path, encoded(ordered(settings)), keep_previous=False)


def other_records(path, ledger):
    """The records beside a one-file ledger that migrate would not write from it."""
    records = divided(ledger)[1]
    return [file for ident, file in record_paths(path).items()
            if ident not in records or file.read_bytes() != encoded(records[ident])]


def unfinished_migration(path):
    """What a one-file ledger with records beside it needs before anything may save to it; None for any other. A
    migrate that stopped before its settings replaced the file leaves every record as migrate writes it from the
    file. A merge that kept the file of a branch that had not migrated leaves records that hold something else."""
    try:
        if not record_paths(path) or not path.exists() or in_records(path):
            return None
        whole = load(path)
    except Refusal:
        return None  # a file that cannot be read has its own repair
    ledger, name, folder = shlex.quote(str(path)), path.name, record_path(path, "D1").parent
    if not other_records(path, whole):
        finish = (f"records are beside {name}, which still holds the ledger. Finish it with decisions.py migrate "
                  f"--ledger {ledger}")
    else:
        copy = shlex.quote(str(folder / "merge-2.json"))
        finish = (f"the records beside {name} hold what it does not, as after a merge with a branch that had not "
                  f"migrated. Copy the migrated branch's {name} to {copy}, then run decisions.py migrate "
                  f"--merge {copy} {ledger} --ledger {ledger}, and delete the copy")
    if held := [e["id"] for e in whole["entries"] if e["status"] in ACTIVE and claimed(e)]:  # migrate refuses a claim
        finish = (f"{', '.join(held)} is claimed for sending, so first move the D*.json records out of {folder}, "
                  "record the delivery with shown --where, or reconcile-card while the claiming run is open, and "
                  f"put them back. After that: {finish}")
    return f"a migration stopped part way: {finish}"


def save(path, ledger):
    """Check the ledger, write it to a scratch file, keep the previous file as <path>.bak and replace. A version 8
    ledger is written as its records that changed, a new one refused when its file exists. No save moves a ledger to version 8. When the
    file on disk is version 1, first move each card it holds into that entry's notes file, so nothing the owner
    was shown is lost; a notes file that exists keeps its text and gains the card at its end."""
    found = ledger_problems(ledger)
    if found:
        raise Refusal(f"nothing was saved: {found[0]}, which decisions.py would refuse to read back; correct the "
                      "value you passed, or report this as a fault in decisions.py")
    path = Path(path)
    if why := unfinished_migration(path):
        raise Refusal(f"nothing was saved: {why}")
    moved = None if isinstance(ledger, Ledger) else earlier_cards(path)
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
    if isinstance(ledger, Ledger):
        write_changed(path, ledger)
    else:
        write_atomically(path, encoded(ordered(ledger)), keep_previous=True)
    try:
        write_page(ledger, path)
    except OSError as err:
        raise Refusal(f"ledger saved at {path}, but the page could not be written ({err}); fix the path and run "
                      "render, do not repeat the ledger change") from err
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
    is more open than the file it replaces or than like, the ledger it sits beside: a ledger kept private, as one
    inside a confidential boundary, stays private, and so do its backup, notes and pages, even a page every save
    wrote before the ledger was restricted."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mode, limit = file_mode(path), file_mode(like) if like is not None else None
    if limit is not None:
        mode = limit if mode is None else mode & limit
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


def create(path, data, like):
    """Write data to a new file at path, whole or not at all; FileExistsError when the file is already there."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = file_mode(like)
    scratch = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        write_with_mode(scratch, data, mode)
        try:
            os.link(scratch, path)
        except FileExistsError:
            raise
        except OSError:  # a file system without hard links: take the name first, then fill it
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666 if mode is None else mode))
            os.replace(scratch, path)
    finally:
        scratch.unlink(missing_ok=True)


def repository(start=None):
    here = Path(start).resolve() if start else Path.cwd().resolve()
    ceilings = {Path(item).resolve() for item in os.environ.get("GIT_CEILING_DIRECTORIES", "").split(os.pathsep) if item}
    for directory in (here, *here.parents):
        if (directory / ".git").exists():
            return directory
        if directory.parent in ceilings:
            break
    return None


@functools.lru_cache(maxsize=1)
def resolver():
    spec = importlib.util.spec_from_file_location("skills_config", Path(__file__).with_name("skills_config.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def settings(root):
    declaration = SCHEMA_FILE.parent.parent / "config" / "decisions.section.json"
    try:
        return resolver().resolve(root, "decisions", declaration)["values"]
    except (OSError, ValueError) as err:
        raise Refusal(f"cannot resolve decisions settings: {err}") from err


def default_path(start=None):
    root = repository(start)
    if root is None:
        raise Refusal(f"{start or Path.cwd()} is not inside a Git repository, so there is no default ledger; "
                      "pass the ledger's own path with --ledger")
    return workspace_path(root)


def workspace_path(root):
    """Resolve the shared ledger at an explicit workspace boundary, even outside Git."""
    root = Path(root).resolve()
    name = settings(root)["ledger"]
    if not re.fullmatch(r"decisions(?:-[a-zA-Z0-9_-]+)?\.json", name):
        raise Refusal("decisions.ledger must be decisions.json or decisions-<name>.json")
    target = (root / DEFAULT_LEDGER).with_name(name)
    if target.resolve() != target:
        raise Refusal(f"the shared ledger must stay in the repository, not a symlink: {target}")
    for existing in target.parent.glob("decisions*.json"):
        if existing != target and (existing.name == LEDGER_NAME or existing.name.startswith("decisions-")):
            raise Refusal(f"multiple ledger names: {existing} conflicts with {target}. Move archives outside "
                          "the decisions-*.json pattern or migrate the ledger and its notes together")
    return target


# --------------------------------------------------------------------------
# What a reader of the ledger needs
# --------------------------------------------------------------------------

def counts(ledger):
    """How many entries are in each state. `blocking` counts open asks that hold something up; `decided` counts
    the standing choices; `unshown` counts the open asks and standing choices whose card the owner has not seen,
    and `claimed` those among them that are claimed for sending.
    The owner's counts (open, answered, decided, unshown) never include a follow-up: an ask the owner answered stays
    answered while its work or referral is owed. `followUps` counts what is still owed after a ruling, split into
    `toDo`, `awaitingProof` and `referred`, and `missingLinks` counts the rulings and follow-ups that lack an action
    link; `superseded` counts the decisions a later ruling replaced."""
    entries = ledger["entries"]

    def of(status):
        return sum(1 for entry in entries if entry["status"] == status)

    owed, missing = follow_ups(ledger)

    def stage(name):
        return sum(1 for item in owed if item["stage"] == name)

    return {"total": len(entries), "open": of("open"), "answered": of("answered"), "withdrawn": of("withdrawn"),
            "decided": of("standing"), "vetoed": of("vetoed"), "superseded": sum(1 for e in entries if e["supersededBy"]),
            "blocking": sum(1 for entry in entries if entry["status"] == "open" and entry["blocks"]),
            "unshown": sum(1 for entry in entries if entry["status"] in ACTIVE and not delivered(entry)),
            "claimed": sum(1 for entry in entries if entry["status"] in ACTIVE and claimed(entry)),
            "followUps": len(owed), "toDo": stage("to-do"), "awaitingProof": stage("awaiting-proof"),
            "referred": stage("referred"), "missingLinks": len(missing)}


def invalidated(ledger):
    """Map criteria to vetoed or replaced rulings that require a fresh check. A decision is listed once more for
    each veto of the sentence that said what it holds."""
    out = {}
    for entry in ledger["entries"]:
        times = len(entry.get("reading", {}).get("vetoed", []))
        times += not replaced_ask(entry) and bool(entry["status"] == "vetoed" or entry["supersededBy"])
        if times and entry["determination"]:
            for criterion in entry["determination"]["criteria"]:
                out.setdefault(criterion, []).extend([entry["id"]] * times)
    return out


def open_asks(ledger, path=None):
    """The asks still waiting on the owner, in priority order, as {"id", "question", "blocks"}; blocks is a copy
    of the list as stored. An ask with an empty list holds nothing up. path is the ledger's own path, which says
    where the runs' task counts are."""
    return [{"id": item["id"], "question": item["entry"]["question"], "blocks": list(item["entry"]["blocks"])}
            for item in ranked(ledger, path)]


def ruled_at(entry):
    """When an entry's ruling was made; a choice that still stands has none, so the moment it was added."""
    return (entry["ruling"] or {"at": entry["added"]})["at"]


def stage_of(item):
    if item["kind"] == "referral":
        return "referred"
    return "awaiting-proof" if item["state"] == "implemented" else "to-do"


def follow_ups(ledger):
    """What is still owed after a ruling, and what lacks an action link, read the same way by every skill.

    Returns (owed, missing). owed is each follow-up that is open or implemented but not yet verified, oldest ruling
    first, as {"id", "decision", "question", "kind", "stage" ("to-do", "awaiting-proof" or "referred"), "state",
    "what", "tasks", "party", "next", "ruled" (when), "where", "added", "implemented", "flags", "superseded"}.
    missing is each answered ask that held tasks up and records no follow-up, and each owed piece of approved work
    that names no task, ticket or pull request, as {"decision", "consequence", "question", "blocks", "reason"}.
    A ruling recorded before follow-ups were tracked has no consequences list, so it is never missing one."""
    owed, missing = [], []
    for entry in ledger["entries"]:
        for item in entry["consequences"] or []:
            if item["state"] not in OPEN_STATES:
                continue
            flags = ["no task link"] if item["kind"] == "work" and not item["tasks"] else []
            if entry["supersededBy"]:
                flags.append("its ruling is superseded")
            owed.append({"id": item["id"], "decision": entry["id"], "question": entry["question"], "kind": item["kind"],
                         "stage": stage_of(item), "state": item["state"], "what": item["what"],
                         "tasks": list(item["tasks"]), "party": item["party"], "next": item["next"],
                         "ruled": ruled_at(entry), "where": (entry["ruling"] or {}).get("where"), "added": item["added"],
                         "implemented": item["implemented"], "flags": flags,
                         "superseded": bool(entry["supersededBy"])})
            if "no task link" in flags:
                missing.append({"decision": entry["id"], "consequence": item["id"], "question": entry["question"],
                                "blocks": list(entry["blocks"]),
                                "reason": "approved work names no task, ticket or pull request"})
        if in_force(entry) == "ruling" and entry["blocks"] and entry["consequences"] == []:
            missing.append({"decision": entry["id"], "consequence": None, "question": entry["question"],
                            "blocks": list(entry["blocks"]),
                            "reason": "answered while holding up work, and no follow-up is recorded"})

    def order(item):
        return (parse_moment(item["ruled"]), int(item["decision"][1:]), int(item["id"].partition(".")[2] or 0))

    owed.sort(key=order)
    missing.sort(key=lambda m: (int(m["decision"][1:]), m["consequence"] or ""))
    return owed, missing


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
    changes = [f"{e['replaces']} replaced by {e['id']}" for e in ledger["entries"] if "replaces" in e]
    history = "; " + ", ".join(changes[-NAMED:]) if changes else ""
    if len(changes) > NAMED:
        history += f", and {several(len(changes) - NAMED, 'earlier replacement')}"
    unread = sum(1 for e in ledger["entries"] if to_confirm(e))
    if c["open"] == 0 and c["decided"] == 0 and not c["followUps"] and not c["missingLinks"] and not unread:
        return f"Decisions: none open{history}."
    if c["open"]:
        named = [f"{ask['id']} blocks {one_line(name, NAME_WIDTH)}" for ask in open_asks(ledger, path)
                 for name in ask["blocks"]]
        rest = f", and {len(named) - NAMED} more" if len(named) > NAMED else ""
        what = f" ({', '.join(named[:NAMED])}{rest})" if named else ""
        head = f"{c['open']} open, {c['blocking']} blocking{what}"
    else:
        head = "none open"
    held = f" ({c['claimed']} claimed, delivery unconfirmed)" if c["claimed"] else ""
    publication = publication_status(ledger, path)
    where = one_line(publication["url"] if publication["ready"] and publication["url"] else publication["path"])
    waiting = f", {unread} to confirm" if unread else ""
    return (f"Decisions: {head}; {c['decided']} decided without you, {c['unshown']} not yet shown{held}{waiting}"
            f"{owed_phrase(c)}{history}. Details: {where}")


def owed_phrase(c):
    """The end of the summary line when something is owed after a ruling: `; 2 follow-ups open (1 awaiting proof,
    1 with an outside party), 1 missing an action link`. Empty when nothing is owed, so a ledger that tracks no
    follow-ups prints the line it always did."""
    parts = []
    if c["followUps"]:
        kinds = [f"{c[key]} {label}" for key, label in (("toDo", "to do"), ("awaitingProof", "awaiting proof"),
                                                       ("referred", "with an outside party")) if c[key]]
        parts.append(f"{several(c['followUps'], 'follow-up')} open ({', '.join(kinds)})")
    if c["missingLinks"]:
        parts.append(f"{c['missingLinks']} missing an action link")
    return f"; {', '.join(parts)}" if parts else ""


# --------------------------------------------------------------------------
# The card and decisions.md, for a person
# --------------------------------------------------------------------------

def entry_problems(entry):
    """Why an entry is not a card its owner can rule from in a minute, each as one sentence that names the form's
    field. A legacy entry, recorded before cards had fields, is not judged."""
    if entry["legacy"]:
        return []
    out, ask = [], entry["kind"] == "ask"
    if ask:
        if not entry["question"].rstrip().endswith(("?", "\uff1f")):
            out.append("question ends with a question mark, so it reads as the thing to answer")
        if not entry["recommendation"].strip():
            out.append("nothing is recommended, and no reason is given")
        out += [f"{name} is missing" for name in ("why", "now") if not entry[name].strip()]
        if entry["options"] and entry["steps"]:
            out.append("it has both options for a choice and steps for an action only the owner can take")
        elif not entry["steps"] and len(entry["options"]) < 2:
            out.append("an ask needs at least two options, or the steps of an action only the owner can take")
        if entry["ifWait"].strip() and not entry["steps"]:
            out.append("if_wait goes with steps; for a choice, say what waiting costs as an option")
        if any(LETTERED.match(option) for option in entry["options"]):
            out.append("write each option without its letter; the card letters them (a), (b) in order")
    else:
        if not entry["why"].strip():
            out.append("why is missing: who chose and why, in a sentence")
        extra = [FIELD_NAMES.get(name, name) for name in
                 ("recommendation", "now", "example", "tradeoff", "ifWait", "options", "steps") if entry[name]]
        if extra:
            out.append(f"a choice made without asking holds the choice and why, not {', '.join(extra)}; when the "
                       "owner has to choose, record it as an ask")
    return out + cap_problems(entry, lambda name, index=None: FIELD_NAMES.get(name, name) +
                              ("" if index is None else f"[{index}]"))


def cap_problems(entry, called, reason_cap=CAPS["recommendation"]):
    """Each field of an entry that is over its word cap. called(name, index) is what the writer calls the field. A
    recommendation that names an option counts as the reason after it, held to reason_cap. submit passes REASON_CAP;
    a card already saved is held only to the recommendation's cap, which every reason it could be saved with fits."""
    out, ask = [], entry["kind"] == "ask"
    notes = "keep what the owner needs in order to choose and put the rest in the entry's notes file (decisions.py notes <id>)"
    named = entry["options"] and not entry["recommendation"].startswith(NO_RECOMMENDATION + " ") and \
        flagged(entry["recommendation"], entry["options"])
    if named:  # the option's own words are counted once, with the options
        entry = {**entry, "recommendation": named[1]}
    for name, cap in ({**CAPS, "recommendation": reason_cap} if named else CAPS).items():
        if words(entry[name]) > cap:
            out.append(f"{called(name)} is {words(entry[name])} words and a card gives it {cap}; {notes}")
    for name, (most, cap) in ITEM_CAPS.items():
        if len(entry[name]) > most:
            out.append(f"{len(entry[name])} {called(name)} were passed and a card holds {most}; merge or drop the "
                       "ones the owner would not pick")
        out += [f"{called(name, index)} is {words(item)} words and a card gives each {cap}; {notes}"
                for index, item in enumerate(entry[name]) if words(item) > cap]
    total = sum(words(entry[name]) for name in TEXT_FIELDS) + sum(words(item) for name in LIST_FIELDS for item in entry[name])
    cap = CARD_CAP_WITH_EXAMPLE if entry["example"].strip() else CARD_CAP
    cap += ITEM_CAPS["options"][1] * max(0, len(entry["options"]) - OPTIONS_IN_CAP)
    if ask and total > cap:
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
        elif replaced_ask(other):
            out.append(f"--after {replacement_hint(by_id, other)}")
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


def letter(index):
    """The letter the card gives its option at index."""
    return chr(ord("a") + index)


def recommendation_start(index, option):
    """How the recommendation of the option at index begins: its letter and its own text, without its then."""
    return f"({letter(index)}) {sentence(getattr(option, 'parts', {}).get('text', option))}"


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
        replaced = f" Superseded by {entry['supersededBy']['by']}." if entry["supersededBy"] else ""
        return [f"- **{ident}.** {question}{stop}{why}{replaced}{more}"]
    out = [f"{heading} {ident}. {question}" if heading else f"**{ident}. {question}**", ""]
    if "replaces" in entry:
        out += [f"Replaces {entry['replaces']}.", ""]
    if entry.get("consultation") and entry["status"] == "open":
        out += [f"Consulting {one_line(entry['consultation']['party'])}. The decision remains open.", ""]
    if entry["recommendation"].strip():
        out += [f"**Recommendation:** {one_line(entry['recommendation'])}", ""]
    for label, name in (("Why it's asked", "why"), ("Now", "now"), ("Example", "example")):
        if entry[name].strip():
            out.append(f"- **{label}:** {one_line(entry[name])}")
    if entry["options"]:
        out.append("- **Options:**")
        out += [f"  - ({letter(index)}) {one_line(option)}" for index, option in enumerate(entry["options"])]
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


def sentence(text):
    text = one_line(text)
    return text if text.endswith((".", "?", "!")) else text + "."


def owed_lines(ledger):
    """Each follow-up still owed and each missing action link as one Markdown bullet, in the order follow_ups
    gives; the page and `obligations` print the same lines."""
    owed, missing = follow_ups(ledger)
    out = []
    for item in owed:
        label = STAGES[item["stage"]]
        line = f"- **{item['id']}** {label}. {sentence(item['what'])}"
        if item["tasks"]:
            line += " Tracked in " + ", ".join(f"`{one_line(name, NAME_WIDTH * 2)}`" for name in item["tasks"]) + "."
        if item["kind"] == "referral":
            line += f" Responsible: {sentence(item['party'])} Next: {sentence(item['next'])}"
        if item["implemented"]:
            line += f" Implemented {item['implemented']['at'][:10]}: {sentence(item['implemented']['evidence'])}"
        line += f" From {item['decision']}, ruled {item['ruled'][:10]}."
        out.append(line + "".join(f" {flag[0].upper()}{flag[1:]}." for flag in item["flags"]))
    for item in missing:
        if item["consequence"]:
            out.append(f"- **{item['consequence']}** missing an action link: {item['reason']}; link it with "
                       f"update {item['consequence']} --task.")
        else:
            held = ", ".join(f"`{one_line(name, NAME_WIDTH)}`" for name in item["blocks"])
            out.append(f"- **{item['decision']}** missing an action link: {item['reason']} (held up {held}); record "
                       f"one with consequence {item['decision']}.")
    return out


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
    owing = owed_phrase(c).lstrip("; ")
    out += [f"{c['open']} open ({c['blocking']} blocking), {c['decided']} decided without you."
            + (f" Still owed: {owing}." if owing else ""), ""]
    if ledger["links"]:
        out += ["See also: " + ", ".join(linked(one_line(link["label"]), link["url"]) for link in ledger["links"])
                + ".", ""]

    def detail(entry):
        return notes_shown(ledger, path, entry)

    def moment(entry):
        stamp = (entry["ruling"] or entry["withdrawn"] or entry["supersededBy"])["at"]
        return (parse_moment(stamp), int(entry["id"][1:]))

    waiting = ranked(ledger, path)
    standing = [e for e in entries if e["status"] == "standing"]
    closed = sorted((e for e in entries if e["status"] in ("answered", "vetoed", "withdrawn", "superseded")),
                    key=moment, reverse=True)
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
    owed = owed_lines(ledger)
    if owed:
        out += ["## Still owed after a ruling", "",
                "The owner's answer stands in each case; this is the work or referral it set in motion.", ""] + owed + [""]
    if closed:
        out += ["## Rulings", "", "| | Decision | Ruling | When |", "| --- | --- | --- | --- |"]
        for entry in closed:
            if replaced_ask(entry):
                ruling, when = f"Replaced by {entry['supersededBy']['by']} without a ruling.", entry["supersededBy"]["at"]
            elif entry["status"] == "withdrawn":
                ruling, when = f"Withdrawn: {cell(entry['withdrawn']['reason'], 160)}", entry["withdrawn"]["at"]
            elif entry["status"] == "superseded":
                ruling, when = replaced(entry).strip(), entry["supersededBy"]["at"]
            else:
                word = "Answered, to confirm" if to_confirm(entry) else \
                    "Answered" if entry["status"] == "answered" else "Vetoed"
                ruling, when = (f"{word}: \u201c{cell(entry['ruling']['text'], 160)}\u201d" + replaced(entry),
                                entry["ruling"]["at"])
                if entry['ruling']['where']:
                    ruling += f" Owner message: {cell(entry['ruling']['where'], None)}."
            if "replaces" in entry:
                ruling += f" Replaces {entry['replaces']}."
            if advice := entry.get('consultation'):
                ruling += f" Consulted {cell(advice['party'], None)} at {cell(advice['where'], None)}."
            link = f" ({detail(entry)})" if detail(entry) else ""
            # the decision is given whole: a form and import already hold it to its word cap
            out.append(f"| {entry['id']} | {cell(entry['question'], None)}{link} | {ruling} | {when[:10]} |")
        out.append("")
    return "\n".join(out + [PAGE_NOTE, ""])


def ruling_label(entry):
    if entry["supersededBy"]:
        return f"Superseded by {entry['supersededBy']['by']}"
    if to_confirm(entry):
        return "Answered, to confirm"
    return "Answered" if entry["status"] == "answered" else "Vetoed"


def replaced(entry):
    """The row's note that a later ruling replaced the decision: empty while it is in force."""
    sup = entry["supersededBy"]
    if not sup:
        return ""
    return f" Superseded by {sup['by']}" + (f": {cell(sup['reason'], 160)}" if sup["reason"].strip() else ".")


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
    if not args.ledger:
        return default_path()
    path = Path(args.ledger).resolve()
    root = repository(path.parent)
    if root is None and path.parent.name == DEFAULT_LEDGER.parent.name:
        root = path.parent.parent
    root = root or repository()
    if root:
        expected = workspace_path(root)
        if path != expected:
            raise Refusal(f"use the shared ledger {expected}; change decisions.ledger through configuring-skills")
    if path.name in (RENDERED_NAME, NOTES_PAGE_NAME):
        raise Refusal("the ledger cannot be its rendered page; use decisions.json")
    return path


def replacement_hint(by_id, entry):
    current = entry
    while replaced_ask(current):  # validated links always point to a higher number
        current = by_id[current["supersededBy"]["by"]]
    return f"{entry['id']} was replaced; the current ask is {current['id']} ({current['status']})"


def find(ledger, ident, path, *, history=False):
    for entry in ledger["entries"]:
        if entry["id"] == ident.strip().upper():
            if not history and replaced_ask(entry):
                raise Refusal(replacement_hint({e["id"]: e for e in ledger["entries"]}, entry))
            return entry
    ids = [entry["id"] for entry in ledger["entries"]]
    known = ", ".join(ids[:10]) + (", and more" if len(ids) > 10 else "") if ids else "none yet"
    raise Refusal(f"{path} holds no entry {ident}; its ids are {known}; find WORDS --all searches them")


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


def noted(faults, check, *args):
    """check(*args), or None with its refusal added to faults, so one refusal can name every fault."""
    try:
        return check(*args)
    except Refusal as refusal:
        faults.append(str(refusal))


def listed(faults):
    if len(faults) == 1:
        return faults[0]
    return f"{len(faults)} faults: " + " ".join(f"[{number}] {fault}" for number, fault in enumerate(faults, 1))


def shape_problems(entry, index):
    """What the schema would refuse at the save in the values a caller passes, to be named with the other faults."""
    rules = schema()["$defs"]["entry"]["properties"]
    found = [(path, message) for name in ("question", "options", "steps", "blocks", "determination")
             for path, message in problems(entry[name], rules[name], ("entries", index, name))]
    if not any("determination" in path for path, _ in found) and (why := routing_problem(entry["determination"])):
        found.append((("entries", index, "determination"), why))
    return [f"{dotted(path)} {message}" for path, message in found]


def blank_form(template, in_parts):
    """The form of one template with a hint in every field. in_parts: whether the ledger is version 8."""
    def hinted(names, hints=HINTS):
        return {name: hints[name] for name in names if in_parts or name not in RECORDS_ONLY}

    form = {"template": template, **({"tags": [HINTS["tags"]]} if in_parts else {})}
    for name in FORMS[template]:
        if name == "options":
            option = hinted(("text", "then", "in_example", *(["grant"] if template == "approval" else [])))
            form[name] = [{**option, "recommended": hinted(("because", "gives_up"))},
                          option if template == "choice" else hinted(HOLD_HINTS, HOLD_HINTS)]
        elif name == "recommended":
            form[name] = dict(hinted(("gives_up",)), because="<why you recommend that the owner does it>")
        elif name == "supersedes_part":
            form.update({name: [hinted(("id", "part"))]} if in_parts else {})
        elif name in ("steps", "blocks", "after", "supersedes"):
            if in_parts or name != "supersedes" or template == "direction":
                form[name] = [HINTS[name]]
        else:
            form[name] = DECIDED_WHY if name == "why" and template == "decided" else HINTS[name]
    return form


def hints_in(value):
    parts = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return {value} if isinstance(value, str) else {hint for part in parts for hint in hints_in(part)}


def filled(value, hints, name=None):
    """What a form's writer filled in: value without the hints left in it, the empty fields and the space around a
    text. None when nothing is left. The owner's words stay as given, and an option stays so its gaps are named."""
    if isinstance(value, str):
        text = value if name == "words" else value.strip()
        return None if text in hints or not text.strip() else text
    if isinstance(value, dict):
        return {key: kept for key, item in value.items() if (kept := filled(item, hints, key)) is not None} or None
    if isinstance(value, list):
        kept = [filled(item, hints) for item in value]
        return [item or {} for item in kept] if name == "options" else [item for item in kept if item is not None] or None
    return value


def texts_in(value, path=()):
    """(path, text) for each text in a form."""
    if isinstance(value, str):
        yield path, value
    for key, item in value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ():
        yield from texts_in(item, (*path, key))


def told(template, name):
    """What a field a form lacks should hold, from its hint."""
    hint = DECIDED_WHY if name == "why" and template == "decided" else HINTS[name]
    return hint.strip("<>").removeprefix("optional: ").partition(";")[0]


def form_problems(template, form, in_parts):
    """Every rule of its template that a filled form breaks, each as one sentence. Values that are not what their
    field takes are named and taken out of form, so the rest of it can still be checked."""
    rules, out, named = schema()["$defs"], [], set()
    options = form.get("options") if isinstance(form.get("options"), list) else []
    flags = [index for index, option in enumerate(options) if isinstance(option, dict) and "recommended" in option]
    known = {**rules["record"]["properties"]["ask"]["properties"], "tags": rules["record"]["properties"]["tags"],
             "words": rules["text"], "where": rules["text"], "at": rules["moment"], "holds": rules["text"]}
    for name in [name for name in form if name not in ("tags", *FORMS[template])]:
        out.append(f"the {template} form has no field {name}; its fields are {', '.join(('tags', *FORMS[template]))}")
        del form[name]
    if not in_parts:
        held = [name for name in RECORDS_ONLY if name in form or any(isinstance(o, dict) and name in o for o in options)]
        if held:
            out.append(f"a version {SCHEMA_VERSION} ledger has no place for {', '.join(held)}; run migrate first, or "
                       "leave it out")
        if "supersedes" in form and template != "direction":
            out.append(f"a version {SCHEMA_VERSION} ledger records what an ask supersedes with its ruling; leave out "
                       "supersedes and pass --supersedes to answer, or run migrate first")
    for path, message in problems(form, {"properties": known}):
        out.append(f"{dotted(path)} {message}")
        named.add(path)
        *above, last = path
        holder = functools.reduce(lambda value, key: value[key], above, form)
        if isinstance(holder, list):
            holder[last] = {} if path[0] in ("options", "supersedes_part") else ""
        else:
            holder.pop(last, None)
    out += [f"{name} is missing: {told(template, name)}" for name in NEEDED[template]
            if not form.get(name) and name != "options" and (name,) not in named]
    if "options" in NEEDED[template] and ("options",) not in named:
        if template == "choice" and len(options) < 2:
            out.append(f"a choice has two or more options, and this form has {len(options)}; add each real alternative, "
                       "or record a choice you made yourself on the decided form")
        if template == "approval" and len(options) < 2:
            out.append(f"an approval has two or more options, such as approve and hold, and this form has {len(options)}")
        out += [f'options[{index}] has no "then"; say what happens if the owner picks it'
                for index, option in enumerate(form["options"] if template == "choice" and options else [])
                if "then" not in option and not {("options", index), ("options", index, "then")} & named]
    if any(LETTERED.match(option.get("text", "")) for option in form.get("options", [])):
        out.append("write each option without its letter; the card letters them (a), (b) in order")
    for index, option in enumerate(form.get("options", [])):
        grant = option.get("grant", {})
        target, until = grant.get("target"), grant.get("until")
        if target and not re.search(rf"(?:^|[\s`'\"“‘(]){re.escape(target)}(?=[`'\"”’),.;:!?]*(?:\s|$))", option.get("text", "")):
            out.append(f"options[{index}].grant.target is {target}, which the option's text does not name; say in text "
                       "what is allowed and on what")
        if until and parse_moment(until) <= datetime.now(timezone.utc):
            out.append(f"options[{index}].grant.until has passed; give a later time or leave it out")
        if not {"action", "target"} <= grant.keys():  # named above; the rest of the form can still be checked
            option.pop("grant", None)
    if len(flags) > 1:
        out.append(" and ".join(f"options[{index}]" for index in flags) + f" are {'both' if len(flags) == 2 else 'all'} "
                   "recommended; flag one, or none with no_recommendation")
    chosen_one = flags or "recommended" in form or ("recommended",) in named
    if "no_recommendation" in FORMS[template] and ("no_recommendation",) not in named:
        if chosen_one and "no_recommendation" in form:
            out.append("the form both recommends and gives no_recommendation; keep one of the two")
        if not chosen_one and "no_recommendation" not in form:
            what = "recommended with because" if template == "action" else "one option as recommended with because"
            out.append(f"nothing is recommended; give {what}, or no_recommendation with the reason")
    if not form.get("example") and ("example",) not in named and any(option.get("in_example") for option in form.get("options", [])):
        out.append("an option has in_example and the form has no example; give the example it is about")
    for path, text in texts_in({key: value for key, value in form.items() if key not in ("tags", "words", "where", "at",
                                                                                      "blocks", "after", "supersedes")}):
        for found in LETTER_NAMED.finditer(text):
            letter_named = found["alone"] or found["told"]
            if not letter_named or ord(letter_named.lower()) - ord("a") < len(options):
                out.append(f"{dotted(path)} names an option by its letter, {found[0]}; say what that option is instead")
                break
    if "question" in form and not form["question"].endswith(("?", "\uff1f")):
        out.append("question ends with a question mark, so it reads as the thing to answer")
    out += [f"supersedes_part[{index}].part is {words(item['part'])} words; name the part in at most {PART_CAP}"
            for index, item in enumerate(form.get("supersedes_part", [])) if words(item.get("part", "")) > PART_CAP]
    return out


def link_problems(ledger, path, entry, detail):
    """Why what a new decision says it supersedes cannot stand."""
    out, parts = [], [item["id"] for item in detail["supersedes_part"] if "id" in item]
    for name, ids in (("supersedes", detail["supersedes"]), ("supersedes_part", parts)):
        for ident in dict.fromkeys(filter(None, ids)):
            try:
                old = find(ledger, ident, path)
            except Refusal as refusal:
                out.append(f"{name}: {refusal}")
                continue
            if old["id"] == entry["id"] or not ruled(old):
                out.append(f"{name} names {old['id']}, which is {'this decision' if old['id'] == entry['id'] else 'not in force'}; "
                           "only a ruling or a standing choice is superseded")
    if both := sorted(set(parts) & set(detail["supersedes"])):
        out.append(f"{', '.join(both)} is superseded both whole and in part; keep one")
    return out


def in_one_string(entry):
    """An entry written on a form as a version 7 ledger holds it: each option its text and its then in one string, and
    the recommendation built from that string."""
    options = [str(option) for option in entry["options"]]
    named = flagged(entry["recommendation"], entry["options"]) if options and \
        not entry["recommendation"].startswith(NO_RECOMMENDATION + " ") else None
    said = f"{recommendation_start(named[0], options[named[0]])} {named[1]}" if named else entry["recommendation"]
    return {**entry, "options": options, "recommendation": said}


def in_two(option):
    """An option kept as one string, from before forms, as the text and then a form takes. The card prints it the
    same. A single sentence stays whole."""
    found = not option.get("then") and re.fullmatch(r"(.+?[.!?])\s+(\S.*)", option["text"], re.S)
    return {**option, "text": found[1], "then": found[2]} if found else option


def cmd_new(args):
    path = ledger_path(args)
    in_parts = in_records(path) or not path.exists()
    if (args.template is None) == (args.source is None):
        raise Refusal(f"new needs --template with one of {', '.join(FORMS)}, or --from ID for a form that holds a "
                      "decision's card")
    form = blank_form(args.template, in_parts) if args.template else None
    if args.source:
        ledger = load(path)
        entry = find(ledger, args.source, path)
        detail = getattr(ledger, "details", {}).get(entry["id"], {})
        ask = record_from(entry, detail)["ask"]
        options = ask.get("options", [])
        if not detail.get("template"):
            # A card from before cards had fields can hold its letters, which the card now adds itself.
            options = [in_two({**option, "text": LETTERED.sub("", option["text"])}) for option in options]
        said = ask.get("recommendation_as_written")
        if said and options and not any("recommended" in option for option in options):
            # No option is named, so no field can hold these words as they are.
            print(f'note: {entry["id"]} recommends "{said}" without naming an option; flag the one it means as '
                  "recommended with because, or give no_recommendation", file=sys.stderr)
        # A version 7 ledger keeps a choice made without asking as one line; take its three fields back out of it.
        line = entry["kind"] == "decided" and re.fullmatch(r"Decided by (.+?[.!?])\s+(.+?)\s+To undo: (.+)",
                                                           ask.get("why", ""), re.S)
        if line:
            ask = {**ask, "by": line[1], "why": line[2], "undo": line[3]}
        # Options that a choice form could not take back fit the approval form, which needs no then.
        template = detail.get("template") or ("decided" if entry["kind"] == "decided" else
                                              "action" if entry["steps"] else
                                              "approval" if not all("then" in o for o in options)
                                              else "choice")
        form = blank_form(template, in_parts)
        form.update({name: value for name, value in {**ask, "tags": detail.get("tags")}.items() if value and name in form})
        if options:
            form["options"] = [{"text": option["text"], "then": HINTS["then"], **option} for option in options]
    print(json.dumps(form, indent=2, ensure_ascii=False))


def form_from(args):
    """The JSON object in the file submit was given."""
    try:
        raw = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
        form = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError) as err:
        raise Refusal(f"nothing was saved: {args.file} is not a form this script can read "
                      f"({getattr(err, 'strerror', None) or err}); print one with new --template NAME")
    template = form.get("template") if isinstance(form, dict) else None
    if not isinstance(template, str) or template not in FORMS:
        raise Refusal(f"nothing was saved: a form names its template, one of {', '.join(FORMS)}; print one with new "
                      "--template NAME")
    return template, form


def cmd_submit(args):
    path = ledger_path(args)
    ledger = load(path)
    in_parts = isinstance(ledger, Ledger)
    template, form = form_from(args)
    hints = hints_in(blank_form(template, True)) | hints_in(blank_form(template, False))
    blank = isinstance(form.get("blocks"), list) and any(str(name).strip() == "" for name in form["blocks"])
    form = filled({key: value for key, value in form.items() if key != "template"}, hints) or {}
    faults = form_problems(template, form, in_parts)
    faults += ["blocks holds a blank name; name the work that waits, or leave it out"] if blank else []
    args.kind = "decided" if template == "decided" else "ask"
    old = find(ledger, args.edit or args.replace, path) if args.edit or args.replace else None
    if old:
        faults += revision_problems(old, template, args)
    tags = list(dict.fromkeys(form.pop("tags", [])))
    given = {key: form.pop(key, None) for key in ("words", "where", "at", "holds")}
    if any("in_example" in option for option in form.get("options", [])):
        form["example"] = sentence(form.get("example", ""))
    args.at = args.at or given["at"]
    at = noted(faults, moment_from, args)
    direct = template == "direction"
    closing = getattr(args, "closing", None)
    number = ledger["nextId"] if closing is None else imported_number(args, ledger, path)
    record = {"id": old["id"] if old else f"D{number}", "kind": args.kind, "template": template, "tags": tags,
              "status": "answered" if direct else "standing" if template == "decided" else "open",
              "ask": {**({name: form.get(name, "") for name in ("decided", "by", "why", "undo")} if template == "decided"
                         else form), **{name: list(dict.fromkeys(form[name])) for name in ("after", "supersedes") if name in form},
                      "options": [{**option, "text": option.get("text", "")} for option in form.get("options", [])]},
              "determination": noted(faults, determination_from, args), "shown": None,
              "ruling": {"words": given["words"] or "", "where": given["where"], "at": at} if direct else None,
              "holds": given["holds"] or "", "consequences": [], "added": at}
    for option in record["ask"]["options"]:
        option.get("recommended", {}).setdefault("because", "")
    entry, detail = entry_from(record), detail_from(record)
    if template == "decided":
        detail["decided"].pop("options")
    if not in_parts:
        entry = in_one_string(entry)
    names = {"question": "decided" if template == "decided" else "holds" if direct else "question", "ifWait": "if_wait",
             "why": "why, with by and undo," if template == "decided" else "why", "tradeoff": "gives_up",
             "recommendation": "no_recommendation" if "no_recommendation" in record["ask"] else "because"}
    faults += cap_problems(entry, lambda name, index=None: names.get(name, name) + ("" if index is None else f"[{index}]"),
                           REASON_CAP)
    if direct and in_parts:
        entry["reading"] = {"holds": record["holds"], "shown": None, "vetoed": []}
        if given["holds"] and SECOND_SENTENCE.search(given["holds"].strip()):
            faults.append("holds is one sentence; say what now holds in one")
    if old:
        entry = {**old, **{key: entry[key] for key in (*SHOWN_FIELDS, "blocks", "after")}, "legacy": False,
                 "determination": entry["determination"] or old["determination"]}
        if args.replace and all(entry[key] == old[key] for key in SHOWN_FIELDS):
            faults.append(f"the form is {old['id']}'s card as it is; change a field, or use edit for blocks or after alone")
    if not old or entry["after"] != old["after"]:  # an ask answered since orders nothing, and the card may keep it
        faults += [fault.replace("--after", "after") for fault in after_problems(ledger, entry)]
    faults += [f"determination{fault.partition('determination')[2]}" for fault in shape_problems(entry, 0)
               if "].determination" in fault]
    faults += link_problems(ledger, path, entry, detail)
    if faults:
        raise Refusal(f"nothing was saved: {listed(faults)}")
    if closing:
        closing(args, entry, detail, in_parts)
    if args.edit:
        old.update(entry)
    else:
        if args.replace:
            entry.update(id=f"D{ledger['nextId']}", replaces=old["id"], shown=None, added=at)
            close_replaced(ledger, old, entry)
        ledger["entries"].append(entry)
        ledger["nextId"] = max(ledger["nextId"], number + 1)  # an imported number below it moves nothing
    if in_parts:
        ledger.details[entry["id"]] = detail
    if direct or closing and entry["status"] == "answered":
        supersede_declared(ledger, path, entry, detail["supersedes"], detail["supersedes_part"])
    save(path, ledger)
    print(f"{entry['id']} edited; its card is not yet shown" if args.edit else entry["id"])
    if to_confirm(entry):
        print(f"note: To confirm. {confirm_step(entry)}", file=sys.stderr)
    elif direct:
        print(f"note: show the owner once how you read their words: {entry['id']}: {sentence(entry['question'])}",
              file=sys.stderr)


def revision_problems(old, template, args):
    """Why a form cannot take the place of the card of the decision old."""
    if template == "direction" or (template == "decided") != (old["kind"] == "decided"):
        return [f"{old['id']} is {'a choice made without asking' if old['kind'] == 'decided' else 'an ask'}, which the "
                f"{template} form does not hold"]
    if args.replace and (old["kind"] != "ask" or old["status"] != "open"):
        return [f"replace needs an open ask, and {old['id']} is {old['status']}"]
    if args.edit and (old["status"] not in ACTIVE or old["shown"]):
        what = "was shown" if old["status"] in ACTIVE else f"is {old['status']}"
        return [f"{old['id']} {what}, so its card cannot change; " + (f"use replace {old['id']} FILE" if old["status"] == "open"
                                                                    else "submit a new decision, and once the owner "
                                                                    f"rules on it run supersede {old['id']} --by ID")]
    return []


def cmd_import(args):
    """A decision that was closed before the ledger held it, as one entry: a checked form, and the owner's words or
    the reason it was dropped."""
    path = ledger_path(args)
    ledger = load(path)
    if args.file is None:
        raise Refusal("nothing was saved: a decision is saved only from a checked form. Print one with new --template "
                      "NAME (choice, approval, action, direction or decided), fill it and run import FILE with "
                      "--ruling and --at, or --withdrawn and --at")
    import_form(args, path, ledger)


def closed_by(args):
    """Whether the decision import was given ended in a ruling, or False when it was withdrawn."""
    ruled = args.ruling is not None or args.ruling_file is not None
    if ruled == (args.withdrawn is not None):
        raise Refusal("import needs how the decision was closed: the owner's own words with --ruling TEXT or "
                      "--ruling-file FILE, or --withdrawn REASON for an ask that was dropped unanswered, not both "
                      "and not neither")
    if args.at is None:
        raise Refusal("import needs --at, when the owner ruled or the ask was dropped, with its offset, such as "
                      "2026-12-14T09:30:00-06:00; a decision still open or standing is written on a form and saved with submit")
    if args.kind == "decided" and not ruled:
        raise Refusal("a choice made without asking is closed only by the owner's veto: pass their words with "
                      "--ruling, or record a choice that still stands on the decided form")
    return ruled


def imported_number(args, ledger, path):
    """The number --id gives an imported decision, or the next free one."""
    if args.id is None:
        return ledger["nextId"]
    match = re.fullmatch(r"[Dd]([1-9][0-9]*)", args.id.strip())
    if not match:
        raise Refusal(f"--id {args.id} is not an id; write the number the owner knows the decision by as D19, "
                      f"or leave --id out for the next free id, D{ledger['nextId']}")
    number = int(match.group(1))
    if any(entry["id"] == f"D{number}" for entry in ledger["entries"]):
        find(ledger, args.id, path)  # name the current ask if this one was replaced
        raise Refusal(f"D{number} is already in the ledger, and an id is used once; leave --id out for the "
                      f"next free id, D{ledger['nextId']}")
    return number


def import_form(args, path, ledger):
    """Save a checked form as a decision already closed: the form is checked as submit checks it, then takes its
    ruling or withdrawal, in one save."""
    if not isinstance(ledger, Ledger) and (args.choice is not None or args.holds is not None):
        raise Refusal(f"nothing was saved: a version {SCHEMA_VERSION} ledger has no place for "
                      f"{'--choice' if args.choice is not None else '--holds'}; run migrate first, or leave it out")
    if args.question is not None or args.kind is not None:
        raise Refusal("nothing was saved: the form says what was decided and by whom, so leave --question and --kind "
                      "out")
    args.edit, args.replace, args.closing = None, None, close_imported
    cmd_submit(args)


def close_imported(args, entry, detail, in_parts):
    """Give the decision a checked form holds the ruling or withdrawal that closed it."""
    if detail["template"] == "direction":
        given = (args.ruling, args.ruling_file, args.withdrawn, args.choice, args.holds, args.where)
        if any(value is not None for value in given):
            raise Refusal("nothing was saved: a direction form holds the owner's words, where they said them and what "
                          "holds, so import takes no --ruling, --where, --choice, --holds or --withdrawn with it")
        if args.at is None:
            raise Refusal("import needs when the owner said it, with --at or the form's at")
        return
    if not closed_by(args):
        if args.choice is not None or args.holds is not None:
            raise Refusal("nothing was saved: a withdrawn ask takes no --choice or --holds")
        if not args.withdrawn.strip():
            raise Refusal("--withdrawn needs the reason the ask was dropped, and what replaced it")
        entry.update(status="withdrawn", withdrawn={"at": entry["added"], "reason": args.withdrawn})
        return
    text = text_from(args, "ruling", "ruling")
    if text is None or not text.strip():
        raise Refusal("import needs the owner's own words: pass them with --ruling TEXT or --ruling-file FILE")
    entry.update(status="answered" if entry["kind"] == "ask" else "vetoed", consequences=None,
                 ruling={"text": text, "at": entry["added"], "where": args.where})
    if entry["kind"] == "ask":
        if in_parts:  # version 7 keeps the words alone, as answer does there
            read_answer(args, entry, detail, "" if args.holds is None else holds_from(args.holds))
    elif args.choice is not None or args.holds is not None:
        raise Refusal("nothing was saved: a veto takes no --choice or --holds")


def cmd_card(args):
    path = ledger_path(args)
    ledger = load(path)
    if args.unshown == bool(args.ids):
        raise Refusal("card needs the ids of the entries to print, or --unshown for every open ask and standing "
                      "choice the owner has not seen, not both and not neither")
    chosen = [e for e in ledger["entries"] if e["status"] in ACTIVE and e["shown"] is None] if args.unshown else \
        [find(ledger, ident, path) for ident in args.ids]
    if chosen:
        require_publication(ledger, path)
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
              "so the card above is incomplete; fill the form new --from ID prints, then use replace if it was shown, "
              "otherwise edit, before you show it", file=sys.stderr)
    for entry in ledger["entries"] if args.unshown else []:
        if entry["status"] in ACTIVE and claimed(entry):
            print(f"note: {unconfirmed(entry['id'])}", file=sys.stderr)


def cmd_notes(args):
    path = ledger_path(args)
    ledger = load(path)
    entry = find(ledger, args.id, path, history=True)
    target = notes_path(path, entry["id"])
    if not target.exists():
        text = (f"# {entry['id']} notes: {one_line(entry['question'])}\n\nThe owner's page does not show this file. "
                "Keep here what the owner does not need in order to choose.\n\n## Evidence\n\n\n## Ruled out\n\n\n"
                "## What each answer sets in motion\n\n")
        write_atomically(target, text.encode("utf-8"), keep_previous=False, like=path)
        write_page(ledger, path)
    print(target)


def cmd_shown(args):
    path = ledger_path(args)
    ledger = load(path)
    if args.all == bool(args.ids):
        raise Refusal("shown needs the ids of the cards you put in front of the owner, or --all for every open ask "
                      "and standing choice not yet shown, not both and not neither")
    if args.claim and (args.all or args.where is not None):
        raise Refusal("shown --claim names each card about to be sent and takes neither --all nor --where; record the "
                      "place with shown --where once it arrives")
    if not args.claim and (args.where is None or not args.where.strip()):
        raise Refusal("shown needs --where with the place the owner saw the cards: a link to the reply, the "
                      "conversation's link or id, or the published page's address, so list --not-shown-in can tell one "
                      "conversation from another")
    if not args.claim and args.where.strip() == CLAIMED:
        raise Refusal("--where names the place the owner saw the card, and this text marks a claim; pass --claim to "
                      "claim a card you are about to send")
    chosen = [e for e in ledger["entries"] if e["status"] in ACTIVE and e["shown"] is None] if args.all else \
        [find(ledger, ident, path) for ident in args.ids]
    stamp = moment_from(args)
    settled = [e["id"] for e in chosen if args.claim and (delivered(e) or e["status"] not in ACTIVE)]
    if settled:
        raise Refusal(f"nothing to claim on {', '.join(settled)}: the card was shown or the decision is closed")
    for entry in chosen if not args.claim and not args.reconciled else []:
        if claimed(entry) and (claim := open_claim(path, entry["id"])):
            raise Refusal(f"nothing was marked: run {claim['run']} claimed {entry['id']} and is still open, so only its "
                          f"reconcile-card --claim {claim['id']} --receipt <the message's ID> can confirm the delivery. "
                          "Marked by hand, the owner's answer could not be recorded")
    readings = [e for e in chosen if to_confirm(e)]
    if unwritten := [e["id"] for e in readings if not e["reading"]["holds"]]:
        raise Refusal(f"nothing was marked: {', '.join(unwritten)} has no sentence for what now holds, so there is "
                      f"nothing to have shown; write it with answer {unwritten[0]} --holds SENTENCE")
    if len(chosen) > len(readings):  # a line that says what holds is not on the page yet
        require_publication(ledger, path)
    for entry in chosen:
        stamped = {"at": stamp, "where": CLAIMED if args.claim else args.where}
        if to_confirm(entry):
            entry["reading"]["shown"] = stamped  # the card's own showing stays as recorded
        else:
            entry["shown"] = stamped
    if chosen:
        save(path, ledger)
    print(("claimed: " if args.claim else "marked shown: ") + (", ".join(e["id"] for e in chosen) or "nothing was waiting"))


def cmd_refer(args):
    path = ledger_path(args)
    ledger = load(path)
    entry = find(ledger, args.id, path)
    if entry["status"] != "open":
        raise Refusal("only an open ask can be referred for evidence or advice")
    advice = {"party": args.party, "where": args.where}
    if entry.get("consultation", advice) != advice:
        raise Refusal("keep the original consultation; record additional advice in notes")
    entry["consultation"] = advice
    save(path, ledger)
    print(f"{entry['id']} remains open")


def conflict_path(path, entry):
    return notes_path(path, entry["id"]).with_suffix(".conflict.json")


def has_conflict(path, entry):
    """A rejected owner answer still disputes this ruling until explicit supersession."""
    if entry["status"] != "answered" or entry["supersededBy"]:
        return False
    try:
        conflict_path(path, entry).stat()
    except FileNotFoundError:
        return False
    return True


def conflict_move(path, old, new, moved, held_in, keepers):
    """Where the file that holds a second answer to the decision numbered old goes when one decision, moved, leaves
    that number for new: (from, to), or None when there is no file or it is not moved's. Only an answered ask has
    one, and the file does not say which it disputes. So this refuses when a decision that stays old, one of
    keepers, {where it is held: decision}, is answered too, unless each has a file, and when a file has the new
    name. It writes nothing: a caller checks every move before its first write and moves before it saves."""
    source, target = (conflict_path(path, {"id": ident}) for ident in (old, new))
    if not source.exists() or moved.get("status") != "answered":
        return None
    taken = os.path.lexists(target)
    if rivals := [str(where) for where, keeper in keepers.items() if keeper.get("status") == "answered"]:
        if taken:
            return None
        raise Refusal(f"nothing was changed: {source} holds a second owner answer to {old}, and does not say whether "
                      f"it disputes the answered ask in {held_in}, which becomes {new}, or the one in "
                      f"{' or '.join(rivals)}. If the first, rename it {target.name}. If the other, move it out of "
                      f"{source.parent} and put it back after this command. Then run this command again")
    if taken:
        raise Refusal(f"nothing was changed: {source} holds a second owner answer to {old}, which becomes {new}, and "
                      f"{target} is in the way. Move that file away if it belongs to no decision, then run this "
                      "command again")
    return source, target


def cmd_answer(args):
    path = ledger_path(args)
    ledger = load(path)
    entry = find(ledger, args.id, path)
    if entry["kind"] != "ask":
        raise Refusal(f"{entry['id']} is a choice the agent made, which the owner vetoes; run veto {entry['id']} "
                      "with the owner's words")
    if to_confirm(entry) and args.holds is not None and args.ruling is None and args.ruling_file is None:
        reword(args, path, ledger, entry)  # a sentence alone; other words from the owner are a second answer
        return
    if entry["status"] == "answered":
        if not entry["supersededBy"] and args.source == "owner" and (args.where or "").strip():
            other = ruling_from(args, "answer", entry["id"])
            if other["text"].strip() != entry["ruling"]["text"].strip():
                candidate = dict(entry, ruling=other)
                found = ledger_problems(dict(ledger, entries=[candidate if e is entry else e for e in ledger["entries"]]))
                if found:
                    raise Refusal(found[0])
                if not has_conflict(path, entry):
                    write_atomically(conflict_path(path, entry), json.dumps(other).encode(), keep_previous=False, like=path)
                raise Refusal(f"{entry['id']} is answered once; conflict recorded. Get a new owner ruling, then "
                              f"supersede {entry['id']} --by NEW before acting")
        how = f"; to say what now holds before the owner sees it, pass --holds alone" if to_confirm(entry) else ""
        raise Refusal(f"{entry['id']} was answered on {entry['ruling']['at']} and an ask is answered once; if the "
                      f"owner changed their mind, submit a new ask that says what changed{how}")
    if entry["status"] == "withdrawn":
        raise Refusal(f"{entry['id']} was withdrawn on {entry['withdrawn']['at']}; if it still needs an answer, submit "
                      "a new ask")
    if entry["shown"] is None:
        raise Refusal(f"{entry['id']}'s current card is not recorded as shown, so the owner has not seen what they "
                      f"would be answering; show them the card, record it with shown {entry['id']} --where <a link to "
                      f"your reply, or this conversation's link or id>, then answer")
    if claimed(entry):
        raise Refusal(f"{unconfirmed(entry['id'])}, then answer")
    own = args.choice == "other" or args.holds is not None
    if own and not isinstance(ledger, Ledger):
        raise Refusal(f"nothing was saved: a version {SCHEMA_VERSION} ledger has no place for "
                      f"{'--choice other' if args.choice == 'other' else '--holds'}; run migrate first, or record "
                      "the owner's words with answer without it")
    holds = "" if args.holds is None else holds_from(args.holds)
    if args.choice == "other":
        args.source = args.source or "owner"  # it says these are the owner's own words
    entry["ruling"] = ruling_from(args, "answer", entry["id"])
    if args.source != "owner" or not (args.where or "").strip():
        raise Refusal("answer needs --source owner and --where naming the owner's message; use refer for advice")
    entry["status"] = "answered"
    whole = list(dict.fromkeys(one.strip().upper() for one in args.supersedes or []))
    parts = [{"id": ident.strip().upper(), "part": one_line(part)} for ident, part in args.supersedes_part or []]
    said = ""
    if isinstance(ledger, Ledger):
        detail = ledger.details.setdefault(entry["id"], {})
        said = read_answer(args, entry, detail, holds)
        declared = [ident for ident in detail.get("supersedes", []) if ruled(find(ledger, ident, path, history=True))]
        named = {item["id"] for item in parts}
        parts += [item for item in detail.get("supersedes_part", []) if item["id"] not in named
                  and ruled(find(ledger, item["id"], path, history=True))]
        detail["supersedes_part"] = parts
        supersede_declared(ledger, path, entry, [ident for ident in declared if ident not in whole], [])
    elif args.choice or parts:  # --choice other and --holds were refused above
        raise Refusal(f"nothing was saved: a version {SCHEMA_VERSION} ledger has no place for "
                      f"{'--choice' if args.choice else '--supersedes-part'}; run migrate first, or leave it out")
    else:
        declared = []
    supersede_declared(ledger, path, entry, whole, parts, "answer without --supersedes {0}, then run supersede {0} "
                       "--drop-open --by")
    whole = list(dict.fromkeys([*declared, *whole]))
    if isinstance(ledger, Ledger):
        detail["supersedes"] = whole
    save(path, ledger)
    print(f"{entry['id']} answered{said}" + (f"; superseded {', '.join(whole)}" if whole else "")
          + "".join(f"; superseded in part {item['id']}, which stays in force: {item['part']}" for item in parts)
          + (f". To confirm. {confirm_step(entry)}" if to_confirm(entry) else ""))
    resting_on(ledger, path, whole)
    status = publication_status(ledger, path)
    if not status["ready"]:
        print(f"Answer saved. {status['action']}", file=sys.stderr)


def read_answer(args, entry, detail, holds):
    """Record on a version 8 decision what the owner's words pick: the option and, as what holds, its text when
    they do nothing but pick it. Other words are the lead's reading, not in force until the owner has seen it.
    Returns what to print after the decision's id."""
    index = by_words = None
    if entry["options"]:
        by_words = words_pick(entry, entry["ruling"]["text"])
        if args.choice is None and by_words is None:
            raise Refusal(f"nothing was saved: the words do not by themselves pick one option of {entry['id']}. Pass "
                          "--choice LETTER for the option you read in them, or --choice other, with --holds SENTENCE "
                          "for what now holds; the words are kept as written and are not in force until the owner has "
                          "seen that sentence")
        if args.choice != "other":
            index = by_words if args.choice is None else choice_from(args.choice, entry, by_words)
    elif args.choice and args.choice != "other":
        raise Refusal(f"nothing was saved: {entry['id']} has no options, so it takes no --choice")
    if index is not None:
        detail["choice"] = index
    if index is not None and index == by_words:
        if args.holds is not None:
            raise Refusal(f"nothing was saved: the words pick ({letter(index)}), whose text is what holds; leave "
                          "--holds out, or pass --choice other when the answer says more than the pick")
        detail.update(chosen(entry, index))
        return f": ({letter(index)}) {one_line(detail['holds']).rstrip('.')}"
    if entry["options"] or args.choice == "other" or args.holds is not None:
        entry["reading"] = {"holds": holds, "shown": None, "vetoed": []}
    return ""


def holds_from(text):
    """The sentence --holds gives, or a Refusal when it is not one sentence within its cap."""
    text = text.strip()
    if not text or "\n" in text or SECOND_SENTENCE.search(text) or words(text) > HOLDS_CAP:
        raise Refusal(f"nothing was saved: --holds is one sentence of at most {HOLDS_CAP} words, saying what now "
                      "holds")
    return text


def read_line(entry):
    """The line that shows the owner once how their own words were read."""
    return f"{entry['id']}: I read your answer as: {sentence(entry['reading']['holds'])} Reply 'no' to correct it."


def confirm_step(entry):
    """What is left before a decision answered in the owner's own words is in force."""
    ident = entry["id"]
    if not entry["reading"]["holds"]:
        return f"Write what now holds with answer {ident} --holds SENTENCE, then show it once."
    return f'Show once:\n  "{read_line(entry)}"\nThen record where with shown {ident} --where LINK.'


def rewritten(ledger, entry, holds):
    """Put holds, or nothing, in place of the sentence of a decision to confirm. A direction is named by it."""
    entry["reading"].update(holds=holds, shown=None)
    if ledger.details.get(entry["id"], {}).get("template") == "direction":
        entry["question"] = holds or one_line(entry["ruling"]["text"])


def reword(args, path, ledger, entry):
    """answer ID --holds on a decision to confirm: the sentence changes, and the owner's words stay as recorded."""
    kept = ("ruling", "ruling_file", "where", "at", "supersedes", "supersedes_part")
    if any(getattr(args, name) is not None for name in kept) or args.choice not in (None, "other"):
        raise Refusal(f"nothing was saved: {entry['id']} already holds the owner's words and where they said them; "
                      "pass --holds alone")
    rewritten(ledger, entry, holds_from(args.holds))
    if args.choice == "other":
        ledger.details.get(entry["id"], {}).pop("choice", None)
    save(path, ledger)
    print(f"{entry['id']}: To confirm. {confirm_step(entry)}")


def choice_from(given, entry, by_words):
    """The position of the option --choice gives, refused when the words alone pick another."""
    found = re.fullmatch(r"\(?([a-z])\)?", given.strip(), re.I)
    at = ord(found[1].lower()) - ord("a") if found else -1
    if not 0 <= at < len(entry["options"]):
        raise Refusal(f"nothing was saved: --choice {given} names no option; {entry['id']} has (a) to "
                      f"({letter(len(entry['options']) - 1)})")
    if by_words not in (None, at):
        raise Refusal(f"nothing was saved: --choice {given} is not what the owner's words name, ({letter(by_words)}); "
                      "leave --choice out")
    return at


def supersede_declared(ledger, path, entry, whole, parts, drop_hint="drop them as replaced by"):
    """Mark each decision in whole as superseded by the ruling entry, and check that it may replace each part in
    parts, whose decisions stay in force."""
    try:
        for ident in whole:
            superseding(ledger, path, ident, entry, entry["ruling"]["at"], drop_hint=drop_hint.format(ident))
        for item in parts:
            if not item["part"].strip() or words(item["part"]) > PART_CAP:
                raise Refusal(f"--supersedes-part {item['id']} names the part replaced, in 1 to {PART_CAP} words")
            replaceable(ledger, path, item["id"], entry)
    except Refusal as refusal:
        raise Refusal(f"nothing was saved: {refusal}")


def cmd_veto(args):
    path = ledger_path(args)
    ledger = load(path)
    entry = find(ledger, args.id, path)
    if entry["kind"] != "decided" and "reading" in entry:
        veto_reading(args, path, ledger, entry)
        return
    if entry["kind"] != "decided":
        raise Refusal(f"{entry['id']} is an ask, which the owner answers; run answer {entry['id']} with the owner's "
                      "words")
    if entry["status"] == "vetoed":
        raise Refusal(f"{entry['id']} was vetoed on {entry['ruling']['at']}; if the owner now wants the choice back, "
                      "submit a new decision that says so")
    if entry["status"] == "superseded":
        raise Refusal(f"{entry['id']} was superseded by {entry['supersededBy']['by']} on "
                      f"{entry['supersededBy']['at']}, so it no longer stands; there is nothing left to veto")
    entry["ruling"] = ruling_from(args, "veto", entry["id"])
    entry["status"] = "vetoed"
    save(path, ledger)
    criteria = (entry["determination"] or {}).get("criteria")
    print(f"{entry['id']} vetoed" + (f"; work resting on {', '.join(criteria)} is invalid until checked again"
                                     if criteria else ""))


def veto_reading(args, path, ledger, entry):
    """The owner says no to the sentence their answer was read as: keep it with their objection, and wait for a new
    one. Their answer stands as recorded."""
    if entry["supersededBy"]:
        raise Refusal(f"{entry['id']} was superseded by {entry['supersededBy']['by']}, so nothing rests on its "
                      "sentence")
    if not entry["reading"]["holds"]:
        raise Refusal(f"{entry['id']} has no sentence to veto; write one with answer {entry['id']} --holds SENTENCE")
    ruling = ruling_from(args, "veto", entry["id"])
    entry["reading"]["vetoed"].append({"holds": entry["reading"]["holds"], "words": ruling["text"],
                                       "where": ruling["where"], "at": ruling["at"]})
    rewritten(ledger, entry, "")
    ledger.details.get(entry["id"], {}).pop("choice", None)  # the owner rejected the reading that chose it
    save(path, ledger)
    print(f"{entry['id']}: the sentence is vetoed. To confirm. {confirm_step(entry)}")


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


def cmd_replace(args):
    """Close an open ask and give the form that replaces its card the next id."""
    args.edit, args.replace = None, args.id
    cmd_submit(args)


def cmd_edit(args):
    """Put a form in place of a card the owner has not seen, or change what a decision blocks or waits on."""
    moved = args.blocks or args.no_blocks or args.after or args.no_after
    if args.file is not None:
        if moved:
            raise Refusal("nothing was changed: a form holds blocks and after, so pass the form alone")
        args.edit, args.replace, args.at = args.id, None, None
        cmd_submit(args)
        return
    if any(getattr(args, name) not in (None, []) for name in ("level", "row", "policy_version", "criteria", "evidence")):
        raise Refusal("nothing was changed: the determination flags go with a form, as edit ID FILE")
    path = ledger_path(args)
    ledger = load(path)
    entry = find(ledger, args.id, path)
    if entry["status"] not in ACTIVE:
        raise Refusal(f"{entry['id']} is {entry['status']}, so it is closed and edit does not change it; submit a new "
                      "decision instead")
    if not moved:
        raise Refusal(f"nothing to edit on {entry['id']}: pass --block, --no-blocks, --after or --no-after; its card "
                      f"changes on a form, which new --from {entry['id']} prints and edit {entry['id']} FILE saves")
    faults = []
    if (args.blocks and args.no_blocks) or (args.after and args.no_after):
        faults.append("pass --block or --no-blocks, and --after or --no-after, not both of a pair")
    if args.blocks and entry["kind"] == "decided":
        faults.append(f"{entry['id']} is a choice the agent made, which holds nothing up, so it takes no --block")
    revised = dict(entry)
    if args.blocks or args.no_blocks:
        revised["blocks"] = [] if args.no_blocks else args.blocks
    if args.after or args.no_after:
        revised["after"] = [] if args.no_after else list(dict.fromkeys(args.after))
        faults += after_problems(ledger, revised)
    faults += shape_problems(revised, ledger["entries"].index(entry))
    if faults:
        raise Refusal(f"nothing was changed: {listed(faults)}")
    entry.update(revised)
    save(path, ledger)
    print(f"{entry['id']} edited")


# --------------------------------------------------------------------------
# What a ruling set in motion, and what a later ruling replaces
# --------------------------------------------------------------------------

def capped(text, name, what):
    """text without the space around it, a Refusal when it is empty or over its cap."""
    text = (text or "").strip()
    flag = CONSEQUENCE_FLAGS[name]
    if not text:
        raise Refusal(f"{what} needs {flag}")
    if words(text) > CONSEQUENCE_CAPS[name]:
        raise Refusal(f"{flag} is {words(text)} words and a follow-up gives it {CONSEQUENCE_CAPS[name]}; keep the "
                      "fact and put the rest in the entry's notes file (decisions.py notes <id>)")
    return text


def proof_from(text, name, what):
    """Evidence or an outcome that says what happened: at least three words that are not all claims such as
    `done` or `tested`. The words cannot show it is true; they make a claim someone else can check."""
    text = capped(text, name, what)
    found = [word.strip(".,;:!") for word in text.casefold().split()]
    if len(found) < 3 or all(word in STOCK_EVIDENCE for word in found):
        raise Refusal(f"{CONSEQUENCE_FLAGS[name]} for {what} only claims the result ({one_line(text, 30)}); say what was "
                      "run or seen: a commit or pull request, a command and what it printed, or a link")
    return text


def find_follow_up(ledger, cid, path):
    """(entry, consequence) for an id such as D4.1."""
    match = CONSEQUENCE_ID.match(cid.strip().upper())
    if not match:
        raise Refusal(f"{cid} is not a follow-up id, which is its decision's id and a number such as D4.1; run "
                      "obligations to list what is owed")
    entry = find(ledger, match.group(1), path)
    for item in entry["consequences"] or []:
        if item["id"] == f"{entry['id']}.{match.group(2)}":
            return entry, item
    have = ", ".join(item["id"] for item in entry["consequences"] or []) or "none yet"
    raise Refusal(f"{entry['id']} holds no follow-up {cid.strip().upper()}; its follow-ups are {have}")


def tasks_from(args):
    return list(dict.fromkeys(name.strip() for name in args.tasks or [] if name.strip()))


def cmd_consequence(args):
    path = ledger_path(args)
    ledger = load(path)
    entry = find(ledger, args.id, path)
    if entry["supersededBy"]:
        raise Refusal(f"{entry['id']} cannot take a follow-up: {entry['supersededBy']['by']} replaced it; record the "
                      f"follow-up on {entry['supersededBy']['by']}")
    if entry["status"] not in ("answered", "vetoed", "standing"):
        why = {"open": "the owner has not ruled on it yet; answer it first, since a follow-up is what a ruling sets in "
                       "motion", "withdrawn": "it was withdrawn, so nothing follows"}[entry["status"]]
        raise Refusal(f"{entry['id']} cannot take a follow-up: {why}")
    what = capped(args.what, "what", "a follow-up")
    tasks = tasks_from(args)
    party, action = (args.party or "").strip(), (args.next_action or "").strip()
    if args.kind == "referral":
        party, action = capped(party, "party", "a referral"), capped(action, "next", "a referral")
    elif party or action:
        raise Refusal(f"--party and --next belong to a referral, the hand-off to someone outside the owner and the "
                      f"run; a {args.kind} follow-up takes --what{' and --task' if args.kind == 'work' else ''}")
    if args.kind == "none" and tasks:
        raise Refusal("--task links work, and a follow-up that says nothing follows has none; record the work with "
                      "--kind work")
    items = entry["consequences"] or []
    live = [item for item in items if item["state"] != "dropped"]
    if args.kind == "none" and live:
        raise Refusal(f"{entry['id']} already has {live[0]['id']}, so it cannot also say nothing follows; drop "
                      f"{live[0]['id']} first, or record this as work or a referral")
    if args.kind != "none" and any(item["kind"] == "none" for item in live):
        raise Refusal(f"{entry['id']} says nothing follows ({next(i for i in live if i['kind'] == 'none')['id']}); drop "
                      "that first, or the ledger would say both")
    at = moment_from(args)
    number = 1 + max((int(item["id"].partition(".")[2]) for item in items), default=0)
    item = {"id": f"{entry['id']}.{number}", "kind": args.kind, "what": what, "tasks": tasks, "party": party,
            "next": action, "state": "resolved" if args.kind == "none" else "open", "added": at, "implemented": None,
            "verified": None, "resolved": {"at": at, "outcome": what} if args.kind == "none" else None, "dropped": None}
    entry["consequences"] = items + [item]
    save(path, ledger)
    print(item["id"])


def cmd_update(args):
    path = ledger_path(args)
    ledger = load(path)
    entry, item = find_follow_up(ledger, args.id, path)
    if item["state"] not in OPEN_STATES:
        raise Refusal(f"{item['id']} is {item['state']}, so it is closed and update does not change it; record a new "
                      "follow-up with consequence instead")
    if args.tasks and args.no_tasks:
        raise Refusal("pass --task or --no-tasks, not both")
    if item["kind"] == "none":
        raise Refusal(f"{item['id']} says nothing follows, so there is nothing to update; drop it and record the "
                      "follow-up")
    if item["kind"] == "work" and (args.party is not None or args.next_action is not None):
        raise Refusal(f"{item['id']} is work, which has no --party or --next; those belong to a referral")
    changes = {}
    if args.what is not None:
        changes["what"] = capped(args.what, "what", item["id"])
    if args.party is not None:
        changes["party"] = capped(args.party, "party", item["id"])
    if args.next_action is not None:
        changes["next"] = capped(args.next_action, "next", item["id"])
    if args.tasks or args.no_tasks:
        changes["tasks"] = [] if args.no_tasks else tasks_from(args)
    if not changes:
        raise Refusal(f"nothing to update on {item['id']}: pass one of --what, --task, --no-tasks, --party or --next")
    item.update(changes)
    save(path, ledger)
    print(f"{item['id']} updated")


def cmd_implemented(args):
    path = ledger_path(args)
    ledger = load(path)
    entry, item = find_follow_up(ledger, args.id, path)
    if item["kind"] != "work":
        raise Refusal(f"{item['id']} is a {item['kind']} follow-up, and only approved work is implemented; a referral "
                      f"is closed with resolve {item['id']} --outcome")
    if item["state"] != "open":
        raise Refusal(f"{item['id']} is {item['state']}; only work that is still open is marked implemented"
                      + (f", and verified {item['id']} --evidence comes next" if item["state"] == "implemented" else ""))
    evidence = proof_from(args.evidence, "evidence", f"implemented {item['id']}")
    item.update(state="implemented", implemented={"at": moment_from(args), "evidence": evidence})
    save(path, ledger)
    print(f"{item['id']} implemented, awaiting proof")


def cmd_verified(args):
    path = ledger_path(args)
    ledger = load(path)
    entry, item = find_follow_up(ledger, args.id, path)
    if item["kind"] != "work":
        raise Refusal(f"{item['id']} is a {item['kind']} follow-up, and only approved work is verified")
    if item["state"] != "implemented":
        raise Refusal(f"{item['id']} is {item['state']}; work is verified only after it is implemented, with "
                      f"implemented {item['id']} --evidence naming the change" if item["state"] == "open"
                      else f"{item['id']} is {item['state']}; only implemented work is verified")
    evidence = proof_from(args.evidence, "evidence", f"verified {item['id']}")
    if one_line(evidence).casefold() == one_line(item["implemented"]["evidence"]).casefold():
        raise Refusal(f"--evidence repeats the evidence of the change; verification is a check of it that is not the "
                      "change itself, such as a test run, the rendered result or a reviewer's pass")
    item.update(state="verified", verified={"at": moment_from(args), "evidence": evidence})
    save(path, ledger)
    print(f"{item['id']} verified")


def cmd_resolve(args):
    path = ledger_path(args)
    ledger = load(path)
    entry, item = find_follow_up(ledger, args.id, path)
    if item["kind"] != "referral":
        raise Refusal(f"{item['id']} is a {item['kind']} follow-up; work is closed with implemented and then "
                      "verified, and resolve closes a referral")
    if item["state"] != "open":
        raise Refusal(f"{item['id']} is already {item['state']}")
    outcome = proof_from(args.outcome, "outcome", f"resolved {item['id']}")
    item.update(state="resolved", resolved={"at": moment_from(args), "outcome": outcome})
    save(path, ledger)
    print(f"{item['id']} resolved")


def cmd_drop(args):
    path = ledger_path(args)
    ledger = load(path)
    entry, item = find_follow_up(ledger, args.id, path)
    if item["state"] not in OPEN_STATES + ("resolved",) or item["state"] == "resolved" and item["kind"] != "none":
        raise Refusal(f"{item['id']} is already {item['state']}, so it is closed")
    item.update(state="dropped", dropped={"at": moment_from(args), "reason": capped(args.reason, "reason", "drop")})
    save(path, ledger)
    print(f"{item['id']} dropped")


def superseding(ledger, path, ident, new, at, reason="", drop_open=False,
                drop_hint="pass --drop-open to drop them as replaced by"):
    """Mark the decision ident as superseded by the ruling new, in memory, or refuse and say why. Returns the
    superseded entry and the ids of the follow-ups dropped with it."""
    old = replaceable(ledger, path, ident, new)
    owed = [item for item in old["consequences"] or [] if item["state"] in OPEN_STATES]
    if owed and not drop_open:
        raise Refusal(f"{old['id']} still owes {', '.join(item['id'] for item in owed)}; settle each with verified, "
                      f"resolve or drop, or {drop_hint} {new['id']}, then record what {new['id']} sets in motion "
                      "with consequence")
    for item in owed:
        item.update(state="dropped", dropped={"at": at, "reason": f"Replaced by {new['id']}."})
    old["supersededBy"] = {"by": new["id"], "at": at, "reason": reason.strip()}
    if old["status"] == "standing":
        old["status"] = "superseded"
    return old, [item["id"] for item in owed]


def replaceable(ledger, path, ident, new):
    """The decision ident, once it is sure that the ruling new may supersede it; a Refusal that says why not."""
    old = find(ledger, ident, path)
    if old["id"] == new["id"]:
        raise Refusal(f"{old['id']} cannot supersede itself; name the later ruling with --by")
    if old["status"] not in ("answered", "standing"):
        raise Refusal(f"{old['id']} is {old['status']}, and only a decision in force is superseded: an answered ask "
                      "or a choice that stands")
    for entry in (old, new):
        if entry["supersededBy"]:
            raise Refusal(f"{entry['id']} was superseded by {entry['supersededBy']['by']}; use the current ruling")
    if new["status"] not in ("answered", "vetoed"):
        raise Refusal(f"{new['id']} is {new['status']}, and only a ruling the owner has made supersedes a decision; "
                      "record the owner's words with answer or veto first")
    if has_conflict(path, new):
        raise Refusal(f"{new['id']} has conflicting answers; reconcile it before using it as a ruling")
    if parse_moment(new["ruling"]["at"]) < parse_moment(ruled_at(old)):
        raise Refusal(f"{new['id']} was ruled on {new['ruling']['at']}, before {old['id']} on {ruled_at(old)}, so it "
                      "is not the later ruling; check which decision replaces which")
    return old


def cmd_supersede(args):
    path = ledger_path(args)
    ledger = load(path)
    new = find(ledger, args.by, path)
    old, dropped = superseding(ledger, path, args.id, new, moment_from(args), args.reason or "", args.drop_open)
    save(path, ledger)
    print(f"{old['id']} superseded by {new['id']}" + (f"; dropped {', '.join(dropped)}" if dropped else ""))
    resting_on(ledger, path, [old["id"]])


def cmd_obligations(args):
    path = ledger_path(args)
    ledger = load(path)
    owed, missing = follow_ups(ledger)
    if args.json:
        c = counts(ledger)
        keys = ("open", "answered", "decided", "unshown", "followUps", "toDo", "awaitingProof", "referred",
                "missingLinks", "superseded")
        print(json.dumps({"counts": {key: c[key] for key in keys}, "followUps": owed, "missingLinks": missing},
                         indent=2, ensure_ascii=False))
        return
    print("\n".join(owed_lines(ledger)) or "Nothing is owed after a ruling.")


def write_page(ledger, path):
    write_atomically(path.with_name(RENDERED_NAME), render(ledger, path).encode("utf-8"), keep_previous=False,
                     like=path)


def file_delivery_available(root):
    try:
        discovery = root / ".nthplusio-skills" / "discovery.json"
        data = json.loads(discovery.read_text(encoding="utf-8"))
        if data["schema_version"] not in (1, 2) or not data["harnesses"]:
            return False
        for facts in data["harnesses"].values():
            destinations = facts["artifacts"]
            if not isinstance(destinations, list) or any(item["id"] not in ("local-file", "local-html-file")
                                                        for item in destinations):
                return False
        return True
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def require_publication(ledger, path):
    status = publication_status(ledger, path)
    if not status["ready"]:
        raise Refusal(status["action"])


def blocker_revisions(ledger, path):
    for entry in ledger["entries"]:
        if entry["blocks"]:
            fields = {key: value for key, value in entry.items() if key != "shown"}
            fields["detail"] = notes_shown(ledger, path, entry)
            yield entry, hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def publication_status(ledger, path):
    """Compare the document an owner should see with the file and last confirmed upload."""
    path = Path(path)
    page = path.with_name(RENDERED_NAME)
    root = repository(path.parent)
    mode = settings(root)["publication"] if root else "file"
    document = mode == "document" or bool(ledger.get("documentRequired") or ledger["published"])
    needs_destination = mode == "auto" and not document and (
        "documentRequired" not in ledger or not file_delivery_available(root))
    content = render(ledger, path).encode("utf-8")
    revision = hashlib.sha256(content).hexdigest()
    action = ""
    if ledger["entries"]:
        try:
            current = page.is_file() and page.read_bytes() == content
        except OSError:
            current = False
        if not current:
            action = f"Run decisions.py render to refresh {page}, then check publication again."
        elif needs_destination:
            action = "Resolve artifacts with harness-discovery; run decisions.py publication --document or --file."
        elif document and (not ledger["published"] or ledger.get("publishedRevision") != revision):
            target = ledger["published"] or "a new decisions document"
            action = (f"Publish {page} to {target}, then record success with decisions.py publish URL "
                      f"--revision {revision}.")
    pending = set()
    if action and document and ledger.get("publishedRevision") != revision:
        published = set(ledger.get("publishedBlockers", []))
        for entry, digest in blocker_revisions(ledger, path):
            if digest not in published:
                pending.update(entry["blocks"])
    return {"ready": not action, "action": action, "path": str(page), "revision": revision,
            "pendingBlocks": sorted(pending),
            "publishedRevision": ledger.get("publishedRevision"), "url": ledger["published"] if document else None,
            "document": document, "needsDestination": needs_destination}


def cmd_publication(args):
    path = ledger_path(args)
    ledger = load(path)
    if args.file:
        root = repository(path.parent)
        mode = settings(root)["publication"] if root else "file"
        if mode == "document" or ledger.get("documentRequired") or ledger["published"]:
            raise Refusal("a document is already required; update the same document")
        if mode == "auto" and not file_delivery_available(root):
            raise Refusal("resolve artifacts with harness-discovery before local delivery; use --document when available")
    if (args.document or args.file) and ledger.get("documentRequired") != args.document:
        ledger["documentRequired"] = args.document
        save(path, ledger)
    status = publication_status(ledger, path)
    if args.check and not status["ready"]:
        raise Refusal(status["action"])
    print(json.dumps(status))


def cmd_publish(args):
    path = ledger_path(args)
    ledger = load(path)
    if args.clear == (args.url is not None):
        raise Refusal("publish needs the URL or path of the page that holds the rendered ledger, or --clear to "
                      "forget it, not both and not neither")
    if args.revision is not None:
        if args.url and not re.fullmatch(r"https?://[^/\s]+(?:/\S*)?", args.url):
            raise Refusal("a document receipt needs its published URL, not a local file path")
        status = publication_status(ledger, path)
        if args.clear or args.revision != status["revision"] or not Path(status["path"]).is_file() or \
                hashlib.sha256(Path(status["path"]).read_bytes()).hexdigest() != args.revision:
            raise Refusal("publish needs the current rendered revision; run render and publication, then publish that file")
        ledger["publishedRevision"] = args.revision
        ledger["publishedBlockers"] = [digest for _, digest in blocker_revisions(ledger, path)]
    else:
        ledger.pop("publishedRevision", None)
        ledger.pop("publishedBlockers", None)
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
        print(f"note: replace the whole content of {one_line(ledger['published'])} with this file; "
              f"that page is never edited by hand{unlinked}", file=sys.stderr)


def cmd_list(args):
    path = ledger_path(args)
    ledger = load(path)

    def elsewhere(e):
        """An active card whose last showing does not name args.not_shown_in, such as a thread id, and was not on
        the page that is still the ledger's published address: that page is the owner's document in any thread."""
        where = (e["shown"] or {}).get("where") or ""
        on_page = bool(ledger["published"]) and where == ledger["published"]
        return e["status"] in ACTIVE and (not delivered(e) or not (args.not_shown_in in where or on_page))

    entries = [e for e in ledger["entries"]
               if (not args.status or e["status"] in args.status) and (not args.unshown or (e["status"] in ACTIVE and not delivered(e)))
               and (args.not_shown_in is None or elsewhere(e))]
    places = {item["id"]: item for item in ranked(ledger, path)}
    # The open asks come first, in priority order; the rest keep the order they were recorded in.
    entries.sort(key=lambda e: places[e["id"]]["rank"] if e["id"] in places else len(places) + 1)
    for entry in entries:
        if has_conflict(path, entry):
            entry["conflict"] = True
    if args.json:
        print(json.dumps(entries, indent=2, ensure_ascii=False))
        return
    for e in entries:
        place = places.get(e["id"])
        priority = f" priority {place['rank']} of {place['of']};" if place and place["of"] > 1 else ""
        blocks = f" blocks {', '.join(one_line(b, NAME_WIDTH) for b in e['blocks'])};" if e["blocks"] else ""
        shown = "" if delivered(e) or e["status"] not in ACTIVE else \
            " claimed, delivery unconfirmed;" if claimed(e) else " not yet shown;"
        owing = sum(1 for item in e["consequences"] or [] if item["state"] in OPEN_STATES)
        owed = f" {several(owing, 'follow-up')} owed;" if owing else ""
        owed += " to confirm;" if to_confirm(e) else ""
        replaced_by = f" superseded by {e['supersededBy']['by']};" if e["supersededBy"] else ""
        if replaced_ask(e):
            replaced_by, blocks = f" replaced by {e['supersededBy']['by']};", ""
        if "replaces" in e:
            replaced_by += f" replaces {e['replaces']};"
        if e.get("conflict"):
            replaced_by += " conflicting answers;"
        print(f"{e['id']} {e['kind']} {e['status']};{replaced_by}{priority}{blocks}{owed}{shown} {one_line(e['question'], 100)}")


def contradictions(path, records):
    """What is wrong between version 8 records, or inside one, when each fits the schema: {id: record}."""
    found = []
    for ident, record in records.items():
        ask, ruling, faults = record["ask"], record["ruling"] or {}, []
        named = [*ask.get("supersedes", []), *(item["id"] for item in ask.get("supersedes_part", [])),
                 *([record["supersededBy"]["by"]] if record.get("supersededBy") else [])]
        faults += [f"it names {other}, which has no record" for other in dict.fromkeys(named) if other not in records]
        options = ask.get("options", [])
        if (choice := ruling.get("choice")) is not None:
            if not 0 <= choice < len(options):
                faults.append(f"ruling.choice {choice} is none of its {len(options)} options, counted from 0")
            elif "reading" not in record and record.get("holds") != options[choice]["text"]:
                faults.append(f"holds is not the text of the option ruling.choice names, ({letter(choice)})")
        flagged_at = [index for index, option in enumerate(options) if "recommended" in option]
        if len(flagged_at) > 1:
            faults.append(f"two options are flagged recommended, ({letter(flagged_at[0])}) and "
                          f"({letter(flagged_at[1])})")
        elif flagged_at and "recommendation_as_written" in ask:
            typed = flagged(ask["recommendation_as_written"], entry_from(record)["options"])
            if typed is None or typed[0] != flagged_at[0]:
                faults.append(f"recommendation_as_written is not about ({letter(flagged_at[0])}), the option flagged "
                              "recommended, and the card prints it")
        found += [f"{record_path(path, ident)}: {fault}" for fault in faults]
    return found


def cmd_check(args):
    path = ledger_path(args)
    ledger = load(path)
    if isinstance(ledger, Ledger) and (found := contradictions(path, ledger.held)):
        raise Refusal(". ".join(found) + ". Only decisions.py writes these files, so restore each from Git")
    if args.docs:
        docs = Path(args.docs)
        if not docs.exists():
            raise Refusal(f"--docs {args.docs} names no file or directory")
        found = document_citations(ledger, path, docs)
        for file, at, ident, _, became in found:
            print(f"{file}:{at}  cites {ident}, {became}")
        if not found:
            print(f"ok: no document under {args.docs} cites a superseded decision")
        return int(any(whole for _, _, _, whole, _ in found))  # a part superseded is listed and fails nothing
    c = counts(ledger)
    print(f"ok: {path} holds {c['total']} entries, {c['open']} open" if path.exists() else f"ok: no ledger at {path}, "
          "so no decisions")
    legacy = [e["id"] for e in ledger["entries"] if e["status"] == "open" and e["legacy"]]
    if legacy:
        print(f"note: {', '.join(legacy)} {'was' if len(legacy) == 1 else 'were'} recorded before cards had fields; "
              "fill the form new --from ID prints, use replace if shown, otherwise edit, then show the new card")
    for entry in ledger["entries"]:  # a file edited by hand, as after a merge, can hold a card no form allows
        if replaced_ask(entry):
            print(f"{entry['id']} replaced by {entry['supersededBy']['by']} without a ruling")
        found = entry_problems(entry) if entry["status"] in ACTIVE else []
        if found:
            more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
            remedy = "replace" if entry["kind"] == "ask" else "supersede with a later ruling"
            print(f"note: {entry['id']} holds a card a form would refuse: {found[0]}{more}; correct it with "
                  + (remedy if entry["shown"] else "edit"))
        found = after_problems(ledger, entry) if entry["status"] == "open" else []
        if found:  # as after an id was renumbered to repair a merge
            print(f"note: {entry['id']}: {found[0]}; correct it with edit --after or --no-after")
    for item in follow_ups(ledger)[1]:
        print(f"note: {item['consequence'] or item['decision']} is missing an action link: {item['reason']}; "
              + (f"link it with update {item['consequence']} --task" if item["consequence"]
                 else f"record one with consequence {item['decision']} --kind work, referral or none"))


def older_copies(root):
    """Every decisions.py installed under root that cannot read a version 8 ledger. A linked skills folder counts,
    since harnesses share one that way."""
    found = set()
    for folder, names, _ in os.walk(root):
        here = Path(folder)
        names[:] = [name for name in names if name not in (".git", "node_modules")]
        linked = [link for link in map(here.joinpath, names) if link.is_symlink()]
        for skill in [here, *linked, *(child for link in linked for child in link.glob("*"))]:
            script = skill / "scripts" / Path(__file__).name
            if script.is_file() and (skill / "assets" / SCHEMA_FILE.name).is_file():
                reads = re.findall(r"^(?:SCHEMA|RECORDS)_VERSION = (\d+)", script.read_text(encoding="utf-8"), re.M)
                if max(map(int, reads), default=0) < RECORDS_VERSION:
                    found.add(script)
    return sorted(found)


def shown_cards(ledger, path):
    """{id: the printed card} of every open ask and standing choice the owner has seen. The recorder matches a
    reply to this text."""
    places = {item["id"]: item for item in ranked(ledger, path)}
    return {e["id"]: "\n".join(card_lines(e, notes_shown(ledger, path, e), place=places.get(e["id"])))
            for e in ledger["entries"] if e["status"] in ACTIVE and delivered(e)}


def merge_layouts(path, files):
    """After a merge of a branch that moved the ledger to version 8 with one that added to the version 7 file: keep
    the version 8 settings and records, and add each decision that only the file holds."""
    sides = [read_object(Path(file)) for file in files]
    settings = [side for side in sides if side is not None and split(side) and "entries" not in side]
    whole = [file for file, side in zip(files, sides) if side is not None and not split(side)]
    if len(settings) != 1 or len(whole) != 1:
        raise Refusal(f"nothing was changed: --merge takes the two sides of the conflict, one a version "
                      f"{RECORDS_VERSION} ledger's own file and one a version {SCHEMA_VERSION} file")
    other = load(Path(whole[0]))
    records = [record for record in read_records(path).values() if not record_problems(record)]  # load() names one
    cards = [*records, *other["entries"]]  # a record keeps status and shown as an entry does
    if held := sorted({card["id"] for card in cards if card.get("status") in ACTIVE and claimed(card)}, key=number):
        raise Refusal("nothing was changed: " + ". ".join(map(unconfirmed, held)) + ". Do that on the branch that "
                      "claimed the card, after git merge --abort, commit, then merge again")
    ledger = load(path, None if in_records(path) else settings[0])  # every check comes before the first write
    here = {entry["id"]: entry for entry in ledger["entries"]}
    held = {(entry["added"], entry["question"]) for entry in ledger["entries"]}
    free = max(ledger["nextId"], other["nextId"])
    new, differs, moved = [], {}, {}
    for entry in other["entries"]:
        kept = here.get(entry["id"])
        if kept and (kept["added"], kept["question"]) == (entry["added"], entry["question"]):
            differs[entry["id"]] = entry
        elif (entry["added"], entry["question"]) not in held:  # else an earlier run added it
            if kept:
                moved[entry["id"]], free = f"D{free}", free + 1
            new.append(entry)
    seen = [entry["id"] for entry in new if entry["shown"] and entry["id"] in moved]
    disputes = [conflict_move(path, entry["id"], moved[entry["id"]], entry, whole[0],
                              {record_path(path, entry["id"]): here[entry["id"]]})
                for entry in new if entry["id"] in moved]
    if not in_records(path):
        write_atomically(path, encoded(ordered(settings[0])), keep_previous=True)

    def now(ident):
        return moved.get(ident, ident)

    for entry in new:
        entry.update(id=now(entry["id"]), after=[now(ident) for ident in entry["after"]])
        if entry["supersededBy"]:
            entry["supersededBy"] = {**entry["supersededBy"], "by": now(entry["supersededBy"]["by"])}
        if entry.get("replaces"):
            entry["replaces"] = now(entry["replaces"])
        for item in entry["consequences"] or []:
            item["id"] = f"{entry['id']}.{item['id'].partition('.')[2]}"
    added = {entry["id"] for entry in new}
    for ident, entry in differs.items():  # a decision the added ones replaced or superseded is closed here too
        by = entry["supersededBy"] and now(entry["supersededBy"]["by"])
        if by in added and not here[ident]["supersededBy"]:
            here[ident].update(status=entry["status"], withdrawn=entry["withdrawn"],
                               supersededBy={**entry["supersededBy"], "by": by})
    for entry in new:
        ledger["entries"].append(entry)
        ledger.details[entry["id"]] = settled(entry)
    ledger["nextId"] = free
    for source, target in filter(None, disputes):  # before the save: a run that stops here leaves no answer unheld
        os.replace(source, target)
    save(path, ledger)
    print(f"{path}: added {', '.join(entry['id'] for entry in new) or 'nothing'}"
          + "".join(f"; {new_id} was {old} in the file, so rename its notes file" for old, new_id in moved.items())
          + "".join(f"; {source.name} is now {target.name}" for source, target in filter(None, disputes))
          + "".join(f"; tell the owner that {old}, as they saw it, is now {moved[old]}" for old in seen))
    for ident, entry in differs.items():
        if fields := [key for key, value in entry.items() if here[ident].get(key) != value]:
            print(f"note: the file reads otherwise for {ident} ({', '.join(fields)}) and the record is kept; record "
                  "again what only the file holds", file=sys.stderr)


def cmd_migrate(args):
    """Move a ledger from one file to one record per decision. Every check runs before the first write."""
    path = ledger_path(args)
    if args.merge:
        merge_layouts(path, args.merge)
        return
    old = load(path)
    if not path.exists():
        raise Refusal(f"there is no ledger at {path} to migrate")
    if isinstance(old, Ledger):
        print(f"{path} is already version {RECORDS_VERSION}; nothing changed")
        return
    why = []
    if earlier_cards(path):
        why.append("it is version 1, whose first save moves each earlier card to a notes file, and that changes what "
                   "a shown card prints. Record the next decision or answer, then run migrate")
    held = [e["id"] for e in old["entries"] if e["status"] in ACTIVE and claimed(e)]
    if held:
        why += [f"{unconfirmed(ident)}, then run migrate" for ident in held]
    root = repository(path.parent) or (path.parent.parent if path.parent.name == DEFAULT_LEDGER.parent.name else None)
    behind = older_copies(root) if root else []
    if behind:
        why.append(f"these copies cannot read version {RECORDS_VERSION}: {', '.join(map(str, behind))}. Update the "
                   "skills they belong to, here and in every other checkout that uses this ledger, then run migrate")
    if other := other_records(path, old):  # a stop leaves none; writing over these would lose what they hold
        why.append(f"it would lose or take in what these records hold: {', '.join(map(str, other))}. Move away any "
                   f"that is neither branch's decision. For the rest, {unfinished_migration(path)}")
    if why:
        raise Refusal("nothing was migrated: " + ". ".join(why))
    settings, records = (json.loads(encoded(part)) for part in divided(old))
    new = joined(settings, records)
    before, after = shown_cards(old, path), shown_cards(new, path)
    changed = [ident for ident in {**before, **after} if before.get(ident) != after.get(ident)]
    if changed:
        raise Refusal(f"nothing was migrated: the card of {', '.join(changed)}, which the owner has seen, would print "
                      "other text; report this as a fault in decisions.py")
    if new != old:
        raise Refusal("nothing was migrated: the records would not give back the same ledger; report this as a fault "
                      "in decisions.py")
    lay_out(path, old)
    unchosen = sum(1 for record in records.values()
                   if record["ruling"] and record["ask"].get("options") and "choice" not in record["ruling"])
    print(f"{path} is version {RECORDS_VERSION}: {several(len(records), 'record')} in {record_path(path, 'D1').parent}, "
          f"{several(len(before), 'shown card')} unchanged, {several(unchosen, 'ruling')} left without a choice. "
          f"{path.name}.bak holds the ledger as it was. Commit "
          f"{path.name} and the records together")


def cmd_renumber(args):
    """Give a record the number its file name holds, after a merge left it with another decision's. The file name
    decides: it is what the script took the number by and what Git kept apart, so the repair needs no new number."""
    path = ledger_path(args)
    settings = read_object(path)
    if settings is None or not split(settings):
        raise Refusal(f"renumber repairs a ledger kept as one record per decision, and {path} is not one")
    records, ident = read_records(path), args.id.strip().upper()
    entry = records.get(ident)
    if entry is None:
        raise Refusal(f"there is no {record_path(path, ident)}; name the record by its file name, such as D7")
    old = entry.get("id")
    if old == ident:
        print(f"{ident} already has the number of its file")
        return
    holder = records.get(old, {})  # the decision that keeps the old number
    dispute = conflict_move(path, str(old), ident, entry, record_path(path, ident),
                            {record_path(path, name): other for name, other in records.items()
                             if other is not entry and other.get("id") == old})

    def by(e):
        return (e.get("supersededBy") or {}).get("by")

    def partner(matches, taken):
        """The ask at the other end of a replacement link: one from the same branch, still misnamed, before any
        other, and none when the link may be the holder's."""
        found = [name for name, other in records.items() if other is not entry and matches(other)]
        return ([name for name in found if records[name]["id"] != name] or ([] if taken else found))[:1]

    touched = {}
    if by(entry):
        for name in partner(lambda e: e.get("id") == by(entry) and e.get("replaces") == old, by(holder) == by(entry)):
            touched[name] = dict(records[name], replaces=ident)
    if earlier := entry.get("replaces"):
        for name in partner(lambda e: e.get("id") == earlier and by(e) == old, holder.get("replaces") == earlier):
            touched[name] = dict(records[name], supersededBy={**records[name]["supersededBy"], "by": ident})
    entry["id"] = ident
    for item in entry.get("consequences") or []:
        item["id"] = f"{ident}.{item['id'].partition('.')[2]}"
    touched[ident] = entry  # last, so a run that stops part way can be repeated
    if dispute:  # first, so a run that stops part way leaves the second answer with the decision it disputes
        os.replace(*dispute)
    for name, changed in touched.items():
        write_atomically(record_path(path, name), encoded(changed), keep_previous=False, like=path)
    print(f"{record_path(path, ident)} is {ident}, not {old}" + (f"; {dispute[0].name} is now {dispute[1].name}"
                                                                  if dispute else ""))
    naming = [name for name, other in {**records, **touched}.items() if old in (by(other), other.get("replaces"))
              or any(old in (cited, isinstance(cited, dict) and cited.get("id"))
                     for key in ("after", "supersedes", "supersedes_part") for cited in other["ask"].get(key, []))]
    if naming:
        print(f"note: {', '.join(naming)} name {old}. Where one means the decision that is now {ident}, change "
              f"{old} to {ident} in its record", file=sys.stderr)
    if notes_path(path, str(old)).exists() and not notes_path(path, ident).exists():
        print(f"note: {notes_path(path, str(old))} is the notes file of {old}; move what belongs to {ident} into "
              f"{notes_path(path, ident)}", file=sys.stderr)
    write_page(load(path), path)


def cmd_summary(args):
    path = ledger_path(args)
    ledger = load(path)
    status = publication_status(ledger, path)
    if not status["ready"] and (status["document"] or status["needsDestination"]):
        raise Refusal(status["action"])
    print(summary_line(ledger, path))


# Lookups. Each prints a bounded answer, so no one has to print the whole ledger.

LOOKUP_CAP = 4000  # characters a lookup prints unless --max or --full asks for more
LEAST_CAP = 200  # the smallest --max, which every line saying what was left out fits in
LINE_WIDTH = 300  # the most of a question, or of what holds, that one line of a lookup gives
CLOSEST = 3  # link candidates taken for their words alone, beside every one that is cited
MENTION = re.compile(r"(?<![\w.])D[1-9][0-9]*(?=[a-zA-Z]?(?!\w))")  # D4, D4.1 and the pick D4b cite D4
COMMON = frozenset("a an and are as at be been but by can do does for from has have how if in into is it its no not of "
                   "on or our so that the their then there these this to was we what when which will with would".split())


def terms(text):
    """The words of text that say what it is about."""
    return {word for word in re.findall(r"\w+", text.casefold()) if len(word) > 1 and word not in COMMON}


def part_links(ledger):
    """{id: [(later entry, part)]} for each part of a decision that a later ruling replaced."""
    out, known = {}, getattr(ledger, "details", {})
    for later in ledger["entries"]:
        if later["kind"] == "ask" and later["status"] == "answered":  # a link takes effect with its ruling
            for item in known.get(later["id"], {}).get("supersedes_part", []):
                out.setdefault(item["id"], []).append((later, item["part"]))
    return out


def some(ids):
    """The first NAMED of ids, and how many more there are."""
    return ", ".join(ids[:NAMED]) + (f" and {len(ids) - NAMED} more" if len(ids) > NAMED else "")


def state_of(entry, parts):
    """Where a decision stands, in a few words. parts is what part_links gives for the ledger."""
    if entry["supersededBy"]:
        return f"{'replaced' if replaced_ask(entry) else 'superseded'} by {entry['supersededBy']['by']}"
    if to_confirm(entry):
        return "to confirm"
    if not in_force(entry):
        return entry["status"]
    later = list(dict.fromkeys(one["id"] for one, _ in parts.get(entry["id"], [])))
    return "in force" + (f", partly superseded by {some(later)}" if later else "")


def held_by(ledger, entry):
    """The sentence that says what holds by a ruling or a choice, or None when no sentence does."""
    if entry["status"] == "answered":
        return details(ledger, entry["id"])["holds"] or settled(entry).get("holds")
    return entry["question"] if entry["kind"] == "decided" and entry["status"] != "vetoed" else None


def holding(ledger, entry, width=None):
    """What a lookup says holds by a decision, under its label."""
    held, words_given = held_by(ledger, entry), (entry["ruling"] or {}).get("text")
    if entry["status"] == "withdrawn":
        label, text = "Withdrawn", entry["withdrawn"]["reason"]
    elif entry["status"] == "vetoed":
        label, text = "Vetoed", words_given
    elif entry["status"] == "open" or replaced_ask(entry):
        return "Unanswered."
    elif to_confirm(entry):
        label, text = "Not confirmed", held or words_given
    else:
        label, text = "Held" if entry["supersededBy"] else "Holds", held or f"the owner wrote: {words_given}"
    return f"{label}: {one_line(text, width)}"


def said_in(ledger, entry):
    """(what names a decision, everything its card and its ruling say), both in lower case."""
    named = [entry["question"], held_by(ledger, entry) or "", *details(ledger, entry["id"])["tags"]]
    rest = [entry[name] for name in ("recommendation", "why", "now", "example", "ifWait", "tradeoff")]
    rest += [*entry["options"], *entry["steps"], (entry["ruling"] or {}).get("text", "")]
    return " ".join(named).casefold(), " ".join(named + rest).casefold()


def lookup_line(ledger, entry, parts, width, why=""):
    state = state_of(entry, parts)
    mark = "" if state == "in force" else f" [{state.removeprefix('in force, ')}]"
    return f"{entry['id']}{mark}{why}  {one_line(entry['question'], width)}  {holding(ledger, entry, width)}"


def link_candidates(ledger, path, ident):
    """The decisions a reader should check ident against, as (id, "cited" or "close"): each ruling or standing
    choice that ident's card, ruling or notes file cites, then the CLOSEST others that share the rarest words with
    it. Only a decision that can still be superseded, and that ident does not already link, is one."""
    entry = next(e for e in ledger["entries"] if e["id"] == ident)
    detail = details(ledger, ident)
    linked = {item["id"] for item in detail["supersedes_part"]}
    others = [e for e in ledger["entries"] if e["id"] != ident and e["id"] not in linked and ruled(e)]
    said = said_in(ledger, entry)[1]
    notes = notes_path(path, ident)
    written = notes.read_text(encoding="utf-8", errors="replace") if notes.is_file() else ""
    cited = set(MENTION.findall(f"{said.upper()} {written}"))
    found = [(e["id"], "cited") for e in others if e["id"] in cited]
    spoken = {e["id"]: terms(said_in(ledger, e)[1]) for e in others}
    spoken[ident] = terms(said)
    used = {}
    for each in spoken.values():
        for word in each:
            used[word] = used.get(word, 0) + 1
    weight = {word: math.log(1 + len(spoken) / count) ** 2 for word, count in used.items()}

    def closeness(other):
        shared = sum(weight[word] for word in spoken[ident] & spoken[other])
        sizes = sum(weight[word] for word in spoken[ident]) * sum(weight[word] for word in spoken[other])
        return shared / math.sqrt(sizes) if shared else 0

    scored = [(closeness(e["id"]), number(e["id"])) for e in others if e["id"] not in cited]
    return found + [(f"D{n}", "close") for score, n in sorted(scored, reverse=True)[:CLOSEST] if score]


def bounded(head, lines, cap, closing):
    """(head, then as many of lines as keep the text within cap characters; how many of lines that is). closing(n) is
    the last line when n of the lines are left out, and closing(0) the last line when none is, or None. A head too
    long for the cap on its own is cut, and the closing line kept."""
    for kept in range(len(lines), -1, -1):
        last = closing(len(lines) - kept)
        out = [*head, *lines[:kept], *([last] if last else [])]
        if cap is None or sum(map(len, out)) + len(out) <= cap:
            return "\n".join(out), kept
    note = last or "Cut short; add --full or --max N to see the rest."
    shown = "\n".join(head)[:max(cap - len(note) - 3, 0)]  # 3: the ellipsis and the two line ends
    return f"{shown}…\n{note}" if shown else note, 0


def print_bounded(*args):
    print(bounded(*args)[0])


def lookup(args):
    """(the ledger's path, the ledger, its part links, the cap on this answer, the width of one of its texts)"""
    path = ledger_path(args)
    ledger = load(path)
    if args.max < LEAST_CAP:
        raise Refusal(f"--max is the most characters to print; pass {LEAST_CAP} or more, so that the line saying what "
                      "was left out fits")
    cap = None if args.full else args.max
    return path, ledger, part_links(ledger), cap, None if args.full else LINE_WIDTH


def more(count, what="more"):
    return f"{count} {what} not shown; add --full or --max N to see them." if count else None


def cmd_find(args):
    path, ledger, parts, cap, width = lookup(args)
    wanted = terms(" ".join(args.words)) or {word.casefold() for word in args.words}
    if bool(wanted) == bool(args.tag):
        raise Refusal("find takes the words to look for, or --tag TAG")
    found = []
    for entry in ledger["entries"]:
        if args.tag:
            score = (int(args.tag.casefold() in (tag.casefold() for tag in details(ledger, entry["id"])["tags"])), 0)
        else:
            named, said = said_in(ledger, entry)
            score = (sum(word in said for word in wanted), sum(word in named for word in wanted))
        if score[0]:
            found.append(((bool(in_force(entry)), *score, number(entry["id"])), entry))
    found = [entry for _, entry in sorted(found, key=lambda pair: pair[0], reverse=True)]
    shown = [e for e in found if args.all or in_force(e)]
    kinds = {}
    for entry in found:
        if entry not in shown:
            kind = "open" if entry["status"] == "open" else "to confirm" if to_confirm(entry) else "closed or superseded"
            kinds[kind] = kinds.get(kind, 0) + 1
    others = ", ".join(f"{count} {kind}" for kind, count in kinds.items())

    def closing(left):
        hidden = [f"{left} more (--full or --max N)"] if left else []
        hidden += [f"{others} (--all)"] if others else []
        return f"Not shown: {'; '.join(hidden)}." if hidden else None

    none = f"is tagged {args.tag}" if args.tag else "holds any of those words"
    head = [] if shown else [f"No decision{'' if args.all else ' in force'} {none}."
                             + ("" if not args.tag or isinstance(ledger, Ledger) else
                                f" A version {SCHEMA_VERSION} ledger holds no tags.")]
    print_bounded(head, [lookup_line(ledger, e, parts, width) for e in shown], cap, closing)


def links_of(ledger, entry, parts):
    """The lines show gives for what a decision is linked to."""
    ident, out = entry["id"], []
    if entry["supersededBy"]:
        link = entry["supersededBy"]
        reason = f" {sentence(link['reason'])}" if link["reason"] else ""
        out.append(f"Superseded by {link['by']} on {link['at'][:10]}.{reason}")
    out += [f"{later['id']} supersedes part of it: {part}" for later, part in parts.get(ident, [])]
    out += [f"Supersedes {old['id']}." for old in ledger["entries"]
            if (old["supersededBy"] or {}).get("by") == ident]
    out += [f"Supersedes part of {old}: {part}" for old, pairs in parts.items()
            for later, part in pairs if later["id"] == ident]
    if entry["status"] == "open":
        detail = details(ledger, ident)
        out += [f"Once answered, supersedes {old}." for old in detail["supersedes"]]
        out += [f"Once answered, supersedes part of {item['id']}: {item['part']}" for item in detail["supersedes_part"]]
    if entry["after"]:
        out.append(f"Answer after: {', '.join(entry['after'])}")
    out += [f"Follow-up {item['id']} ({item['kind']}, {item['state']}): {one_line(item['what'])}"
            + (f" [{', '.join(item['tasks'])}]" if item.get("tasks") else "") for item in entry["consequences"] or []]
    return out


def cmd_show(args):
    path, ledger, parts, cap, _ = lookup(args)
    entry = find(ledger, args.id, path, history=True)
    ident, ruling = entry["id"], entry["ruling"]
    tags = details(ledger, ident)["tags"]
    out = [f"{ident}  {state_of(entry, parts)}"]
    if ruling:
        where = f" ({ruling['where']})" if ruling["where"] else ""
        out.append(f'Ruled {ruling["at"][:10]}{where}: "{ruling["text"]}"')
    out.append(holding(ledger, entry))
    out += [f"Tags: {', '.join(tags)}"] if tags else []
    out += links_of(ledger, entry, parts)
    place = next((item for item in ranked(ledger, path) if item["id"] == ident), None)
    out += ["", *card_lines(entry, notes_shown(ledger, path, entry), place=place)]
    notes = notes_path(path, ident)
    if args.full and notes.is_file():
        out += ["", notes.read_text(encoding="utf-8", errors="replace").rstrip()]
    text = "\n".join(out)
    if cap is not None and len(text) + 1 > cap:
        kept = text[:max(cap - 100, 0)]
        text = f"{kept}\n… {len(text) - len(kept)} more characters not shown; show {ident} --full prints all."
    print(text)


def cmd_trace(args):
    path, ledger, parts, cap, width = lookup(args)
    entry = find(ledger, args.id, path, history=True)
    by_id = {e["id"]: e for e in ledger["entries"]}
    links = [(e["id"], e["supersededBy"]["by"], None, e["supersededBy"]["at"]) for e in ledger["entries"]
             if e["supersededBy"]]
    links += [(old, later["id"], part, later["ruling"]["at"]) for old, pairs in parts.items() for later, part in pairs]

    def walk(start, side):
        """Each link met going from start one way, nearest first. side is the end of a link already reached."""
        found, reached = [], [start]
        for ident in reached:
            for link in sorted(links, key=lambda link: (link[3], number(link[1]))):
                if link[side] == ident:
                    found.append(link)
                    if link[1 - side] not in reached:
                        reached.append(link[1 - side])
        return found

    lines = []
    for old, new, part, at in walk(entry["id"], 0):
        target = "" if old == entry["id"] else f" {old}"
        verb = "replaces as a reworded card" if replaced_ask(by_id[old]) else "supersedes"
        what = f"{verb}{target}: {sentence(part)}" if part else f"{verb}{target or ' it'}."
        lines.append(f"  {new} ({at[:10]}) {what} {holding(ledger, by_id[new], width)}")
    for old, new, part, at in walk(entry["id"], 1):
        if part:  # later rulings can have replaced the rest of it since
            reads = one_line(held_by(ledger, by_id[old]) or by_id[old]["question"], width)
            others = list(dict.fromkeys(one["id"] for one, _ in parts[old] if one["id"] != new))
            if whole := by_id[old]["supersededBy"]:
                rest = f"{whole['by']} has since superseded all of {old}; it read"
            else:
                rest = f"The rest stands{f' except what {some(others)} replaced' if others else ''}; {old} reads"
            what = f"superseded part of {old}: {sentence(part)} {rest}: {reads}"
        else:
            what = f"superseded all of {old}. {holding(ledger, by_id[old], width)}"
        lines.append(f"  {new} ({at[:10]}) {what}")
    head = [f"{entry['id']}  {state_of(entry, parts)}", f"  {one_line(entry['question'], width)}",
            f"  {holding(ledger, entry, width)}"]
    if not lines:
        head.append("  It supersedes nothing, and nothing supersedes it.")
    print_bounded(head, lines, cap, lambda left: more(left, "more links"))


def planned(path, run):
    """(the plans of the run named run, by its workspace's directory or its rootSlug, the decision ids they list)"""
    plans = []
    for file in sorted((Path(path).resolve().parent.parent / RUNS_DIR).glob("*/plan.json")):
        try:
            plan = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(plan, dict) and run in (file.parent.name, plan.get("rootSlug")):
            plans.append((file.parent.name, plan))
    plans = [plan for name, plan in plans if name == run] or [plan for _, plan in plans]
    listed_ids = []
    for plan in plans:
        try:
            listed_ids += plan_ids(plan)
        except (AttributeError, KeyError, TypeError):
            raise Refusal(f"the plan.json of run {run} lists its decisions in a shape this script cannot read")
    return plans, list(dict.fromkeys(listed_ids))


def plan_ids(plan):
    """The decision ids a plan.json lists."""
    return [*plan.get("decisionIds", []), *(ref for route in plan.get("decisionRoutes", []) for ref in route["after"]),
            *(ref for item in plan.get("outcomes", []) for ref in item.get("after", []) if MENTION.fullmatch(ref))]


def for_task(ledger, names, listed_ids):
    """{id: why a task rests on it}: what blocks the task under one of names, as RUN/TASK, then what its plan lists,
    each followed by the decisions that replaced it or a part of it, then the decisions in force that share a tag."""
    by_id, parts, why = {e["id"]: e for e in ledger["entries"]}, part_links(ledger), {}

    def add(reasons):
        waiting = [ident for ident in reasons if ident in by_id and ident not in why]
        why.update((ident, reasons[ident]) for ident in waiting)
        for ident in waiting:  # which grows as it is read, since a replacement can itself be replaced
            replaced = by_id[ident]["supersededBy"]
            later = [(replaced["by"], f"replaces {ident}")] if replaced else []
            later += [(entry["id"], f"replaces part of {ident}: {one_line(part, 80)}") for entry, part in parts.get(ident, [])]
            for new, reason in later:
                if new not in why:
                    why[new] = reason
                    waiting.append(new)

    add({e["id"]: "blocks it" for e in ledger["entries"] if set(names).intersection(e["blocks"])})
    add(dict.fromkeys(listed_ids, "in the plan"))
    tags = {tag.casefold() for ident in why for tag in details(ledger, ident)["tags"]}
    tagged = {}
    for entry in reversed(ledger["entries"]) if tags else ():
        shared = [tag for tag in details(ledger, entry["id"])["tags"] if tag.casefold() in tags]
        if shared and in_force(entry):
            tagged[entry["id"]] = f"tag {shared[0]}"
    add(tagged)
    return why


def cmd_for_task(args):
    path, ledger, parts, cap, width = lookup(args)
    run, slash, task = args.task.partition("/")
    if not (run and slash and task):
        raise Refusal("for-task takes RUN/TASK, such as release/cut-branch")
    plans, listed_ids = planned(path, run)
    by_id = {e["id"]: e for e in ledger["entries"]}
    why = for_task(ledger, {args.task, *(f"{plan.get('rootSlug')}/{task}" for plan in plans)}, listed_ids)
    head = []
    if not plans:
        head.append(f"No plan.json for run {run} is beside this ledger, so only blockers and their tags are listed.")
    elif not any(row.get("name") == task for plan in plans for row in plan.get("tasks", [])):
        head.append(f"The plan of run {run} has no task {task}.")
    if missing := [ident for ident in listed_ids if ident not in by_id]:
        head.append(f"The plan lists {several(len(missing), 'id')} the ledger does not hold: "
                    f"{one_line(', '.join(missing), LINE_WIDTH)}")
    if not why:
        head.append("No decision blocks this task, is listed by its plan or shares a tag with one that is.")
    lines = [lookup_line(ledger, by_id[ident], parts, width, f" ({reason})") for ident, reason in why.items()]
    print_bounded(head, lines, cap, more)


def cmd_link_candidates(args):
    path, ledger, parts, cap, width = lookup(args)
    ident = find(ledger, args.id, path, history=True)["id"]
    by_id = {e["id"]: e for e in ledger["entries"]}
    lines = [lookup_line(ledger, by_id[other], parts, width, f" ({'cited' if why == 'cited' else 'close by text'})")
             for other, why in link_candidates(ledger, path, ident)]
    head = [] if lines else [f"{ident} cites no decision in force and shares no words with one."]
    print_bounded(head, lines, cap, more)


# Citations of superseded decisions, in documents and in the lines other scripts hold.

CITATION = re.compile(MENTION.pattern + r"(?!\.[0-9])")  # D4 and the pick D4b cite D4; the follow-up D4.1 does not
UNREAD_DIRS = (".git", "node_modules", RUNS_DIR)  # where check --docs looks for no document


def citation_reader(ledger):
    """A function of one line of text that gives the superseded decisions it cites, by number, as (id, whole, what
    became of it): whole says that all of the decision was superseded, not a part. A citation on a line that also
    names what replaced it is history and is not given."""
    by_id, parts = {entry["id"]: entry for entry in ledger["entries"]}, part_links(ledger)

    def since(ident):
        """What has stood in ident's place, in turn."""
        while link := by_id[ident]["supersededBy"]:
            ident = link["by"]
            yield ident

    def read(line):
        named, found = set(CITATION.findall(line)), []
        for ident in sorted(named & by_id.keys(), key=number):
            if chain := list(since(ident)):
                if not named.intersection(chain):
                    verb = "replaced" if replaced_ask(by_id[ident]) else "superseded"
                    now = f"; {chain[-1]} now stands in its place" if len(chain) > 1 else ""
                    found.append((ident, True, f"which {chain[0]} {verb}{now}"))
                continue
            for later, part in parts.get(ident, []):
                if not named.intersection([later["id"], *since(later["id"])]):
                    found.append((ident, False, f"which {later['id']} superseded in part: {one_line(part)}"))
        return found

    return read


def document_citations(ledger, path, docs):
    """(file, line number, id, whole, what became of it) for each such citation in the Markdown at or under docs,
    leaving out the pages rendered from the ledger at path, its notes files and what a run records."""
    read, path = citation_reader(ledger), Path(path).resolve()
    rendered = {path.parent / RENDERED_NAME, path.parent / NOTES_PAGE_NAME}
    notes = notes_path(path, "D1").parent
    files = [docs] if docs.is_file() else []
    for folder, names, found in os.walk(docs):
        names[:] = [name for name in names if name not in UNREAD_DIRS]
        files += [Path(folder, name) for name in found if name.lower().endswith((".md", ".markdown"))]
    out = []
    for file in sorted(files):
        where = file.resolve()
        if not file.is_file() or where in rendered or where.parent == notes:  # a broken link is no document
            continue
        text = file.read_text(encoding="utf-8", errors="replace")
        if text.rstrip().endswith((PAGE_NOTE, NOTES_PAGE_NOTE)):  # a page rendered to another file
            continue
        out += [(file, at, *cited) for at, line in enumerate(text.splitlines(), 1) for cited in read(line)]
    return out


def resting_on(ledger, path, idents):
    """Print, for each decision in idents that a ruling has just superseded whole, what still rests on it: the lines
    of the repository's Markdown that cite it, and the follow-ups still owed that do."""
    read, found = citation_reader(ledger), {ident: [] for ident in idents}
    path = Path(path).resolve()
    root = repository(path.parent) or (path.parent.parent if path.parent.name == DEFAULT_LEDGER.parent.name else None)
    if root and idents:
        try:
            for file, at, ident, whole, _ in document_citations(ledger, path, root):
                if whole and ident in found:
                    found[ident].append(f"  {file.relative_to(root).as_posix()}:{at} cites {ident}")
        except OSError as err:  # the ruling is saved by now, so this must not read as a refusal
            print(f"note: the documents were not searched ({err}); run check --docs on them", file=sys.stderr)
    for entry in ledger["entries"]:
        for item in entry["consequences"] or []:
            if item["state"] in OPEN_STATES:
                said = " ".join(filter(None, (item["what"], item.get("next"))))
                for ident, whole, _ in read(said):
                    if whole and ident in found:
                        found[ident].append(f'  {item["id"]} "{one_line(item["what"], LINE_WIDTH)}" is {item["state"]}')
    for ident, lines in found.items():
        if lines:
            print_bounded([f"Still resting on {ident}:"], lines, LOOKUP_CAP, lambda left:
                          f"  {left} more not shown; run check --docs on the repository." if left else None)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refusal(f"{message}; see {self.prog} --help")


class TwoValues(argparse.Action):
    """An option that takes two values, neither of them a flag. Some Python versions hand such an option the flag that
    follows its first value, which would then be stored as the second."""

    def __call__(self, parser, namespace, values, option_string=None):
        if any(value.startswith("--") or value.startswith("-") and " " not in value for value in values):
            parser.error(f"{option_string} takes two values, {' and '.join(self.metavar)}, and neither is a flag")
        setattr(namespace, self.dest, [*(getattr(namespace, self.dest) or []), values])


def cmd_add_gone(args):
    raise Refusal("add is gone: print a form with new --template NAME, fill it, and save it with submit FILE")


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

    def ruling_flags(p):
        p.add_argument("id")
        p.add_argument("--ruling", "--words", help="the owner's own words, stored exactly as given")
        p.add_argument("--ruling-file", help="read the owner's words from this file (- for standard input)")
        p.add_argument("--at", help="when the owner said it, with its offset; defaults to now")
        p.add_argument("--where", help="where the owner said it, such as a message or a link")

    def determination_flags(p):
        p.add_argument("--level", help="the determination level that routed the choice: low, balanced or high")
        p.add_argument("--row", help="the row of the determination table that applied, as determination.py names it")
        p.add_argument("--policy-version", type=int, help="the version of the determination table that applied")
        p.add_argument("--criterion", dest="criteria", action="append", metavar="ID",
                       help="the stable id of an acceptance criterion the choice affects; repeat for each")
        p.add_argument("--evidence", action="append", metavar="TEXT",
                       help="what the routing rests on, such as why the choice can be undone; repeat for each")

    at_help = "when it happened, with its offset, such as 2026-12-14T09:30:00-06:00; defaults to now"
    # `add` is gone. It still parses, taking whatever an older instruction passes, to say what replaced it.
    p = sub.add_parser("add", add_help=False, allow_abbrev=False, prefix_chars="\0")
    p.add_argument("passed", nargs="*")
    p.set_defaults(func=cmd_add_gone)
    p = command("new", cmd_new, help="print a form to fill for one decision")
    p.add_argument("--template", choices=FORMS, help="choice: between options. approval: yes or hold, or options kept as written. action: only the "
                   "owner can do it. direction: the owner said it unprompted. decided: a choice you made")
    p.add_argument("--from", dest="source", metavar="ID", help="the form that holds this decision's card, to change")
    p = command("submit", cmd_submit, help="check a filled form and save it as a decision")
    p.add_argument("file", metavar="FILE", help="the filled form (- for standard input)")
    p.add_argument("--at", help=at_help)
    p.set_defaults(edit=None, replace=None)
    determination_flags(p)
    p = command("import", cmd_import)
    p.add_argument("file", metavar="FILE", nargs="?", help="a filled form (- for standard input)")
    # Neither is taken any more. Both still parse, so an older instruction is told what replaced them.
    p.add_argument("--kind", help=argparse.SUPPRESS)
    p.add_argument("--question", help=argparse.SUPPRESS)
    p.add_argument("--choice", help="with FILE: as answer takes it")
    p.add_argument("--holds", help="with FILE: as answer takes it")
    p.set_defaults(level=None, row=None, policy_version=None, criteria=None, evidence=None)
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
    p.set_defaults(reconciled=False)  # no flag: only the recorder sets it, once it has checked the delivery
    p.add_argument("ids", nargs="*", metavar="ID")
    p.add_argument("--all", action="store_true")
    p.add_argument("--claim", action="store_true", help="fix the wording of cards about to be sent, in place of --where")
    p.add_argument("--where", help="required without --claim: where the owner saw the cards, such as a link to the reply, the "
                   "conversation's link or id, or the published page's address")
    p.add_argument("--at", help=at_help)
    p = command("refer", cmd_refer)
    p.add_argument("id")
    p.add_argument("--party", required=True)
    p.add_argument("--where", required=True)
    p = command("answer", cmd_answer)
    ruling_flags(p)
    p.add_argument("--source", help="owner for a direct ruling; use refer for advice or evidence")
    p.add_argument("--supersedes", action="append", metavar="ID", help="an earlier decision this ruling replaces, "
                   "marked superseded in the same save; repeat for each")
    p.add_argument("--supersedes-part", action=TwoValues, nargs=2, metavar=("ID", "PART"), help="an earlier decision this "
                   "ruling replaces only in part, and that part in a few words; it stays in force; repeat for each")
    p.add_argument("--choice", metavar="LETTER", help="the option the owner chose, when their words do not name it by "
                   "its letter; other when they answered in their own words")
    p.add_argument("--holds", metavar="SENTENCE", help=f"with an answer in their own words: what now holds, as one "
                   f"sentence of at most {HOLDS_CAP} words. Alone, it rewrites a sentence they have not seen")
    ruling_flags(command("veto", cmd_veto))
    p = command("withdraw", cmd_withdraw)
    p.add_argument("id")
    p.add_argument("--reason", required=True)
    p.add_argument("--at", help=at_help)
    p = command("edit", cmd_edit, help="change an unseen card on its form, or what a decision blocks or waits on")
    p.add_argument("id")
    p.add_argument("file", nargs="?", metavar="FILE", help="the filled form new --from ID printed (- for standard input)")
    p.add_argument("--block", "--blocks", dest="blocks", action="append",
                   help="what waits on the answer, stored exactly as given; replaces the whole list")
    p.add_argument("--no-blocks", action="store_true")
    p.add_argument("--after", action="append", metavar="ID",
                   help="an open ask the owner should answer before this one; replaces the whole list")
    p.add_argument("--no-after", action="store_true")
    determination_flags(p)
    p = command("replace", cmd_replace, help="close an open ask and give the form that changes its card the next id")
    p.add_argument("id")
    p.add_argument("file", metavar="FILE", help="the filled form new --from ID printed (- for standard input)")
    p.add_argument("--at", help=at_help)
    determination_flags(p)

    def follow_flags(p, kind_required=False):
        p.add_argument("--what", help=f"work: what was approved. referral: what is asked of the outside party. none: "
                       f"why nothing follows; at most {CONSEQUENCE_CAPS['what']} words")
        p.add_argument("--task", "--tasks", dest="tasks", action="append", metavar="NAME",
                       help="where the work is tracked, stored as given: <rootSlug>/<task>, a ticket or a pull request; "
                            "repeat for each")
        p.add_argument("--party", help=f"a referral: who outside the owner and the run is responsible; at most "
                       f"{CONSEQUENCE_CAPS['party']} words")
        p.add_argument("--next", dest="next_action", metavar="ACTION", help=f"a referral: the next action and who "
                       f"takes it; at most {CONSEQUENCE_CAPS['next']} words")

    p = command("consequence", cmd_consequence, help="record what a ruling set in motion")
    p.add_argument("id")
    p.add_argument("--kind", required=True, choices=CONSEQUENCE_KINDS, help="work: approved work; referral: a "
                   "hand-off to someone outside the owner and the run; none: nothing follows, and why")
    follow_flags(p)
    p.add_argument("--at", help=at_help)
    p = command("update", cmd_update, help="change an open or implemented follow-up")
    p.add_argument("id", metavar="CID")
    follow_flags(p)
    p.add_argument("--no-tasks", action="store_true")
    for name, func, flag, what in (("implemented", cmd_implemented, "evidence", "what changed: a commit, a pull request"),
                                   ("verified", cmd_verified, "evidence", "a check that is not the change itself"),
                                   ("resolve", cmd_resolve, "outcome", "what the outside party answered"),
                                   ("drop", cmd_drop, "reason", "why it no longer matters")):
        p = command(name, func)
        p.add_argument("id", metavar="CID")
        p.add_argument("--" + flag, help=f"{what}; at most {CONSEQUENCE_CAPS[flag]} words")
        p.add_argument("--at", help=at_help)
    p = command("supersede", cmd_supersede, help="record that a later ruling replaced a decision in force")
    p.add_argument("id")
    p.add_argument("--by", required=True, metavar="ID", help="the later ruling: an answered ask or a vetoed choice")
    p.add_argument("--reason", help="what changed, in a sentence")
    p.add_argument("--drop-open", action="store_true", help="drop the follow-ups the replaced decision still owes")
    p.add_argument("--at", help=at_help)
    p = command("obligations", cmd_obligations, help="list what is still owed after a ruling")
    p.add_argument("--json", action="store_true", help="print the data a project report reads")
    p = command("publication", cmd_publication)
    destination = p.add_mutually_exclusive_group()
    destination.add_argument("--document", action="store_true", help="discovery found an owner-facing document adapter")
    destination.add_argument("--file", action="store_true", help="only the Markdown file is available")
    p.add_argument("--check", action="store_true", help="refuse when the file or required publication is stale")
    p = command("publish", cmd_publish)
    p.add_argument("url", nargs="?")
    p.add_argument("--revision", help="revision from publication, after the adapter successfully published that file")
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
                   "--where does not contain WHERE, such as this conversation's id")
    p.add_argument("--json", action="store_true", help="print the full entries, every field included")
    p = command("check", cmd_check, help="check the ledger, or with --docs what cites a superseded decision")
    p.add_argument("--docs", metavar="PATH", help="list each superseded decision the Markdown at or under PATH "
                   "cites, and exit 1 when one is superseded whole")
    p = command("migrate", cmd_migrate)
    p.add_argument("--merge", nargs=2, metavar="FILE", help="the two sides of a merge conflict between a version 8 "
                   "ledger and a version 7 file, as check prints them")
    p = command("renumber", cmd_renumber)
    p.add_argument("id", metavar="ID", help="the number in the record's file name, which the record will take")
    command("summary", cmd_summary)

    def lookup_command(name, func, what):
        p = command(name, func, help=what)
        p.add_argument("--max", type=int, default=LOOKUP_CAP, metavar="N",
                       help=f"print at most N characters, {LEAST_CAP} or more; {LOOKUP_CAP} when left out")
        p.add_argument("--full", action="store_true", help="print everything" + (", with the notes file"
                                                                               if name == "show" else ""))
        return p

    p = lookup_command("find", cmd_find, "list decisions in force that hold these words or this tag")
    p.add_argument("words", nargs="*", metavar="WORDS")
    p.add_argument("--tag", help="the decisions that carry this tag, in place of words")
    p.add_argument("--all", action="store_true", help="open, to-confirm, closed and superseded ones too, marked")
    lookup_command("show", cmd_show, "one decision's card, ruling and links").add_argument("id")
    lookup_command("trace", cmd_trace, "what a decision superseded and what superseded it since").add_argument("id")
    lookup_command("for-task", cmd_for_task, "the decisions a brief for a task of a run must carry").add_argument(
        "task", metavar="RUN/TASK")
    lookup_command("link-candidates", cmd_link_candidates,
                   "the decisions to check this one against").add_argument("id")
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
        result = args.func(args) or 0
        if why := unfinished_migration(ledger_path(args)):  # a command that only read ran all the same
            print(f"note: {why}", file=sys.stderr)
        return result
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


if __name__ == "__main__":
    sys.exit(main())
