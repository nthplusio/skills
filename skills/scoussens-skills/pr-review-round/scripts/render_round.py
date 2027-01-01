#!/usr/bin/env python3
"""Render saved round_report.py JSON without network access or forge writes.

  render_round.py <round.json> --base <base> [--timezone ZONE] [--assessments FILE] --out-dir DIR

Writes DIR/report.html (the page, always this template) and DIR/summary.md (the chat summary), then prints their
paths and one count line. Publish report.html as the artifact by path and paste summary.md; neither needs reading.
Every record must match assets/round.schema.json, or nothing is written.
"""
import argparse
from html import escape
import json
import sys
from pathlib import Path
from string import Template

from md_to_html import render as markdown
from pr_history import format_time, render as history_html
from ledger import (DECISIONS, RELATIONS, RESULTS, assessment_current, coverage_summary, current_decisions, marker_current,
                    reference_results, unresolved, validate_assessment, waiting as waiting_on_owner)
from stacks import label as stack_label

REPORT_BUDGET = 100_000
GLYPHS = {"failed": "✗", "open": "○", "waived": "!", "clean": "✓", "na": "–"}
WORST = tuple(GLYPHS)  # failed first: a matrix cell shows the worst result of the references it covers


def ref_label(name):
    return name.split(":", 1)[1] if name.startswith("ticket:") else name.replace("-", " ").capitalize()


def ref_chip(name, result, extra=""):
    return (f'<span class="ref-chip" data-result="{result}"><span class="glyph" aria-hidden="true">{GLYPHS[result]}'
            f'</span>{escape(extra or ref_label(name))}<span class="sr">: {RESULTS[result]}</span></span>')


def ref_strip(results, stale):
    """One chip per reference, failures first, with a tally a skimming reader can read alone."""
    ordered = sorted(results, key=lambda item: WORST.index(item[1]))
    counts = [f"{sum(r == result for _, r, _ in results)} {RESULTS[result].lower()}" for result in WORST[:4]
              if any(r == result for _, r, _ in results)]
    return (f'<div class="ref-strip">{"".join(ref_chip(n, r) for n, r, _ in ordered)}</div>'
            f'<p class="muted">References · {escape(" · ".join(counts))}'
            + (" · checked at an earlier head; review again" if stale else "") + '</p>')


def ref_notes(results):
    return ('<section class="ref-notes"><h3>Reference results</h3>' + "".join(
        f'<p>{ref_chip(n, r)} {escape(note)}</p>' for n, r, note in results) + '</section>')


def ref_trail(history):
    """Each reference that ever failed or stayed unchecked, across this PR's saved assessments, oldest first."""
    rounds, trail = [], {}
    for item in history:
        if not item.get("references"):
            continue
        key = item.get("round") or item["assessed_at"]
        if key not in rounds:
            rounds.append(key)
        for name, result, _ in reference_results(item):
            steps = trail.setdefault(name, [])
            step = (f"R{rounds.index(key) + 1}", result)
            steps[-1:] = [step] if steps and steps[-1][0] == step[0] else steps[-1:] + [step]
    rows = [(name, steps) for name, steps in trail.items() if any(r in ("failed", "open") for _, r in steps)]
    if not rows:
        return ""
    end = {"clean": "addressed", "waived": "waived", "na": "no longer applies"}
    return ('<section class="ref-trail"><h3>Reference history</h3><p class="muted">R1 is this PR\'s first saved '
            'assessment.</p>' + "".join(
                f'<p><span class="muted">{escape(ref_label(name))}</span> '
                + ' → '.join(ref_chip(name, r, label) for label, r in steps)
                + f' <span class="muted">{end.get(steps[-1][1], "still " + RESULTS[steps[-1][1]].lower())}</span></p>'
                for name, steps in rows) + '</section>')


def all_clean(results):
    return bool(results) and all(r in ("clean", "na") for _, r, _ in results)


