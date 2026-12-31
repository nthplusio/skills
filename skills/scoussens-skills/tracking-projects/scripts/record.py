#!/usr/bin/env python3
"""Check, parse and draw a project tracking record with its owner decisions.

Usage:
  record.py check <record.md> [--ledger PATH]               exit 1 and name each problem
  record.py parse <record.md> [--ledger PATH]               print the record and its decisions as JSON
  record.py overview <record.md> <out.html> [--ledger PATH] write the overview page
  record.py run <status.json> [--format json|markdown] [--ledger PATH]  read an orchestrated run's generated view

The record is the Markdown described in references/document.md. It holds no owner decisions: they are entries in
the decisions ledger, which decisions.py beside this script keeps. --ledger names the ledger; without it the ledger
is the one decisions.py uses (default .nthplusio-skills/decisions.json at the Git root).
--ledger has two uses: naming that file when the command runs outside its repository, and naming the ledger of a
project in no Git repository. A ledger inside a Git repository that is not that repository's file is refused.
The ledger is read only through decisions.py. `run` uses the status file's repository unless given --ledger.
It takes the status.json that
orchestrating-work's `run.py` refreshes after every write, and prints what the editor copies into the record: the
Lanes table rows, the counts, each blocker and next action, and the latest changes. Only the Python standard library
is used.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path

DATE = r"\d{4}-\d{2}-\d{2}"

# Section kinds, matched in this order by keyword against `##` and `###` headings. The last four held owner
# decisions in records written before the ledger; check names them and how to move each item.
SECTIONS = [
    ("standing", r"^where things stand"),
    ("lanes", r"^lanes\b"),
    ("questions", r"^how open questions get answered"),
    ("lane_work", r"^lane work"),
    ("done", r"^done\b"),
    ("needs", r"^needs\b"),
    ("research", r"^answered by research"),
    ("approved", r"approved"),
    ("stopped", r"^stopped\b"),
    ("decisions", r"^decisions\b"),
]
REQUIRED = ["standing", "lanes", "questions", "decisions", "lane_work", "done"]
LEGACY = ["needs", "research", "approved", "stopped"]
TITLES = {
    "standing": "Where things stand",
    "lanes": "Lanes",
    "questions": "How open questions get answered",
    "decisions": "Decisions",
    "needs": "Needs <Owner>",
    "research": "Answered by research",
    "approved": "Decisions already approved",
    "stopped": "Stopped",
    "lane_work": "Lane work",
    "done": "Done",
}

# Fields of a decision written in a record from before the ledger, by the labels that start a line of it. The
# second group of labels is how decision-needed named the same things then.
FIELDS = ["context", "sources", "options", "recommendation", "why", "holding_up"]
FIELD_LABELS = {
    "context": r"context|why it'?s asked|now|example|what you do",
    "sources": r"sources checked|sources|evidence",
    "options": r"options",
    "recommendation": r"recommendations?",
    "why": r"why|tradeoff",
    "holding_up": r"holding up|holds",
}
HISTORY_KINDS = {"delivery": "Delivery", "ruling": "Ruling", "other": "Other", "unclassified": "Unclassified"}
RULING_WIDTH = 160  # how many characters of the owner's words, or of a withdrawal's reason, a ruling's one line keeps


def decisions_module():
    """decisions.py beside this script, imported without leaving a compiled copy inside the skill folder."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.dont_write_bytecode = True  # a compiled copy inside the skill folder would ship as a binary file
    import decisions
    return decisions


def read_ledger(path: str | None = None) -> dict:
    """The decisions a record shows, read through decisions.py: the ledger's path, its entries, counts, summary
    line and open asks, under `notes` the path of each entry's notes file that exists, never its content, the
    ledger's own `notesPublished` address and named `links`, and under `priority` the open asks in the order
    decisions.py ranks them, each with its place and the reason for it. `forms` says whether the ledger takes a
    closed decision only on a form, which a version 8 ledger does, as a new one is.
    Raises decisions.Refusal when there is no ledger to read or it is not one."""
    decisions = decisions_module()
    where = decisions.ledger_path(argparse.Namespace(ledger=path))
    ledger = decisions.load(where)
    notes = {}
    for e in ledger["entries"]:
        file = decisions.notes_path(where, e["id"])
        if file.is_file():  # from the repository's root, as decisions.py card names it
            notes[e["id"]] = decisions.shown_from_root(file, where)
    owed, missing = decisions.follow_ups(ledger)
    return {"path": str(where), "published": ledger["published"], "entries": ledger["entries"],
            "forms": not where.exists() or decisions.in_records(where),
            "publication": decisions.publication_status(ledger, where), "followUps": owed, "missingLinks": missing,
            "counts": decisions.counts(ledger), "summary": decisions.summary_line(ledger, where),
            "open": decisions.open_asks(ledger, where), "notes": notes, "notesPublished": ledger["notesPublished"],
            "links": ledger["links"],
            "priority": [{key: value for key, value in item.items() if key != "entry"}
                         for item in decisions.ranked(ledger, where)]}


def empty_ledger() -> dict:
    return {"path": "", "published": None, "entries": [], "summary": "Decisions: none open.", "open": [], "notes": {},
            "notesPublished": None, "links": [], "priority": [],
            "counts": {"total": 0, "open": 0, "answered": 0, "withdrawn": 0, "decided": 0, "vetoed": 0,
                       "blocking": 0, "unshown": 0}}


def kind_of(heading: str) -> str | None:
    text = heading.strip().lower()
    for kind, pattern in SECTIONS:
        if re.search(pattern, text):
            return kind
    return None


