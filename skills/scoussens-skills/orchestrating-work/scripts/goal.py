#!/usr/bin/env python3
"""The goal file: what the owner wants, how each check got there, and their approval. Python 3.9+, standard library only.

  goal.py template                                 print a goal file to fill in
  goal.py check FILE                               name everything the file still lacks
  goal.py page FILE                                print the page to show the owner, with its approval line
  goal.py approve FILE --words WORDS --where REF   record the owner's reply to the page shown last

The approval line carries a code made from the goal's own content, so an approval never covers a goal edited after it.
`page` starts a new showing: an earlier approval no longer counts. Use `check` to look without doing that.
defining-goals owns this file; orchestrating-work carries a copy, because its recorder starts no run without an approval.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

SCHEMA_VERSION = 1
BASIS = {"said": "You said this", "agreed": "You agreed to this", "assumed": "**I assumed this**"}
# How strong the evidence for a criterion must be, weakest first. orchestrating-work refuses a pass below it.
EVIDENCE = {"built": "a build or type check, with nobody running it", "tested": "a test that runs it",
            "used": "using the real result"}
TEMPLATE = {
    "schemaVersion": SCHEMA_VERSION,
    "kind": "delivery",
    "title": "",
    "request": {"text": "", "where": ""},
    "story": "",
    "criteria": [{"text": "", "proof": "", "evidence": "used", "basis": "assumed", "source": ""}],
    "finish": "",
    "excludes": [],
    "inputs": [{"what": "", "have": False, "without": ""}],
    "stopRules": [""],
    "open": [{"topic": "", "harmless": ""}],
}
RECORDS = ("shown", "approval")  # written by this script; everything else is the goal the owner approves


class GoalError(ValueError):
    pass


def load(path):
    try:
        goal = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError:
        raise GoalError(f"there is no goal file at {path}") from None
    except ValueError as err:
        raise GoalError(f"{path} is not valid JSON: {err}") from None
    if not isinstance(goal, dict):
        raise GoalError(f"{path} must hold one JSON object")
    return goal


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def rows(goal, key, found, *fields):
    """The list under key, with a fault for every entry that is not an object holding these texts."""
    items = goal.get(key)
    if not isinstance(items, list):
        found.append(f"{key} must be a list; use [] when there are none")
        return []
    good = []
    for number, item in enumerate(items, 1):
        lacks = [field for field in fields if not isinstance(item, dict) or not filled(item.get(field))]
        if lacks:
            found.append(f"{key}[{number}] needs {' and '.join(lacks)}")
        else:
            good.append((number, item))
    return good


def texts(goal, key, found):
    items = goal.get(key)
    if not isinstance(items, list) or not all(map(filled, items)):
        found.append(f"{key} must be a list of sentences; use [] when there are none")
        return []
    return items


def problems(goal):
    """Everything that keeps the goal from being shown for approval."""
    found = []
    if goal.get("schemaVersion") != SCHEMA_VERSION:
        found.append(f"schemaVersion must be {SCHEMA_VERSION}")
    found += [f"{key} is not a field of a goal file" for key in sorted(goal.keys() - TEMPLATE.keys() - set(RECORDS))]
    if goal.get("kind") not in ("delivery", "discovery"):
        found.append("kind must be delivery, or discovery for a run that only answers whether something can work")
    request = goal.get("request")
    if not isinstance(request, dict) or not filled(request.get("text")) or not filled(request.get("where")):
        found.append("request needs text, the owner's own words, and where, the message that holds them")
    for key, holds in (("title", "a few words"), ("story", "one person using the finished result, start to end"),
                       ("finish", "where the result must be when the work is done, such as merged or live")):
        if not filled(goal.get(key)):
            found.append(f"{key} is empty; it holds {holds}")
    criteria = rows(goal, "criteria", found, "text", "proof")
    if not goal.get("criteria"):
        found.append("criteria is empty; nothing would say when the goal is met")
    for number, item in criteria:
        if item.get("evidence") not in EVIDENCE:
            found.append(f"criteria[{number}] evidence must be used, tested or built: the weakest kind of proof the owner "
                         "should accept")
        if item.get("basis") not in BASIS:
            found.append(f"criteria[{number}] basis must be said, agreed or assumed")
        elif item["basis"] != "assumed" and not filled(item.get("source")):
            found.append(f"criteria[{number}] is marked {item['basis']}, so source must quote the owner's words; "
                         "without them it is assumed")
    if len({item["text"].strip() for _, item in criteria}) < len(criteria):
        found.append("two criteria say the same thing")
    texts(goal, "excludes", found)
    if not texts(goal, "stopRules", found) and goal.get("stopRules") == []:
        found.append("stopRules is empty; say when to stop trying and come back to the owner")
    for number, item in rows(goal, "inputs", found, "what"):
        if not isinstance(item.get("have"), bool):
            found.append(f"inputs[{number}] have must be true or false")
        elif not item["have"] and not filled(item.get("without")):
            found.append(f"inputs[{number}] is missing, so without must say what cannot be proven until it arrives")
    rows(goal, "open", found, "topic", "harmless")
    return found


def code(goal):
    """The approval code: it changes whenever anything the owner reads changes."""
    content = {key: value for key, value in goal.items() if key not in RECORDS}
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8]


def approval_line(goal):
    return f"Approve goal {code(goal)}"


def approves(words, line):
    """Whether the owner's whole message is the approval line. A condition beside it is a change, not an approval."""
    return isinstance(words, str) and words.strip().removesuffix(".").split() == line.split()


