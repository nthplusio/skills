#!/usr/bin/env python3
"""Check a findings ledger, freeze it into a numbered filing plan, and track filing. Stdlib only.

  triage.py cited CANDIDATES --recording ID           tickets that already cite the recording
  triage.py check LEDGER                              validate findings and verdicts; print counts
  triage.py plan LEDGER --tracker TRACKER.json        print the frozen plan with its hash
  triage.py pending PLAN --approved HASH --filed LOG  writes the approval covers and the log has not finished
  triage.py record LOG --write W1 --status done|existing|failed [--ticket ID] [--url URL] [--note TEXT]
  triage.py compare PLAN --write W1 --readback TICKET.json

TRACKER.json is `skills_config.py get tracker` output. LOG is a JSON Lines filing log; the last line for a
write wins, so a rerun resumes. No command contacts a tracker.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

PRIORITIES = ("urgent", "high", "medium", "low")
# Each verdict carries only the fields it needs. A finding has exactly one.
VERDICTS = {
    "new": ("team", "parent", "priority", "title", "body"),
    "fold_into": ("ticket", "comment"),
    "fixed_not_deployed": ("pr", "commit"),
    "tracker_lags": ("ticket", "pr", "comment"),
    "merge_tickets": ("keep", "duplicate", "comment"),
    "conflicts_with_decision": ("source",),
    "needs_decision": ("owner", "question"),
    "confirms_fix": ("ticket",),
    # A ticket filed from this same recording already holds the finding; filing writes nothing.
    "already_filed": ("ticket",),
    "no_ticket": ("reason",),
}
OPTIONAL = {"new": ("assignee", "status", "labels", "related")}
FINDING = ("id", "quote", "speaker", "at", "area", "kind", "verdict", "confidence")
KINDS = ("bug", "feature", "observation")
CONFIDENCE = ("high", "medium", "low")
# Which verdicts write, and how. Everything else is reported, not filed.
ACTIONS = {"new": "create", "fold_into": "comment", "tracker_lags": "close", "merge_tickets": "mark_duplicate"}


def fail(message):
    raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_text())


def check(ledger):
    if not isinstance(ledger, dict) or not isinstance(ledger.get("recording"), dict) or not ledger["recording"].get("id"):
        fail("ledger: expected recording.id")
    build = ledger.get("build")
    findings = ledger.get("findings")
    if not isinstance(findings, list) or not findings:
        fail("ledger: expected a non-empty findings list")
    seen = set()
    for finding in findings:
        where = f"finding {finding.get('id') if isinstance(finding, dict) else finding!r}"
        if not isinstance(finding, dict) or any(not finding.get(k) for k in FINDING):
            fail(f"{where}: expected {', '.join(FINDING)}")
        if finding["id"] in seen:
            fail(f"{where}: duplicate id")
        seen.add(finding["id"])
        if not re.fullmatch(r"\d+:\d{2}(:\d{2})?", finding["at"]):
            fail(f"{where}: at must be a recording offset such as 1:23:45")
        if finding["kind"] not in KINDS or finding["confidence"] not in CONFIDENCE:
            fail(f"{where}: kind is {', '.join(KINDS)}; confidence is {', '.join(CONFIDENCE)}")
        verdict = finding["verdict"]
        kind = verdict.get("type") if isinstance(verdict, dict) else None
        if kind not in VERDICTS:
            fail(f"{where}: verdict.type must be one of {', '.join(VERDICTS)}")
        allowed = {"type", *VERDICTS[kind], *OPTIONAL.get(kind, ())}
        if verdict.keys() - allowed or any(not verdict.get(k) for k in VERDICTS[kind]):
            fail(f"{where}: a {kind} verdict takes {', '.join(VERDICTS[kind])}"
                 + (f" and optionally {', '.join(OPTIONAL[kind])}" if kind in OPTIONAL else ""))
        if kind == "new" and verdict["priority"] not in PRIORITIES:
            fail(f"{where}: priority must be one of {', '.join(PRIORITIES)}")
        # "Fixed but not deployed" compares against the build the tester ran, so that build must be pinned.
        if kind in ("fixed_not_deployed", "confirms_fix") and not (isinstance(build, dict) and build.get("commits")):
            fail(f"{where}: a {kind} verdict needs build.commits, the exact build the tester ran")
    return {"findings": len(findings),
            "verdicts": {k: sum(f["verdict"]["type"] == k for f in findings) for k in VERDICTS
                         if any(f["verdict"]["type"] == k for f in findings)}}


def cited(candidates, recording):
    """Tickets whose text already names the recording: filed from it before, so their findings are already_filed."""
    tickets = candidates.get("tickets") if isinstance(candidates, dict) else None
    if not isinstance(tickets, list) or not recording:
        fail("candidates: expected {tickets: [...]} and a recording id")
    found = []
    for ticket in tickets:
        text = " ".join(str(ticket.get(k) or "") for k in ("title", "description", "body"))
        text += " ".join(map(str, ticket.get("comments") or []))
        if recording in text:
            found.append({"ticket": ticket.get("identifier") or ticket.get("id"), "title": ticket.get("title"),
                          "state": ticket.get("state"), "url": ticket.get("url")})
    return found


def key(ledger, finding):
    """The marker a rerun searches for before it files, so a retry cannot file twice."""
    return f"triage-key: {ledger['recording']['id']}/{finding['id']}"


def plan(ledger, tracker):
    counts = check(ledger)
    defaults = tracker.get("values", tracker).get("create", {})
    writes, reported = [], []
    for finding in ledger["findings"]:
        verdict = finding["verdict"]
        action = ACTIONS.get(verdict["type"])
        if not action:
            reported.append({"finding": finding["id"], "verdict": verdict})
            continue
        write = {"id": f"W{len(writes) + 1}", "finding": finding["id"], "action": action, "key": key(ledger, finding)}
        if action == "create":
            fields = {k: verdict[k] for k in ("team", "parent", "priority", "title", "labels", "related") if verdict.get(k)}
            # An open field takes the configured default, and the plan says so, so approval covers it.
            defaulted = [k for k in ("assignee", "status") if not verdict.get(k)]
            fields.update({k: verdict.get(k) or defaults.get(k) for k in ("assignee", "status")})
            fields["body"] = f"{verdict['body'].rstrip()}\n\n{write['key']}"
            write.update(fields=fields, defaulted=defaulted)
        elif action == "comment":
            write.update(ticket=verdict["ticket"], body=f"{verdict['comment'].rstrip()}\n\n{write['key']}")
        elif action == "close":
            write.update(ticket=verdict["ticket"], body=f"{verdict['comment'].rstrip()}\n\n{write['key']}")
        else:
            write.update(ticket=verdict["duplicate"], keep=verdict["keep"],
                         body=f"{verdict['comment'].rstrip()}\n\n{write['key']}")
        writes.append(write)
    frozen = {"recording": ledger["recording"]["id"], "build": ledger.get("build"), "writes": writes, "reported": reported}
    frozen["hash"] = hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()[:12]
    frozen["counts"] = counts
    return frozen


def entries(log):
    path = Path(log)
    latest = {}
    for line in path.read_text().splitlines() if path.exists() else []:
        if line.strip():
            entry = json.loads(line)
            latest[entry["write"]] = entry
    return latest


def pending(frozen, approved, log):
    body = {k: v for k, v in frozen.items() if k not in ("hash", "counts")}
    if hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12] != frozen["hash"]:
        fail("plan: its contents no longer match its hash; regenerate it and ask for approval again")
    if approved != frozen["hash"]:
        fail(f"approval covers plan {approved}, not {frozen['hash']}; show the current plan and ask again")
    done = entries(log)
    return [w for w in frozen["writes"] if done.get(w["id"], {}).get("status") not in ("done", "existing")]


def record(log, write, status, ticket=None, url=None, note=None):
    entry = {"write": write, "status": status, "ticket": ticket, "url": url, "note": note,
             "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    with open(log, "a") as handle:
        handle.write(json.dumps(entry) + "\n")
    return entry


def normalize(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def compare(frozen, write_id, readback):
    """Differences between a whole ticket read back from the tracker and what the plan said to write."""
    write = next((w for w in frozen["writes"] if w["id"] == write_id), None)
    if write is None:
        fail(f"plan has no write {write_id}")
    problems = []
    if write["action"] == "create":
        for field, wanted in write["fields"].items():
            if wanted is None or field == "body":
                continue
            got = readback.get(field)
            same = sorted(map(str, wanted)) == sorted(map(str, got or [])) if isinstance(wanted, list) else \
                normalize(got).lower() == normalize(wanted).lower()
            if not same:
                problems.append(f"{field}: planned {wanted!r}, read back {got!r}")
        if normalize(write["fields"]["body"]) != normalize(readback.get("body")):
            problems.append("body: read back differs from the planned body")
    else:
        comments = [normalize(c) for c in readback.get("comments", [])]
        if normalize(write["body"]) not in comments:
            problems.append("comment: the planned comment is not on the ticket")
        if write["action"] == "close" and normalize(readback.get("state")).lower() not in ("closed", "done", "canceled", "cancelled"):
            problems.append(f"state: planned closed, read back {readback.get('state')!r}")
        if write["action"] == "mark_duplicate" and write["keep"] not in readback.get("duplicate_of", []):
            problems.append(f"duplicate_of: planned {write['keep']}, read back {readback.get('duplicate_of')!r}")
    if write["key"] not in str(readback.get("body", "")) + " ".join(map(str, readback.get("comments", []))):
        problems.append(f"marker: {write['key']} is missing, so a rerun could file this again")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check").add_argument("ledger")
    seen = sub.add_parser("cited")
    seen.add_argument("candidates")
    seen.add_argument("--recording", required=True)
    make = sub.add_parser("plan")
    make.add_argument("ledger")
    make.add_argument("--tracker", required=True)
    wait = sub.add_parser("pending")
    wait.add_argument("plan")
    wait.add_argument("--approved", required=True)
    wait.add_argument("--filed", required=True)
    log = sub.add_parser("record")
    log.add_argument("log")
    log.add_argument("--write", required=True)
    log.add_argument("--status", required=True, choices=("done", "existing", "failed"))
    for name in ("--ticket", "--url", "--note"):
        log.add_argument(name)
    same = sub.add_parser("compare")
    same.add_argument("plan")
    same.add_argument("--write", required=True)
    same.add_argument("--readback", required=True)
    args = parser.parse_args()
    try:
        if args.command == "check":
            result = check(read(args.ledger))
        elif args.command == "cited":
            result = cited(read(args.candidates), args.recording)
        elif args.command == "plan":
            result = plan(read(args.ledger), read(args.tracker))
        elif args.command == "pending":
            result = pending(read(args.plan), args.approved, args.filed)
        elif args.command == "record":
            result = record(args.log, args.write, args.status, args.ticket, args.url, args.note)
        else:
            result = compare(read(args.plan), args.write, read(args.readback))
            print(json.dumps(result, indent=2))
            sys.exit(1 if result else 0)
    except (ValueError, OSError, KeyError, json.JSONDecodeError) as error:
        parser.exit(2, f"Triage error: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