def ref_matrix(entries, fold=False):
    """entries: [(number, url, results or None)]. Tickets share one column, showing the worst ticket result.
    With fold, changes whose every reference is clean or does not apply share one line instead of a row each."""
    if not entries:
        return ""
    folded = [(n, u) for n, u, results in entries if fold and all_clean(results)]
    entries = [e for e in entries if not (fold and all_clean(e[2]))]
    columns = []
    for _, _, results in entries:
        for name, _, _ in results or []:
            column = "Ticket" if name.startswith("ticket:") else name
            if column not in columns:
                columns.append(column)
    columns.sort(key=lambda c: c == "Ticket")
    cells, failed = [], {c: 0 for c in columns}
    for number, url, results in entries:
        row = f'<tr><th scope="row"><a href="{escape(url, quote=True)}">#{number}</a></th>'
        if results is None:
            row += f'<td colspan="{len(columns)}" class="muted">No reference results recorded</td>'
        for column in columns if results is not None else []:
            found = [(n, r) for n, r, _ in results if (n.startswith("ticket:") if column == "Ticket" else n == column)]
            if not found:
                row += '<td class="muted">·</td>'
                continue
            result = min((r for _, r in found), key=WORST.index)
            failed[column] += result == "failed"
            label = ", ".join(ref_label(n) for n, _ in found)
            row += (f'<td><span class="glyph" data-result="{result}" title="{escape(label, quote=True)}">'
                    f'{GLYPHS[result]}</span><span class="sr">{escape(label)}: {RESULTS[result]}</span></td>')
        cells.append(row + '</tr>')
    total = sum(1 for _, _, results in entries if results and any(r == "failed" for _, r, _ in results))
    clean_line = ('<p class="muted">All clean or not applicable · ' + ", ".join(
        f'<a href="{escape(u, quote=True)}">#{n}</a>' for n, u in folded) + '</p>') if folded else ""
    head = "".join(f'<th scope="col">{escape(ref_label(c) if c != "Ticket" else c)}'
                   f'<span class="muted">{f"{failed[c]} failed" if failed[c] else ""}</span></th>' for c in columns)
    legend = " ".join(f'<span><span class="glyph" data-result="{k}">{g}</span> {RESULTS[k]}</span>'
                      for k, g in GLYPHS.items())
    table = (f'<div class="matrix-wrap"><table><thead><tr><th scope="col">Change</th>{head}</tr></thead>'
             f'<tbody>{"".join(cells)}</tbody></table></div>') if entries else ""
    return (f'<section class="ref-matrix"><h2>Review references · {total} of {len(entries) + len(folded)} open '
            f'changes fail one or more</h2><p class="muted ref-legend">{legend}</p>{table}{clean_line}</section>')


ANOTHER_APPROVER = "Another eligible approver to review. This reviewer's approval did not clear the branch's review rules."


SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "assets" / "round.schema.json").read_text())
TYPES = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool, "null": type(None)}


def check(value, schema=SCHEMA, where="round"):
    """The subset of JSON Schema round.schema.json uses: type, required, properties, items, enum."""
    kinds = schema.get("type")
    if kinds and not any(isinstance(value, TYPES[k]) and not (k == "integer" and isinstance(value, bool))
                         for k in ([kinds] if isinstance(kinds, str) else kinds)):
        raise ValueError(f"{where}: expected {kinds}, got {type(value).__name__}; regenerate it with round_report.py")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{where}: {value!r} is not one of {schema['enum']}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                raise ValueError(f"{where}: missing {key}; regenerate it with round_report.py")
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                check(value[key], sub, f"{where}.{key}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            check(item, schema["items"], f"{where}[{i}]" if where != "round" else f"PR #{item.get('number', i)}"
                  if isinstance(item, dict) else f"{where}[{i}]")


def reviewer(records):
    """The login the round reviews as, from round_report.py; None for reports collected before it was saved."""
    return next((r["reviewer"] for r in records if r.get("reviewer")), None)


def reviewed_label(record, proposal, timezone):
    """When this round's reviewer last looked: its review this round, an earlier review that still stands at this
    head, or a local assessment. "not reviewed" only when none exists."""
    if record["reviewed_at"]:
        return format_time(record["reviewed_at"], timezone)
    earlier = record.get("my_review") or {}
    if earlier.get("submitted_at") and earlier.get("at_head") and not earlier.get("dismissed"):
        return "reviewed " + format_time(earlier["submitted_at"], timezone) + ", earlier round"
    if proposal:
        return "assessed " + format_time(proposal["assessed_at"], timezone)
    return "not reviewed"


