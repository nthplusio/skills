#!/usr/bin/env python3
"""Say who settles an unresolved choice in an orchestrated run: the worker, the lead or the owner.

Usage:
  determination.py level [--root DIR] [--override LEVEL] [--personal FILE]
  determination.py assess (--level LEVEL... | [--root DIR] [--override LEVEL] [--personal FILE])
                   [--impact IMPACT]... [--criterion ID]... [--across-outcomes] [--reversible EVIDENCE]
                   [--evidence TEXT]... [--ruling ID] [--ledger PATH]
  determination.py table

`level` resolves the run's determination level: --override when the owner gave one for this run, otherwise the
`determination` key of the orchestrate settings (default balanced), and prints {"level", "source",
"policyVersion", "settingsRevision"} as JSON. source is "override" or the settings layer that set the value:
default, personal, repository or personal:repository[<n>]. Store all three at kickoff.

`assess` routes one choice and prints JSON. Apply a ruling first: --ruling names the ledger entry that already
bears on the choice, read from --ledger, which is always passed explicitly, inside Git or not. An open ask means
the owner is already asked, so nobody settles it in the meantime; an answer, a veto or a standing choice is
followed. Otherwise the choice is classified:

  --impact      routine or difficult for a method inside the agreed outcome, minor or material for a choice that
                changes how a criterion is met, goal for one that changes the goal or breaks a commitment. Repeat
                it when unsure; the most consequential row applies.
  --criterion   the stable id of each acceptance criterion the choice affects. None means a method; one or several
                picks the row. --across-outcomes marks a tradeoff between outcomes.
  --reversible  the evidence that the choice can be undone. A choice that affects a criterion without it is
                treated as hard to reverse.
  --level       the level of each run the choice spans; the least delegated applies.

The JSON holds actor (worker, lead, owner or ruling), level, policyVersion, row, rowText, reason, record (ask,
decided or null) and ledgerFlags, the flags to append to decision-needed's `decisions.py add` with the question
and why: an owner row is recorded as an ask, a lead row as a choice the owner sees once and may veto, and a worker
row is not recorded. Determination never grants permission to publish, spend, disclose, delete, change access or
archive workers.

`table` prints the policy table as Markdown. Another script imports LEVELS, POLICY_VERSION, ROWS, determine,
row_of, resolve_level and Refusal. A refusal prints one line starting `error: ` on stderr and exits 1. Only the
Python standard library is used.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
DECLARATION = SKILL / "config" / "orchestrate.section.json"
POLICY_VERSION = 1  # raise when a cell changes; a recorded determination keeps the version that routed it
LEVELS = ("low", "balanced", "high")  # from the fewest choices the lead settles to the most
IMPACTS = ("routine", "difficult", "minor", "material", "goal")
# Each row: its key, the policy's words for it, and who settles it at low, balanced and high. The rows run from
# the least consequential to the most; when several apply, the last one wins.
ROWS = (
    ("routine-method", "Routine method inside an approved brief", ("worker", "worker", "worker")),
    ("difficult-method", "Difficult method, same agreed outcome", ("lead", "lead", "lead")),
    ("minor-one", "Minor reversible detail affecting one criterion", ("owner", "lead", "lead")),
    ("minor-several", "Minor reversible choice affecting several criteria", ("owner", "owner", "lead")),
    ("material-one", "Material reversible choice within one agreed criterion", ("owner", "owner", "lead")),
    ("material-tradeoff", "Material tradeoff across outcomes", ("owner", "owner", "owner")),
    ("irreversible", "Changes the goal, breaks a commitment or is hard to reverse", ("owner", "owner", "owner")),
)
ROW_INDEX = {key: index for index, (key, _, _) in enumerate(ROWS)}
RECORD = {"owner": "ask", "lead": "decided", "worker": None}
FOLLOWED = {"answered": "answer", "vetoed": "veto", "standing": "standing choice"}


class Refusal(Exception):
    """A request this script will not carry out; the message says what to do next."""


def sibling(name):
    """A script beside this one, imported without leaving a compiled copy inside the skill folder."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.dont_write_bytecode = True
    return __import__(name)