def plain(text: str) -> str:
    """Markdown inline text as plain text."""
    text = re.sub(r"\{\{date(?:#[^:]*)?:([^}]*)\}\}", r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_`]", "", text)
    return text.replace("\\", "").strip()


def parse_table(lines: list[str]) -> list[dict]:
    rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in lines]
    if len(rows) < 2:
        return []
    head = [plain(c).lower() for c in rows[0]]
    out = []
    for row in rows[2:]:
        out.append({head[i]: row[i] if i < len(row) else "" for i in range(len(head))})
    return out


def field_of(line: str) -> tuple[str, str] | None:
    m = re.match(r"\s*- \*\*([^*]+?):?\*\*:?\s*(.*)", line)
    if not m:
        return None
    label = m.group(1).strip().rstrip(":").lower()
    for name in FIELDS:
        if re.match(rf"({FIELD_LABELS[name]})\b", label):
            return name, m.group(2)
    return None


def parse(text: str) -> dict:
    lines = text.splitlines()
    record: dict = {
        "title": "",
        "last_updated": None,
        "sections": [],
        "standing": [],
        "lanes": [],
        "done": [],
        "standing_lines": [],
        "items": [],
        "tables_with_chips": [],
        "lines": [],
    }
    section = None
    item = None
    table: list[str] = []
    table_section = None

    def flush_table():
        nonlocal table
        if table:
            if any("{{dropdown" in l for l in table):
                record["tables_with_chips"].append(TITLES.get(table_section, table_section or "top"))
            if table_section in ("lanes", "done"):
                record[table_section].extend(parse_table(table))
        table = []

    fence = None  # the characters that opened the code block the line is in
    for n, line in enumerate(lines, 1):
        opened = re.match(r"\s*(`{3,}|~{3,})", line)
        if opened and (fence is None or opened.group(1).startswith(fence)):
            fence = opened.group(1)[:3] if fence is None else None
            continue
        if fence:
            continue
        record["lines"].append({"n": n, "section": section, "text": line})
        if line.startswith("|"):
            if not table:
                table_section = section
            table.append(line)
            continue
        flush_table()
        m = re.match(r"^(#{1,6}) (.*)", line)
        if m:
            item = None
            if len(m.group(1)) == 1 and not record["title"]:
                record["title"] = plain(m.group(2))
                record["lines"][-1]["heading"] = "title"
                continue
            kind = kind_of(m.group(2))
            record["lines"][-1]["heading"] = kind
            if len(m.group(1)) > 3 and kind not in LEGACY + ["decisions"]:
                continue  # a sub-heading inside a section keeps its section
            if kind or len(m.group(1)) == 2:
                section = kind
                if kind:
                    record["sections"].append({"kind": kind, "heading": plain(m.group(2)), "line": n})
            continue
        m = re.search(rf"Last updated:\s*(?:\{{\{{date[^:]*:)?({DATE})", line)
        if m and record["last_updated"] is None:
            record["last_updated"] = m.group(1)
            continue
        m = re.match(r"^- (?:\[( |x|X)\] )?(.*)", line)
        if m and section:
            if section == "standing":
                record["standing"].append(m.group(2))
                record["standing_lines"].append((n, m.group(2)))
                item = None
                continue
            title = m.group(2)
            bold = re.match(r"\*\*(.+?)\*\*", title)
            item = {
                "section": section,
                "checked": m.group(1) in ("x", "X") if m.group(1) is not None else None,
                "title": plain(bold.group(1) if bold else title),
                "line": n,
                "text": [title],
                "fields": {},
                "field_content": {},
            }
            record["items"].append(item)
            continue
        if item and line.startswith("  "):
            item["text"].append(line)
            if re.match(r"  - ", line):
                found = field_of(line)
                item["_open"] = None
                item["_field"] = found[0] if found else None
                if found and found[0] not in item["fields"]:
                    item["fields"][found[0]] = found[1]
                    item["field_content"][found[0]] = found[1]
                    if not found[1].strip():
                        item["_open"] = found[0]
            else:
                if item.get("_field"):
                    item["field_content"][item["_field"]] += "\n" + line
                if item.get("_open"):
                    # Keep the first-bullet summary for callers of parse.
                    item["fields"][item["_open"]] = re.sub(r"^\s*(?:- |\d+\. )", "", line)
                    item["_open"] = None
            continue
        if line.strip() and not line.startswith(" "):
            item = None
    flush_table()
    for it in record["items"]:
        it["text"] = "\n".join(it["text"])
        it.pop("_open", None)
        it.pop("_field", None)
    return record


# What the form of an ask takes from a decision written in an older record: each field and where it comes from.
ASK_FILL = ('why "<its Context: what made this a question and who raised it>", '
            'now "<its Context: where things stand today>", '
            'options "<two or more: each of its Options, without its letter, as a text and a then>", '
            'recommended "<on the option its Recommendation picks: because from it, gives_up from its Why>"')
# How the messages of check say to record a decision.
WRITE_FORM = ("python3 -B <this skill>/scripts/decisions.py new --template choice|approval|action|decided, fill it, "
              "then submit <form file>")
NOTES_STEP = "decisions.py notes <the id it printed>"


def on_a_form(template: str, fields: str, closing: str) -> str:
    """The commands that write a decision on a form and save it: closing says what saves the filled form."""
    return (f"decisions.py new --template {template} > <form file>, fill {fields}, then decisions.py {closing}")


def ledger_command(item: dict, record_name: str = "<this record>", forms: bool = True) -> str:
    """How to move one decision written in an older record into the ledger, dated as the record dates it. An
    item still open becomes an ask written on a form. A closed one, ruled, vetoed or stopped, goes in with
    `import`: with forms, as a version 8 or a new ledger takes it, a filled form and how it closed; otherwise
    what was decided and how it closed, since nobody rules on it again. The owner's words on the direction form
    are a reading, so the last step shows its line. An item's Sources checked go in the entry's notes file,
    which NOTES_STEP, when it is the last command, creates and prints."""
    title = re.sub(r"\s*\((research|decided by me)[^)]*\)\s*:?$|:$", "", item["title"]).replace('"', "'")
    date = re.search(DATE, item["text"])
    at = f"--at {date.group()}T12:00:00+00:00" if date else "--at <when, such as 2026-11-05T12:00:00+00:00>"
    where = '--where "<where the owner said it>"'
    words = f'--ruling "<the owner\'s own words>" {at} {where}'
    dropped = f'--withdrawn "<why, and what replaced it>" {at}'
    section = item["section"]
    # decisions.py refuses an ask whose question does not end with a question mark
    asked = title if title.endswith(("?", "\uff1f")) else f"<{title}, as a question ending with a question mark>"
    notes = (f", then {NOTES_STEP}"
             if "sources" in item["fields"] or re.search(r"\bsources:", item["text"], re.I) else "")
    ask = (f'question "{asked}", {ASK_FILL}, blocks "<each thing its Holding up names; none if nothing>"')
    decided = (f'decided "{title}", by "<who chose: research or the editor>", why "<why, in a sentence>", '
               'undo "<how to undo it>"')
    if section == "needs" and not item["checked"]:
        return on_a_form("choice", ask, f"submit <form file>{notes}")
    if section in ("needs", "approved"):
        if not forms:
            return f'decisions.py import --question "{title}" {words}{notes}'
        said = (f'words "<the owner\'s own words>", where "<where the owner said it>", '
                f'holds "<what now holds about {title}, in one sentence>"')
        return on_a_form("direction", said, f"import <form file> {at}, then decisions.py shown <the id it printed> "
                         f'--where "<the reply that showed the owner its To confirm line>"{notes}')
    if section == "research":
        if re.search(r"\bveto(ed)?\b.*" + DATE, item["text"], re.I):
            if forms:
                return on_a_form("decided", decided, f"import <form file> {words}{notes}")
            return f'decisions.py import --kind decided --question "{title}" {words}{notes}'
        return on_a_form("decided", decided, f"submit <form file> {at}{notes}")
    if forms:
        return on_a_form("choice", ask, f"import <form file> {dropped}{notes}")
    return f'decisions.py import --question "{title}" {dropped}{notes}'