def coverage_label(row):
    if row.get("in_scope") is False:
        return "Outside scope"
    if not row.get("in_scope"):
        return ""
    return "Round coverage: " + row.get("coverage", "unreviewed")


def summary_markdown(records, assessments=None, timezone="UTC"):
    """The chat summary, grouped by outcome, from the same records as the page."""
    proposals = {a["number"]: a for a in (assessments or {}).get("assessments", [])}
    groups = {"Merged": [], "Queued, not merged": [], "Approved, not merged": [], "Changes requested": [],
              "Needs review": [], "Returned to draft": [], "Closed": []}
    failing = []
    for r in records:
        v = r["verdict"]
        group = ("Merged" if v == "MERGED" else "Queued, not merged" if v == "APPROVED_QUEUED"
                 else "Approved, not merged" if v.startswith("APPROVED") else "Changes requested"
                 if "CHANGES_REQUESTED" in v else "Closed" if v == "CLOSED" else "Returned to draft" if v == "DRAFT"
                 else "Needs review")
        proposal = proposals.get(r["number"]) or r.get("assessment")
        what = r.get("summary") or r["title"]
        if proposal:
            blockers = unresolved(proposal)
            if blockers:
                what = blockers[0]["summary"]
            bad = [n for n, res, _ in reference_results(proposal) if res in ("failed", "open")]
            if bad and r["state"] == "OPEN":
                failing.append(f'#{r["number"]} ' + ", ".join(ref_label(n) for n in bad))
        when = reviewed_label(r, proposal, timezone)
        label = coverage_label(r)
        groups[group].append(f'- [#{r["number"]}]({r["url"]}) ({when}) ' + (f'{label} · ' if label else '') + what)
    lines = [f"**{coverage_summary(records)}**", ""] if any(r.get("in_scope") is not None for r in records) else []
    for name, rows in groups.items():
        if rows:
            lines += [f"**{name} · {len(rows)}**", *rows, ""]
    decisions = waiting_on_owner(list(proposals.values()), reviewer(records))
    for title, rows in (("Waiting on you", [g for g in decisions if g["mine"]]),
                        ("Waiting on someone else", [g for g in decisions if not g["mine"]])):
        if rows:
            lines += [f"**{title} · {len(rows)}**"] + [
                f'- `{g["key"]}` ({", ".join(f"#{n}" for n in g["prs"])}): {g["owner"]}, {g["question"]}'
                for g in rows] + [""]
    if failing:
        lines += ["**References failed or not checked**", *(f"- {line}" for line in failing), ""]
    return "\n".join(lines).rstrip() + "\n"