def least_delegated(policy):
    """The level that applies to a choice spanning runs at these levels: the one that gives the lead least."""
    levels = [policy] if isinstance(policy, str) else list(policy)
    if not levels:
        raise Refusal("pass the determination level of each run the choice spans")
    for level in levels:
        if level not in LEVELS:
            raise Refusal(f"{level!r} is not a determination level; use low, balanced or high")
    return min(levels, key=LEVELS.index)


def row_of(impact, coupling, reversible):
    """The row one reading of a choice falls in. coupling is none, one, several or outcomes; reversible is
    whether there is evidence the choice can be undone."""
    if impact not in IMPACTS:
        raise Refusal(f"{impact!r} is not an impact; use {', '.join(IMPACTS)}")
    if impact == "goal":
        return "irreversible"
    if coupling == "none":
        if impact in ("routine", "difficult"):
            return f"{impact}-method"
        raise Refusal(f"a {impact} choice changes how a criterion is met, so name each criterion it affects with "
                      "--criterion; a choice that affects none is a method: pass --impact routine or difficult")
    if not reversible:
        return "irreversible"  # a claim of reversibility needs evidence
    if coupling == "outcomes":
        return "material-tradeoff"
    if impact == "material":
        # The policy names a material choice within one criterion; across several it is the more consequential row.
        return "material-one" if coupling == "one" else "material-tradeoff"
    return f"minor-{coupling}"  # a method that changes a criterion is at least a minor detail


def determine(policy, impact, coupling="none", ruling=None, reversible=None):
    """Who settles one choice. policy is a level or the levels of every run it spans. impact is an impact or the
    candidates when unsure. ruling is the ledger entry already bearing on the choice, as {"id", "kind",
    "status"}, or None. reversible is the evidence the choice can be undone, or None. Pure: reads nothing."""
    level = least_delegated(policy)
    out = {"actor": None, "level": level, "policyVersion": POLICY_VERSION, "row": None, "rowText": None,
           "reason": None, "record": None, "follows": None}
    if ruling and ruling["status"] == "open":
        return {**out, "actor": "owner", "follows": ruling["id"],
                "reason": f"{ruling['id']} already asks the owner, so nobody settles it in the meantime; work that "
                          "depends on it waits for the answer"}
    if ruling and ruling["status"] in FOLLOWED:
        return {**out, "actor": "ruling", "follows": ruling["id"],
                "reason": f"follow the {FOLLOWED[ruling['status']]} recorded as {ruling['id']}"}
    impacts = [impact] if isinstance(impact, str) else list(impact or ())
    if not impacts:
        raise Refusal("pass --impact: routine, difficult, minor, material or goal; repeat it when unsure")
    row = max((row_of(each, coupling, bool(reversible and reversible.strip())) for each in impacts),
              key=ROW_INDEX.__getitem__)
    _, text, actors = ROWS[ROW_INDEX[row]]
    actor = actors[LEVELS.index(level)]
    reason = {"worker": "it stays with the worker inside the approved brief",
              "lead": "the lead settles it, records it as a decided entry and shows it to the owner once for veto",
              "owner": "it goes to the owner as an ask, and work that depends on it waits"}[actor]
    return {**out, "actor": actor, "row": row, "rowText": text, "record": RECORD[actor],
            "reason": f"At {level}: {text[0].lower()}{text[1:]}, so {reason}"}


def resolve_level(root, override=None, personal=None):
    """{"level", "source", "policyVersion", "settingsRevision"} for a run at root."""
    if override is not None and override not in LEVELS:
        raise Refusal(f"--override {override} is not a determination level; use low, balanced or high")
    try:
        found = sibling("skills_config").resolve(root, "orchestrate", DECLARATION, personal=personal)
    except ValueError as err:
        raise Refusal(f"the orchestrate settings do not resolve: {err}")
    level = override or found["values"]["determination"]
    source = "override" if override else found["sources"].get("determination", "default")
    return {"level": level, "source": source, "policyVersion": POLICY_VERSION, "settingsRevision": found["revision"]}