def legacy_problems(record: dict, record_name: str = "<this record>", forms: bool = True) -> list[str]:
    """Owner decisions written in the record, which belong in the ledger, each with how to move it."""
    out = []
    for it in record["items"]:
        label = f"line {it['line']} \"{it['title']}\""
        if it["section"] in LEGACY:
            command = ledger_command(it, record_name, forms)
            after = ("put its Sources checked in the notes file the last command prints, then"
                     if command.endswith(NOTES_STEP) else "then")
            out.append(f"{label}: a decision under {TITLES[it['section']]} belongs in the decisions ledger; with "
                       f"python3 -B <this skill>/scripts/decisions.py, run {command}; {after} delete it from the "
                       "record")
    for section in record["sections"]:
        if section["kind"] in LEGACY and not any(it["section"] == section["kind"] for it in record["items"]):
            out.append(f"line {section['line']} heading \"{section['heading']}\": decisions are in the ledger now; "
                       "delete this heading")
    for n, bullet in record["standing_lines"]:
        if re.match(r"\*\*waiting on\b", bullet, re.I):
            out.append(f"line {n} \"{plain(bullet)[:50]}\": the overview puts the ledger's summary line here; "
                       "delete this bullet")
    for row in record["done"]:
        if history_kind(row) == "ruling":
            date = plain(row.get("date", ""))
            at = f"--at {date}T12:00:00+00:00" if re.fullmatch(DATE, date) else "--at <when>"
            answer = f"decisions.py answer <id> {at} --source owner --where <message> --ruling <their words>"
            veto = f"veto <id> {at} --where <message> --ruling <their words>"
            if forms:
                answer += (' (words that do more than pick one option also take --choice <a letter, or other> '
                           '--holds "<what now holds>"; then show the line it prints and run decisions.py shown <id> '
                           '--where <that reply>)')
                missing = ("fill decisions.py new --template direction with their words, where and what holds, then "
                           f"run decisions.py import <form file> {at} and show its line the same way")
            else:
                missing = ("record it closed with decisions.py import --question \"<what was decided>\" --ruling "
                           f"\"<the owner's own words>\" {at}")
            out.append(f'Done row "{plain(row.get("what", ""))[:50]}": rulings are in the ledger; record it on the '
                       f"decision it settled with {answer} or {veto} (if the ledger lacks the decision, {missing}), "
                       "then delete this row")
    return out


LINE_FORM = re.compile(r"^\s*(?:[-*+] |\d+[.)] |>|#{1,6} |\||</?[a-z][a-z0-9-]*(?:\s[^>]*)?/?>)")
MARKERS = re.compile(r"^\s*(?:[-*+] (?:\[[ xX]\] )?|\d+[.)] |>+ ?|#{1,6} )")
TAGS = re.compile(r"</?[a-z][a-z0-9-]*(?:\s[^>]*)?/?>")
DECISION_ID = re.compile(r"\bD\d+\b")
ID_START = re.compile(r"^D\d+\b")
LABEL_START = re.compile(
    r"^(?:decisions?|decided|questions?|open questions|asks?|recommend\w*|rulings?|ruled|waiting on|pending|owners?|"
    r"approved|vetoed|veto|options?|holding up|needs|answered by research|open to veto)\b", re.I)
RULING_VERB = re.compile(r"\b(?:chose|chosen|decided|ruled|approved|agreed|accepted|vetoed|signed off|said|says)\b",
                         re.I)
HEADING_NAMES = re.compile(r"\b(?:owners?|rul(?:ed|ing|ings)|questions?|decisions?|decided|asks?|asked|"
                           r"veto(?:es|ed)?|approv\w*)\b", re.I)
QUESTION = re.compile(r"[?\uff1f]")
# A lane names its worker; documents written before GLOSSARY.md called that column Owner.
LANES_HEADERS = (["lane", "worker", "branch", "state", "now"], ["lane", "owner", "branch", "state", "now"])
OLD_RULE = re.compile(r"\*\*needs\b|decided by me|answered by research", re.I)
NEW_RULE = ("Only a question the sources cannot settle goes to <Owner>, as an ask in the decisions ledger with what "
            "it is holding up and the sources checked in its notes file. <Editor> decides reversible, in-scope "
            "questions itself and records them in the ledger as choices open to <Owner>'s veto.")
NEXT = (f"record the decision in the ledger with {WRITE_FORM}, and refer to it by id, as in \"held on D4\", or "
        "reword the line if it is not a decision")


def visible(text: str) -> str:
    """The text check reads: without code spans or web addresses."""
    text = re.sub(r"`[^`]*`", "", text)
    text = re.sub(r"\]\([^)]*\)", "]", text)
    return re.sub(r"<?https?://[^\s>)\]]+>?", "", text)


def opening(text: str) -> str:
    """Where a line or cell starts, past its markers, tags, emphasis and brackets."""
    return re.sub(r"^[\W_]+", "", plain(TAGS.sub("", MARKERS.sub("", text))))


def decision_rule(line: str, section, kind, held: set) -> str | None:
    """Which of rules (a) to (d) makes a list item, numbered item, table row, quote, heading or HTML line a
    decision, as the message to print; None when it is not one."""
    seen = visible(line)
    heading = kind is not None or re.match(r"#{1,6} ", line)
    if line.lstrip().startswith("|"):
        cells = [c for c in seen.strip().strip("|").split("|") if not re.fullmatch(r"[-: ]*", c.strip())]
        if section == "lanes" and [plain(c).lower() for c in cells] in LANES_HEADERS:
            return None  # the Lanes table's own header row
    else:
        cells = [seen]
    if QUESTION.search(seen):
        return "asks a question"
    if kind != "title":
        for cell in cells:
            start = opening(cell)
            if ID_START.match(start) or LABEL_START.match(start):
                return "opens with a decision's id or label"
    verb = RULING_VERB.search(plain(seen))
    delivery = section == "done" and any(plain(c).lower() == "delivery" for c in cells)
    if verb and not delivery and not (set(DECISION_ID.findall(seen)) & held):
        return (f"states a ruling (\"{verb.group()}\"); citing the decision's id, as in \"D4 {verb.group()}\", makes "
                "the line a reference to it")
    if heading and kind != "title" and HEADING_NAMES.search(plain(seen)):
        return "is a heading that names a decision"
    return None


def line_problems(record: dict, ledger: dict | None = None) -> list[str]:
    """Decisions written anywhere in the record, in any form, ids the ledger does not hold, and a stale rule for
    answering questions."""
    out = []
    held = {e["id"] for e in (ledger or {"entries": []})["entries"]}
    starts = {it["line"] for it in record["items"] if it["section"] in LEGACY}
    flagged = False  # the last top-level line was reported, so the lines indented under it are not
    paragraph = []   # the Decisions section's lines of prose, until its first blank line
    closed = False
    decisions_message = ("the Decisions section holds only the paragraph naming the ledger; record this in the "
                         f"ledger with {WRITE_FORM} (answer, veto or withdraw it there if it is settled), then "
                         "delete it from the record")
    for entry in record["lines"]:
        n, section, line = entry["n"], entry["section"], entry["text"]
        label = f"line {n} \"{plain(MARKERS.sub('', line))[:50]}\""
        for ident in sorted(set(DECISION_ID.findall(visible(line))) - held, key=lambda i: int(i[1:])):
            out.append(f"{label}: cites {ident}, which the decisions ledger does not hold; record the decision with "
                       f"{WRITE_FORM}, and cite the id it prints, or correct the id")
        if "heading" in entry:
            kind = entry["heading"]
            if kind == "title" and not re.fullmatch(r"# .+: work done and remaining", line.strip()):
                kind = None  # only a title in the format's own form keeps a project name that reads as a decision
            if section == "decisions" and paragraph:
                closed = True
            if kind is None and section == "decisions":
                out.append(f"{label}: {decisions_message}")
            elif kind is None or kind == "title":
                rule = decision_rule(line, section, kind, held)
                if rule:
                    out.append(f"{label}: {rule}; {NEXT}")
            flagged = False
            continue
        if not line.strip():
            closed = closed or (section == "decisions" and bool(paragraph))
            continue
        indented = line.startswith(" ")
        if indented and flagged:
            continue
        flagged = False
        if section == "decisions":
            prose = not LINE_FORM.match(line) and not indented
            if prose and not closed and not re.search(r"\b(decided|ruled|approved|vetoed|recommend\w*)\b|\?",
                                                      plain(line), re.I):
                paragraph.append(line)
                continue
            out.append(f"{label}: {decisions_message}")
            flagged = True
            continue
        if section in LEGACY:
            if n in starts or indented:
                continue
            out.append(f"{label}: under {TITLES[section]}, which held decisions before the ledger; record it with "
                       f"{WRITE_FORM}, then delete it and the heading")
            flagged = True
            continue
        if section == "questions" and OLD_RULE.search(line):
            out.append(f"{label}: the rule still sends decisions to the record; make it read: \"{NEW_RULE}\"")
            continue
        if not LINE_FORM.match(line):
            continue
        if section == "standing" and re.match(r"- \*\*waiting on\b", line, re.I):
            continue  # reported with its own message in legacy_problems
        if section == "done" and re.search(r"\|\s*ruling\s*\|", line, re.I):
            continue  # reported with its move in legacy_problems
        rule = decision_rule(line, section, None, held)
        if rule:
            out.append(f"{label}: {rule}; {NEXT}")
            flagged = not indented
    sections = [s for s in record["sections"] if s["kind"] == "decisions"]
    if sections and not any(re.search(r"ledger|decisions\.json", l, re.I) for l in paragraph):
        out.append(f"line {sections[0]['line']} heading \"{sections[0]['heading']}\": write one paragraph under it "
                   "naming the decisions ledger (references/document.md#decisions)")
    return out