def page(goal):
    criteria = goal["criteria"]
    assumed = [f"{n}" for n, item in enumerate(criteria, 1) if item["basis"] == "assumed"]
    out = [f"## Goal: {goal['title']}", ""]
    if goal["kind"] == "discovery":
        out += ["**This is a trial run.** It answers whether the idea works. The full goal comes back to you afterward.", ""]
    out += [f"You asked: “{goal['request']['text'].strip()}”", "", goal["story"].strip(), "", "### It is done when", ""]
    if assumed:
        checks, them = ("check", "it") if len(assumed) == 1 else ("checks", "them")
        out += [f"**Read {checks} {', '.join(assumed)} first.** I assumed {them}; you have not said {them}.", ""]
    for number, item in enumerate(criteria, 1):
        out += [f"{number}. {item['text'].strip()}", f"   - {BASIS[item['basis']]}. Checked by {EVIDENCE[item['evidence']]}: {item['proof'].strip()}"]
    out += ["", f"**Finished means:** {goal['finish'].strip()}"]
    missing = [item for item in goal["inputs"] if not item["have"]]
    if missing:
        out += ["", "### Still missing", ""] + [f"- {item['what'].strip().rstrip('.')}. Without it: {item['without'].strip()}" for item in missing]
    out += ["", "### Not part of this", ""] + ([f"- {text.strip()}" for text in goal["excludes"]] or ["- Nothing ruled out yet."])
    out += ["", "### I stop and come back to you when", ""] + [f"- {text.strip()}" for text in goal["stopRules"]]
    if goal["open"]:
        out += ["", "### Decided later, during the work", ""]
        out += [f"- {item['topic'].strip().rstrip('.')}. This can wait: {item['harmless'].strip()}" for item in goal["open"]]
    out += ["", "**Is this the goal?** Tell me what to change, or approve it by replying with exactly this line:", "",
            f"`{approval_line(goal)}`"]
    return "\n".join(out)


def approval_problem(goal):
    """Why the goal does not count as approved, or None."""
    shown, approval = goal.get("shown"), goal.get("approval")
    if not isinstance(shown, dict) or not filled(shown.get("at")):
        return "the owner has not been shown the goal; run goal.py page and send what it prints"
    if shown.get("code") != code(goal):
        return "the goal changed after the owner saw it; run goal.py page and ask again"
    if not isinstance(approval, dict) or not approves(approval.get("words"), approval_line(goal)):
        return f"the owner has not approved it; wait for the reply {approval_line(goal)!r}, then run goal.py approve"
    if not filled(approval.get("where")):
        return "the approval does not say which message holds it"
    return None


def save(path, goal):
    Path(path).write_text(json.dumps(goal, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("template")
    for name in ("check", "page", "approve"):
        command = commands.add_parser(name)
        command.add_argument("file")
    command.add_argument("--words", required=True, help="the owner's whole reply")
    command.add_argument("--where", required=True, help="a link to that reply, or the conversation and message number")
    args = parser.parse_args(argv)
    if args.command == "template":
        print(json.dumps(TEMPLATE, indent=2))
        return 0
    try:
        goal = load(args.file)
        if faults := problems(goal):
            raise GoalError("the goal is not ready to show:\n  " + "\n  ".join(faults))
        now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        if args.command == "check":
            print(json.dumps({"ready": True, "code": code(goal), "approved": approval_problem(goal) is None,
                              "next": approval_problem(goal)}, indent=2))
        elif args.command == "page":
            goal.pop("approval", None)
            goal["shown"] = {"code": code(goal), "at": now}
            save(args.file, goal)
            print(page(goal))
        else:
            if (goal.get("shown") or {}).get("code") != code(goal):
                raise GoalError(approval_problem({**goal, "approval": None}))
            if not approves(args.words, approval_line(goal)):
                raise GoalError(f"that reply is not {approval_line(goal)!r} on its own. Make the change it asks for and "
                                "show the page again, or ask what it means")
            goal["approval"] = {"words": args.words.strip(), "where": args.where, "at": now}
            if why := approval_problem(goal):
                raise GoalError(why)
            save(args.file, goal)
            print(json.dumps({"approved": code(goal), "goal": goal["request"]["text"],
                              "acceptanceCriteria": [item["text"] for item in goal["criteria"]],
                              "decisionAreas": [item["topic"] for item in goal["open"]]}, indent=2, ensure_ascii=False))
    except GoalError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