def table():
    lines = ["| Unresolved choice | Low | Balanced | High |", "| --- | --- | --- | --- |"]
    lines += [f"| {text} | " + " | ".join(actor.capitalize() for actor in actors) + " |" for _, text, actors in ROWS]
    return "\n".join(lines)


def ruling_from(ident, ledger_path):
    decisions = sibling("decisions")
    try:
        ledger = decisions.load(Path(ledger_path))
    except decisions.Refusal as err:
        raise Refusal(str(err))
    for entry in ledger["entries"]:
        if entry["id"] == ident.strip().upper():
            if entry.get("supersededBy"):
                raise Refusal(f"{entry['id']} was superseded by {entry['supersededBy']['by']}; assess the later ruling")
            return {"id": entry["id"], "kind": entry["kind"], "status": entry["status"]}
    raise Refusal(f"{ledger_path} holds no entry {ident}; list them with decisions.py list --ledger {ledger_path}")


def cmd_level(args):
    print(json.dumps(resolve_level(args.root or ".", args.override, args.personal), indent=2))


def cmd_assess(args):
    if args.level and (args.override or args.personal or args.root):
        raise Refusal("pass --level for each run the choice spans, or --root with an optional --override to read "
                      "the settings, not both")
    level = args.level or resolve_level(args.root or ".", args.override, args.personal)["level"]
    if args.ruling and not args.ledger:
        raise Refusal("--ruling needs --ledger, the ledger's own path; it is passed explicitly, inside Git or not")
    ruling = ruling_from(args.ruling, args.ledger) if args.ruling else None
    criteria = list(dict.fromkeys(args.criteria or []))
    coupling = "outcomes" if args.across_outcomes else {0: "none", 1: "one"}.get(len(criteria), "several")
    out = determine(level, args.impact, coupling, ruling, args.reversible)
    flags = []
    if out["record"]:
        flags = ["--kind", out["record"], "--level", out["level"], "--row", out["row"], "--policy-version",
                 str(out["policyVersion"])]
        for criterion in criteria:
            flags += ["--criterion", criterion]
        for item in ([args.reversible] if args.reversible and args.reversible.strip() else []) + (args.evidence or []):
            flags += ["--evidence", item]
    print(json.dumps({**out, "criteria": criteria, "ledgerFlags": flags}, indent=2, ensure_ascii=False))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refusal(f"{message}; see {self.prog} --help")


def build_parser():
    parser = Parser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=Parser)

    def settings_flags(p):
        p.add_argument("--root", help="the run's root, whose orchestrate settings hold the level; by default the "
                       "working directory")
        p.add_argument("--override", help="the owner's level for this run: low, balanced or high")
        p.add_argument("--personal", help="the personal config file, when not the default")

    p = sub.add_parser("level", allow_abbrev=False)
    p.set_defaults(func=cmd_level)
    settings_flags(p)
    p = sub.add_parser("assess", allow_abbrev=False)
    p.set_defaults(func=cmd_assess)
    settings_flags(p)
    p.add_argument("--level", action="append", help="the level of a run the choice spans; repeat for each")
    p.add_argument("--impact", action="append", help=f"one of {', '.join(IMPACTS)}; repeat when unsure")
    p.add_argument("--criterion", dest="criteria", action="append", metavar="ID",
                   help="the stable id of an acceptance criterion the choice affects; repeat for each")
    p.add_argument("--across-outcomes", action="store_true", help="the choice trades one outcome against another")
    p.add_argument("--reversible", metavar="EVIDENCE", help="the evidence that the choice can be undone")
    p.add_argument("--evidence", action="append", metavar="TEXT", help="other evidence the routing rests on")
    p.add_argument("--ruling", metavar="ID", help="the ledger entry that already bears on the choice")
    p.add_argument("--ledger", metavar="PATH", help="the decision ledger's own path")
    p = sub.add_parser("table", allow_abbrev=False)
    p.set_defaults(func=lambda args: print(table()))
    return parser


def main(argv=None):
    if not (sys.argv[1:] if argv is None else argv):
        print(__doc__.strip())
        return 0
    try:
        args = build_parser().parse_args(argv)
        args.func(args)
    except Refusal as refusal:
        print("error: " + " ".join(str(refusal).split()), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