def ledger_problems(ledger: dict) -> list[str]:
    """Open asks recorded before cards had fields, which the owner cannot rule from. decisions.py refuses an
    incomplete or over-long ask when it is written, so a card with fields needs no check here."""
    return [f"{e['id']} \"{e['question'][:60]}\": open ask was recorded before cards had fields, so its card lacks "
            "them; give it its fields with python3 -B <this skill>/scripts/decisions.py, run decisions.py new --from "
            f"{e['id']} > <form file>, fill why \"<what raised it>\", now \"<where things stand>\", options \"<two or "
            "more, each with any then the form asks>\", recommended \"<because, on the option "
            "it recommends>\" (for a step only the owner can take, fill new --template action instead), then "
            f"decisions.py {'replace' if e['shown'] else 'edit'} {e['id']} <form file>, then show the owner what "
            f"decisions.py card {'<new id>' if e['shown'] else e['id']} prints"
            for e in ledger["entries"] if e["status"] == "open" and e["legacy"]]


def problems(record: dict, ledger: dict | None = None, record_name: str = "<this record>") -> list[str]:
    out = []
    if not record["title"]:
        out.append("no `# <Project>: ...` title")
    if not record["last_updated"]:
        out.append("no `Last updated: YYYY-MM-DD` line")
    present = {s["kind"] for s in record["sections"]}
    for kind in REQUIRED:
        if kind not in present:
            out.append(f"missing section: {TITLES[kind]}" + (
                "; add `### Decisions` under Remaining work with one paragraph naming the decisions ledger "
                "(references/document.md#decisions)" if kind == "decisions" else ""))
    for where in record["tables_with_chips"]:
        out.append(f"dropdown chip inside a table under {where}; use a plain State column")
    out += legacy_problems(record, record_name, ledger is None or ledger.get("forms", True))
    out += line_problems(record, ledger)
    for row in record["done"]:
        kind = plain(row.get("kind", "")).lower()
        if kind and kind not in HISTORY_KINDS:
            out.append(f'Done row "{plain(row.get("what", ""))[:50]}": Kind must be Delivery, Other or Unclassified')
        date = plain(row.get("date", ""))
        if not re.fullmatch(DATE, date) and date.lower() != "earlier":
            out.append(f"Done row \"{plain(row.get('what', ''))[:50]}\": date \"{date}\" is not YYYY-MM-DD")
        if not plain(row.get("where", "")):
            out.append(f"Done row \"{plain(row.get('what', ''))[:50]}\": empty Where; link the commit")
    if ledger is not None:
        out += ledger_problems(ledger)
    return out


def ci_state(text: str) -> str:
    t = text.lower()
    if re.search(r"not (ci-)?green|ci (failed|red)|failed on|ci: fail", t):
        return "fail"
    if "green" in t or "ci: pass" in t:
        return "pass"
    return "none"


def lane_tone(state: str) -> str:
    s = state.lower()
    if re.search(r"held|block|wait|stuck", s):
        return "held"
    if re.search(r"work|active|run|watch", s):
        return "work"
    return "idle"


def web_address(text: str) -> bool:
    """Whether text is an address a browser opens from any page, the only kind the overview links."""
    return bool(re.fullmatch(r"https?://\S+", text))


def inline(text: str) -> str:
    """Markdown inline text as safe HTML: code, bold and http(s) links only."""
    text = re.sub(r"\{\{date(?:#[^:]*)?:([^}]*)\}\}", r"\1", text).replace("\\", "")
    out = html.escape(text, quote=True)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', out)
    return out


def first_sentence(text: str, limit: int = 220) -> str:
    text = text.strip()
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    s = m.group(1) if m else text
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def spell_option(rec: str, options: list[str]) -> str:
    """Expand a bare option letter, such as "(b)" or "B.", into that option as the card letters it."""
    m = re.fullmatch(r"\s*\**\(?([A-Za-z])\)?\**\.?\s*", rec)
    index = ord(m.group(1).lower()) - ord("a") if m else -1
    return f"({m.group(1).lower()}) {options[index]}" if 0 <= index < len(options) else rec


def blocks(text: str) -> str:
    """Render record paragraphs and nested bullets without accepting raw HTML."""
    out = []
    indents = []
    for line in text.splitlines():
        if not line.strip():
            continue
        bullet = re.match(r"^(\s*)(?:- |\d+\. )(.*)", line)
        if bullet:
            indent = len(bullet.group(1))
            while indents and indent < indents[-1]:
                out.append("</li></ul>")
                indents.pop()
            if not indents or indent > indents[-1]:
                out.append("<ul>")
                indents.append(indent)
            else:
                out.append("</li>")
            out.append(f"<li>{inline(bullet.group(2))}")
        else:
            out.append(f"<p>{inline(line.strip())}</p>")
    out.extend("</li></ul>" for _ in indents)
    return "".join(out)


def anchor(kind: str, title: str) -> str:
    return kind + "-" + hashlib.sha256(title.encode()).hexdigest()[:12]


def history_kind(row: dict) -> str:
    kind = plain(row.get("kind", "")).lower()
    return kind if kind in HISTORY_KINDS else "unclassified"


def linked(text: str) -> str:
    """inline(), with a bare web address made a link."""
    text = text.strip()
    return f'<a href="{html.escape(text, quote=True)}">{html.escape(text)}</a>' if re.fullmatch(r"https?://\S+", text) \
        else inline(text)


def sentence(text: str) -> str:
    text = " ".join(text.split())
    return text if re.search(r"[.?!]$", text) else text + "."


