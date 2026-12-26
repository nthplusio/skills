#!/usr/bin/env python3
"""Check a findings ledger, freeze it into a numbered filing plan, and track filing. Stdlib only.

  triage.py cited CANDIDATES --recording ID           tickets that already cite the recording
  triage.py check LEDGER                              validate findings and verdicts; print counts
  triage.py plan LEDGER --tracker TRACKER.json --settings SKILL.json  print the frozen plan with its hash
  triage.py pending PLAN --approved HASH --filed LOG --tracker TRACKER.json
                                                      writes the approval covers and the log has not finished
  triage.py record LOG --plan PLAN --write W1 --status done|existing|failed [--ticket ID] [--url URL] [--note TEXT]
  triage.py marked PLAN --write W1 --readback TICKETS.json   tickets read back that already hold the write's marker
  triage.py compare PLAN --write W1 --readback TICKET.json

TRACKER.json and SKILL.json (the calling skill's own section, such as triage) are `skills_config.py get` output.
This file is shared: triaging-test-feedback owns it, and every copy must match. LOG is a JSON Lines filing log keyed by each
write's marker, so a rerun of a revised plan resumes by finding, not by write number. No command contacts a tracker.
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
    "new": ("team", "priority", "title", "body"),
    "fold_into": ("ticket", "comment"),
    "fixed_not_deployed": ("pr", "commit"),
    "tracker_lags": ("ticket", "pr", "comment"),
    "merge_tickets": ("keep", "duplicate", "comment"),
    "conflicts_with_decision": ("source",),
    "needs_decision": ("owner", "question"),
    "confirms_fix": ("ticket",),
    # A ticket filed from this same recording already holds the finding; filing writes nothing.
    "already_filed": ("ticket",),
    # A decision someone made is not work: the plan reports it and the tracker gets nothing.
    "decided": ("decision",),
    "no_ticket": ("reason",),
}
# A new ticket with no parent files at the top of the project; not every tracker or team uses umbrella tickets.
OPTIONAL = {"new": ("parent", "assignee", "owner", "status", "labels", "related")}
# A finding also needs `at`, a recording offset, or `link`, where it was said when the source has no offsets.
FINDING = ("id", "quote", "speaker", "area", "kind", "verdict", "confidence")
KINDS = ("bug", "feature", "task", "decision", "observation")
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
        if not finding.get("at") and not finding.get("link"):
            fail(f"{where}: expected at, a recording offset, or link, where it was said")
        if finding.get("at") and not re.fullmatch(r"\d+:\d{2}(:\d{2})?", str(finding["at"])):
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
    """The marker filing looks for before it writes, so a retry cannot file twice.

    The closing bracket ends it, so the N2 marker is not found inside the N20 one."""
    return f"[triage-key: {ledger['recording']['id']}/{finding['id']}]"


def evidence(ledger, finding, frames):
    """The recording link and frames a write carries. They are part of the write, so the hash covers them."""
    items = []
    if finding.get("at") and ledger["recording"].get("url"):
        items.append({"link": ledger["recording"]["url"], "at": finding["at"]})
    elif finding.get("link"):
        items.append({"link": finding["link"]})
    for frame in finding.get("frames") or []:
        if frames == "none":
            break
        if frames == "attach":
            items.append({"attach": frame["file"], "frame": frame.get("id")})
        elif frame.get("url"):
            items.append({"link": frame["url"], "frame": frame.get("id")})
        else:
            fail(f"finding {finding['id']}: frame {frame.get('id') or frame.get('file')} has no url to link; "
                 "add the link a tool returned, or attach frames")
    return items


def plan(ledger, tracker, settings=None):
    counts = check(ledger)
    tracker = tracker.get("values", tracker)
    defaults = tracker.get("create", {})
    # Frames are attached only when the tracker can take an attachment; otherwise they become links.
    settings = settings or {}
    frames = settings.get("values", settings).get("evidence", {}).get("frames", "link")
    if frames == "attach" and (tracker.get("capabilities") or {}).get("attachment") != "native":
        frames = "link"
    teams, scale, names = tracker.get("teams") or [], tracker.get("priority_scale") or {}, tracker.get("labels") or {}
    writes, reported = [], []
    for finding in ledger["findings"]:
        verdict = finding["verdict"]
        if verdict["type"] == "new" and teams and verdict["team"] not in teams:
            fail(f"finding {finding['id']}: team {verdict['team']} is not one of tracker.teams ({', '.join(teams)})")
        action = ACTIONS.get(verdict["type"])
        if not action:
            reported.append({"finding": finding["id"], "verdict": verdict})
            continue
        write = {"id": f"W{len(writes) + 1}", "finding": finding["id"], "action": action, "key": key(ledger, finding),
                 "evidence": evidence(ledger, finding, frames)}
        # Links go in the written text, so the body readback proves they landed.
        links = [f"Evidence: {e['link']}" + (f" at {e['at']}" if e.get("at") else "") for e in write["evidence"]
                 if "link" in e and e["link"] not in (verdict.get("body") or verdict.get("comment") or "")]
        mark = "\n\n".join(filter(None, ["\n".join(links), write["key"]]))
        if action == "create":
            fields = {k: verdict[k] for k in ("team", "parent", "title", "related") if verdict.get(k)}
            # The plan writes the tracker's own names, so approval and readback see what the ticket will show.
            fields["priority"] = scale.get(verdict["priority"]) or verdict["priority"]
            if tracker.get("project"):
                fields["project"] = tracker["project"]
            # A bug or feature takes the configured label for its kind; a verdict's label key maps the same way.
            labels = [names.get(name, name) for name in [*(verdict.get("labels") or []), finding["kind"]]
                      if name != finding["kind"] or name in names]
            if labels:
                fields["labels"] = list(dict.fromkeys(labels))
            # An open field takes the configured default, and the plan says so, so approval covers it.
            # An owner named in the source becomes the assignee through the ledger's attendees map; a name with
            # no tracker user stays open, so approval sees the gap instead of a guess.
            assignee = verdict.get("assignee") or (ledger.get("attendees") or {}).get(verdict.get("owner"))
            defaulted = [k for k, v in (("parent", verdict.get("parent")), ("assignee", assignee), ("status", verdict.get("status")))
                         if not v]
            # Statuses often belong to a team, so a team's own default wins over the tracker-wide one.
            team = {**defaults, **(defaults.get("teams") or {}).get(verdict["team"], {})}
            fields.update(assignee=assignee or team.get("assignee"), status=verdict.get("status") or team.get("status"))
            if verdict.get("owner") and not assignee:
                write["unmatched_owner"] = verdict["owner"]
            fields["body"] = f"{verdict['body'].rstrip()}\n\n{mark}"
            write.update(fields=fields, defaulted=defaulted)
        elif action == "comment":
            write.update(ticket=verdict["ticket"], body=f"{verdict['comment'].rstrip()}\n\n{mark}")
        elif action == "close":
            write.update(ticket=verdict["ticket"], body=f"{verdict['comment'].rstrip()}\n\n{mark}")
        else:
            write.update(ticket=verdict["duplicate"], keep=verdict["keep"],
                         body=f"{verdict['comment'].rstrip()}\n\n{mark}")
        writes.append(write)
    frozen = {"recording": ledger["recording"]["id"], "build": ledger.get("build"), "writes": writes, "reported": reported}
    frozen["hash"] = hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()[:12]
    frozen["counts"] = counts
    return frozen


def entries(log):
    """The last log line for each marker. Write numbers change when a plan is revised; markers do not."""
    path = Path(log)
    latest = {}
    for line in path.read_text().splitlines() if path.exists() else []:
        if line.strip():
            entry = json.loads(line)
            latest[entry["key"]] = entry
    return latest


def pending(frozen, approved, log, tracker):
    writes = tracker.get("values", tracker).get("writes", "ask")
    if writes != "ask":
        fail(f"tracker.writes is {writes!r}, not 'ask'; this plan can be shown but not filed")
    body = {k: v for k, v in frozen.items() if k not in ("hash", "counts")}
    if hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12] != frozen["hash"]:
        fail("plan: its contents no longer match its hash; regenerate it and ask for approval again")
    if approved != frozen["hash"]:
        fail(f"approval covers plan {approved}, not {frozen['hash']}; show the current plan and ask again")
    done = entries(log)
    return [w for w in frozen["writes"] if done.get(w["key"], {}).get("status") not in ("done", "existing")]


def record(log, frozen, write, status, ticket=None, url=None, note=None):
    planned = next((w for w in frozen["writes"] if w["id"] == write), None)
    if planned is None:
        fail(f"plan {frozen['hash']} has no write {write}")
    entry = {"write": write, "key": planned["key"], "plan": frozen["hash"], "status": status,
             "ticket": ticket, "url": url, "note": note,
             "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    with open(log, "a") as handle:
        handle.write(json.dumps(entry) + "\n")
    return entry


def normalize(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def plain(text):
    """Stored Markdown as a reader sees it. Trackers rewrite what they store: Linear escapes brackets, wraps bare
    links as [url](<url>), turns references such as PR #12 into tags with a label, and changes bullet marks."""
    text = re.sub(r'<[a-z][\w-]*\b[^>]*?\blabel="([^"]*)"[^>]*?/>', r"\1", str(text or ""))
    text = re.sub(r"\[([^\]\n]*)\]\(<?[^)\s>]*>?\)", r"\1", text)
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!<>|~])", r"\1", text)
    text = re.sub(r"(?m)^(\s*)[-*+](?=\s)", r"\1*", text)
    return normalize(text)


