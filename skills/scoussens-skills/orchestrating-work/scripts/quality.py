#!/usr/bin/env python3
"""Hold a run to the criteria it started with: freeze them, amend them only on a ruling, generate briefs that
quote them, and say which criteria current evidence covers.

Usage:
  quality.py freeze <workspace> --writer ID
  quality.py amend <workspace> --writer ID --decision D# (--criterion ID (--text TEXT | --retire) | --add-to SCOPE --text TEXT)
  quality.py brief <workspace> --writer ID --task NAME [--decision D#]... [--report TEXT] [--save-to PATH] [--block-only]
  quality.py check <workspace> --writer ID --criterion ID... --outcome pass|fail|inconclusive --expected TEXT
                   --observed TEXT --method TEXT --reviewer HANDLE [--producer HANDLE]...
                   [--result-file PATH | --result-revision SHA --of SCOPE | --receipt SOURCE --observed-at TIME
                   [--content FILE]] [--fresh-until TIME] [--depends-on Q#]... [--decision D#]...
                   [--findings JSON] [--addresses ID]... [--control EXPECTED OBSERVED]...
  quality.py report <workspace> --writer ID --source TASK@N|Q# --findings JSON
  quality.py triage <workspace> --writer ID --finding ID --disposition ACTION ...
  quality.py status <workspace>

Every command needs a workspace that run.py init has made. The record is <workspace>/quality.json. The recorder
imports a handoff's findings with its attempt. Once frozen, run.py refuses a dispatch whose brief
lacks the task's current criteria block, refuses every dispatch while plan.json says something the record does
not, and reports allPassed only when every live criterion has current passing evidence.

Criteria come from plan.acceptanceCriteria (scope `run`, ids R1, R2, ...) and each task's acceptance (scope
<task>, ids <task>.1, ...). freeze records them once. Later it only adds the criteria of tasks new to the plan;
it never changes a frozen one, whatever plan.json now says. A change needs amend with a decision from the
repository ledger: an answered owner ask for a run criterion, or an answered ask or standing agent decision for
a task criterion. A check names the criteria it covers and the result it looked at; a later change to that
result, to a criterion, to a ruling it relied on or to the attempt it checked makes it stale. Only the latest
check of a criterion counts, and missing, stale, failed or inconclusive evidence never passes.

A refusal prints one line starting "error:" on stderr and exits 1. Only the standard library is used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import binding
import coordination
import decisions
import findings
import intake
import planning

RECORD = "quality.json"
SCHEMA_VERSION = 1
OUTCOMES = ("pass", "fail", "inconclusive")
MARKER = "Criteria digest:"  # the line every criteria block ends with; dispatch finds stale briefs by it
# How a block words its rulings. A brief issued before the format was recorded is in format 1. Never reword a format
# that briefs were issued in: add the next one, or every brief already sent reads as stale.
# Format 2 gives each ruling's question and what holds. Format 3 gives an accepted recommendation as its option alone.
BLOCK_FORMAT = 3
PICK = r"(?:D?([1-9][0-9]*)\s*(?:[:=.-]\s*)?)?(?:option\s+)?(?:\(([a-z])\)|([a-z]))(?!\w)"
PICKS = re.compile(rf"{PICK}(?:(?:\s*[,;.]\s*|\s+)(?:and\s+)?{PICK})*\s*\.?", re.I)
CLI = binding.invocation()["quality"]


class Refusal(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def moment(text, what):
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise Refusal(f"{what} {text!r} is not an ISO 8601 time such as 2026-12-19T15:00:00Z")
    if value.tzinfo is None:
        raise Refusal(f"{what} {text!r} has no time zone; add Z or an offset")
    return value


def sha(value):
    data = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(data).hexdigest()


def one_line(text):
    return " ".join(str(text).split())


# --------------------------------------------------------------------------
# The record
# --------------------------------------------------------------------------

def record_path(workspace):
    return Path(workspace) / RECORD


def carried_digests(workspace):
    """Criteria digests quoted by the briefs run.py stored. They prove a record existed when it is gone."""
    found = set()
    for path in sorted((Path(workspace) / "briefs").glob("*.md")):
        try:
            found.update(re.findall(rf"^{re.escape(MARKER)} (\S+)", path.read_text(encoding="utf-8"), re.M))
        except OSError:
            continue
    return found


def load(workspace, rows):
    """(the record or None, why the run's quality gates cannot be trusted or None)."""
    path = record_path(workspace)
    attempts = [attempt for row in rows.values() for attempt in row["history"] if attempt.get("findingIds")]
    reported = {key for attempt in attempts for key in attempt["findingIds"]}
    if not path.exists():
        if reported - {key for attempt in attempts for key in attempt.get("pendingFindings", {})}:
            return None, f"{path} is gone but handoffs reference findings; restore the verified generation"
        if path.with_name(RECORD + ".bak").exists():
            return None, (f"{path} is gone but its backup {path.name}.bak is beside it; restore the verified "
                          f"generation and check it with `{CLI} status {workspace}`")
        if carried_digests(workspace):
            return None, (f"{path} is gone, and stored briefs quote frozen criteria, so this run had a quality "
                          f"record; restore it from a copy. Do not freeze again: that would trust plan.json as it is "
                          f"now, not the criteria the run started with")
        return None, None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        return None, f"{path} cannot be read ({err}); restore the verified generation"
    if not isinstance(record, dict) or record.get("schemaVersion") != SCHEMA_VERSION:
        return None, f"{path} has an unsupported version; use the matching runtime and whole-generation recovery"
    if (not all(isinstance(record.get(key), list) for key in ("criteria", "amendments", "scopes", "checks"))
            or not isinstance(record.get("briefs"), dict) or not record.get("originalDigest")
            or "run" not in record["scopes"] or any(not isinstance(c, dict) or c.get("scope") not in record["scopes"]
            or not {"id", "text", "status", "digest"} <= c.keys() for c in record["criteria"])):
        return None, f"{path} is incomplete; restore the last verified generation"
    known = record.setdefault("findings", {})
    if not isinstance(known, dict):
        return None, f"{path} has invalid findings; restore the last verified generation"
    for check in record["checks"]:
        reported.update(check.get("findingIds", []))
        if check["outcome"] == "fail" and "findingIds" not in check:
            key = check["id"] + ":failure"
            known.setdefault(key, {"source": check["id"], "report": failed_report(check), "history": []})
    if missing := reported - known.keys():
        return None, f"{path} lost findings {', '.join(sorted(missing))}; restore the verified generation"
    return record, None


def failed_report(check):
    return {"id": "failure", "claim": check["expected"], "evidence": check["observed"], "role": "lead",
            "severity": "defect", "criteria": list(check["criteria"]), "result": check["result"]}


def save(workspace, record):
    """Write a scratch file and flush it, keep the live file as .bak once it reads back, replace, sync the folder."""
    path = record_path(workspace)
    record["revision"] = record.get("revision", 0) + 1
    store = recorder().sibling("persistence")
    store.atomic_write(path, store.encode(record))
    store.changed(workspace)


def plan_criteria(plan):
    """{scope: [text, ...]} as plan.json states them now."""
    found = {"run": list(plan.get("acceptanceCriteria") or [])}
    for task in plan.get("tasks") or []:
        if isinstance(task, dict) and isinstance(task.get("name"), str):
            found[task["name"]] = task.get("acceptance") or []
    return found


def criterion_digest(item):
    return sha({"id": item["id"], "text": item["text"], "status": item["status"]})[:16]


def active(record, scopes=None):
    return [c for c in record["criteria"] if c["status"] == "active" and (scopes is None or c["scope"] in scopes)]


def criteria_digest(record):
    """The digest of every criterion as it stands, retired ones included: any amendment changes it."""
    return sha([[c["id"], c["text"], c["status"]] for c in record["criteria"]])[:16]


def new_criterion(scope, index, text, source):
    ident = f"R{index}" if scope == "run" else f"{scope}.{index}"
    item = {"id": ident, "scope": scope, "text": text, "source": source, "status": "active", "version": 1}
    item["digest"] = criterion_digest(item)
    return item


def freeze(record, plan, approval=None):
    """The record with every criterion plan.json holds for a scope it has not frozen yet. Never changes one.
    approval is the goal record's; each run criterion keeps the proof the owner approved with it."""
    stated = plan_criteria(plan)
    approved = {c["text"]: c for c in ((approval or {}).get("goal") or {}).get("criteria", [])}
    if record is None:
        record = {"schemaVersion": SCHEMA_VERSION, "revision": 0, "frozenAt": now(), "scopes": [],
                  "criteria": [], "amendments": [], "briefs": {}, "checks": [], "findings": {}}
    else:
        problems = issues(record, plan)
        if any(item["kind"] == "missing-checks" for item in problems) or (
                any(item["kind"] == "additive" for item in problems) and len(problems) > 1):
            raise Refusal("; ".join(item["message"] for item in problems if item["kind"] != "additive"))
    added = []
    for scope, texts in stated.items():
        if scope in record["scopes"]:
            continue
        record["scopes"].append(scope)
        where = "plan.acceptanceCriteria" if scope == "run" else f"plan.tasks[{scope}].acceptance"
        for index, text in enumerate(texts, 1):
            item = new_criterion(scope, index, text, f"{where}[{index - 1}]")
            if scope == "run" and text in approved:
                item.update({key: approved[text][key] for key in ("proof", "evidence") if key in approved[text]})
            record["criteria"].append(item)
            added.append(item["id"])
    record.setdefault("originalDigest", criteria_digest(record))
    return record, added


def issues(record, plan, fault=None):
    """One batch of new scopes, plus each conflict that needs a ruling or restoration before adding it."""
    if fault:
        return [{"kind": "unreadable", "scopes": [], "criteria": [], "message": fault}]
    if record is None:
        return []
    stated, problems = plan_criteria(plan), []
    frozen = {scope: [] for scope in record["scopes"]}
    for item in active(record):
        frozen[item["scope"]].append(item)
    for scope in record["scopes"]:
        texts = [c["text"] for c in frozen[scope]]
        if stated.get(scope, []) == texts:
            continue
        ids = [c["id"] for c in frozen[scope]]
        if scope not in stated:
            kind = "removed"
            message = (f"task {scope} left plan.json, but its criteria {', '.join(ids)} still stand; "
                       "retire each with amend and a ruling, or put the task back")
        else:
            kind = "conflict"
            message = (f"plan.json states the {scope} criteria as {json.dumps(stated[scope])}, but the frozen "
                       f"criteria are {json.dumps(texts)}; the frozen ones stand. A real change needs amend "
                       "with a ruling, then plan.json edited to match")
        problems.append({"kind": kind, "scopes": [scope], "criteria": ids, "message": message})
    new = [scope for scope in stated if scope not in frozen]
    missing = [s for s in new if not isinstance(stated[s], list) or not stated[s]
               or not all(isinstance(text, str) and text.strip() for text in stated[s])]
    if missing:
        problems.append({"kind": "missing-checks", "scopes": missing, "criteria": [],
                         "message": f"new tasks {', '.join(missing)} need acceptance in plan.json: give each a "
                                    "non-empty list of observable checks, then run sync"})
    elif new:
        problems.append({"kind": "additive", "scopes": new, "criteria": [],
                         "message": f"{', '.join(new)} {'is' if len(new) == 1 else 'are'} new in plan.json and not frozen"
                                    + ("" if problems else "; run freeze to add their criteria")})
    return problems


def drift(record, plan):
    """Compatibility text for dispatch and quality status, from the same discrepancies as next."""
    return [item["message"] for item in issues(record, plan)]


# --------------------------------------------------------------------------
# Rulings: decisions in the repository ledger
# --------------------------------------------------------------------------

def entry(ledger, ident):
    return next((e for e in (ledger or {}).get("entries", []) if e["id"] == ident), None)


def fingerprint(ledger, ident):
    """What a brief or check relied on in a decision: its kind, status and ruling. Any change to them changes it."""
    found = entry(ledger, ident)
    if found is None:
        return "missing"
    fields = {k: found.get(k) for k in ("id", "kind", "status", "ruling", "question")}
    if found.get("reading"):
        # The receipt for the owner's message must outlast the sentence read from it. A direction's question is that
        # sentence, and an ask's cannot change once shown.
        del fields["question"]
    if found.get("supersededBy"):
        fields["supersededBy"] = found["supersededBy"]
    return sha(fields)[:12]


def basis(ledger, ident):
    """What a check's evidence rests on: the decision's fingerprint, and each sentence the owner has vetoed since.
    A receipt for the owner's message takes the fingerprint alone, since the message still stands."""
    vetoed = (entry(ledger, ident) or {}).get("reading", {}).get("vetoed")
    return fingerprint(ledger, ident) + (f"-{len(vetoed)}" if vetoed else "")


def sentence(text):
    text = one_line(text)
    return text if text.endswith((".", "?", "!")) else text + "."


def options_named(found, words):
    """The options a reply points at by letter, in order. Prose holds "a" and "I", so there they need a label."""
    number = found["id"][1:]
    if PICKS.fullmatch(words):
        named = [m[2] or m[3] for m in re.finditer(PICK, words, re.I) if m[1] in (None, number)]
    else:
        named = [next(filter(None, m.groups())) for m in re.finditer(
            rf"(?<!\w)D{number}\s*[:=.-]?\s*\(?([a-z])(?!\w)|\boption\s+\(?([a-z])(?!\w)|\(([a-z])\)"
            r"|^([a-z])(?=\s*[.,:;]\s|\s+(?:please|but|only|if)\b)|(?<![\w'’.])(?<!\d )([b-hj-z])(?![\w'’]|\.\w)"
            r"|(?<=\s)([a-z])\.?$", words, re.I)]
    return [n for n in dict.fromkeys(map(str.lower, named)) if ord(n) - 97 < len(found["options"])]


def what_holds(found, form):
    """What an answer settled: the text of the option it picked, or the owner's own words with any letter explained."""
    words = one_line(found["ruling"]["text"])
    if intake.all_recommended(words) and found["recommendation"].strip():
        words = one_line(found["recommendation"])
        for index, option in enumerate(found["options"] if form > 2 else ()):
            if words.startswith(decisions.recommendation_start(index, option) + " "):
                return one_line(option)
    named = options_named(found, words)
    texts = {n: one_line(found["options"][ord(n) - 97]) for n in named}
    if len(named) == 1:
        text = texts[named[0]]
        quoted = re.match(PICK + r"[.:]?\s+(.+)", words, re.I)
        if PICKS.fullmatch(words) or quoted and text.startswith(quoted[4]):
            return text
    return " ".join([sentence(words) if texts else words, *(f"Option ({n}): {text}" for n, text in texts.items())])


def ruling_line(ledger, ident, form):
    found = entry(ledger, ident)
    if found is None:
        return f"- {ident} missing [{fingerprint(ledger, ident)}]: not in the ledger; do not rely on it"
    if found.get("supersededBy"):
        return f"- {ident} superseded by {found['supersededBy']['by']}; do not rely on it"
    if reading := found.get("reading"):  # no brief quoted one before, so every format words it alike
        # A direction has no question of its own: it is named by the sentence, which may not be confirmed.
        ask = "" if decisions.details(ledger, ident)["template"] == "direction" else f"{sentence(found['question'])} "
        said = (f"Owner's words: “{one_line(found['ruling']['text'])}” The lead's reading is not yet confirmed; do "
                "not rely on it." if decisions.to_confirm(found) else
                f"Holds: {sentence(reading['holds'])} Shown to the owner: {reading['shown']['where']}")
        return f"- {ident} {ask}{said} [{fingerprint(ledger, ident)}]"
    if form > 1:
        said = {"answered": lambda: f"Holds: {what_holds(found, form)}",
                "standing": lambda: "Holds unless the owner vetoes it.",
                "vetoed": lambda: f"Vetoed, do not rely on it: {one_line(found['ruling']['text'])}",
                }.get(found["status"], lambda: f"Not settled ({found['status']}), do not rely on it.")()
        # The fingerprint also moves when the ruling is replaced by one that reads the same.
        return f"- {ident} {sentence(found['question'])} {said} [{fingerprint(ledger, ident)}]"
    said = found["ruling"]["text"] if found.get("ruling") else found["question"]
    note = "" if decisions.in_force(found) else "; do not rely on it"
    return f"- {ident} {found['status']} [{fingerprint(ledger, ident)}]: {one_line(said)}{note}"


def vetoed_sentences(found):
    """How often the owner has vetoed the sentence that said what their own-words answer holds."""
    return len(found.get("reading", {}).get("vetoed", []))


def apply_vetoes(record, ledger):
    """Reconstruct each affected criterion without relying on vetoed amendments."""
    if not record or not ledger:
        return
    by_id = {c["id"]: c for c in record["criteria"]}
    for change in reversed(record["amendments"]):
        ruling = entry(ledger, change["decision"])
        if not ruling or change.get("void"):
            continue
        reworded = vetoed_sentences(ruling) > change.get("sentencesVetoed", 0)
        if ruling["status"] != "vetoed" and not ruling.get("supersededBy") and not reworded:
            continue
        item = by_id[change["criterion"]]
        change["void"] = True
        if change["action"] == "retire" or item["text"] == change["to"]:
            item["status"] = "retired" if change["from"] is None else "active"
            item["text"] = change["from"] or item["text"]
            item["version"] += 1
            item["digest"] = criterion_digest(item)


def authorize_amendment(ledger, ident, scope):
    """Refuse a decision that cannot change criteria of this scope."""
    found = entry(ledger, ident)
    if ledger is None:
        raise Refusal("the repository has no readable decision ledger, so no ruling can authorize an amendment")
    if found is None:
        raise Refusal(f"{ident} is not in the decision ledger; an amendment needs a recorded ruling")
    if found.get("supersededBy"):
        raise Refusal(f"{ident} was superseded by {found['supersededBy']['by']}")
    force = decisions.in_force(found)
    if decisions.to_confirm(found):
        raise Refusal(f"{ident} waits for the owner to see what their answer holds; show it and record that with "
                      "decisions.py shown first")
    if scope == "run" and force != "ruling":
        raise Refusal(f"{ident} is a {found['kind']} entry with status {found['status']}; a run criterion is the "
                      "owner's, so only an answered ask changes it")
    if not force:
        raise Refusal(f"{ident} has status {found['status']}; only an answered ask or a standing decision "
                      "changes a task criterion")


def limitation_authority(run, key, ident):
    # Check and handoff IDs are local to one member, even when siblings share the same goal and ledger.
    authorize_amendment(run.ledger, ident, "run")
    proof = recorder().sibling("directives").authority(run, ident, "limitation", scope=run.workspace.name, finding=key)
    affected = run.quality["findings"][key]["report"]["criteria"]
    return {"ruling": fingerprint(run.ledger, ident), "source": proof["id"], "revision": proof["revision"],
            "criteria": {c["id"]: c["digest"] for c in run.quality["criteria"] if c["id"] in affected}}


class Rulings:
    """Resolve every origin through the same prerequisites and replacements in this ledger snapshot."""

    def __init__(self, record, plan, ledger, linked=()):
        self.amendments = [a for a in record["amendments"] if a["decision"] and not a.get("void")]
        self.blocks = {}
        self.links = {}
        # A missing ledger entry must not erase an answer whose original is on record.
        self.current = set(linked)
        self.replacements = set()
        prefix = f"{plan.get('rootSlug')}/"
        for item in (ledger or {}).get("entries", []):
            key = item["id"]
            if item["status"] == "answered":
                for task in item["blocks"]:
                    if task.startswith(prefix):
                        self.blocks.setdefault(task[len(prefix):], set()).add(key)
            if replacement := item.get("supersededBy"):
                self.current.discard(key)
                self.links[key] = [replacement["by"]]
                self.replacements.add(replacement["by"])
            else:
                self.links[key] = item["after"]
                if item["status"] in ("answered", "vetoed"):
                    self.current.add(key)

    def resolve(self, scopes, named, *, criterion=None, related=(), recorded=()):
        ids = set(named)
        ids.update(a["decision"] for a in self.amendments if a["scope"] in scopes
                   and (criterion is None or a["criterion"] == criterion))
        roots = ids.union(related)
        for scope in scopes:
            roots.update(self.blocks.get(scope, ()))
        reached = planning.descendants(self.links, roots)
        ids.update(reached.intersection(self.current))
        # An older check stored fingerprints together. Match even a superseded one to its origin.
        ids.update(reached.intersection(recorded))
        return sorted(ids, key=lambda ident: int(ident[1:]) if ident[1:].isdigit() else 0)


# --------------------------------------------------------------------------
# Briefs
# --------------------------------------------------------------------------

def task_scopes(plan, name):
    """The criteria scopes a task answers to: the run's, the target's when it verifies one, and its own."""
    task = next((t for t in plan.get("tasks") or [] if t.get("name") == name), None)
    if task is None:
        raise Refusal(f"{name} is not a task in plan.json")
    scopes = ["run"] + ([task["verifies"]] if task.get("verifies") else []) + [name]
    return list(dict.fromkeys(scopes)), task


def block(record, plan, ledger, name, brief=None):
    """The criteria block every brief of this task must hold verbatim. Its last line is its digest."""
    scopes, task = task_scopes(plan, name)
    if brief is None:
        brief = record["briefs"].get(name, {})
    extra = brief.get("decisions", [])
    lines = ["## Criteria", "These criteria are quoted verbatim from the run's frozen record. Do not reword them; "
             "report against their ids."]
    if request := task.get("request"):
        lines.append(f"Owner request: {request}" if not brief.get("internal") else
                     f"Request: {request} (author unverified at assignment; internal work only, no approval)")
    for item in active(record, set(scopes)):
        lines.append(f"- {item['id']}: {item['text']}")
        if item.get("proof"):
            wording = "" if item["version"] == 1 else " for the original wording"
            lines.append(f"  - Proof the owner approved{wording}: {one_line(item['proof'])}")
    if fit := task.get("fit"):
        lines.append(f"On {fit['environment']}, prove only: {', '.join(fit['proves'])}. Report anything outside that scope.")
    for mandate in plan.get("mandates", []):
        if mandate["role"] == task.get("mandate"):
            lines += [f"Mandate for {mandate['role']} in this goal:",
                      *(f"- {k}: {mandate[k]}" for k in ("scope", "contribution", "discussion", "independence", "end")),
                      "Forward owner requests with their original reference and revision. Do not expand this assignment."]
    rulings = Rulings(record, plan, ledger).resolve(scopes, extra)
    if rulings:
        lines.append("Rulings that apply:")
        lines += [ruling_line(ledger, ident, brief.get("blockFormat", 1)) for ident in rulings]
    body = "\n".join(lines)
    return f"{body}\n{MARKER} {sha(body)[:16]} (criteria {criteria_digest(record)})\n"


SAVE_BRIEF = """Before you start, save this brief unedited to `{path}`. If you are ever unsure what your task is, as after your context was compacted, read that file. It replaces anything earlier in your conversation, including its first message."""

WORKING_RULES = """Work on this task until it is finished or blocked, then send the handoff. Nothing restarts you once your turn ends, so do not end a turn on what you will do next: keep working, or send a handoff with `partial` or `blocked` that says what is left. A question or a side request from the lead does not end the task: answer it and keep working.

If the lead tells you to pause, start nothing new. Finish or undo the step you are on, save your work where your boundaries allow, then send a `partial` handoff. Name the first action on return under Notes.

If you loosen a check to make it pass, such as raising a limit, adding an exception or skipping a test, say so and why under Notes. It needs independent proof."""

PLAYBOOK = """Load the `following-playbooks` skill and follow its `{name}` playbook. This brief decides scope, permissions, checks and the handoff format; where the two differ, follow this brief. Put the evidence the playbook asks for under {evidence} or Notes, with any `Playbook feedback:` line under Notes. If you cannot load the skill or it has no such playbook, say so under Notes and work from this brief."""

MONITOR_RULES = """Keep checking the latest watch list until the lead suspends or dismisses you. Between checks, end your turn with the next check scheduled. Do not hold the turn open with a wait or a sleep unless your host cannot wake you on a timer. Do not edit the plan, ledger, recorder or deliverable. Never launch, restart or close workers. When dismissed, save the handoff for the lead to collect. Do not send a completion alert for yourself."""

FINDING_RULE = """Under Notes include one `Findings: ` line with a JSON array, [] only if you found no defects or advisories. A verifier-failed verdict needs a defect. Give each a stable local id, claim, evidence, criteria (IDs, or [] for an advisory that concerns none of them), severity (defect or advisory), role responsible for repair and exact result. Example: {"id":"movement","claim":"Missed a step","evidence":"Step 3 absent in trace","criteria":["R1"],"severity":"defect","role":"verifier","result":{"kind":"revision","of":"run","ref":"<full commit>"}}. For a file use {"kind":"file","path":"<absolute path>","digest":"<SHA-256>"}. Report defects even if a replay passed. Call something a defect only when you can show it: a failing run, a wrong result, or a statement this work made false. Run the same check on the starting version. If it already failed there, report an `advisory` with both runs, unless this work copies the problem, newly reaches it, or a criterion requires it fixed."""

DECISION_RULE = """If you made or need a decision that this brief does not settle and later work would rest on, propose it on one more line under Notes, `Decisions: ` with a JSON array. Leave the line out otherwise. Example: [{"id":"retention","question":"How long do exports stay on disk?","holds":"Seven days, then the nightly job deletes them.","why":"The disk fills after nine."}]. This proposes it and records nothing: the lead decides or asks the owner."""

WORKER_HANDOFF = """Your final message is your handoff; the lead reads nothing else. Use exactly these headings, each on its own line with its value on the next line.

## Status
success | partial | blocked

## Branch
`<the branch you pushed>` or `<your branch> at <its head commit> (not pushed)` or (no branch)

## What I did
- <summary, by file where that helps>

## Verification
live-ui-verified | unit-test-verified | type-check-only | not-verified

## Notes
Findings: <JSON array>
- <assumptions, surprises, anything that broke, your view of how the task was scoped>

## Suggested follow-ups
- <tasks the lead should consider>
"""

VERIFIER_HANDOFF = """- Run the code or inspect the actual result. Reading a diff or a summary is not a check.
- Use the result the way the person or program it serves would. Under What I ran, list each thing you tried and what happened.
- Do not change the target's files. Commit only your own scripts and notes.
- `live-ui-verified` means you used the real result: ran the program and saw the behavior, or read a document against its sources. `unit-test-verified` means a test ran it. `type-check-only` means nothing ran it.
- If the environment stops you, report `verifier-blocked`. Do not report a weaker pass for a check you could not run.
- Under Findings, give each criterion id above with met or not met and its evidence. A criterion you did not check is not met.

Your final message is your handoff; the lead reads nothing else:

## Verification
live-ui-verified | unit-test-verified | type-check-only | verifier-blocked | verifier-failed

## Target
`<task name>` at `<full commit>`

## What I ran
- <command or step> -> <what happened>

## Findings
- <each criterion id>: met | not met, with the evidence
- <other findings, most serious first>

## Notes
Findings: <JSON array>
- <flaky tests, nearby problems, suggested follow-ups>
"""


def where(row):
    """The exact commit a task's work is at, else its branch."""
    return (row.get("integration") or {}).get("commit") or row.get("headCommit") or row.get("branch")


SNAPSHOT = "## Decisions this task rests on"
SNAPSHOT_RULE = ("These are the decisions in force when this brief was written. The lead keeps the ledger, and your "
                 "checkout may not hold it, so work from this text.")


def quote_marks(ledger, idents):
    """{id: a digest of what quoting that decision rests on}: its ruling, the sentence that holds, and what replaced it
    or a part of it. How a line is worded, and why it was listed, are not part of it."""
    parts = decisions.part_links(ledger) if ledger else {}
    return {ident: sha([basis(ledger, ident), ((entry(ledger, ident) or {}).get("reading") or {}).get("holds"),
                        [[later["id"], part] for later, part in parts.get(ident, [])]])[:12] for ident in idents}


def snapshot_line(ledger, found, parts, width, reason):
    """The line a brief quotes the decision found in."""
    shown = f" Shown to the owner: {found['reading']['shown']['where']}" if found.get("reading") else ""
    return f"- {decisions.lookup_line(ledger, found, parts, width, f' ({reason})')}{shown}"


def snapshot(plan, ledger, name):
    """(the section that gives a worker the decisions its task needs, the marks of those it quotes)."""
    if not ledger:
        return "", {}
    scopes, _ = task_scopes(plan, name)
    why = decisions.for_task(ledger, {f"{plan.get('rootSlug')}/{scope}" for scope in scopes[1:]}, decisions.plan_ids(plan))
    held = [(found, reason) for ident, reason in why.items() if decisions.in_force(found := entry(ledger, ident))]
    if not held:
        return "", {}
    parts = decisions.part_links(ledger)
    for width in (None, decisions.LINE_WIDTH):  # long texts are cut only when the whole ones do not fit
        lines = [snapshot_line(ledger, found, parts, width, reason) for found, reason in held]
        text, kept = decisions.bounded([SNAPSHOT, SNAPSHOT_RULE], lines, decisions.LOOKUP_CAP, lambda left: (
            f"{left} more not shown. Ask the lead if your work touches something these do not settle." if left else None))
        if kept == len(lines):
            break
    return text, quote_marks(ledger, [found["id"] for found, _ in held[:kept]])


def quote_changes(ledger, marks):
    """What happened to each decision a brief quotes that no longer stands as quoted."""
    current, parts = quote_marks(ledger, marks), decisions.part_links(ledger) if ledger else {}
    return "; ".join(change_of(ledger, ident, parts) for ident in marks if current[ident] != marks[ident])


def change_of(ledger, ident, parts):
    """What to say of a quoted decision that no longer stands as quoted."""
    found = entry(ledger, ident)
    state = decisions.state_of(found, parts) if found else "missing from the ledger"
    return f"{ident}, " + ("which changed" if state == "in force" else f"now {state}")


def misquotes(ledger, text):
    """quote_changes for a brief whose words nobody issued, so that no record says what it quoted: each decision it
    quotes in other words than a brief written now would, whatever the reason it was listed for."""
    lines, parts = text.splitlines(), decisions.part_links(ledger) if ledger else {}
    changes = []
    for line in lines[lines.index(SNAPSHOT) + 1:]:
        if line.startswith("## "):
            break
        if not (quoted := re.match(r"- (D[1-9][0-9]*)\b", line)):
            continue
        found = entry(ledger, quoted[1])
        if found and decisions.in_force(found):
            forms = [snapshot_line(ledger, found, parts, width, "\0").split("\0")
                     for width in (None, decisions.LINE_WIDTH)]
            if any(line.startswith(head) and line.endswith(tail) for head, tail in forms):
                continue
        changes.append(change_of(ledger, quoted[1], parts))
    return "; ".join(changes)


def brief_text(record, plan, ledger, meta, rows, name, report, save_to, candidate=None, excludes=(), needs=None,
               quoted=""):
    """The whole brief for a task's next attempt, generated from the plan and the frozen criteria."""
    scopes, task = task_scopes(plan, name)
    row = rows.get(name, {})
    attempt = row.get("attempts", 0) + 1
    if attempt > 1 and task.get("retryScope"):
        task = {**task, "scopedGoal": task["retryScope"], "brief": None, "verify": None}
    authority = meta["authority"] or {}
    monitor = coordination.is_monitor(task)
    if monitor:
        if task.get("seat") not in ("mechanical", "worker_mechanical"):
            raise Refusal("use the cheapest configured mechanical seat for the standing monitor")
        report = (f"{report} " if report else "") + (
            "Watch only the current watch list from the lead. Confirm its receipt in your own activity. "
            "Follow the standing monitor protocol in references/coordination.md. Message the lead once per "
            "assignment on error, stall or completion without a report. Send no routine updates.")
    elif task.get("agent", "delegate") == "delegate":
        report = (f"{report} " if report else "") + (
            f"Save the exact handoff before notifying `{meta['writer']}`. Send one report-back message with "
            f"`{meta['runId']}/{name}@{attempt}`, status and handoff location, even for file transfer. "
            "The lead does not poll.")
    else:
        report = report or "Return the handoff as your result."
    out = [f"You are a {task['type']} in run `{meta['runId']}`, task `{name}`, attempt {attempt}. "
           f"The lead is `{meta['writer']}`. {report}", "",
           "## The run's goal (context; you do not own it)", plan.get("goal", ""), "",
           "## Your task", task["scopedGoal"]]
    if (role := task.get("support")) and not monitor:
        proposal = {
            "planning": "Map unmet outcomes to independent later work and name the input each blocked part needs.",
            "decisions": "List independent choices, prerequisites, affected rulings and work still owed.",
            "integration": "Compare the combined result against shared assumptions and name conflicting behavior.",
            "verification": "Propose observable user scenarios, negative controls and missing evidence. Do not approve the result.",
        }[role]
        out += ["", f"## Advisory support: {role}", proposal,
                "Cite evidence and return proposals to the lead. Do not edit the plan, ledger, recorder or deliverable, "
                "launch agents, ask the owner or act on permissions."]
    if task.get("brief"):
        out += ["", task["brief"]]
    if task.get("playbook"):
        out += ["", "## Playbook", PLAYBOOK.format(
            name=task["playbook"], evidence="What I ran" if task["type"] == "verifier" else "What I did")]
    if row.get("history") and (review := row["history"][-1].get("reassessment")):
        out += ["", "## Revised approach", f"Evidence: {review['evidence']}", review["approach"]]
    if row.get("history") and (prior := row["history"][-1].get("briefPath")):
        out += ["", f"History only: the lead retains the preceding brief at `{prior}`. Follow this brief instead."]
    out += ["", "## Boundaries"]
    if plan.get("repoUrl"):
        out.append(f"- Repository: {plan['repoUrl']}")
    if candidate:
        out.append(f"- Check the integrated candidate `{candidate}`.")
    elif task.get("startingRef") or plan.get("baseBranch"):
        out.append(f"- Start from: {task.get('startingRef') or plan['baseBranch']}")
    if plan.get("baseBranch") and row.get("branch"):
        out.append(f"- Work on branch: {row['branch']}")
    if task.get("pathsAllowed"):
        out.append(f"- You may change only: {', '.join(task['pathsAllowed'])}")
    if task.get("pathsForbidden"):
        out.append(f"- Leave alone: {', '.join(task['pathsForbidden'])}")
    if plan.get("baseBranch") and not task.get("openPR"):
        out.append("- Do not merge, rebase or open a pull request.")
    if plan.get("baseBranch"):
        may_push = authority.get("pushBranches") and not task.get("support")
        out.append(f"- Pushing branches is {'allowed' if may_push else 'not allowed'}.")
    if authority.get("mergeStack"):
        out.append("- The lead merges this run's branches into its integration branch once each passes its check and CI. "
                   "Merging into the default or base branch stays the owner's.")
    if authority.get("offLimits"):
        out.append(f"- Do not touch: {', '.join(authority['offLimits'])}")
    out += [f"- Not part of this goal: {text}" for text in excludes]
    if task.get("verifies"):
        target = next(t for t in plan["tasks"] if t["name"] == task["verifies"])
        out += ["", "## What you check", f"Target `{target['name']}`: {target['scopedGoal']}",
                f"Check it at: {where(rows.get(target['name'], {})) if plan.get('baseBranch') else 'the exact result named by the lead'}"]
        if target.get("verify"):
            out.append(f"Its recipe: {target['verify']}")
    out += ["", block(record, plan, ledger, name).rstrip("\n")]
    if quoted:
        out += ["", quoted]
    if needs:
        out += ["", f"Evidence this check needs: {needs}. A weaker label does not pass. Report a label only when everything listed for it was checked that way."]
    if task.get("verify"):
        out += ["", f"Verify with: {task['verify']}"]
    earlier = [rows[d] for d in task.get("dependsOn") or [] if d in rows]
    result = record["briefs"][name].get("result")
    if result:
        out += ["", "## Integrated result"]
        out += [f"Check `{item['path']}` (SHA-256 `{item['digest']}`)." for item in result.get("files", [result])]
    if earlier and (not result or result["kind"] == "files"):
        out += ["", "## Results you build on"]
        out += [f"- {r['name']}: {where(r)}" for r in earlier]
    out += ["", "## Working rules", SAVE_BRIEF.format(path=save_to), "", MONITOR_RULES if monitor else WORKING_RULES, ""]
    handoff = VERIFIER_HANDOFF if task["type"] == "verifier" else WORKER_HANDOFF
    if candidate:
        handoff = handoff.replace("`<task name>` at `<full commit>`", f"`<integration branch>` at `{candidate}`")
    out.extend([FINDING_RULE, "", *([] if monitor else [DECISION_RULE, ""]), handoff])
    return "\n".join(out)


def assigned(text):
    """What a brief says from the run's goal to its working rules: the goal, the task, its boundaries and its criteria.
    Neither how to report nor where to save the brief is in it."""
    found = re.search(r"^## The run's goal.*(?=^## Working rules$)", text, re.M | re.S)
    return found and found[0]


def own_criteria(text):
    """text without the record-wide digest on its criteria block, which another task's criteria change."""
    return re.sub(rf"^({re.escape(MARKER)} \S+) \(criteria \S+$", r"\1", text, flags=re.M)


def written_now(run, record, name, rows, report, save_to, candidate, quoted):
    """brief_text with what `quality.py brief` takes from the run as it stands, so that a bind compares the same words."""
    excludes = (recorder().sibling("goal_gate").limits(getattr(run, "goal", None)) or {}).get("excludes", ())
    return brief_text(record, run.plan, run.ledger, {**run.meta, "authority": run.may()}, rows, name, report, save_to,
                      candidate, excludes, verifying(run, name) if run.rows[name]["type"] == "verifier" else None, quoted)


def current_assignment(run, name, issued, inbox):
    """A pattern that assigned() of a saved copy must match to say what the brief for name written now says, with the
    decisions and candidate the issued one named. Only what brief_text itself writes about where another task's
    result is, and the digest of every task's criteria, may differ. A final check answers to every criterion, so its
    block must also be the one it was issued, as at dispatch."""
    record = {**run.quality, "briefs": {**run.quality["briefs"], name: issued}}
    _, task = task_scopes(run.plan, name)
    if task["type"] == "verifier":  # a check briefed before a later attempt of what it checks was not briefed on it
        moment = recorder().lifecycle().moment
        checked = [task["verifies"]] if task.get("verifies") else task.get("dependsOn") or []
        if any(h["attempt"] > 1 and moment(h["startedAt"]) > moment(issued["at"])
               for other in checked for h in run.rows.get(other, {}).get("history", [])):
            return None
    if (task["type"] == "verifier" and not task.get("verifies")
            and sha(block(record, run.plan, run.ledger, name)) != issued.get("criteria")):
        return None
    # As at dispatch, an issued text keeps the decisions it quotes while the marks of its latest issue hold. Any other
    # copy must quote what a brief written now would.
    if issues := run.quality.get("issuedBriefs", {}).get(name, {}).get(inbox.get("digest")):
        if quote_changes(run.ledger, issues[-1].get("snapshot", {})):
            return None
        found = re.search(rf"^{re.escape(MARKER)} .*\n\n({SNAPSHOT}(?:\n.+)*)", inbox.get("says") or "", re.M)
        quoted = found[1] if found else ""
    else:
        quoted = "" if coordination.is_monitor(task) else snapshot(run.plan, run.ledger, name)[0]
    slot = os.urandom(8).hex()  # stands for what may differ, and no text of the plan's can hold it
    rows = {n: row if n == name else {**row, "integration": None, "headCommit": None, "branch": slot}
            for n, row in run.rows.items()}
    says = assigned(written_now(run, record, name, rows, None, "", issued.get("candidate", {}).get("commit"), quoted))
    says = says.replace(f"(criteria {criteria_digest(record)})", f"(criteria {slot})")
    return r"\S+".join(map(re.escape, says.split(slot)))


def brief_problem(record, plan, ledger, name, text, workspace, brief=None):
    """Why this brief cannot be dispatched under the frozen criteria, or None."""
    if brief is None:
        brief = record["briefs"].get(name, {})
    # The text may be an earlier issue than this one, so each format it can be written in counts as current.
    own = brief.get("blockFormat", 1)
    forms = [block(record, plan, ledger, name, {**brief, "blockFormat": form})
             for form in sorted(range(1, BLOCK_FORMAT + 1), key=lambda form: form != own)]
    headings = re.findall(r"^## Criteria$", text, re.M)
    carried = re.findall(rf"^{re.escape(MARKER)} (\S+)", text, re.M)
    if len(headings) > 1 or len(carried) > 1:
        return f"the brief for {name} contains multiple criteria blocks or digest lines"
    _, task = task_scopes(plan, name)
    if task["type"] == "verifier" and not task.get("verifies"):
        same = any(form in text for form in forms)
    else:  # Its own criteria and rulings decide. The run-wide digest also moves when another task gains criteria.
        same = any(form.rsplit(" (criteria ", 1)[0] + " (criteria " in text for form in forms)
    fix = f"generate it again with `{CLI} brief {workspace} --task {name}`"
    if same and headings:
        # A newer draft may be on record, so the marks are those of the issue this text is, and an edited text is read
        # line by line. One without the section predates it or was written by hand, and quotes nothing.
        issues = record.get("issuedBriefs", {}).get(name, {}).get(sha(text.rstrip().encode()))
        changes = "" if SNAPSHOT not in text.splitlines() else (
            quote_changes(ledger, issues[-1].get("snapshot", {})) if issues else misquotes(ledger, text))
        if changes:
            return f"the brief for {name} quotes {changes}. Send the agent a current brief; {fix}"
        return None
    expected = forms[0]
    current = expected.rsplit(MARKER, 1)[1].split()[0]
    if carried == [current]:
        actual = text[text.find("## Criteria"):].splitlines(keepends=True)
        for i, line in enumerate(expected.splitlines(keepends=True)):
            if i >= len(actual) or actual[i] != line:
                return (f"the brief for {name} quotes the current digest but criteria block line {i + 1} differs: "
                        f"expected {line.rstrip()!r}, got {actual[i].rstrip() if i < len(actual) else '(missing)'!r}")
    if carried:
        return (f"the brief for {name} quotes criteria digest {carried[-1]}, and the current one is {current}: a "
                f"criterion, an amendment or a ruling changed since it was written. Send the agent a current brief; {fix}")
    return f"the brief for {name} lacks its criteria block; {fix}, or for a follow-up add its --block-only output"


def received_criteria(text):
    """Hash the whole block as issued, not just the digest printed in it."""
    starts = list(re.finditer(r"^## Criteria$", text, re.M))
    ends = list(re.finditer(rf"^{re.escape(MARKER)} .*(?:\n|$)", text, re.M))
    if len(starts) == len(ends) == 1 and starts[0].start() < ends[0].start():
        return sha(text[starts[0].start():ends[0].end()])


def correction_problem(run, row, issued, text, stale):
    """A corrected inbox cannot borrow another assignment's criteria or verification target."""
    name = row["name"]
    identity = (f"You are a {row['type']} in run `{run.meta['runId']}`, task `{name}`, attempt {issued['attempt']}. "
                f"The lead is `{issued['writer']}`.")
    if not text.startswith(identity):
        return "the corrected brief must identify the original run, task, attempt and lead"
    if not issued.get("criteria") or issued["criteria"] != received_criteria(text):
        if issued.get("criteria") == sha(block(run.quality, run.plan, run.ledger, name, issued)) and stale:
            return stale
        return "the corrected brief must quote the originally issued criteria and rulings verbatim"
    if candidate := issued.get("candidate"):
        if f"- Check the integrated candidate `{candidate['commit']}`." not in text.splitlines():
            return "the corrected brief must name the original integration candidate"
    if result := issued.get("result"):
        for item in result.get("files", [result]):
            if f"Check `{item['path']}` (SHA-256 `{item['digest']}`)." not in text.splitlines():
                return f"the corrected brief must name the original file and digest for {item['path']}"


# --------------------------------------------------------------------------
# Evidence
# --------------------------------------------------------------------------

def file_digest(path):
    """A file's bytes, or every file under a folder with its relative path. None when it cannot be read."""
    path = Path(path)
    try:
        if path.is_file():
            return sha(path.read_bytes())
        if path.is_dir():
            digest = hashlib.sha256()
            for item in sorted(p for p in path.rglob("*") if p.is_file()):
                digest.update(str(item.relative_to(path)).encode() + b"\0" + item.read_bytes() + b"\0")
            return digest.hexdigest()
    except OSError:
        return None
    return None


def check_scopes(record, ids):
    return {c["scope"] for c in record["criteria"] if c["id"] in ids}


def remember_citations(by_criterion, check):
    # Only direct citations bind every criterion. A joint rerun must not spread an inherited answer
    # to unrelated criteria. Older checks recorded only the combined set of rulings.
    for key in check["criteria"]:
        by_criterion.setdefault(key, set()).update(check.get("citations", check["rulings"]))


def check_provenance(run, check, citations, rulings):
    """Map each criterion to its own governing decisions, even in a combined check."""
    record = run.quality
    scopes = {c["id"]: c["scope"] for c in record["criteria"]}
    parents = {name: [leaf for dep in row["dependsOn"] for leaf in run.leaves(dep)] for name, row in run.rows.items()}
    review = run.meta.get("decisionReview", {}).get("coverage", {})
    direct = check.get("citations", check.get("rulings", {}))
    provenance = {}
    for key in check["criteria"]:
        scope = scopes[key]
        sources = {scope}
        related = set(citations.get(key, ()))
        if scope == "run":
            sources.update(set(check["attempts"]) - {check.get("verifier")})
            related.update(run.plan.get("decisionIds", []))
        if target := check["result"].get("of"):
            sources.add(target)
        for finding in check.get("addresses", []):
            item = record["findings"][finding]
            if key in item["report"]["criteria"] and (repair := last_repair(item)):
                sources.add(repair["task"])
        work = {name for name in planning.descendants(parents, sources) if name in run.tasks and not run.superseded(name)}
        # The verifier's own brief applies, but it may also have verified unrelated producers.
        if check.get("verifier"):
            work.add(check["verifier"])
        for name in work.intersection(run.rows):
            related.update(attempt_brief(record, run.rows[name]).get("decisions", []))
        if review.get(key, {}).get("kind") == "decision":
            related.add(review[key]["detail"])
        named = check.get("provenance", {}).get(key, direct)
        provenance[key] = rulings.resolve(work | {scope}, named, criterion=key, related=related,
                                          recorded=check.get("rulings", {}))
    return provenance


def ruling_gap(run, ident):
    found = entry(run.ledger, ident)
    link = getattr(run, "goal", {}).get("rulings", {}).get(ident)
    if found and decisions.to_confirm(found):
        return f"ruling {ident} waits for the owner to see what their answer holds"
    if found and found["status"] == "vetoed":
        if (not link or link["ruling"] != fingerprint(run.ledger, ident)
                or not recorder().sibling("presentation").current_permission(run, link["observation"])):
            route = (f"run `{run.link_command(ident, found['ruling']['where'])}`"
                     if intake.takes_leads_word(run) else intake.adapter_fault(run) or "reconcile with reply-card")
            return f"ruling {ident} needs the original owner veto; {route}"
    elif link and (not found or found["status"] != "answered"):
        return f"ruling {ident} is no longer in force; reconcile the decision ledger"
    try:
        recorder().sibling("directives").design(run, ident)
    except recorder().sibling("persistence").Refusal as err:
        return f"ruling {ident} is no longer current: {err}"


def ruling_gaps(run):
    """Compare each criterion's recorded basis with the ledger and the original owner messages."""
    gaps = {}
    if not run.quality or not run.quality["checks"]:
        return gaps
    linked = getattr(run, "goal", {}).get("rulings", {})
    rulings = Rulings(run.quality, run.plan, run.ledger, linked)
    citations, checked, fingerprints = {}, {}, {}
    for check in run.quality["checks"]:
        remember_citations(citations, check)
        for key, ids in check_provenance(run, check, citations, rulings).items():
            recorded = check.get("provenance", {}).get(key, check["rulings"])
            for ident in ids:
                if ident not in fingerprints:
                    fingerprints[ident] = basis(run.ledger, ident)
                if ident in recorded and fingerprints[ident] != check["rulings"].get(ident):
                    found = entry(run.ledger, ident)
                    change = (f"was superseded by {found['supersededBy']['by']}" if found and found.get("supersededBy")
                              else f"changed after the check (now {found['status'] if found else 'missing'})")
                    gaps[check["id"], key] = f"ruling {ident} {change}"
                    break
                if ident not in recorded and ("provenance" in check or ident in rulings.replacements):
                    gaps[check["id"], key] = f"verify again under ruling {ident}"
                    break
                # Pre-upgrade evidence need not invent an original. A later link must stay authentic.
                if "citations" not in check and ident not in linked:
                    continue
                if ident not in checked:
                    checked[ident] = ruling_gap(run, ident)
                if checked[ident]:
                    gaps[check["id"], key] = checked[ident]
                    break
    return gaps


def checked_revision(check, observed):
    result = check["result"]
    if result["of"] == "run" and check["outcome"] == "pass":
        reviewed = observed.get("closing", {}).get(check.get("verifier"))
        if reviewed:
            return reviewed
    return observed["revisions"].get(result["of"])


def assess(record, check, seen, by_id, observed, *, only=None):
    """Evaluate the shared result and the requested criteria. A dependency on a whole check needs them all."""
    if check["id"] in seen:
        return False, "its dependencies loop"
    seen = seen | {check["id"]}
    criteria = {c["id"]: c for c in record["criteria"]}
    vetoes = observed.get("vetoes", {})
    for ident in check["criteria"] if only is None else only:
        if vetoes.get(ident, []) != check.get("vetoes", {}).get(ident, []):
            return False, f"a veto affected criterion {ident}; check the result again"
        item = criteria.get(ident)
        if item is None or item["status"] != "active" or item["digest"] != check["criteria"][ident]:
            return False, f"criterion {ident} changed after the check"
        if reason := observed.get("rulingGaps", {}).get((check["id"], ident)):
            return False, reason
    integrated = check.get("integratedFile")
    if integrated:
        for item in integrated.get("files", [integrated]):
            if observed["files"][item["path"]] != item["digest"]:
                return False, f"{item['path']} changed or cannot be read since final verification"
    result = check["result"]
    if result["kind"] == "file":
        if observed["files"][result["path"]] != result["digest"]:
            return False, f"{result['path']} changed or cannot be read since the check"
    elif result["kind"] == "revision":
        current = checked_revision(check, observed)
        if current is None:
            return False, f"the current revision of {result['of']} cannot be observed, so the check is reopened"
        if not (current.startswith(result["ref"]) or result["ref"].startswith(current)):
            return False, f"{result['of']} is now at {current[:12]}, and the check saw {result['ref'][:12]}"
    elif result.get("path") and observed["files"][result["path"]] != result["digest"]:
        return False, f"the receipt's content {result['path']} changed since the check"
    for task, attempt in check["attempts"].items():
        if observed["attempts"].get(task) != attempt:
            return False, f"{task} is at attempt {observed['attempts'].get(task)}, and the check saw attempt {attempt}"
    if check["freshUntil"] and moment(check["freshUntil"], "freshUntil") <= observed["at"]:
        return False, f"its observation expired at {check['freshUntil']}"
    for dep in check["dependsOn"]:
        other = by_id.get(dep)
        if other is None:
            return False, f"it depends on {dep}, which is not on record"
        ok, why = assess(record, other, seen, by_id, observed)
        if not ok or other["outcome"] != "pass":
            return False, f"it depends on {dep}, which {why or 'did not pass'}"
    return True, None


def coverage(record, observed, scopes=None):
    """{criterion id: {state, check, why}} for every active criterion in the scopes. Only the latest check of a
    criterion counts. state is pass, fail, inconclusive, stale or missing."""
    by_id = {c["id"]: c for c in record["checks"]}
    out = {}
    for item in active(record, scopes):
        latest = next((c for c in reversed(record["checks"]) if item["id"] in c["criteria"]), None)
        if latest is None:
            out[item["id"]] = {"state": "missing", "check": None, "why": "no check covers it"}
            continue
        ok, why = assess(record, latest, frozenset(), by_id, observed, only=(item["id"],))
        if (ok and latest["outcome"] == "pass" and "reviewers" in observed
                and latest["reviewer"] not in observed["reviewers"]):
            ok, why = False, "no current final verifier for this check"
        out[item["id"]] = {"state": latest["outcome"] if ok else "stale", "check": latest["id"], "why": why}
    return out


def summary(record, plan, observed, live_scopes, *, details=False):
    """What run.py's next reports: the digests, drift, and coverage of the live scopes."""
    cover = coverage(record, observed, set(live_scopes))
    gaps = {ident: f"{c['state']}: {c['why']}" if c["why"] else c["state"]
            for ident, c in cover.items() if c["state"] != "pass"}
    current = criteria_digest(record)
    problems = issues(record, plan)
    checks = {c["id"]: c for c in record["checks"]}
    proofs = {key: current_proof(record, check, observed, checks) for key, check in checks.items()
              if check.get("addresses")}
    review = findings.view(record, observed, cover, proofs)
    if details:
        review["coverage"] = cover
    return {**review, "record": RECORD, "criteriaDigest": current, "originalDigest": record["originalDigest"],
            "completedTasks": observed["completedTasks"],
            "amended": current != record["originalDigest"], "amendments": [a["id"] for a in record["amendments"]],
            "issues": problems, "drift": [item["message"] for item in problems],
            "covered": sum(1 for c in cover.values() if c["state"] == "pass" and not c.get("blockingFindings")),
            "of": len(cover), "gaps": gaps, "allCovered": bool(cover) and not gaps and not problems
            and not review["findingBlockers"] and not review["legacyReviews"]}


def current_proof(record, check, observed, checks):
    result = check["result"]
    if result["kind"] == "revision" and checked_revision(check, observed) != result["ref"]:
        return False
    return (check["outcome"] == "pass" and check["reviewer"] not in check["producers"]
            and ("reviewers" not in observed or check["reviewer"] in observed["reviewers"])
            and assess(record, check, frozenset(), checks, observed)[0])


# --------------------------------------------------------------------------
# Reading the run
# --------------------------------------------------------------------------

def recorder():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.dont_write_bytecode = True  # a compiled copy inside the skill folder would ship as a binary file
    import run
    return run


def closing_revisions(run, top, head):
    """Keep a recorded pass at its original candidate, never substitute that revision for HEAD globally."""
    if not head or not run.tracks_closeout or run.ledger_fault or run.quality_fault or run.plan_edited():
        return {}
    candidates = {}
    for check in (run.quality or {}).get("checks", []):
        result = check["result"]
        row = run.rows.get(check.get("verifier"))
        if (check["outcome"] != "pass" or result.get("of") != "run" or not row or not run.passed(row)
                or run.superseded(row["name"]) or row["agentId"] != check["reviewer"]
                or row["attempts"] != check["attempts"].get(row["name"])):
            continue
        evidence = run.evidence(row)
        if not evidence or not evidence["checked"] or run.wrong_commit(row):
            continue
        revision = evidence["candidate"]["commit"]
        if head != revision and revision.startswith(result["ref"]):
            candidates[row["name"]] = revision
    if not candidates or any(run.stale(row) for row in run.rows.values()
                             if row["status"] != "pruned" and not run.superseded(row["name"])):
        return {}
    repo_plan = recorder().sibling("repo_plan")
    try:
        records = repo_plan.Records(run, None)
        generated = repo_plan.render(run, records.entries)
        valid = {revision for revision in set(candidates.values())
                 if findings.record_history(run, top, revision, head, records, generated)}
    except (OSError, ValueError):
        return {}
    return {name: revision for name, revision in candidates.items() if revision in valid}


def observations(run):
    """What a check is compared with now, read from a run.py Run."""
    revisions = {}
    for name, row in run.rows.items():
        commit = (row.get("integration") or {}).get("commit") or row.get("headCommit")
        if commit:
            revisions[name] = commit
    top = recorder().top_of(run.meta["root"])
    head = top and recorder().commit_of(top, "HEAD")
    if head:
        revisions["run"] = head
    paths = set()
    for check in (run.quality or {}).get("checks", []):
        integrated = check.get("integratedFile") or {}
        for item in [check["result"], *integrated.get("files", [integrated])]:
            if item.get("path"):
                paths.add(item["path"])
    return {"attempts": {n: r["attempts"] for n, r in run.rows.items()},
            "vetoes": recorder().sibling("decisions").invalidated(run.ledger) if run.ledger else {},
            "closing": closing_revisions(run, top, head),
            "revisions": revisions, "at": run.at, "files": {path: file_digest(path) for path in paths}}


def final_inputs(run):
    """Inputs to the integrated check, independent of planning acknowledgements and worker closure."""
    directives = recorder().sibling("directives").inputs(run)
    inputs = {n: [run.tasks[n].get("scopedGoal"), r["attempts"], r["integration"]] for n, r in run.rows.items()
              if n in run.tasks and r["type"] != "verifier" and not run.superseded(n)}
    return sha([run.plan.get("goal"), run.plan.get("outcomes"), directives, inputs, criteria_digest(run.quality)])


def attempt_brief(record, row):
    """Generating the next brief does not replace the one the current verifier received."""
    if row["history"] and (issued := row["history"][-1].get("reservation", {}).get("issued")):
        return {**issued, "digest": row["history"][-1]["reservation"]["brief"]}
    # Older dispatches kept their inputs only in the quality record.
    brief = record["briefs"].get(row["name"], {})
    if brief.get("attempt") != row["attempts"]:
        brief = brief.get("previous", {})
    return brief if brief.get("attempt") == row["attempts"] else {}


def verifier_change(run, row, observed=None):
    """A fresh attempt is needed before the same reviewer can attest to changed evidence."""
    record = run.quality
    brief = attempt_brief(record, row)
    if brief:
        if brief.get("criteria") and row["name"] in run.tasks and not run.ledger_fault:
            if brief["criteria"] != sha(block(record, run.plan, run.ledger, row["name"], brief)):
                return "the criteria or rulings changed since the final brief"
        if not run.ledger_fault and (changes := quote_changes(run.ledger, brief.get("snapshot", {}))):
            return f"the final brief quotes {changes}"
        if brief.get("inputs") and brief["inputs"] != final_inputs(run):
            return "the goal or integrated result changed since the final brief"
        if brief.get("result") != integrated_result(run, row, observed):
            return "the integrated file changed since the final brief"
    by_id = {c["id"]: c for c in record["checks"]}
    for check in record["checks"]:
        if (check["reviewer"] != row["agentId"] or check["outcome"] != "pass"
                or check.get("verifier", row["name"]) != row["name"]
                or check["attempts"].get(row["name"]) != row["attempts"]):
            continue
        if check.get("inputs") and check["inputs"] != final_inputs(run):
            return "the goal or integrated result changed since verification"
        observed = observed or observations(run)
        # A changed ruling reopens its criteria, not everything this handle verified.
        ok, reason = assess(record, check, frozenset(), by_id, observed, only=())
        if not ok:
            return f"{check['id']} is stale: {reason}"


def legacy_sources(run):
    sources = {}
    record = run.quality or {"checks": [], "findings": {}}
    for key, row, attempt in findings.attempts(run):
        if "findingIds" in attempt:
            continue
        name = row["name"]
        needed = (getattr(run, "goal", {}).get("status") == "open" and not run.withdrawn()
                  and name in run.tasks and not run.superseded(name) and row["attempts"] == attempt["attempt"]
                  and row["status"] == "handed-off" and row["resultStatus"] == "success")
        checks = [c["id"] for c in record["checks"] if c["attempts"].get(name) == attempt["attempt"]
                  and c["reviewer"] not in c["producers"]]
        unreported = False
        if row["type"] == "verifier" and not any(item["source"] == key and item["report"]["severity"] == "defect"
                                                 for item in record["findings"].values()):
            path = run.workspace / attempt["handoffPath"]
            if path.resolve().parent == run.workspace.resolve() / "handoffs" and path.is_file():
                verdicts = recorder().values(path.read_text(encoding="utf-8"), "Verification")
                unreported = any(v.lower() == "verifier-failed" for v in verdicts)
        sources[key] = {"kind": "legacy-unstructured", "task": name, "needed": needed,
                        "checks": checks, "unreportedFailure": unreported}
    return sources


def unfrozen(run):
    pending = findings.pending(run)
    legacy = legacy_sources(run)
    if pending or (legacy and hasattr(run, "goal")):
        view = findings.view({"findings": pending, "criteria": []}, {"legacy": legacy}, {}, {})
        return {**view, "criteriaDigest": None, "allCovered": not (pending or view["legacyReviews"])}


def observe(run, observed=None):
    observed = observed or observations(run)
    observed["rulingGaps"] = ruling_gaps(run)
    observed["liveTasks"] = {name for name in run.tasks if name in run.rows and not run.superseded(name)
                             and run.rows[name]["status"] != "pruned"}
    observed["completedTasks"] = sorted(name for name in observed["liveTasks"] if run.passed(run.rows[name]))
    observed["legacy"] = legacy_sources(run)
    observed["limitations"] = set()
    for key, item in (run.quality or {}).get("findings", {}).items():
        latest = item["history"][-1] if item["history"] else {}
        if latest.get("disposition") != "limitation":
            continue
        try:
            current = limitation_authority(run, key, latest["decision"])
        except (Refusal, recorder().sibling("persistence").Refusal):
            continue  # Unavailable or changed originals reopen the finding without changing its history.
        if all(latest.get(k) == value for k, value in current.items()):
            observed["limitations"].add(key)
    if run.tracks_closeout:
        observed["reviewers"] = [r["agentId"] for r in run.rows.values() if run.final(r) and run.passed(r)
                                 and not run.superseded(r["name"]) and not run.stale(r) and not run.moved(r)]
    return observed


def live_scopes(run):
    """The run's scope and every task still in plan.json; a task that left it keeps its criteria in drift."""
    return ["run"] + [name for name in run.tasks]


def evidence(run):
    """The latest check behind each live criterion of a run, as a delivered goal keeps them."""
    view = summary(run.quality, run.plan, observe(run), live_scopes(run), details=True)
    if not view["allCovered"]:
        return []
    return [{"criterion": ident, "check": c["check"], "state": c["state"], "run": run.workspace.name}
            for ident, c in view["coverage"].items()]


def producers(run, record, ids):
    """Every handle that made what these criteria judge: each attempt's agent of a task whose criteria they are,
    and, for a run criterion, every worker and the lead, who integrated the result."""
    scopes, found = check_scopes(record, ids), set()
    for name, row in run.rows.items():
        if row["type"] != "verifier" and ("run" in scopes or name in scopes):
            found.update(attempt["agentId"] for attempt in row["history"] if attempt.get("agentId"))
    if "run" in scopes:
        found.add(run.meta["writer"])
    return found


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def open_run(args, write):
    run_module = recorder()
    try:
        run = run_module.Run(args.workspace)
    except (run_module.Refusal, run_module.sibling("persistence").Refusal) as err:
        raise Refusal(str(err))
    if write and args.writer != run.meta["writer"]:
        raise Refusal(f"this run's only writer is {run.meta['writer']}, not {args.writer}")
    return run


def locked(args, body):
    run_module = recorder()
    try:
        with run_module.Lock(args.workspace):
            run = open_run(args, write=True)
            if run.settings.get("seatPlan"):
                run_module.seen_check(run, args.seen)
                if run.ledger_fault:
                    raise Refusal(run.ledger_fault)
            return body(run)
    except (run_module.Refusal, run_module.sibling("persistence").Refusal) as err:
        raise Refusal(str(err))


def needs_record(run):
    record, fault = run.quality, run.quality_fault
    if fault:
        raise Refusal(fault)
    if record is None:
        raise Refusal(f"{run.workspace} has no {RECORD}; run freeze first")
    return record


def cmd_freeze(args):
    def body(run):
        record, fault = run.quality, run.quality_fault
        if fault:
            raise Refusal(fault)
        first = record is None
        if not first and run.plan_edited() and any(item["kind"] == "additive" for item in issues(record, run.plan)):
            raise Refusal("Run sync before freezing new acceptance criteria.")
        record, added = freeze(record, run.plan, getattr(run, "goal", {}).get("approval"))
        if first:
            record["findings"].update(findings.pending(run))
        if not first and not added:
            return {"ok": True, "unchanged": True, "criteriaDigest": criteria_digest(record),
                    "drift": drift(record, run.plan)}
        if not first:
            for ident in added:
                item = next(c for c in record["criteria"] if c["id"] == ident)
                record["amendments"].append({"id": f"A{len(record['amendments']) + 1}", "action": "add",
                                             "criterion": ident, "scope": item["scope"], "from": None,
                                             "to": item["text"], "decision": None, "ruling": None,
                                             "source": "a task new in plan.json", "at": now()})
        save(run.workspace, record)
        return {"ok": True, "added": added, "criteriaDigest": criteria_digest(record),
                "originalDigest": record["originalDigest"], "drift": drift(record, run.plan)}
    return locked(args, body)


def cmd_amend(args):
    def body(run):
        record = needs_record(run)
        if args.add_to:
            if args.add_to not in record["scopes"]:
                raise Refusal(f"{args.add_to} is not a frozen scope; use run or a task name freeze recorded")
            scope = args.add_to
            if not args.text:
                raise Refusal("--add-to needs --text")
        else:
            item = next((c for c in record["criteria"] if c["id"] == args.criterion), None)
            if item is None or item["status"] != "active":
                raise Refusal(f"{args.criterion} is not an active criterion")
            if bool(args.text) == bool(args.retire):
                raise Refusal("pass --text with the new wording, or --retire")
            scope = item["scope"]
        authorize_amendment(run.ledger, args.decision, scope)
        ruling = entry(run.ledger, args.decision)
        source = None
        if ruling["kind"] == "ask":
            proof = recorder().sibling("directives").authority(run, args.decision, "amend",
                                                              criterion=args.criterion or args.add_to)
            if proof["host"] in intake.LOOKUP:
                recorder().sibling("amp_cards").check_amendment(run, proof, args.text)
            source = proof["id"]
        if run.settings.get("seatPlan") and ruling["kind"] == "decided":
            policy = ruling.get("determination")
            frozen = run.settings["policy"]
            if not policy or policy["level"] != frozen["level"] or policy["policyVersion"] != frozen["version"]:
                raise Refusal("the decision must follow the frozen determination level and policy version")
            if args.add_to or args.criterion not in policy["criteria"] or policy["row"] == "difficult-method":
                raise Refusal("this decision does not authorize changing that criterion")
        ident = f"A{len(record['amendments']) + 1}"
        if args.add_to:
            index = sum(1 for c in record["criteria"] if c["scope"] == scope) + 1
            item = new_criterion(scope, index, args.text, f"amendment {ident}")
            record["criteria"].append(item)
            action, before = "add", None
        else:
            before = item["text"]
            action = "retire" if args.retire else "change"
            if args.text:
                item["text"] = args.text
            else:
                item["status"] = "retired"
            item["version"] += 1
            item["digest"] = criterion_digest(item)
        record["amendments"].append({"id": ident, "action": action, "criterion": item["id"], "scope": scope,
                                     "from": before, "to": None if args.retire else item["text"],
                                     "decision": args.decision, "ruling": fingerprint(run.ledger, args.decision),
                                     "sentencesVetoed": vetoed_sentences(ruling), "source": source, "at": now()})
        save(run.workspace, record)
        return {"ok": True, "amendment": ident, "criterion": item["id"], "criteriaDigest": criteria_digest(record),
                "originalDigest": record["originalDigest"], "drift": drift(record, run.plan),
                "advice": ["Reconcile existing starts with their original briefs. Edit plan.json to match, run sync, "
                           "and use fresh attempts for the changed requirements."]}
    return locked(args, body)


def integrated_result(run, verifier, observed=None):
    """Bind each literal file integrated in place. Only a sole producer's one file is an implicit result."""
    if not run.meta["root"]:
        return None
    root = Path(run.meta["root"]).resolve()
    covered = {leaf for wanted in verifier["dependsOn"] for leaf in run.leaves(wanted)}
    producers = [t for t in run.tasks.values() if t["type"] != "verifier"]
    paths = set()
    for task in producers:
        row = run.rows.get(task["name"])
        if task["name"] in covered and row and run.integrated(row) and row["integration"]["mode"] == "in-place":
            paths.update(task.get("pathsAllowed") or [])
    files = []
    for name in sorted(paths):
        path = root / name
        if "*" in name or "?" in name or root not in path.parents or not path.is_file() or path.resolve() != path:
            continue
        files_seen = observed["files"] if observed else {}
        if str(path) not in files_seen:
            files_seen[str(path)] = file_digest(path)
        if digest := files_seen[str(path)]:
            files.append({"kind": "file", "path": str(path), "digest": digest})
    if files:
        return files[0] if len(producers) == 1 and len(paths) == 1 else {"kind": "files", "files": files}


def verifying(run, name):
    """What a verifier's brief says its label must reach."""
    checks = recorder().sibling("verification")
    return checks.said(checks.short(checks.needs(run, name), None))


def cmd_brief(args):
    def body(run):
        record = needs_record(run)
        problems = drift(record, run.plan)
        if problems:
            raise Refusal("the plan and the frozen criteria disagree: " + "; ".join(problems))
        _, task = task_scopes(run.plan, args.task)
        if args.candidate_ref and (args.block_only or not run.final(run.rows[args.task])
                                   or not recorder().top_of(run.meta["root"])):
            raise Refusal("--candidate-ref goes with the full brief of a final check (a verifier with no verifies) in a "
                          f"Git repository; {args.task} is not one")
        for ident in args.decision or []:
            if entry(run.ledger, ident) is None:
                raise Refusal(f"{ident} is not in the decision ledger")
        previous = record["briefs"].get(args.task, {})
        cited = sorted(set(args.decision or []) | set(previous.get("decisions", [])))
        required = recorder().sibling("directives").citations(run, task)
        if missing := required.difference(cited):
            raise Refusal("the linked request requires " + " ".join(f"--decision {key}" for key in sorted(missing)))
        for ident in cited:
            recorder().sibling("directives").design(run, ident)
        brief = {"decisions": cited, "blockFormat": BLOCK_FORMAT, "at": now()}
        if getattr(run, "goal", {}).get("routes", {}).get(task.get("request"), {}).get("internal"):
            brief["internal"] = True
        row = run.rows[args.task]
        if row["history"] and not row["history"][-1].get("reservation", {}).get("issued"):
            current = attempt_brief(record, row)
            brief["previous"] = {k: current[k] for k in ("attempt", "inputs", "result", "decisions") if k in current}
        if run.final(row):
            if run.tracks_closeout:
                brief["inputs"] = final_inputs(run)
            if result := integrated_result(run, row):
                brief["result"] = result
        record["briefs"][args.task] = brief
        text = block(record, run.plan, run.ledger, args.task)
        brief["criteria"] = sha(text)
        brief["title"] = recorder().lifecycle().launch_title(run.meta["runId"], row)
        # An early worker can first appear after regeneration. Keep the first full
        # issue for this title alongside the latest draft, without nesting old drafts.
        if previous.get("title") == brief["title"]:
            if previous.get("first"):
                brief["first"] = previous["first"]
            elif not previous.get("blockOnly"):
                brief["first"] = {k: v for k, v in previous.items() if k != "previous"}
        if args.block_only:
            brief["blockOnly"] = True
        else:
            save_to = args.save_to or str(run.workspace / "inbox" / f"{args.task}.brief.md")
            candidate = None
            ref = args.candidate_ref or "HEAD"
            if run.final(row) and (top := recorder().top_of(run.meta["root"])) and (
                    args.candidate_ref or recorder().commit_of(top, ref)):
                brief["candidate"] = run.candidate_for(top, args.task, ref, None)
                candidate = brief["candidate"]["commit"]
            quoted, marks = ("", {}) if coordination.is_monitor(task) else snapshot(run.plan, run.ledger, args.task)
            if marks:
                brief["snapshot"] = marks
            text = written_now(run, record, args.task, run.rows, args.report, save_to, candidate, quoted)
        brief.update(digest=sha(text.rstrip().encode()), attempt=row["attempts"] + 1,
                     plan=run.meta["planDigest"], writer=run.meta["writer"])
        if not args.block_only:
            brief["assignmentDigest"] = recorder().assignment_digest(run.plan)
            history = record.setdefault("issuedBriefs", {}).setdefault(args.task, {})
            history.setdefault(brief["digest"], []).append({k: v for k, v in brief.items() if k not in ("first", "previous")})
        save(run.workspace, record)
        return text
    return locked(args, body)


def parse_result(args, run, integrated):
    given = [bool(args.result_file), bool(args.result_revision), bool(args.receipt)]
    if (integrated and integrated["kind"] == "file" and not any(given)
            and not (args.of or args.content or args.observed_at)):
        return integrated
    if sum(given) != 1:
        raise Refusal("name the result checked with exactly one of --result-file, --result-revision or --receipt")
    if args.result_file:
        digest = file_digest(args.result_file)
        if digest is None:
            raise Refusal(f"{args.result_file} cannot be read")
        return {"kind": "file", "path": str(Path(args.result_file).resolve()), "digest": digest}
    if args.result_revision:
        if not args.of:
            raise Refusal("--result-revision needs --of: run, or the task whose revision it is")
        if not re.fullmatch(r"[0-9a-fA-F]{7,64}", args.result_revision):
            raise Refusal(f"--result-revision {args.result_revision!r} is not a commit; pass at least 7 hex digits")
        if args.of != "run" and args.of not in run.rows:
            raise Refusal(f"--of {args.of} is neither run nor a task")
        return {"kind": "revision", "ref": args.result_revision, "of": args.of}
    if not args.observed_at or not args.fresh_until:
        raise Refusal("--receipt needs --observed-at, when the source was read, and --fresh-until, when that "
                      "observation stops being good enough")
    moment(args.observed_at, "--observed-at")
    result = {"kind": "receipt", "source": args.receipt, "observedAt": args.observed_at, "path": None, "digest": None}
    if args.content:
        result.update(path=str(Path(args.content).resolve()), digest=file_digest(args.content))
        if result["digest"] is None:
            raise Refusal(f"{args.content} cannot be read")
    return result


def cmd_check(args):
    def body(run):
        record = needs_record(run)
        criteria = {c["id"]: c for c in active(record)}
        unknown = [ident for ident in args.criterion if ident not in criteria]
        if unknown:
            raise Refusal(f"{', '.join(unknown)} {'is' if len(unknown) == 1 else 'are'} not an active criterion; "
                          "see them with status")
        reviewer = next((r for r in run.rows.values() if run.final(r) and r["agentId"] == args.reviewer
                         and run.passed(r) and not run.stale(r)), None)
        integrated = None
        if reviewer and args.outcome == "pass":
            brief = attempt_brief(record, reviewer)
            integrated = brief.get("result")
            if brief and integrated != integrated_result(run, reviewer):
                raise Refusal("the integrated file changed since the final brief; verify the new result again")
        result = parse_result(args, run, integrated)
        if args.fresh_until:
            moment(args.fresh_until, "--fresh-until")
        made = producers(run, record, set(args.criterion)) | set(args.producer or [])
        if args.outcome == "pass" and args.reviewer in made:
            raise Refusal(f"{args.reviewer} produced what these criteria judge, and no producer approves its own "
                          "output; have an independent verifier check it and record that verifier as --reviewer")
        observed = observations(run)
        if args.outcome == "pass" and run.tracks_closeout:
            if (not reviewer or run.superseded(reviewer["name"]) or reviewer["name"] in observed["closing"]
                    or run.observe_candidate(reviewer, observed)):
                raise Refusal("passing evidence needs a successful current final verifier handle; verify changed inputs again")
            claim = reviewer["history"][-1].get("claim")
            if claim and not set(args.criterion) <= set(claim["proves"]):
                raise Refusal("the verifier's environment cannot prove these criteria; assign the missing checks separately")
            checks = recorder().sibling("verification")
            if weak := checks.short({i: checks.level(run, criteria[i]) for i in args.criterion}, reviewer["verification"]):
                raise Refusal(f"{reviewer['name']} reported {reviewer['verification']}, but {checks.said(weak)}; "
                              "have a verifier check it that way")
        known = {c["id"] for c in record["checks"]}
        missing = [dep for dep in args.depends_on or [] if dep not in known]
        if missing:
            raise Refusal(f"--depends-on {', '.join(missing)} is not a recorded check")
        scopes = check_scopes(record, set(args.criterion))
        check = {"id": f"Q{len(record['checks']) + 1}", "criteria": {i: criteria[i]["digest"] for i in args.criterion},
                 "outcome": args.outcome, "expected": args.expected, "observed": args.observed,
                 "method": args.method, "reviewer": args.reviewer, "producers": sorted(made),
                 "result": result, "freshUntil": args.fresh_until, "dependsOn": args.depends_on or [],
                 "vetoes": observed["vetoes"],
                 "attempts": {name: row["attempts"] for name, row in run.rows.items() if name in scopes or
                              ("run" in scopes and (not run.tracks_closeout or row["type"] != "verifier"))},
                 "at": now()}
        if run.tracks_closeout and args.outcome == "pass":
            check["verifier"] = reviewer["name"]
            check["attempts"][reviewer["name"]] = reviewer["attempts"]
            check["inputs"] = final_inputs(run)
        if integrated and integrated != result:
            check["integratedFile"] = integrated
        if args.directive:
            check["directives"] = recorder().sibling("directives").bindings(run, args.directive, check["criteria"])
        raw = args.findings
        if raw is None:
            raw = json.dumps([failed_report(check)] if args.outcome == "fail" else [])
        reports = findings.parse(raw, check=check, failed=args.outcome == "fail")
        new = findings.additions(run, record, check["id"], reports)
        check["findingIds"] = list(new)
        if args.addresses:
            if args.outcome != "pass" or not all(map(findings.text, [args.method, args.observed, args.expected, args.reviewer])):
                raise Refusal("--addresses needs passing evidence from an independent verifier")
            check.update(addresses=args.addresses, controls=args.control)
            if not all(findings.text(v) for pair in args.control for v in pair):
                raise Refusal("each control needs its expectation and observation")
            for key in args.addresses:
                item = record["findings"].get(key)
                if not item:
                    raise Refusal(f"unknown finding {key}")
                findings.require_redesign(record, key)
                findings.correction(item, check)
                if repair := last_repair(item):
                    name = repair["task"]
                    row = run.rows[name]
                    if not run.passed(row) or run.superseded(name) or name not in run.tasks:
                        raise Refusal(f"{name} has not delivered the repair")
                    if any(c["id"] not in check["criteria"] for c in active(record, {name})):
                        raise Refusal(f"cover {name}'s observable checks in the repair proof")
                    if any(a["agentId"] == args.reviewer for a in row["history"]):
                        raise Refusal(f"{name}'s producer cannot verify the repair")
                    check["attempts"][name] = row["attempts"]
        citations = {}
        for prior in record["checks"]:
            remember_citations(citations, prior)
        check["citations"] = args.decision or []
        graph = Rulings(record, run.plan, run.ledger, getattr(run, "goal", {}).get("rulings", {}))
        check["provenance"] = check_provenance(run, check, citations, graph)
        rulings = dict.fromkeys(ident for ids in check["provenance"].values() for ident in ids)
        for ident in rulings:
            found = entry(run.ledger, ident)
            if found and found.get("supersededBy"):
                raise Refusal(f"{ident} was superseded by {found['supersededBy']['by']}")
            if args.outcome == "pass" or ident in check["citations"]:
                if reason := ruling_gap(run, ident):
                    raise Refusal(reason)
        check["rulings"] = {ident: basis(run.ledger, ident) for ident in rulings}
        record["findings"].update(new)
        record["checks"].append(check)
        save(run.workspace, record)
        return {"ok": True, "check": check["id"], "covers": list(check["criteria"]),
                "coverage": summary(record, run.plan, observe(run), live_scopes(run))}
    return locked(args, body)


def last_repair(item):
    return next((d for d in reversed(item["history"]) if d.get("task")), None)


def cmd_report(args):
    def body(run):
        record = needs_record(run)
        check = next((c for c in record["checks"] if c["id"] == args.source), None)
        if not check and not any(k == args.source for k, _, _ in findings.attempts(run)):
            raise Refusal("name a recorded check or source handoff as task@attempt")
        reports = findings.parse(args.findings, check=check)
        new = findings.additions(run, record, args.source, reports)
        if new:
            record["findings"].update(new)
            save(run.workspace, record)
        return {"ok": True, "added": list(new), "unchanged": not new}
    return locked(args, body)


def cmd_triage(args):
    def body(run):
        record = needs_record(run)
        item = record["findings"].get(args.finding)
        if not item:
            raise Refusal(f"unknown finding {args.finding}")
        action = args.disposition
        decision = {"disposition": action}

        def require(*fields):
            for field in fields:
                value = getattr(args, field)
                if not findings.text(value):
                    raise Refusal(f"{action} needs --{field}")
                decision[field] = value

        if action in ("fix", "investigate"):
            require("task")
            task = run.tasks.get(args.task)
            checks = active(record, {args.task})
            if (not task or args.task not in run.rows or run.superseded(args.task) or not task.get("scopedGoal")
                    or not checks or drift(record, run.plan)):
                raise Refusal("link scoped work with observable acceptance checks; sync and freeze the task first")
            decision["checks"] = {c["id"]: c["digest"] for c in checks}
            decision.update(findings.repair(record, args.finding, args.basis))
        elif action in ("wait", "defer"):
            require("dependency", "party", "trigger")
            if action == "defer":
                require("basis")
        elif action == "limitation":
            require("decision", "basis")
            decision.update(limitation_authority(run, args.finding, args.decision))
        elif action == "reject":
            args.contrary = "\n".join(args.contrary or [])
            require("contrary")
        elif action == "resolve":
            require("proof")
            findings.require_redesign(record, args.finding)
            checks = {c["id"]: c for c in record["checks"]}
            proof = checks.get(args.proof)
            repair = last_repair(item)
            if (not proof or args.finding not in proof.get("addresses", [])
                    or (repair and (repair["task"] not in proof["attempts"] or proof["at"] < repair["at"]
                                    or not repair["checks"].items() <= proof["criteria"].items()))
                    or not current_proof(record, proof, observe(run), checks)):
                raise Refusal("resolve needs current independent proof explicitly addressing this finding and repair")
            decision["result"] = proof["result"]
        history = item["history"]
        if history and history[-1] == {**decision, "at": history[-1]["at"]}:
            return {"ok": True, "unchanged": True}
        history.append({**decision, "at": now()})
        save(run.workspace, record)
        return {"ok": True, "finding": args.finding, **decision}
    return locked(args, body)


def cmd_status(args):
    run = open_run(args, write=False)
    record = needs_record(run)
    observed = observe(run)
    return {**summary(record, run.plan, observed, live_scopes(run), details=True),
            "criteria": [{k: c[k] for k in ("id", "scope", "status", "version", "text", "proof", "evidence") if k in c}
                         for c in record["criteria"]]}


@intake.invocation()
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("freeze")
    p.add_argument("workspace")
    p.add_argument("--writer", required=True)
    p.add_argument("--seen")
    p = sub.add_parser("amend")
    p.add_argument("workspace")
    p.add_argument("--writer", required=True)
    p.add_argument("--seen")
    p.add_argument("--decision", required=True)
    p.add_argument("--criterion")
    p.add_argument("--add-to")
    p.add_argument("--text")
    p.add_argument("--retire", action="store_true")
    p = sub.add_parser("brief")
    p.add_argument("workspace")
    p.add_argument("--writer", required=True)
    p.add_argument("--seen")
    p.add_argument("--task", required=True)
    p.add_argument("--decision", action="append")
    p.add_argument("--report", help="adapter instructions for saving the handoff and reporting back")
    p.add_argument("--save-to", metavar="PATH", help="Tell the worker where to save the brief. This command "
                   "prints to stdout; redirect it to write a file.")
    p.add_argument("--candidate-ref", metavar="REF", help="a final check only: the branch that holds the merged work it "
                   "checks; defaults to HEAD. dispatch then uses the same ref")
    p.add_argument("--block-only", action="store_true")
    p = sub.add_parser("check")
    p.add_argument("workspace")
    p.add_argument("--writer", required=True)
    p.add_argument("--seen")
    p.add_argument("--criterion", nargs="+", required=True)
    p.add_argument("--directive", action="append", help="the source part this independent check covers")
    p.add_argument("--outcome", choices=OUTCOMES, required=True)
    for name in ("expected", "observed", "method", "reviewer"):
        p.add_argument(f"--{name}", required=True)
    p.add_argument("--producer", action="append")
    p.add_argument("--result-file", help="File or directory checked. Defaults to the single in-place file "
                   "captured in the passing final verifier's brief, when unambiguous.")
    p.add_argument("--result-revision")
    p.add_argument("--of")
    p.add_argument("--receipt")
    p.add_argument("--observed-at")
    p.add_argument("--content")
    p.add_argument("--fresh-until")
    p.add_argument("--depends-on", nargs="+")
    p.add_argument("--decision", action="append")
    p.add_argument("--findings", metavar="JSON")
    p.add_argument("--addresses", action="append")
    p.add_argument("--control", nargs=2, action=recorder().Values, default=[], metavar=("EXPECTED", "OBSERVED"))
    p = sub.add_parser("report")
    p.add_argument("workspace")
    p.add_argument("--writer", required=True)
    p.add_argument("--seen")
    p.add_argument("--source", required=True)
    p.add_argument("--findings", required=True, metavar="JSON")
    p = sub.add_parser("triage")
    p.add_argument("workspace")
    p.add_argument("--writer", required=True)
    p.add_argument("--seen")
    p.add_argument("--finding", required=True)
    p.add_argument("--disposition", required=True,
                   choices=("fix", "investigate", "wait", "defer", "limitation", "reject", "resolve"))
    for name in ("dependency", "party", "trigger", "task", "basis", "decision", "proof"):
        p.add_argument(f"--{name}")
    p.add_argument("--contrary", action="append", help="evidence against the claim; repeat it for each run")
    p = sub.add_parser("status")
    p.add_argument("workspace")
    args = parser.parse_args(argv)
    if args.command in ("amend",) and not args.criterion and not args.add_to:
        parser.error("amend needs --criterion or --add-to")
    try:
        recorder().keep_reader(args.workspace)
        out = {"freeze": cmd_freeze, "amend": cmd_amend, "brief": cmd_brief, "check": cmd_check,
               "status": cmd_status, "report": cmd_report, "triage": cmd_triage}[args.command](args)
    except (Refusal, findings.Invalid) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(out if isinstance(out, str) else json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