def one_line(text: str, width: int | None = None) -> str:
    """Text on one line, cut to width characters when it is longer."""
    text = " ".join(text.split())
    return text if width is None or len(text) <= width else text[: width - 1].rstrip() + "…"


def ledger_history(ledger: dict) -> list[dict]:
    """Each ruling, veto and withdrawal in the ledger as a history row."""
    rows = []
    for e in ledger["entries"]:
        if e["ruling"]:
            label = decisions_module().ruling_label(e)
            word = label[0].lower() + label[1:]
            rows.append({"date": e["ruling"]["at"][:10], "kind": "Ruling",
                         "what": f"{e['id']} {word}: {sentence(e['question'])} The owner: \u201c{one_line(e['ruling']['text'], RULING_WIDTH)}\u201d",
                         "where": e["ruling"]["where"] or e["id"]})
        elif e["withdrawn"]:
            rows.append({"date": e["withdrawn"]["at"][:10], "kind": "Other",
                         "what": f"{e['id']} withdrawn: {sentence(e['question'])} {one_line(e['withdrawn']['reason'], RULING_WIDTH)}",
                         "where": e["id"]})
    return rows


def overview(record: dict, ledger: dict | None = None) -> str:
    ledger = ledger or empty_ledger()
    publication = ledger.get("publication")
    warning = ""
    summary = ledger["summary"]
    if publication and (not publication["ready"] or not web_address(publication["url"] or "")):
        summary = summary.rsplit(" Details: ", 1)[0]
    if publication and not publication["ready"]:
        warning = '<p><strong>The separate decisions page is out of date.</strong> Use the decisions below.</p>'
    items = record["items"]
    entries = ledger["entries"]
    of = lambda status: [e for e in entries if e["status"] == status]
    open_asks = of("open")
    ruled = of("answered") + of("vetoed")
    standing_choices = of("standing")
    stopped = of("withdrawn")
    holding = [e for e in open_asks if e["blocks"]]
    lanes = record["lanes"]
    ruling_history = ledger_history(ledger)
    done = sorted(record["done"] + ruling_history, key=lambda r: plain(r.get("date", "")) if re.fullmatch(DATE, plain(r.get("date", ""))) else "",
                  reverse=True)
    deliveries = [r for r in done if history_kind(r) == "delivery"]
    unclassified = sum(history_kind(r) == "unclassified" for r in done)
    ci = {"pass": 0, "fail": 0, "none": 0}
    for row in deliveries:
        ci[ci_state(row.get("what", ""))] += 1

    tiles = [
        ("needs", "Needs the owner", len(open_asks), f"{len(holding)} holding up work", "warn" if holding else ""),
        ("ruled", "Owner ruled", len(ruled), "answers and vetoes, one row each", ""),
        ("research", "Open to veto", len(standing_choices), "answered by research or decided by the editor", ""),
        ("lanes", "Lanes", len(lanes), f"{sum(1 for l in lanes if lane_tone(l.get('state', '')) == 'held')} held", ""),
        ("done", "Delivered", len(deliveries), f"{ci['pass']} CI green, {ci['fail']} failed", "bad" if deliveries and ci_state(deliveries[0].get("what", "")) == "fail" else ""),
        ("stopped", "Stopped", len(stopped), "withdrawn; deliberately not done", ""),
    ]
    tile_html = "".join(
        f'<div class="tile card {tone}"><div class="n">{n}</div><div class="k"><button type="button" class="card-link" data-target="{key}">{html.escape(k)}</button></div>'
        f'<div class="s">{html.escape(s)}</div></div>'
        for key, k, n, s, tone in tiles
    )

    notes = ledger.get("notes", {})

    def title_of(e):
        return f"{e['id']}. {one_line(e['question'])}"

    def notes_label(e):
        return "Card as first shown" if e["legacy"] else "Detail"

    def notes_file(e):
        """Link published notes; otherwise show just the filename, never the editor's path."""
        if e["id"] not in notes:
            return ""
        address = (ledger.get("notesPublished") or "").replace("{id}", e["id"])
        if web_address(address):
            return f'<a href="{html.escape(address, quote=True)}">{e["id"]} notes</a>'
        return f'<code>{html.escape(Path(notes[e["id"]]).name)}</code>'

    see_also = ", ".join(f'<a href="{html.escape(link["url"], quote=True)}">{html.escape(one_line(link["label"]))}</a>'
                         for link in ledger.get("links", []) if web_address(link["url"]))
    see_also = f" See also: {see_also}." if see_also else ""

    def question_summary(e, linked_title=False):
        hold = ", ".join(one_line(b) for b in e["blocks"]) or "nothing yet"
        said = plain(spell_option(one_line(e["recommendation"]), e["options"]))
        none = decisions_module().NO_RECOMMENDATION + " "  # what follows it is why nothing is recommended
        advice = f"No recommendation: {said.removeprefix(none)}" if said.startswith(none) else \
            f"Recommended: {said or 'No recommendation yet.'}"
        title = html.escape(title_of(e))
        if linked_title:
            title = f'<button type="button" class="card-link" data-target="decision-{e["id"]}">{title}</button>'
        return (
            f'<span class="ask"><strong>{title}</strong>'
            f'<span class="rec">{html.escape(advice)}</span></span>'
            f'<span class="hold"><span class="lbl">Holding up</span>{html.escape(one_line(hold, 160))}</span>'
        )

    # The one order decisions.py gives open asks: what each answer frees first, then the oldest.
    places = {place["id"]: place for place in ledger.get("priority", [])}
    ordered = sorted(open_asks, key=lambda e: places[e["id"]]["rank"] if e["id"] in places else len(places) + 1)
    queue = "".join(
        f'<li class="q card{"" if e["blocks"] else " idle"}"><div class="question">{question_summary(e, linked_title=True)}</div></li>'
        for e in ordered
    ) or '<li class="empty">Nothing waits on the owner.</li>'

    def decision(e):
        """One open ask from its fields, in the order and under the labels decisions.card_lines gives them. An
        ask recorded before cards had fields has only its question, recommendation and options."""
        rows = []
        if e["recommendation"].strip():
            rows.append(("Recommendation", inline(spell_option(one_line(e["recommendation"]), e["options"]))))
        rows += [(label, inline(one_line(e[name]))) for label, name in
                 (("Why it's asked", "why"), ("Now", "now"), ("Example", "example")) if e[name].strip()]
        if e["options"]:
            rows.append(("Options", '<ul class="options">' + "".join(
                f"<li>({chr(ord('a') + n)}) {inline(one_line(o))}</li>" for n, o in enumerate(e["options"])) + "</ul>"))
        if e["steps"]:
            rows.append(("What you do", "<ol>" + "".join(f"<li>{inline(one_line(step))}</li>" for step in e["steps"]) + "</ol>"))
        rows += [(label, inline(one_line(e[name]))) for label, name in
                 (("If you wait", "ifWait"), ("Tradeoff", "tradeoff")) if e[name].strip()]
        rows.append(("Holding up", ", ".join(f"<code>{html.escape(one_line(b))}</code>" for b in e["blocks"]) or "nothing yet"))
        place = places.get(e["id"])
        if place and place["of"] > 1:
            reason = place["reason"][0].upper() + place["reason"][1:]
            rows.append(("Priority", html.escape(f"{place['rank']} of {place['of']}. {reason}.")))
        if place and place["first"]:
            rows.append(("Answer first", html.escape(", ".join(place["first"]))))
        if notes_file(e):
            rows.append((notes_label(e), notes_file(e)))
        legacy = ('<p class="meta">This card was recorded before cards had fields. Ask the editor to give it its '
                  'fields.</p>') if e["legacy"] else ""
        return (
            f'<details class="decision" id="decision-{e["id"]}">'
            f'<summary><span class="question">{question_summary(e)}</span><span class="hint">Decision card</span></summary>'
            f'<div class="decision-body"><dl>{"".join(f"<dt>{label}</dt><dd>{body}</dd>" for label, body in rows)}</dl>{legacy}'
            f'<p class="feedback">To rule or give feedback, quote {e["id"]} in a comment on the record or a reply to its editor. This view does not submit rulings.</p>'
            '</div></details>'
        )

    decisions = "".join(decision(e) for e in ordered) or '<p class="empty">Nothing waits on the owner.</p>'

    def choice(e):
        """A choice made without the owner, as one line: the choice and why."""
        why = f" {inline(one_line(e['why']))}" if e["why"].strip() else ""
        more = f". {notes_label(e)}: {notes_file(e)}" if notes_file(e) else ""
        return (f'<li id="decision-{e["id"]}"><strong>{e["id"]}.</strong> {inline(sentence(e["question"]))}{why} '
                f'<span class="note">Decided {e["added"][:10]}{more}</span></li>')

    choices = (f'<ul class="choices">{"".join(choice(e) for e in standing_choices)}</ul>' if standing_choices
               else '<p class="empty">No decisions recorded.</p>')

    def closed_table(selected, label):
        """One row per ruling or withdrawal, newest first: the question, the owner's words or the reason on one
        line, and the date."""
        rows = []
        for e in sorted(selected, key=lambda e: (e["ruling"] or e["withdrawn"])["at"][:10], reverse=True):
            if e["ruling"]:
                said = (f'{decisions_module().ruling_label(e)}: '
                        f'\u201c{inline(one_line(e["ruling"]["text"], RULING_WIDTH))}\u201d')
            else:
                said = f'Withdrawn: {inline(one_line(e["withdrawn"]["reason"], RULING_WIDTH))}'
            more = f' <span class="note">{notes_label(e)}: {notes_file(e)}</span>' if notes_file(e) else ""
            rows.append(f'<tr id="decision-{e["id"]}"><td class="d">{(e["ruling"] or e["withdrawn"])["at"][:10]}</td>'
                        f'<td>{e["id"]}</td><td>{inline(one_line(e["question"]))}{more}</td><td>{said}</td></tr>')
        if not rows:
            return '<p class="empty">No decisions recorded.</p>'
        return (f'<div class="table-scroll" role="region" aria-label="{label}" tabindex="0"><table>'
                '<thead><tr><th>Date</th><th></th><th>Decision</th><th>Ruling</th></tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table></div>')

    def item_list(selected):
        return "".join(
            '<article class="entry">'
            + (f'<p class="meta">{"Completed" if i["checked"] else "Open"}</p>' if i["section"] == "lane_work" else "")
            + blocks(i["text"]) + '</article>' for i in selected
        ) or '<p class="empty">No items recorded.</p>'

    lane_html = "".join(
        f'<div class="lane card {lane_tone(l.get("state", ""))}"><div class="lh"><strong><button type="button" class="card-link" data-target="{anchor("lane", plain(l.get("lane", "")))}">{html.escape(plain(l.get("lane", "")))}</button></strong>'
        f'<span class="st">{html.escape(plain(l.get("state", "")))}</span></div>'
        f'<div class="now">{html.escape(plain(l.get("now", "")))}</div></div>'
        for l in lanes
    ) or '<p class="empty">No lanes recorded.</p>'

    lane_details = "".join(
        f'<article class="entry" id="{anchor("lane", plain(l.get("lane", "")))}" tabindex="-1">'
        f'<h3>{inline(l.get("lane", ""))}</h3><dl>'
        + "".join(f'<dt>{label}</dt><dd>{inline(l.get(key, l.get("owner", "") if key == "worker" else ""))}</dd>'
                  for key, label in [("worker", "Worker"), ("branch", "Branch"), ("state", "State"), ("now", "Now")])
        + '</dl></article>' for l in lanes
    ) or '<p class="empty">No lanes recorded.</p>'

    def history_table(rows, label):
        rendered = []
        for row in rows:
            kind = history_kind(row)
            ci_status = ci_state(row.get("what", "")) if kind == "delivery" else "none"
            ci_label = {"pass": "CI green", "fail": "CI failed", "none": "no CI"}[ci_status] if kind == "delivery" else "—"
            rendered.append(
                f'<tr><td class="d">{html.escape(plain(row.get("date", "")))}</td><td>{HISTORY_KINDS[kind]}</td>'
                f'<td><span class="ci {ci_status}">{ci_label}</span></td>'
                f'<td>{inline(row.get("what", ""))}</td><td>{linked(row.get("where", ""))}</td></tr>'
            )
        return (f'<div class="table-scroll" role="region" aria-label="{label}" tabindex="0"><table>'
                '<thead><tr><th>Date</th><th>Kind</th><th>CI</th><th>What happened and checks</th><th>Where</th></tr></thead>'
                f'<tbody>{"".join(rendered)}</tbody></table></div>')

    standing = "".join(f"<li>{inline(s)}</li>" for s in record["standing"][:5])
    recent = "".join(f'<li>{inline(first_sentence(r.get("what", ""), 200))}</li>' for r in deliveries[:3])
    history_note = (f'<p class="meta">{unclassified} unclassified history entries are not counted as deliveries. '
                    '<button type="button" data-target="history">Review history</button></p>') if unclassified else ""
    sections = [
        ("overview", "Overview", f'<p class="summary">{html.escape(summary)}</p><ul class="standing">{standing}</ul>'
         f'<div class="tiles">{tile_html}</div>{history_note}'
         f'<h2>Waiting on the owner, and what each decision holds up</h2><ol class="queue">{queue}</ol>'
         f'<h2>Lanes</h2><div class="lanes">{lane_html}</div>'
         f'<h2>Latest deliveries</h2><ul>{recent}</ul><button type="button" data-target="done">View all deliveries and checks →</button>'),
        ("needs", "Needs the owner", f'<h2>Needs the owner</h2><p>Open a question for its card: the recommendation, why it is asked, the options and the tradeoff.</p>{decisions}'),
        ("ruled", "Owner ruled", '<h2>Owner ruled</h2>' + closed_table(ruled, "Owner rulings")),
        ("research", "Open to veto", '<h2>Open to veto</h2><p>Answered by research or decided by the editor. The owner may veto any of them.</p>'
         + choices),
        ("lanes", "Lanes", f'<h2>Lanes</h2>{lane_details}<h2>Lane work</h2>' + item_list([i for i in items if i["section"] == "lane_work"])),
        ("done", "Delivered", '<h2>Delivered</h2>' + (history_table(deliveries, "Delivery history") if deliveries else '<p class="empty">No deliveries recorded.</p>')
         + '<button type="button" data-target="history">View all project history</button>'),
        ("history", "History", '<h2>Project history</h2><p>Deliveries, the owner\'s rulings from the decisions ledger, and other events. Unclassified entries are retained, not counted as deliveries.</p>'
         + (history_table(done, "Project history") if done else '<p class="empty">No history recorded.</p>')),
        ("stopped", "Stopped", '<h2>Stopped</h2>' + closed_table(stopped, "Stopped decisions")),
    ]
    tabs = "".join(f'<button type="button" id="tab-{key}" data-target="{key}">{label}</button>' for key, label, _ in sections)
    panels = "".join(f'<section id="{key}" class="panel" aria-labelledby="tab-{key}" tabindex="0">{body}</section>' for key, _, body in sections)

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(record['title'])}: overview</title>
<style>
:root{{color-scheme:light dark;--bg:#fff;--fg:#1d2433;--mute:#5d6778;--line:#e3e7ee;--card:#f6f8fb;--warn:#a15c00;--warnbg:#fff4e0;--bad:#b42318;--badbg:#fdecea;--ok:#1a7f37;--okbg:#e6f4ea;--work:#1f5fbf;--workbg:#e8f0fc}}
@media (prefers-color-scheme:dark){{:root{{--bg:#14171c;--fg:#e6e9ef;--mute:#9aa3b2;--line:#2a2f38;--card:#1b1f26;--warn:#f0b35a;--warnbg:#3a2a12;--bad:#ff8a80;--badbg:#3b1d1b;--ok:#6fd38a;--okbg:#16301f;--work:#8db7ff;--workbg:#18263d}}}}
*{{box-sizing:border-box}}body{{margin:0;font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--fg)}}
main{{max-width:1080px;margin:0 auto;padding:20px}}h1{{font-size:20px;margin:0}}h2{{font-size:15px;margin:22px 0 8px}}
.meta{{color:var(--mute);margin:2px 0 12px}}a{{color:var(--work)}}code{{font-size:12px}}
.standing{{margin:0 0 16px;padding-left:18px}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,150px),1fr));gap:8px}}
.tile{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px}}
.tile .n{{font-size:24px;font-weight:650}}.tile .k{{font-weight:600}}.tile .s{{color:var(--mute);font-size:12px}}
.tile.warn{{background:var(--warnbg);border-color:var(--warn)}}.tile.bad{{background:var(--badbg);border-color:var(--bad)}}
ol.queue{{list-style:none;margin:0;padding:0;display:grid;gap:6px}}
.q{{border:1px solid var(--warn);background:var(--warnbg);border-radius:8px;padding:12px}}
.q.idle{{border-color:var(--line);background:var(--card)}}
.lanes{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:8px}}
.lane{{border:1px solid var(--line);border-left:4px solid var(--mute);border-radius:6px;padding:8px 10px;background:var(--card)}}
.lane.work{{border-left-color:var(--work)}}.lane.held{{border-left-color:var(--warn)}}
.lh{{display:flex;justify-content:space-between;gap:8px}}.st{{font-size:12px;color:var(--mute)}}.now{{font-size:13px;margin-top:2px}}
table{{width:100%;border-collapse:collapse}}td{{border-top:1px solid var(--line);padding:6px 6px;vertical-align:top}}td.d{{white-space:nowrap;color:var(--mute)}}
.ci{{font-size:12px;padding:1px 7px;border-radius:10px;white-space:nowrap;background:var(--card);color:var(--mute)}}
.ci.pass{{background:var(--okbg);color:var(--ok)}}.ci.fail{{background:var(--badbg);color:var(--bad)}}
.empty{{color:var(--mute)}}
.tabs{{display:flex;flex-wrap:wrap;gap:4px;border-block-end:1px solid var(--line);padding-block:8px;margin-block-end:16px;position:sticky;inset-block-start:0;background:var(--bg);z-index:2}}
button{{font:inherit;text-align:inherit;border:0;padding:0;background:transparent;color:var(--work);cursor:pointer}}
.tabs button{{padding:10px 12px;border-radius:6px;color:var(--mute)}}
.tabs [aria-selected="true"]{{background:var(--workbg);color:var(--work);font-weight:650}}
[hidden]{{display:none!important}}.panel{{scroll-margin-block-start:16px}}
.card{{position:relative}}.card-link{{color:inherit;text-decoration:none}}.card-link::after{{content:"";position:absolute;inset:0}}
:focus-visible{{outline:2px solid var(--work);outline-offset:3px}}
.card-link:focus-visible{{outline:2px solid transparent}}.card:has(.card-link:focus-visible){{outline:2px solid var(--work);outline-offset:3px}}
a:active,button:active,summary:active{{background:var(--workbg)}}
@media (hover:hover) and (pointer:fine){{.card:hover,.tabs button:hover,summary:hover{{background:color-mix(in oklch,var(--workbg) 65%,var(--bg))}}}}
.question{{display:flex;flex-wrap:wrap;gap:16px;align-items:start}}.ask{{flex:3 1 280px}}.hold{{flex:2 1 180px}}
.rec,.lbl{{display:block;color:var(--mute);font-size:13px}}.rec{{margin-block-start:4px}}.lbl{{font-size:11px;text-transform:uppercase;letter-spacing:.04em}}
.decision,.entry{{border:1px solid var(--line);border-radius:8px;margin-block:10px;background:var(--card);scroll-margin-block-start:16px}}
summary{{cursor:pointer;padding:14px}}.decision>summary{{list-style:none}}.decision>summary::-webkit-details-marker{{display:none}}
.hint{{display:block;color:var(--work);font-size:12px;margin-block-start:10px}}.hint::before{{content:"＋ "}}.decision[open] .hint::before{{content:"− "}}
.decision-body,.entry{{padding:16px}}.decision-body{{border-block-start:1px solid var(--line);background:var(--bg);border-radius:0 0 8px 8px}}
dl{{margin:0}}dt{{font-weight:650;margin-block-start:16px}}dt:first-child{{margin-block-start:0}}dd{{margin:4px 0 0;max-inline-size:85ch}}dd p,.entry p{{margin-block:4px}}dd ul{{padding-inline-start:20px}}
dd ul.options{{list-style:none;padding-inline-start:0;margin:0}}dd ol{{margin:0;padding-inline-start:20px}}.choices{{padding-inline-start:18px}}.choices li{{margin-block:6px}}
.summary{{font-weight:600;margin:0 0 12px}}.note{{color:var(--mute);font-size:12px}}
.feedback{{font-size:12px;color:var(--mute);margin-block:20px 0}}h3{{font-size:16px;margin-block:0 12px}}
.table-scroll{{overflow:auto}}th{{text-align:start;padding:8px 6px;white-space:nowrap}}td:nth-child(2){{white-space:nowrap}}td:last-child{{min-inline-size:9ch}}body{{overflow-wrap:anywhere}}
</style></head><body><main>
<h1>{html.escape(record['title'])}</h1>
{warning}
<p class="meta">Last updated {html.escape(record['last_updated'] or 'unknown')}. Drawn from the project record and its decisions ledger.{see_also}</p>
<nav class="tabs" aria-label="Project sections">{tabs}</nav>
{panels}
</main>
<script>
{{
const tabs = [...document.querySelectorAll('.tabs button')];
const panels = [...document.querySelectorAll('.panel')];
document.querySelector('.tabs').setAttribute('role', 'tablist');
tabs.forEach(tab => {{
  tab.setAttribute('role', 'tab');
  tab.setAttribute('aria-controls', tab.dataset.target);
}});
panels.forEach(panel => panel.setAttribute('role', 'tabpanel'));
function navigate(targetId = 'overview', focus = false) {{
  const target = document.getElementById(targetId);
  const panel = target?.closest('.panel') || panels[0];
  panels.forEach(p => p.hidden = p !== panel);
  tabs.forEach(tab => {{
    const selected = tab.dataset.target === panel.id;
    tab.setAttribute('aria-selected', String(selected));
    tab.tabIndex = selected ? 0 : -1;
  }});
  if (target && target !== panel) {{
    if (target.matches('details')) target.open = true;
    target.style.scrollMarginBlockStart = document.querySelector('.tabs').offsetHeight + 16 + 'px';
    if (focus) (target.querySelector('summary') || target).focus({{preventScroll: true}});
    target.scrollIntoView({{block: 'start'}});
  }} else if (focus) {{
    document.getElementById('tab-' + panel.id).focus();
    document.querySelector('.tabs').scrollIntoView({{block: 'start'}});
  }}
}}
document.querySelector('.tabs').addEventListener('keydown', event => {{
  const index = tabs.indexOf(event.target);
  if (index < 0) return;
  const next = {{ArrowRight: (index + 1) % tabs.length, ArrowLeft: (index + tabs.length - 1) % tabs.length, Home: 0, End: tabs.length - 1}}[event.key];
  if (next === undefined) return;
  event.preventDefault();
  tabs[next].click();
  tabs[next].focus();
}});
document.addEventListener('click', event => {{
  const button = event.target.closest('button[data-target]');
  if (button) navigate(button.dataset.target, true);
}});
navigate();
}}
</script></body></html>
"""


# How a run's work state reads as a lane's State word in the record: Working, Held, Idle, Watching or Ended.
LANE_STATE = {"working": "Working", "waiting": "Held", "blocked": "Held", "needs_decision": "Held", "unknown": "Held",
              "ready": "Idle", "awaiting_acceptance": "Idle", "delivered": "Ended", "no_change_needed": "Ended",
              "cancelled": "Ended", "deferred": "Ended"}


def cell(text: str) -> str:
    """Text for one cell of a Lanes row: one line, no pipe, and no question mark, which check reads as an ask."""
    return " ".join(str(text).replace("|", "/").replace("?", ".").split())


def run_view(status: dict) -> dict:
    """What an orchestrated run's status.json gives the record: one lane per task, the count of tasks in each work
    state, and each blocker, next action and recent change the run states. Raises ValueError for a file that is
    not a schema 3 status record."""
    if not isinstance(status, dict) or status.get("schema_version") != 3 or not isinstance(status.get("tasks"), list):
        raise ValueError("not a schema_version 3 status record with a tasks list; refresh it with "
                         "`run.py status <workspace>`")
    lanes, counts, blockers, actions = [], {}, [], []
    for n, task in enumerate(status["tasks"], 1):
        if not (isinstance(task, dict) and isinstance(task.get("id"), str) and isinstance(task.get("worker"), dict)):
            raise ValueError(f"tasks[{n - 1}] has no id and worker")
        worker, work = task["worker"], task.get("work") or {}
        state = work.get("state") or "unknown"
        counts[state] = counts.get(state, 0) + 1
        label = cell(worker.get("label") or worker.get("id") or "")
        who = f"[{label}]({worker['href']})" if worker.get("href") else label
        lanes.append({"lane": f"{n}, {cell(task['id'])}", "worker": who, "branch": cell(worker.get("location") or "—"),
                      "state": LANE_STATE.get(state, "Held"),
                      "now": cell(work.get("summary") or work.get("reason") or task.get("title") or "")})
        if task.get("blocker"):
            blockers.append({"task": task["id"], "reason": " ".join(task["blocker"].split())})
        if task.get("next_action"):
            actions.append({"task": task["id"], "action": " ".join(task["next_action"].split())})
    return {"runId": status.get("run_id"), "title": status.get("title"), "updatedAt": status.get("updated_at"),
            "counts": counts, "lanes": lanes, "blockers": blockers, "nextActions": actions,
            "notice": status.get("notice", ""),
            "recent": [str(item) for item in status.get("history") or []]}


def lanes_table(view: dict) -> str:
    rows = ["| Lane | Worker | Branch | State | Now |", "| --- | --- | --- | --- | --- |"]
    rows += [f"| {l['lane']} | {l['worker']} | {l['branch']} | {l['state']} | {l['now']} |" for l in view["lanes"]]
    return "\n".join(rows)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="record.py", description=__doc__.split("\n\n")[0], allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "parse", "overview"):
        command = sub.add_parser(name, allow_abbrev=False)
        command.add_argument("record", help="the record's Markdown file")
        if name == "overview":
            command.add_argument("out", help="where to write the overview page")
        command.add_argument("--ledger", metavar="PATH", help="the repository's configured decisions ledger")
    command = sub.add_parser("run", allow_abbrev=False)
    command.add_argument("status", help="the status.json an orchestrated run keeps")
    command.add_argument("--ledger", help="the decisions ledger, by default the status file's repository ledger")
    command.add_argument("--format", choices=("json", "markdown"), default="json",
                         help="json prints the whole view; markdown prints the Lanes table to paste into the record")
    args = parser.parse_args(argv)
    if args.command == "run":
        decisions = decisions_module()
        try:
            status = Path(args.status).resolve()
            view = run_view(json.loads(status.read_text(encoding="utf-8")))
            where = args.ledger
            if not where and decisions.repository(status.parent):
                configured = decisions.default_path(status.parent)
                if configured.exists():
                    where = str(configured)
            if where:
                ledger = read_ledger(where)
                view.update({key: ledger[key] for key in ("publication", "followUps", "missingLinks")})
        except (OSError, ValueError, decisions.Refusal) as err:
            print(f"error: {args.status}: {err}", file=sys.stderr)
            return 1
        print(lanes_table(view) if args.format == "markdown" else json.dumps(view, indent=2, ensure_ascii=False))
        return 0
    record = parse(Path(args.record).read_text(encoding="utf-8"))
    decisions = decisions_module()
    try:
        ledger = read_ledger(args.ledger)
    except decisions.Refusal as err:
        print(("FAIL " if args.command == "check" else "error: ") + "the decisions ledger: " + " ".join(str(err).split()),
              file=sys.stdout if args.command == "check" else sys.stderr)
        return 1
    if args.command == "parse":
        record.pop("lines")
        record["decisions"] = ledger
        print(json.dumps(record, indent=2, ensure_ascii=False))
        return 0
    publication = ledger["publication"]
    if not publication["ready"]:
        print(f"Decision page not current. Use decision-needed: {publication['action']}", file=sys.stderr)
    if args.command == "check":
        found = problems(record, ledger, args.record)
        if not publication["ready"] and (publication["document"] or publication.get("needsDestination")):
            found.append("the required decision page is not current")
        for p in found:
            print(f"FAIL {p}")
        if found:
            print(f"{len(found)} problem(s)")
            return 1
        print(f"PASS record follows the format; its decisions are in {ledger['path']}")
        return 0
    out = Path(args.out)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(overview(record, ledger), encoding="utf-8")
    tmp.replace(out)
    print(f"PASS wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