def label(name):
    """A label's own name. Trackers that group labels show the group as a path, such as Linear's `Type › feature`."""
    return normalize(str(name).rsplit("›", 1)[-1]).lower()


def same_text(planned, stored):
    """True when the stored text says what the plan wrote, word for word, allowing the tracker's rewrites, such as
    `#12` stored as `owner/repo#12`."""
    want, got = plain(planned).split(), plain(stored).split()
    return len(want) == len(got) and all(w == g or w in g for w, g in zip(want, got))


def texts(ticket):
    return [str(ticket.get("body") or ticket.get("description") or "")] + [
        str(c.get("body") if isinstance(c, dict) else c) for c in ticket.get("comments") or []]


def marked(frozen, write_id, tickets):
    """Tickets read back from the tracker that already hold this write's marker, in the form the tracker stored."""
    write = next((w for w in frozen["writes"] if w["id"] == write_id), None)
    if write is None:
        fail(f"plan has no write {write_id}")
    tickets = tickets if isinstance(tickets, list) else [tickets]
    return [t.get("identifier") or t.get("id") for t in tickets if any(write["key"] in plain(x) for x in texts(t))]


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
            if field == "labels":
                same = sorted(map(label, wanted)) == sorted(map(label, got or []))
            elif isinstance(wanted, list):
                same = sorted(map(str, wanted)) == sorted(map(str, got or []))
            else:
                same = \
                normalize(got).lower() == normalize(wanted).lower()
            if not same:
                problems.append(f"{field}: planned {wanted!r}, read back {got!r}")
        # A top-level ticket must read back without a parent, so a wrong default parent is caught.
        if "parent" not in write["fields"] and readback.get("parent"):
            problems.append(f"parent: planned none, read back {readback['parent']!r}")
        if not same_text(write["fields"]["body"], readback.get("body")):
            problems.append("body: read back differs from the planned body")
    else:
        if not any(same_text(write["body"], c) for c in texts(readback)[1:]):
            problems.append("comment: the planned comment is not on the ticket")
        if write["action"] == "close" and normalize(readback.get("state")).lower() not in ("closed", "done", "canceled", "cancelled"):
            problems.append(f"state: planned closed, read back {readback.get('state')!r}")
        if write["action"] == "mark_duplicate" and write["keep"] not in readback.get("duplicate_of", []):
            problems.append(f"duplicate_of: planned {write['keep']}, read back {readback.get('duplicate_of')!r}")
    text = " ".join(plain(x) for x in texts(readback))
    if write["key"] not in text:
        problems.append(f"marker: {write['key']} is missing, so a rerun could file this again")
    attached = " ".join(map(str, readback.get("attachments", [])))
    for item in write.get("evidence", []):
        if "link" in item and item["link"] not in text:
            problems.append(f"evidence: link {item['link']} is not in the ticket")
        if "attach" in item and Path(item["attach"]).name not in attached:
            problems.append(f"evidence: {Path(item['attach']).name} is not attached")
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
    make.add_argument("--settings", "--triage", dest="settings", required=True)
    wait = sub.add_parser("pending")
    wait.add_argument("plan")
    wait.add_argument("--approved", required=True)
    wait.add_argument("--filed", required=True)
    wait.add_argument("--tracker", required=True)
    log = sub.add_parser("record")
    log.add_argument("log")
    log.add_argument("--plan", required=True)
    log.add_argument("--write", required=True)
    log.add_argument("--status", required=True, choices=("done", "existing", "failed"))
    for name in ("--ticket", "--url", "--note"):
        log.add_argument(name)
    seen_key = sub.add_parser("marked")
    seen_key.add_argument("plan")
    seen_key.add_argument("--write", required=True)
    seen_key.add_argument("--readback", required=True)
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
            result = plan(read(args.ledger), read(args.tracker), read(args.settings))
        elif args.command == "pending":
            result = pending(read(args.plan), args.approved, args.filed, read(args.tracker))
        elif args.command == "record":
            result = record(args.log, read(args.plan), args.write, args.status, args.ticket, args.url, args.note)
        elif args.command == "marked":
            result = marked(read(args.plan), args.write, read(args.readback))
        else:
            result = compare(read(args.plan), args.write, read(args.readback))
            print(json.dumps(result, indent=2))
            sys.exit(1 if result else 0)
    except (ValueError, OSError, KeyError, json.JSONDecodeError) as error:
        parser.exit(2, f"Triage error: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