def render(records, base, timezone="UTC", assessments=None, compact=False, fold=False):
    """compact drops embedded history; fold also folds rows with nothing open to one line. Each tier is
    tried only when the one before it is over REPORT_BUDGET."""
    compact = compact or fold
    check(records)
    rows = []
    complete = 0
    unhandled_requests = 0
    unknown_requests = 0
    identities = [(record["repository"], record["number"]) for record in records]
    if len(set(identities)) != len(identities):
        raise ValueError("duplicate PRs in round report")
    if assessments and any(record["repository"] != assessments["repository"] for record in records):
        raise ValueError("assessments belong to a different repository")
    proposals = {item["number"]: item for item in (assessments or {}).get("assessments", [])}
    if len(proposals) != len((assessments or {}).get("assessments", [])):
        raise ValueError("duplicate assessments for one PR")
    stray = sorted(set(proposals) - {record["number"] for record in records})
    if stray:
        raise ValueError("assessments refer to PR(s) outside the report: " + ", ".join(f"#{n}" for n in stray)
                         + ". A report covers one base; a PR on another base is rendered from its own round's report")
    current_proposals = []
    matrix_entries = []
    for record in records:
        number = record["number"]
        proposal = proposals.get(number) or record.get("assessment")
        current = ""
        matches = False
        posted_urls = {r.get("url") for r in record["reviews"]
                       if r.get("url") and r.get("commit_id") == record["head"] and r.get("state") not in ("DISMISSED", "PENDING")}
        posted_urls.update(c["url"] for c in record["comments"] if c.get("url") and record["head"] in c.get("body", ""))
        references = ""
        if proposal:
            validate_assessment(proposal)
            # round_report.py classified this proposal with the guards' rule; anything else needs an exact match.
            fresh = record.get("freshness") or {}
            classified = (fresh.get("assessed_at"), fresh.get("head")) == (proposal["assessed_at"], proposal["head"])
            holds = (fresh["verdict"] != "stale" and proposal["evidence_inputs"]["issues"] == record["evidence_inputs"]["issues"]
                     if classified else assessment_current(proposal, record["head"], record.get("base"), record.get("evidence_inputs")))
            matches = not record.get("requirements_gaps") and holds and not any(
                gap in record["history"]["gaps"] for gap in
                ("snapshot-consistency", "queue-head-changed", "history-collection", "target-ref-unavailable"))
            blockers = unresolved(proposal)
            if matches and record["state"] == "OPEN":
                current_proposals.append(proposal)
            if matches and not any(d["kind"] == "reviewer-incomplete" for d in proposal["decisions"]):
                complete += 1
            decision = (blockers or proposal["decisions"])[0]
            label = ("Report recommendation · " + ("review or comment posted on GitHub at this head" if posted_urls
                                                   else "not posted to GitHub")) if matches else "Earlier recommendation · inputs changed or incomplete; review again"
            current = (f'<section class="proposal"><h3>{label} · {escape(DECISIONS[decision["kind"]])}</h3>'
                       f'<p class="muted">Assessed {escape(proposal["assessed_at"])} at '
                       f'<code>{escape(proposal["head"])}</code></p>'
                       f'<p class="muted">{escape(proposal.get("provenance") or "Local assessment")}</p>'
                       + (f'<p class="muted">{"Inputs changed" if fresh["verdict"] == "stale" else "Accepted moved inputs"} · '
                          f'{escape("; ".join(fresh["reasons"]))}</p>' if classified and fresh.get("reasons") else '') +
                       f'<p>Recommended next person · {escape(decision["owner"])}</p>'
                       f'<p>{escape(decision["unblock"])}</p>')
            results = reference_results(proposal) if proposal.get("references") is not None else None
            if results is not None:
                references = ref_strip(results, not matches)
                current += ref_notes(results)
            if not compact:
                current += ref_trail(record.get("assessment_history") or [proposal])
            if record["state"] == "OPEN":
                matrix_entries.append((number, record["url"], results))
            for relation in proposal.get("relations", []):
                current += (f'<p>{escape(RELATIONS[relation["kind"]])} #{relation["pr"]} · '
                            f'{escape(relation["evidence"])}</p>')
            for item in current_decisions(proposal):
                current += (f'<p>{escape(DECISIONS[item["kind"]])} · {escape(item["axis"])} · '
                            f'{escape(item["severity"])} · {escape(item["criterion"])}<br>'
                            f'{escape(item["owner"])}: {escape(item["unblock"])} · {escape(item["effort"])}<br>'
                            f'Evidence: {escape(item["evidence"]["source"])} · {escape(item["evidence"]["at"])}<br>'
                            f'{escape(item["evidence"]["observation"])}</p>')
                if item.get("waiver"):
                    waiver = item["waiver"]
                    current += f'<p>Accepted gap · {escape(waiver["actor"])} · {escape(waiver["scope"])} · {escape(waiver["source"])}</p>'
                posted = item.get("posted_action")
                current += (f'<p>Posted action · {escape(posted["action"])} · {escape(posted["url"])}</p>' if posted and posted["url"] in posted_urls
                            else '<p>Proposed, not posted</p>')
            current += '</section>'
        verdict = record["verdict"]
        forge_status = {
            "MERGED": "Merged", "CLOSED": "Closed without merge", "CHANGES_REQUESTED": "GitHub changes requested",
            "APPROVED_QUEUED": "Queued · not merged", "APPROVED_QUEUE_UNKNOWN": "GitHub approved · queue unknown",
            "APPROVED": "GitHub approved · not merged", "APPROVED_CONFLICTING": "GitHub approved · branch conflict",
            "CHANGES_REQUESTED_CONFLICTING": "GitHub changes requested · branch conflict", "CONFLICTING": "Branch conflict",
            "NEEDS_REVIEW": "GitHub review needed", "DRAFT": "Draft",
            "APPROVED_NEEDS_ANOTHER_REVIEWER": "Approved by this reviewer · GitHub still requires another review",
        }.get(verdict, verdict.replace("_", " ").capitalize())
        status = forge_status
        if verdict in ("MERGED", "CLOSED"):
            owner = "No review action needed."
        elif "CONFLICTING" in verdict:
            owner = "Developer to resolve the branch conflict and address any requested changes."
        elif verdict == "CHANGES_REQUESTED":
            owner = "Developer to address the changes requested on GitHub."
        elif verdict == "APPROVED_QUEUED":
            owner = "Wait for the merge queue. This change has not merged."
        elif verdict == "APPROVED_NEEDS_ANOTHER_REVIEWER":
            owner = ANOTHER_APPROVER
        elif verdict == "DRAFT":
            owner = "Developer to mark the change ready for review."
        elif verdict.startswith("APPROVED"):
            owner = "Maintainer to confirm it is safe to merge."
        else:
            owner = "Reviewer to check this change."
        if proposal and verdict not in ("MERGED", "CLOSED"):
            if matches:
                owner = f'{decision["owner"]} · {decision["unblock"]}'
                status = DECISIONS[decision["kind"]] if blockers else "Source review complete · merge checks pending"
                if not blockers and verdict == "APPROVED_NEEDS_ANOTHER_REVIEWER":
                    # The reviewer has nothing left to do here; the next move is someone else's approval.
                    owner = ANOTHER_APPROVER
            else:
                owner = "Reviewer to refresh the changed code, target or evidence before reusing the recommendation."
                status = "Review again · inputs changed or incomplete"
        handoffs = record.get("handoffs", {"coverage": "unknown", "requests": [], "gaps": ["request-evidence-not-collected"]})
        request_notes = []
        unknown_requests += handoffs["coverage"] != "complete"
        # A local disposition holds at its assessed head even when the recommendation is stale.
        handled_here = any(marker_current(item, record["head"])
                           for item in (proposal, *record.get("assessment_history", [])))
        open_request = False
        for request in handoffs["requests"]:
            disposition = request["disposition"]
            if disposition in ("assessed-locally", "awaiting-owner-decision", "reviewer-incomplete") and not handled_here:
                disposition = "unhandled · previous local disposition is stale"
            unhandled_requests += disposition.startswith("unhandled")
            open_request = open_request or (request["outstanding"] and disposition.startswith("unhandled"))
            request_notes.append(f'<p>Request {escape(request["event_id"])} · {escape(request["requester"] or "Unknown requester")} → '
                                 f'{escape(request["target"])} · {escape(request["at"])} · {escape(disposition)}'
                                 + (f' · after an earlier {escape(request["prior_state"])} review'
                                    if request.get("prior_state") else '') + '. '
                                 'A local assessment is not an approval or a posted response.</p>')
        waiting = [r for r in handoffs["requests"] if r["outstanding"]]
        if waiting and verdict not in ("MERGED", "CLOSED"):
            request_notes.insert(0, '<p><strong>Review requested again</strong></p>' if any(r["renewed"] for r in waiting)
                                 else '<p><strong>Review requested</strong></p>')
            if open_request and (not proposal or not matches):
                owner = "Reviewer to reconcile the outstanding request; code, CI and conflicts remain separate."
        if handoffs["coverage"] != "complete":
            request_notes.append('<p>Review request coverage unknown: ' + escape(', '.join(handoffs["gaps"])) + '</p>')
        if record.get("requirements_gaps"):
            request_notes.append('<p>Spec coverage incomplete: ' + escape(', '.join(record["requirements_gaps"])) + '</p>')
        if record["history"].get("ticketEvidence", {}).get("requirements"):
            request_notes.append('<p>Requirement checks verify retained-source and matrix consistency, not extraction completeness.</p>')
        if record.get("target"):
            target = record["target"]
            request_notes.append(f'<p>Independent target · {escape(target["ref"])} · '
                                 f'<code>{escape(target.get("sha") or "Unknown")}</code> · '
                                 f'PR-reported base <code>{escape(record.get("base") or "Unknown")}</code>. '
                                 'A target read is not a tested merged result.</p>')
        if record.get("target_moved"):
            moved = record["target_moved"]
            request_notes.append(f'<p>Target moved during collection · <code>{escape(moved["from"])}</code> → '
                                 f'<code>{escape(moved["to"])}</code>. Information, not a gap: each assessment\'s '
                                 'freshness decides whether it still holds.</p>')
        if record.get("merge_review_gap"):
            status = "Merged head has no saved local assessment before merge"
            owner = "Maintainer to reconcile saved records and linked assessments. Missing local records do not establish missing review."
        merged_evidence = record.get("merge_evidence")
        if merged_evidence:
            if not merged_evidence.get("landing_requests"):
                request_notes.append('<p>No round landing request recorded before merge.</p>')
            for key, label in (("open_at_merge", "Open at merge"), ("later_findings", "After merge")):
                for finding in merged_evidence.get(key, []):
                    request_notes.append(f'<p>{label}: {escape(finding)}</p>')
            request_notes.append('<p>Merge evidence · Observed reviews are not acceptance certification or landing authority.</p>')
            if merged_evidence["review_coverage"] == "unknown":
                request_notes.append('<p>Exact-head review coverage unknown.</p>')
            if merged_evidence.get("human_approval_at_head") is False:
                bots = ', '.join(a["actor"] or "Unknown actor" for a in merged_evidence.get("approvers_at_head", []))
                request_notes.append('<p>No approval from a person observed at the merged head · Merged by '
                                     f'{escape(merged_evidence.get("merged_by") or "Unknown")} · GitHub review decision '
                                     f'{escape(record.get("review_decision") or "Unknown")}'
                                     + (f' · Approved at head by automation only: {escape(bots)}' if bots else '')
                                     + '. Repository policy decides whether that is allowed.</p>')
            for entry in merged_evidence.get("landing_requests", []):
                request_notes.append(f'<p>Landing requested through this round\'s helper · {escape(entry["action"] or "Unknown")} · '
                                     f'{escape(entry["at"] or "Unknown time")}</p>')
            for entry in merged_evidence["local_assessments"]:
                request_notes.append(f'<p>Saved exact-head assessment · {escape(entry["at"])} · {escape(entry["timing"])} · '
                                     f'{escape(entry["provenance"])}</p>')
            for entry in merged_evidence["exact_head_reviews"]:
                url = entry.get("url") or ""
                link = f'<a href="{escape(url, quote=True)}">Review source</a>' if url.startswith(("https://", "http://")) else escape(url)
                request_notes.append(f'<p>Observed exact-head review · {escape(entry.get("actor") or "Unknown actor")} · '
                                     f'{escape(entry.get("actor_type") or "Unknown account type")} · {escape(entry["state"])} · '
                                     f'{escape(entry.get("at") or "Unknown time")} · {escape(entry["timing"])} · {link}</p>')
        gate = record.get("approval_gate") or (proposal or {}).get("approval_gate")
        if gate:
            request_notes.append(f'<p>Approval gate · {escape(gate["owner"])}: {escape(gate["reason"])} · '
                                 f'{escape(gate["source"])}</p>')
        bodies = []
        # Older report JSON has no posted_by; say nothing instead of guessing.
        outside = lambda item: " · Not posted through this round's helper" if item.get("posted_by") == "outside the round" else ""
        for review in record["reviews"]:
            bodies.append(f'<section><p>Posted review · {escape(review["submitted_at"])} · '
                          f'{escape(review["state"])}{outside(review)}</p><p class="muted">Reviewed head '
                          f'<code>{escape(review.get("commit_id") or "Unknown")}</code></p>'
                          f'<div class="md">{markdown(review["body"])}</div></section>')
        for comment in record["comments"]:
            bodies.append(f'<section><p>Commented · {escape(comment["created_at"])}{outside(comment)}</p>'
                          f'<div class="md">{markdown(comment["body"])}</div></section>')
        url = record["url"]
        if not url.startswith(("https://", "http://")):
            raise ValueError("PR URL must use HTTP or HTTPS")
        if type(number) is not int or number < 1:
            raise ValueError("PR number must be a positive integer")
        stamp = "No review posted this round"
        if record["reviewed_at"]:
            stamp = "Reviewed " + format_time(record["reviewed_at"], timezone)
            lapsed = record.get("my_review") or {}
            if (record.get("state") == "OPEN" and lapsed.get("submitted_at") == record["reviewed_at"]
                    and (lapsed.get("dismissed") or not lapsed.get("at_head"))):
                stamp += " · that review was dismissed" if lapsed.get("dismissed") else " · the code changed after that review"
        elif record["comments"]:
            stamp = "Commented " + format_time(max(c["created_at"] for c in record["comments"]), timezone)
        risk = (proposal or {}).get("risk") or "not assessed"
        evidence = (f'<p>Original PR title · {escape(record["title"])}</p>'
                    f'<p class="muted">{escape(record["repository"])} · Developer {escape(record["author"] or "Unknown")} · '
                    f'Code version <code>{escape(record["head"] or "Unknown")}</code></p>'
                    f'<p class="muted">{escape(stamp)} · Technical risk {escape(risk)} · '
                    f'GitHub status {escape(verdict)}</p>{"".join(request_notes)}{current}'
                    '<details><summary>Reviews and comments posted in this round</summary>'
                    f'{"".join(bodies) or "<p>No review or comment posted by this reviewer in this round.</p>"}</details>')
        summary = record.get("summary") or record["title"]
        basis = ""
        if proposal and verdict not in ("MERGED", "CLOSED"):
            basis = " · Report recommendation, not posted" if matches else " · Earlier recommendation, not posted; stale"
            if matches and all(d.get("posted_action", {}).get("url") in posted_urls for d in proposal["decisions"]):
                basis = " · Action posted on GitHub; assessment remains local"
            elif matches and posted_urls:
                basis = " · Review or comment posted on GitHub at this head"
        settled = verdict in ("MERGED", "CLOSED") or bool(proposal and matches and not unresolved(proposal))
        if fold and settled and proposal and proposal.get("references") is not None \
                and all_clean(reference_results(proposal)):
            references = f'<p class="muted">References · all {len(proposal["references"])} clean or not applicable</p>'
        if fold and settled:
            # Nothing waits on anyone here, so the row keeps its status, next step and chips and links the rest.
            detail = (f'<p class="muted"><a href="{escape(url, quote=True)}">Evidence on GitHub</a> · detail omitted '
                      'to fit the report budget; the retained round JSON holds it.</p>')
        elif compact:
            detail = ('<details><summary>Evidence and limits</summary>'
                      '<p>Full history omitted to keep this report within its publication budget. '
                      'Read the linked PR and retained round JSON; this is not additional verification.</p>'
                      f'<a href="{escape(url, quote=True)}">Original evidence on GitHub</a>{"".join(request_notes)}{current}</details>')
        else:
            detail = history_html(record["history"], timezone, evidence)
        if not proposal and record["state"] == "OPEN":
            matrix_entries.append((number, url, None))
            references = '<p class="muted">References · not assessed, so none checked yet</p>' 
        request_summary = ('Review requested again' if any(r["renewed"] for r in waiting) else 'Review requested') if waiting else 'No outstanding request'
        if handoffs["coverage"] != "complete":
            request_summary = request_summary + ' · Request coverage unknown' if waiting else 'Request coverage unknown'
        if gate:
            request_summary += ' · ' + gate["owner"] + ': ' + gate["reason"]
        if record.get("stack"):
            request_summary += ' · ' + stack_label(record["stack"], number)
        if coverage_label(record):
            request_summary = coverage_label(record) + ' · ' + request_summary
        rows.append(f'<article class="pr-row" data-pr="{number}"><div class="row-heading">'
                    f'<h2><a href="{escape(url, quote=True)}">#{number}</a> {escape(summary)}</h2>'
                    f'<span class="verdict">{escape(status)}</span></div>'
                    f'<p class="current-action"><strong>Next</strong> {escape(owner)}<span class="muted">{basis}</span></p>'
                    f'{references}'
                    f'<p class="muted">Observed on GitHub · {escape(forge_status.removeprefix("GitHub "))}</p>'
                    f'<p class="muted">{escape(request_summary)}</p>{detail}</article>')
    # One batch for the owner: each open owner or evidence decision once, with every PR it gates.
    groups = waiting_on_owner(current_proposals, reviewer(records))
    others = [g for g in groups if not g["mine"]]
    groups = [g for g in groups if g["mine"]]
    waiting = ""
    if groups:
        waiting = ('<section class="waiting"><h2>Waiting on you · ' + str(len(groups)) + ' decision'
                   + ("s" if len(groups) > 1 else "") + '</h2><p class="muted">Answer them in one message. '
                   'Each answer is recorded with <code>ledger.py decide</code> and approves what it unblocks '
                   'when approvals are on.</p><ul>')
        for group in groups:
            key = escape(group["key"])
            waiting += (f'<li data-decision="{escape(group["key"], quote=True)}"><strong>{key}</strong> · '
                        + ", ".join(f'#{n}' for n in group["prs"]) + f' · {escape(group["owner"])}: '
                        f'{escape(group["question"])}<br><span class="muted">Recommended: '
                        + (escape(group["recommend"]) + " · " if group["recommend"] else "")
                        + f'{escape(group["unblock"])} · Answer: “accept {key}”, “waive {key}”, '
                        f'“rescope {key} to …” or “reject {key}”</span></li>')
        waiting += '</ul></section>'
    if others:
        # Someone else owes these, so the report names them without asking the round's user.
        waiting += ('<section class="waiting"><h2>Waiting on someone else · ' + str(len(others)) + '</h2><ul>'
                    + "".join(f'<li data-decision="{escape(g["key"], quote=True)}"><strong>{escape(g["key"])}</strong> · '
                              + ", ".join(f'#{n}' for n in g["prs"]) + f' · {escape(g["owner"])}: '
                              f'{escape(g["question"])}</li>' for g in others) + '</ul></section>')
    assets = Path(__file__).resolve().parents[1] / "assets"
    result = Template((assets / "report-template.html").read_text()).substitute(
        base=escape(base), timezone=escape(timezone), count=len(records),
        merged=sum(record["state"] == "MERGED" for record in records), rows="".join(rows),
        collected=escape(max((r["history"].get("collectedAt") or "Unknown" for r in records), default="No PR evidence")),
        complete=complete, waiting=waiting, matrix=ref_matrix(matrix_entries, fold=fold), unhandled=unhandled_requests, unknown=unknown_requests,
        bounded=("Changes with nothing open show one line; full history is linked, not embedded, to meet the report "
                 "budget." if fold else "Full history is linked, not embedded, to meet the report budget."
                 if compact else ""),
        noun="change" if len(records) == 1 else "changes",
        coverage=f'<p>{coverage_summary(records)}</p>' if any(r.get("in_scope") is not None for r in records) else "",
        synthesis=f'<p>{escape(assessments["synthesis"])}</p>' if not compact and assessments and assessments.get("synthesis") else "",
        history_css=(assets / "pr-history.css").read_text())
    if len(result.encode("utf-8")) > REPORT_BUDGET:
        if not compact:
            return render(records, base, timezone, assessments, compact=True)
        if not fold:
            return render(records, base, timezone, assessments, fold=True)
        raise ValueError("open changes alone exceed 100 KB even with settled changes folded to one line; split the "
                         "round by base or scope and render each, never a hand-written report")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--timezone", default="UTC")
    parser.add_argument("--assessments", type=Path)
    parser.add_argument("--out-dir", type=Path, help="write report.html and summary.md here; without it, print the HTML")
    args = parser.parse_args()
    try:
        records = json.loads(args.report.read_text())
        bundle = json.loads(args.assessments.read_text()) if args.assessments else None
        page = render(records, args.base, args.timezone, bundle)
        if args.out_dir is None:
            print(page)
            sys.exit(0)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "report.html").write_text(page)
        (args.out_dir / "summary.md").write_text(summary_markdown(records, bundle, args.timezone))
    except ValueError as error:
        sys.exit(f"render_round.py: {error}. Nothing rendered")
    tier = ("folded" if "Changes with nothing open show one line" in page else "compact"
            if "Full history is linked, not embedded" in page else "full")
    print(f'{args.out_dir / "report.html"} ({len(page.encode()) // 1024} KB, {tier} tier)\n{args.out_dir / "summary.md"}\n'
          f'{len(records)} changes · {sum(r["state"] == "MERGED" for r in records)} merged')
