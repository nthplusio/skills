#!/usr/bin/env python3
"""ledger.py -- what one round remembers for the next one.

Run a round:

    python3 ledger.py start <base>                          # open a round; prints its id
    python3 ledger.py record <round-id> <assessments.json>  # save every assessment, clean ones too
    python3 ledger.py end <round-id> --scope <scope.json> --report <round.json>

`record` refuses a round id that `start` did not print, and an assessment
without a result for every enabled review reference, with a finding no
reference links, or that says `ready` without a complete `use_check`. `end` closes the round only when every scoped PR is in the
report with complete request coverage and no unhandled request, every open PR's
latest assessment is at its head with no reference left `open`, and every
related pair in `<scope>.related.json` has a relation on an assessment from
this round; otherwise it prints each blocker and exits 1.

Settle owner decisions in one batch:

    python3 ledger.py waiting [--assessments <f>]  # open owner/evidence decisions across PRs, one line each
    python3 ledger.py decide <key> --decision-id D<n> --answer accept|waive|rescope|reject
                             [--scope "<what it covers>"] [--actor <who>] [--assessments <f>]

`decide` appends a new assessment for every PR whose latest saved assessment carries
the decision `<key>` (its `subject`, or `<pr>/<decision id>`), and prints each PR as
clear at its saved head or still blocked by the gates it names. An answer can
arrive after its round closed, so `decide` appends to that round; `record` refuses
a closed round.

Record how two PRs relate, in the round's assessments file (never by hand):

    python3 ledger.py relate <pr> <kind> <other-pr> --evidence "<what decided it>" --assessments <f>

`relate` replaces any earlier relation between the two on <pr>'s entry, validates the entry and writes the
file only when it still holds; `record` then saves it. When you rebuild the file later in the round, `record`
keeps each relation this round already saved at the same head and writes it back to the file.

Read a round's history:

    python3 ledger.py open               # findings still open, per PR
    python3 ledger.py heads              # head SHA each PR carried at its last review
    python3 ledger.py precision          # how often my findings were overstated
    python3 ledger.py rounds             # round history, newest first

Every field here exists because it changes what the *next* round does. A field
that does not name the step whose behaviour it changes does not belong in the
ledger, and per-author or per-week aggregates deliberately are not recorded.

    head/base -> matching source permits reuse of code checks, not the verdict:
                 refresh discussion, issue evidence and accepted decisions.
    status    -> `open` findings are what step 3 verifies first, instead of
                 re-deriving them from the review body. `fixed` drafts the
                 dismissal evidence.
    overstated-> the only field that audits the reviewer. After a few rounds it
                 gives a per-tier precision rate; a tier that runs consistently
                 overstated has the wrong depth in the risk table.
    unblock   -> the smallest change that makes the finding false, carried
                 forward so a blocked PR's next round opens with the path off it.
    writes    -> what review_write.py posted and land.py requested. The report
                 uses it to tell the round's own reviews from ones posted from
                 the same account some other way, which step 7 must not claim.
                 The freshness check uses it so the round's own posts do not
                 count as new discussion. `accepted` names a moved base or
                 discussion the write judged benign.

State lives outside the repository, so git worktrees share one ledger and
nothing is ever committed:

    ~/.local/state/pr-review-round/<owner>__<repo>/{findings,assessments,rounds,writes}.jsonl
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
import decisions
import use_check
from review_config import KINDS, MODES, resolve as review_config, supports

STATUSES = ("open", "fixed", "overstated", "pre-existing", "withdrawn")
DECISIONS = {
    "code": "Needs code changes", "evidence": "Needs evidence",
    "decision": "Needs owner decision", "reviewer-incomplete": "Review incomplete",
    "ready": "Source review complete",
}
# The decisions an owner's answer can settle, and the answers. Code and unfinished review need a new head or a review.
OWNED = ("evidence", "decision")
ANSWERS = ("accept", "waive", "rescope", "reject")
# How a PR stands against another one. Superseded and duplicate PRs are never ready.
RELATIONS = {
    "supersedes": "Supersedes", "superseded-by": "Superseded by", "duplicates": "Duplicates",
    "conflicts": "Conflicts with", "depends-on": "Depends on", "independent": "Overlaps, independent of",
}
# What a reviewer records per review reference. The result a report shows is derived from the decisions that
# name the reference, so an owner's answer through `decide` changes it without anyone editing the record.
REFERENCE_STATUSES = ("checked", "na", "open")
RESULTS = {"failed": "Failed", "open": "Not checked yet", "waived": "Waived by owner", "clean": "Clean",
           "na": "Does not apply"}


def validate_assessment(assessment):
    """Validate saved decisions at the boundary, including clean assessments."""
    for field in ("number", "head", "base", "assessed_at", "evidence_inputs", "decisions"):
        if field not in assessment:
            raise ValueError(f"assessment requires {field}")
    if type(assessment["number"]) is not int or assessment["number"] <= 0:
        raise ValueError("assessment requires a positive PR number")
    for field in ("head", "base"):
        if not re.fullmatch(r"[0-9a-f]{40}", assessment[field]):
            raise ValueError(f"assessment {field} must be a full SHA")
    if not all(assessment["evidence_inputs"].get(field) for field in ("forge", "issues", "policy")):
        raise ValueError("assessment requires forge updatedAt, refreshed issue evidence and review policy revisions")
    if not assessment["decisions"]:
        raise ValueError("include a ready decision for a clean assessment")
    for decision in assessment["decisions"]:
        if decision.get("kind") not in DECISIONS:
            raise ValueError("use code, evidence, decision, reviewer-incomplete, or ready; not hold")
        for field in ("id", "axis", "criterion", "severity", "owner", "summary", "unblock", "effort", "proposed_action"):
            if not decision.get(field):
                raise ValueError(f"decision requires {field}")
        if decision["severity"] not in ("blocking", "should-fix", "non-blocking"):
            raise ValueError("severity must be blocking, should-fix or non-blocking")
        evidence = decision.get("evidence") or {}
        if not all(evidence.get(field) for field in ("source", "at", "observation")):
            raise ValueError("decision evidence requires source, at and observation")
        posted = decision.get("posted_action")
        if posted and not all(posted.get(field) for field in ("action", "url", "at")):
            raise ValueError("posted action requires actual action, URL and time")
        waiver = decision.get("waiver")
        if waiver and (not all(waiver.get(field) for field in ("actor", "source", "at", "scope"))
                       or waiver.get("criterion") != decision["criterion"]):
            raise ValueError("waiver must name actor, source, time, scope and this exact criterion")
        if waiver and decision["kind"] not in OWNED:
            raise ValueError("a waiver cannot substitute for code verification or unfinished review")
        rejected = decision.get("rejected")
        if rejected and (not all(rejected.get(field) for field in ("actor", "source", "at"))
                         or waiver or decision["kind"] not in OWNED):
            raise ValueError("a rejection names actor, source and time, on an unwaived evidence or owner decision")
        subject = decision.get("subject")
        if subject is not None and (not isinstance(subject, str) or not re.fullmatch(r"[a-z][a-z0-9-]*:\S+", subject)):
            raise ValueError(f'subject {subject!r} must be "<kind>:<id>": a lowercase kind, a colon and an id with no '
                             'spaces, such as "adr:183" or "linear:IL-4073", the same on every PR the decision gates. '
                             'Leave subject out when the decision gates one PR')
        login = decision.get("owner_login")
        if login is not None and (not isinstance(login, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*(\[bot\])?", login)):
            raise ValueError("owner_login is the forge login of the one person who answers the decision")
        if decision.get("recommend") not in (None, *ANSWERS):
            raise ValueError("recommend is one of " + ", ".join(ANSWERS))
    carried = assessment.get("carried")
    if carried is not None and (
            not isinstance(carried, dict) or carried.get("head") != assessment["head"]
            or not re.fullmatch(r"[0-9a-f]{40}", carried.get("from_head") or "") or not carried.get("check")
            or not carried.get("at") or not isinstance(carried.get("commits"), list)
            or not (carried["commits"] or carried["from_head"] == carried["head"]) or not assessment.get("provenance")):
        raise ValueError("carried requires from_head, this head, the check, its commits (none only when the head is "
                         "unchanged) and time, plus a provenance")
    for finding in assessment.get("verified_findings", []):
        if (type(finding.get("comment")) is not int or finding.get("status") not in ("fixed", "overstated")
                or not finding.get("file") or type(finding.get("line")) is not int or not finding.get("observation")):
            raise ValueError("verified finding requires the inline comment id, status fixed or overstated, "
                             "the file and line checked at the head, and the observation")
    gate = assessment.get("approval_gate")
    if gate and not all(gate.get(k) for k in ("owner", "source", "reason")):
        raise ValueError("approval gate requires owner, source and reason from repository setup/policy")
    from review_requests import DISPOSITIONS
    request_keys = []
    for request in assessment.get("request_events", []):
        if not all(request.get(k) for k in ("event_id", "target", "at", "disposition")):
            raise ValueError("request event requires event_id, target, at and disposition")
        if request["disposition"] not in DISPOSITIONS or not request["target"].startswith(("user:", "team:")):
            raise ValueError("use a local request disposition and a user/team target; forge responses come from readback")
        request_keys.append((str(request["event_id"]), request["target"]))
    if len(request_keys) != len(set(request_keys)):
        raise ValueError("duplicate handled request event")
    ids = [d["id"] for d in assessment["decisions"]]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate decision IDs")
    references = assessment.get("references")
    if references is not None:
        if not isinstance(references, list):
            raise ValueError("references is a list with one entry per review reference")
        names = []
        for ref in references:
            name = ref.get("ref")
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][\w-]*(:\S+)?", name):
                raise ValueError('a reference names a review category, such as "security", or a ticket, such as '
                                 '"ticket:UI-964"')
            if ref.get("status") not in REFERENCE_STATUSES or not ref.get("note"):
                raise ValueError(f"reference {name}: status is checked, na or open, with a note saying what was "
                                 "checked or why not")
            names.append(name)
        if len(set(names)) != len(names):
            raise ValueError("duplicate reference")
    for decision in assessment["decisions"]:
        source = decision.get("reference")
        if source is None:
            continue
        checked = {r["ref"]: r["status"] for r in references or []}
        if checked.get(source) != "checked":
            raise ValueError(f'decision {decision["id"]}: reference {source} must be a checked entry in references')
    if any(d["kind"] == "ready" for d in assessment["decisions"]) and any(map(_holds, assessment["decisions"])):
        raise ValueError("ready cannot mask a decision that holds approval")
    for relation in assessment.get("relations", []):
        if (type(relation.get("pr")) is not int or relation["pr"] == assessment["number"]
                or relation.get("kind") not in RELATIONS or not relation.get("evidence")):
            raise ValueError("relation requires another PR number, a kind from "
                             + ", ".join(RELATIONS) + " and the evidence that decided it")
        if relation["kind"] in ("superseded-by", "duplicates") and not any(
                d["kind"] != "ready" and d["severity"] == "blocking" and not d.get("waiver")
                for d in assessment["decisions"]):
            raise ValueError(f'a PR {relation["kind"]} #{relation["pr"]} cannot be ready; record a blocking '
                             "decision naming who closes or keeps which PR")


def _holds(d):
    return d["kind"] != "ready" and not d.get("waiver") and (
        d["severity"] == "blocking" or d["kind"] == "reviewer-incomplete" or d.get("subject"))


def current_decisions(assessment):
    """Recheck linked owner answers without rewriting the saved assessment or its history."""
    for decision in assessment["decisions"]:
        saved = decision.get("waiver") or decision.get("rejected")
        if saved and saved.get("decision_id"):
            answer = saved.get("answer", "reject")
            scope = saved.get("scope") if answer == "rescope" else None
            try:
                key = decision_key(assessment["number"], decision)
                ruling = owner_answer(saved["decision_id"], key, answer, scope)["ruling"]
            except (decisions.Refusal, OSError, ValueError):
                ruling = None
            if not ruling or (ruling["at"], ruling["where"], ruling["text"]) != (
                    saved.get("ruled_at"), saved.get("where"), saved["source"]):
                decision = {k: v for k, v in decision.items() if k not in ("waiver", "rejected")}
        yield decision


def unresolved(assessment):
    """Decisions that hold approval: blocking ones, unfinished review, and any unanswered decision with a
    `subject`, whatever its severity, because a shared decision waits on a person."""
    validate_assessment(assessment)
    return [d for d in current_decisions(assessment) if _holds(d)]


def reference_results(assessment):
    """[(ref, result, note)] with result in RESULTS. A checked reference fails while a linked finding that is not
    a non-blocking note stands unwaived; a waiver on a linked finding makes it waived."""
    results = []
    current = list(current_decisions(assessment))
    for ref in assessment.get("references") or []:
        linked = [d for d in current if d.get("reference") == ref["ref"] and d["kind"] != "ready"]
        result = ref["status"]
        if result == "checked":
            if any(not d.get("waiver") and (_holds(d) or d["severity"] != "non-blocking") for d in linked):
                result = "failed"
            elif any(d.get("waiver") for d in linked):
                result = "waived"
            else:
                result = "clean"
        results.append((ref["ref"], result, ref["note"]))
    return results


def reference_gaps(assessment, enabled):
    """What a new assessment still owes before `record` saves it: a result for every enabled review reference, and
    a reference for every finding, so a report never shows a clean chip beside an unlinked blocker."""
    references = assessment.get("references")
    if references is None:
        return ["no references: record a result for each enabled review reference (" + ", ".join(enabled) + ")"]
    named = {r["ref"] for r in references}
    return ([f"reference {name}: no result" for name in enabled if name not in named]
            + [f'decision {d["id"]}: name the reference it came from in its reference field'
               for d in assessment["decisions"]
               if d["kind"] not in ("ready", "reviewer-incomplete") and not d.get("reference")])


def ticket_revision(evidence):
    return hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()


def coverage_status(item, rid, head):
    """Round work at this exact head, independent of the recommendation and any forge action."""
    if not item or not rid or item.get("round") != rid or not head or item.get("head") != head:
        return "unreviewed"
    if (not item.get("references") or any(r["status"] == "open" for r in item["references"])
            or any(d["kind"] == "reviewer-incomplete" for d in item["decisions"])):
        return "unreviewed"
    proof = item.get("carried")
    if not proof:
        return "fresh"
    origin, checks = proof.get("origin") or {}, proof.get("checks") or {}
    inputs = item["evidence_inputs"]
    if (not origin.get("round") or proof.get("head") != head or instant(proof.get("at")) < instant(rid)
            or not origin.get("head") or origin.get("assessed_at") != item["assessed_at"]
            or checks.get("policy") != inputs["policy"] or checks.get("ticket") != inputs["issues"]
            or checks.get("base") != item["base"] or checks.get("target") != inputs.get("target")
            or checks.get("discussion") != inputs["forge"] or checks.get("conflicts") != "clear"
            or checks.get("requests") != "complete" or checks.get("rulings") != "current"):
        return "unreviewed"
    return "revalidated"


def coverage_summary(rows):
    scoped = [r for r in rows if r.get("in_scope") is True]
    counts = [sum(r.get("coverage", "unreviewed") == status for r in scoped)
              for status in ("fresh", "revalidated", "unreviewed")]
    return f"Round coverage · {len(scoped)} scoped: {counts[0]} fresh, {counts[1]} revalidated, {counts[2]} unreviewed"


def reference_blockers(rows, history, rid):
    """Only this round's latest record for an open, non-draft PR can close its reference checks."""
    latest = round_assessments(history, rid)
    blockers = []
    for row in rows:
        if row.get("state") != "OPEN" or row.get("is_draft"):
            continue
        number, item = row["number"], latest.get(row["number"])
        if item is None:
            blockers.append(f"PR #{number}: no saved assessment in this round; review or revalidate this head")
        elif row.get("head") and item["head"] != row["head"]:
            blockers.append(f'PR #{number}: references checked at {item["head"][:9]}, but the PR is at '
                            f'{row["head"][:9]}')
        elif item.get("references") is None:
            blockers.append(f'PR #{number}: the assessment at {item["head"][:9]} records no reference results')
        else:
            unchecked = [r["ref"] for r in item["references"] if r["status"] == "open"]
            if unchecked:
                blockers.append(f'PR #{number}: reference(s) not checked yet: {", ".join(unchecked)}')
            elif coverage_status(item, rid, row.get("head")) == "unreviewed":
                blockers.append(f"PR #{number}: no complete review or revalidation at this head in this round")
    return blockers


def target_state(repo, ref):
    """Read the actual target ref, independently of a PR's baseRefOid."""
    from urllib.parse import quote
    target = {"ref": ref, "sha": None}
    if not repo or not ref:
        return target
    result = subprocess.run(["gh", "api", f"repos/{repo}/git/ref/heads/{quote(ref, safe='')}"],
                            capture_output=True, text=True)
    try:
        data = json.loads(result.stdout)
        if (result.returncode == 0 and data["ref"] == "refs/heads/" + ref
                and data["object"]["type"] == "commit"
                and re.fullmatch(r"[0-9a-f]{40}", data["object"]["sha"])):
            target["sha"] = data["object"]["sha"]
    except (ValueError, KeyError, TypeError):
        pass
    return target


def assessment_current(assessment, head, base, evidence_inputs):
    """Exact match of saved and collected inputs, for offline rendering of records nobody classified."""
    validate_assessment(assessment)
    target = evidence_inputs.get("target") or {}
    return (assessment["head"] == head and assessment["base"] == base
            and bool(re.fullmatch(r"[0-9a-f]{40}", target.get("sha") or ""))
            and assessment["evidence_inputs"] == evidence_inputs)


def marker_current(assessment, head):
    """A request disposition holds for its request event at the assessed head.

    Deliberately narrower than the assessment's freshness. Discussion, requirement,
    policy and target-branch movement can make the recommendation stale, not the handoff.
    """
    return bool(assessment and head) and assessment.get("head") == head


def check_origin(item, rid, history):
    earlier = [a for a in history if a["number"] == item["number"] and a["assessed_at"] == item["assessed_at"]]
    proof = item.get("carried")
    if not proof:
        if item.get("round", rid) != rid or (earlier and earlier[0]["round"] != rid):
            raise ValueError("assessment copied from another round; run reapprove.py --carry or review again")
        return
    origin = proof.get("origin") or {}
    if (not any(a["round"] == origin.get("round") and a["head"] == origin.get("head") and not a.get("carried")
                for a in earlier) or not any(a["head"] == proof["from_head"] for a in earlier)
            or any(a["round"] != rid and a.get("carried") == proof for a in earlier)
            or coverage_status({**item, "round": rid}, rid, item["head"]) != "revalidated"):
        raise ValueError("missing original assessment or current revalidation; run reapprove.py --carry or review again")


def round_assessments(history, rid):
    """Keep legacy copies readable as history without crediting them as work in a later round."""
    latest = {a["number"]: a for a in history if rid and a.get("round") == rid}
    for number, item in list(latest.items()):
        try:
            check_origin(item, rid, history)
        except ValueError:
            del latest[number]
    return latest


def record_assessment(rid, assessment, repo=None):
    validate_assessment(assessment)
    _append("assessments", {**assessment, "round": rid, "recorded_at": _now()}, repo)


def assessment_history(repo=None):
    return _read("assessments", repo)


def assessments(repo=None):
    return {a["number"]: a for a in assessment_history(repo)}


def decision_key(number, decision):
    """What an owner's answer names: a `subject` shared across PRs (one ADR gating three PRs),
    otherwise this PR's own decision id."""
    return decision.get("subject") or f'{number}/{decision["id"]}'


def waiting(items, me=None):
    """Open owner and evidence decisions across PRs, one entry per key, in the order first seen.
    A rejected decision still blocks but was answered, so it is not asked again. A decision whose
    `owner_login` names someone other than `me` is marked `mine: False`: it waits on someone else."""
    groups = {}
    for item in items:
        for decision in unresolved(item):
            if decision["kind"] not in OWNED or decision.get("rejected"):
                continue
            key = decision_key(item["number"], decision)
            group = groups.setdefault(key, {"key": key, "prs": [], "kind": decision["kind"], "owner": decision["owner"],
                                            "question": decision["summary"], "criterion": decision["criterion"],
                                            "recommend": decision.get("recommend"), "unblock": decision["unblock"],
                                            "mine": decision.get("owner_login") in (None, me)})
            if item["number"] not in group["prs"]:
                group["prs"].append(item["number"])
    return list(groups.values())


def waiting_lines(groups):
    """The batch to ask in one message: one line per decision, then its answer forms."""
    lines = []
    for g in groups:
        prs = ", ".join(f"#{n}" for n in g["prs"])
        lines.append(f'{g["key"]} · {prs} · {g["owner"]}: {g["question"]} ({g["criterion"]})')
        lines.append(f'    Recommended: {g["recommend"] + " · " if g["recommend"] else ""}{g["unblock"]}')
        lines.append(f'    Answer the review:{g["key"]} card by ID and letter or reply "accept {g["key"]}", "waive {g["key"]}", '
                     f'"rescope {g["key"]} to <follow-up>" or "reject {g["key"]}"')
    return lines


def publication_blocker():
    try:
        root = decisions.repository()
        if root is None:
            return None
        path = decisions.default_path(root)
        shared = decisions.load(path)
        if shared["entries"]:
            status = decisions.publication_status(shared, path)
            if not status["ready"]:
                return f'decision-needed: {status["action"]} ({status["path"]})'
    except (decisions.Refusal, OSError, ValueError) as error:
        return f"decision-needed: {error}"


def owner_answer(ident, key, answer, scope):
    path = decisions.default_path(os.getcwd())
    entry = decisions.find(decisions.load(path), ident, path)
    if decisions.has_conflict(path, entry):
        raise ValueError(f"{ident} has conflicting owner answers; reconcile prior writes and supersede it")
    if decisions.claimed(entry):
        raise ValueError(decisions.unconfirmed(entry["id"]))
    if (decisions.in_force(entry) != "ruling" or not decisions.delivered(entry)
            or not entry["ruling"] or not (entry["ruling"]["where"] or "").strip()):
        raise ValueError(f"{ident} must be a current, shown and answered ask with the owner's message in decision-needed")
    if [b for b in entry["blocks"] if b.startswith("review:")] != [f"review:{key}"]:
        raise ValueError(f"{ident} must name exactly one review gate with --block review:{key}")
    # A letter refers to the option the owner saw, not the recommendation or a fixed option order.
    reply = entry["ruling"]["text"].strip()
    choice = re.fullmatch(rf'{entry["id"]}\s*([a-z])', reply, re.IGNORECASE | re.ASCII)
    expected = f"{answer} {key}"
    option = answer
    if answer == "rescope":
        if not scope or not scope.strip():
            raise ValueError("rescope needs --scope naming what moves to the follow-up")
        expected += f" to {scope}"
        option += f" to {scope}"
    elif scope:
        raise ValueError("only rescope takes --scope; other answers apply to the saved criterion and head")
    if choice:
        index = ord(choice[1].lower()) - ord("a")
        selected = entry["options"][index] if index < len(entry["options"]) else ""
        action, _, effect = selected.partition(": ")
        if action != option or not effect.strip():
            raise ValueError(f"{ident}: owner's selected option does not match {option!r}")
    elif reply != expected:
        raise ValueError(f"{ident}: owner's ruling does not match {expected!r}; see `ledger.py waiting` for answer forms")
    return entry


def decide(key, answer, instruction, scope=None, actor=None, repo=None, bundle=None, entry=None):
    """Record an owner's answer on every saved assessment carrying the decision `key`, as a new record.

    accept, waive and rescope add a waiver whose source is the owner's words; reject records the answer
    and leaves the decision blocking. A code or reviewer-incomplete decision refuses every answer, and
    nothing is recorded. With `bundle`, the round's assessments file, its matching entries are replaced
    too, so the write helpers see the answer; each must first equal the saved record. Returns
    [(number, unresolved decisions)] for every PR the key matched."""
    if answer not in ANSWERS:
        raise ValueError("answer is one of " + ", ".join(ANSWERS))
    if not instruction:
        raise ValueError("the owner's ruling is empty")
    if answer == "rescope" and not scope:
        raise ValueError("rescope needs --scope naming what moves to the follow-up")
    decision_id = entry["id"] if entry else None
    at, touched, changed = _now(), [], []
    for number, saved in sorted(assessments(repo).items()):
        if not any(decision_key(number, d) == key for d in saved["decisions"]):
            continue
        item = json.loads(json.dumps({k: v for k, v in saved.items() if k not in ("round", "recorded_at")}))
        fresh = False
        for d in item["decisions"]:
            if decision_key(number, d) != key:
                continue
            if d["kind"] not in OWNED:
                raise ValueError(f'#{number} {d["id"]} is a {d["kind"]} decision; an owner answer cannot settle it. '
                                 "Nothing recorded")
            field = "rejected" if answer == "reject" else "waiver"
            previous = d.get(field)
            if previous and previous.get("decision_id") == decision_id and previous.get("answer", "reject") == answer:
                continue
            fresh = True
            d.pop("waiver", None)
            d.pop("rejected", None)
            d[field] = {"actor": actor or d["owner"], "source": instruction, "at": at}
            if entry:
                d[field].update(decision_id=decision_id, where=entry["ruling"]["where"], ruled_at=entry["ruling"]["at"])
            if field == "waiver":
                d[field].update(answer=answer, criterion=d["criterion"],
                                scope=scope or f'{answer} {key} on #{number} at {item["head"]}')
        validate_assessment(item)
        touched.append(item)
        if fresh:
            changed.append((saved, item))
    if not touched:
        raise ValueError(f"no saved assessment carries decision {key}; `ledger.py waiting` lists the open ones")
    if bundle is not None:
        entries = {a.get("number"): a for a in bundle.get("assessments", [])}
        for saved, item in changed:
            if item["number"] in entries and entries[item["number"]] != {
                    k: v for k, v in saved.items() if k not in ("round", "recorded_at")}:
                raise ValueError(f'#{item["number"]} in the assessments file differs from its saved record; '
                                 "run `ledger.py record` with it first. Nothing recorded")
    for saved, item in changed:
        record_assessment(saved["round"], item, repo)
    if bundle is not None:
        answered = {item["number"]: item for _, item in changed}
        bundle["assessments"] = [answered.get(a.get("number"), a) for a in bundle.get("assessments", [])]
    return [(item["number"], unresolved(item)) for item in touched]


def handled_requests(repo=None):
    """Last handled event per PR/target, retaining its original evidence identity."""
    latest = {}
    for assessment in assessment_history(repo):
        for marker in assessment.get("request_events", []):
            latest[(assessment["number"], marker["target"])] = {
                **marker, **{k: assessment[k] for k in ("number", "head", "base", "evidence_inputs", "assessed_at")}}
    return list(latest.values())


# The work level the user picked caps the writes. Approval is a separate yes/no at
# every level above assess. The writes outside the level table are separate: each one
# is governed by a decision kind in review_config.KINDS (auto, ask or never), or, with
# no kind, needs its own one-PR grant. authority.py writes and extends the record.
LEVELS = {
    "assess": (),
    "review": ("comment", "request-changes"),
    "moderate": ("comment", "request-changes", "update-branch", "push-fix"),
    "major": ("comment", "request-changes", "update-branch", "push-fix", "delegate"),
}
SEPARATE = ("dismiss-bot", "dismiss-human", "enqueue", "enable-auto-merge", "sweep-auto-merge", "reapprove",
            "land-own-pr", "requeue")
# Writes that can make a PR merge, directly or by releasing an author's auto-merge.
LANDING = ("approve", *SEPARATE)
GOVERNED = {action: kind for kind, entry in KINDS.items() for action in entry["actions"]}


def standing_actions(level, approvals, policies):
    """The writes a level, approvals choice and policies allow on every scoped PR without asking."""
    actions = [*LEVELS[level], *(["approve"] if approvals and level != "assess" else [])]
    return actions + [action for kind, mode in policies.items() if mode == "auto" and supports(kind, level, approvals)
                      for action in KINDS[kind]["actions"]]


def possible_landing(actions, grants):
    return any(action in LANDING for action in [*actions, *(g["action"] for g in grants)])


def check_write_answer(repo, number, action, head):
    prefix = f"review:write:{repo}:{number}:{action}:"
    try:
        shared = decisions.load(decisions.default_path())
        for entry in shared["entries"]:
            if entry["supersededBy"] or entry["status"] == "withdrawn":
                continue
            for block in entry["blocks"]:
                if block.startswith(prefix):
                    if block != prefix + head:
                        raise ValueError(f'{entry["id"]}: write decision belongs to another head; refresh the ruling')
                    owner_answer(entry["id"], block.removeprefix("review:"), "accept", None)
    except decisions.Refusal as error:
        raise ValueError(f"cannot verify write decisions: {error}") from error


def check_authority(authority, repo, number, action, head=None):
    if os.path.exists(os.path.join(state_dir(repo), 'refresh-required')):
        raise ValueError('refresh the restored round before writing')
    if authority.get("version") != 2:
        raise ValueError("authority file predates decision policies; regenerate it with authority.py init")
    level, approvals, policies = authority.get("level"), authority.get("approvals"), authority.get("policies")
    if level not in LEVELS or type(approvals) is not bool or not isinstance(policies, dict) \
            or set(policies) != set(KINDS) or any(mode not in MODES for mode in policies.values()):
        raise ValueError("authority requires a work level, approvals and a mode for every decision kind; "
                         "regenerate it with authority.py init")
    grants = authority.get("grants", [])
    actions = standing_actions(level, approvals, policies)
    if authority.get("actions") != actions or authority.get("possible_landing") != possible_landing(actions, grants):
        raise ValueError("authority actions do not follow from its level and policies; it was edited by hand. "
                         "Regenerate it with authority.py init, and add one-PR writes with authority.py grant")
    if authority.get("repository") != repo or number not in authority.get("prs", []) or not authority.get("instruction"):
        raise ValueError("out-of-scope authority: record instruction, repository and exact PRs")
    if head:
        check_write_answer(repo, number, action, head)
    if action in (*LANDING, "update-branch", "push-fix", "delegate"):
        from merge_hold import active
        try:
            held = active(repo, number)
        except (OSError, ValueError) as error:
            raise ValueError(f"cannot verify merge hold: {error}") from error
        if held:
            raise ValueError(f"merge hold on #{number} blocks {action}; continue reviewing")
    kind = GOVERNED.get(action)
    if kind and policies[kind] == "never":
        raise ValueError(f"{action} on #{number} is refused: the {kind} policy is never")
    if action in actions:
        return
    if action not in SEPARATE:
        raise ValueError(f"{action} is outside the {level} level" + (" without approvals" if action == "approve" else "")
                         + "; ask before raising the level")
    if any(g.get("pr") == number and g.get("action") == action for g in grants):
        return
    ask = f'the {kind} policy is ask. Ask: "{KINDS[kind]["question"]}"' if kind else "it needs its own instruction"
    raise ValueError(f"{action} on #{number} is held: {ask} After a yes, record it with "
                     f'authority.py grant <authority.json> --pr {number} --action {action} --instruction "<their words>"')


def current_assessment(bundle, repo, number, live, conflict_ok=False):
    """The PR's one saved assessment and its freshness verdict; raises when the verdict is Stale.
    `conflict_ok` is for review writes only; see freshness.classify."""
    from freshness import Stale, classify
    if bundle.get("repository") != repo:
        raise ValueError("assessment belongs to a different repository")
    matches = [a for a in bundle.get("assessments", []) if a.get("number") == number]
    if len(matches) != 1:
        raise ValueError("one current assessment required for this PR")
    assessment = matches[0]
    validate_assessment(assessment)
    discussed = assessment["evidence_inputs"]["forge"] != live.get("forge")
    verdict = classify(assessment, live, policy=review_config(".", bundle.get("review_config"))["revision"],
                       repo=repo, number=number, writes=writes(repo) if discussed else [],
                       conflict_ok=conflict_ok)
    if isinstance(verdict, Stale):
        raise ValueError(verdict.message())
    return assessment, verdict


def require_resolved(assessment, config=None):
    import risk_proof
    blockers = unresolved(assessment)
    if blockers:
        raise ValueError("unresolved decisions: " + "; ".join(f'{d["owner"]}: {d["unblock"]}' for d in blockers))
    gaps = use_check.gaps(assessment)
    if gaps:
        raise ValueError("; ".join(gaps))
    if "independent" in risk_proof.require(assessment, review_config(".", config)):
        if not independent_clearance(assessment):
            raise ValueError("need a clean independent review and receipt on this head and base")


def independent_clearance(assessment):
    proof = assessment.get("independent_review")
    author = assessment.get("implementer")
    return (isinstance(proof, dict) and all(isinstance(s, str) and s.strip() for s in
            (author, proof.get("reviewer"), proof.get("source")))
            and author.strip().casefold() != proof["reviewer"].strip().casefold()
            and proof.get("head") == assessment["head"] and proof.get("base") == assessment["base"]
            and proof.get("verdict") == "pass" and proof.get("findings") == [])


def check_clearance(bundle, repo, number, live):
    """Fresh or Benign verdict for a current assessment with no unresolved decisions; raises otherwise."""
    assessment, verdict = current_assessment(bundle, repo, number, live)
    require_resolved(assessment, bundle.get("review_config"))
    return verdict


def _now(timespec="microseconds"):
    return datetime.now(timezone.utc).isoformat(timespec=timespec).replace("+00:00", "Z")


def instant(value):
    """Sort old whole-second Z stamps alongside fractional and offset ISO timestamps."""
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else datetime.min.replace(tzinfo=timezone.utc)


def me():
    """The login behind `gh`; None when it cannot be read."""
    try:
        r = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True)
    except OSError:
        return None
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def gh_said(stderr=""):
    """The `gh` a helper ran and the first line of its error. A helper can run a different `gh` than
    the shell does, or run without the shell's token, so `gh auth status` passing there proves nothing here."""
    path = shutil.which("gh")
    if not path:
        return "no `gh` on PATH"
    lines = (stderr or "").strip().splitlines()
    return f"{path} said: {lines[0]}" if lines else f"{path} failed without an error message"


_repo_error = ""


def repo_slug():
    global _repo_error
    try:
        r = subprocess.run(["gh", "repo", "view", "--json", "nameWithOwner",
                            "-q", ".nameWithOwner"], capture_output=True, text=True)
    except OSError as error:
        _repo_error = str(error)
        return ""
    _repo_error = r.stderr
    return r.stdout.strip() if r.returncode == 0 else ""


def no_repo():
    return (f"could not determine the repo: {gh_said(_repo_error)}. If `gh auth status` passes in your shell, "
            "this process runs a different `gh` or lacks its token")


def state_dir(repo=None):
    repo = repo or repo_slug()
    if not repo:
        raise SystemExit(no_repo())
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    d = os.path.join(base, "pr-review-round", repo.replace("/", "__"))
    os.makedirs(d, exist_ok=True)
    return d


def _path(name, repo=None):
    return os.path.join(state_dir(repo), f"{name}.jsonl")


def _read(name, repo=None):
    p = _path(name, repo)
    if not os.path.exists(p):
        return []
    out = []
    with open(p) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # a torn line must not take down the round
    return out


def _append(name, rec, repo=None):
    with open(_path(name, repo), "a") as f:
        f.write(json.dumps(rec, separators=(",", ":")) + "\n")


# ---------------------------------------------------------------- writes

def record_write(repo, number, action, head, url=None, accepted=None, conditions=None):
    """One accepted write by a helper. Never a proposed action or a failed request.
    `accepted` is a Benign freshness record: the moved inputs the write went ahead on, and why.
    `conditions` is what an own-PR landing observed for each condition it went ahead on."""
    _append("writes", {"number": number, "action": action, "head": head, "url": url, "at": _now("seconds"),
                       **({"accepted": accepted} if accepted else {}),
                       **({"conditions": conditions} if conditions else {})}, repo)


def writes(repo=None):
    return _read("writes", repo)


# ---------------------------------------------------------------- rounds

def round_start(base, repo=None):
    """Stamp the start of a round and return its id. The id is what findings
    are tagged with, so `--since` can be the round itself rather than a
    guessed clock window."""
    rid = _now()
    used = {r["round"] for r in _read("rounds", repo)}
    while rid in used:
        rid = (instant(rid) + timedelta(microseconds=1)).isoformat().replace("+00:00", "Z")
    _append("rounds", {"round": rid, "base": base, "started_at": rid,
                       "ended_at": None, "prs": []}, repo)
    return rid


def round_known(rid, repo=None):
    return any(r.get("round") == rid for r in _read("rounds", repo))


def open_round(base=None, repo=None):
    """The most recent round that was started and never closed."""
    pending = [r for r in _read("rounds", repo)
               if not r.get("ended_at") and (base is None or r.get("base") == base)]
    return sorted(pending, key=lambda r: instant(r.get("started_at")))[-1] if pending else None


def round_blockers(reconciliation):
    """Every reason the collected records cannot close a round, one line per PR and cause."""
    blockers = []
    for row in reconciliation:
        state = row.get("handoffs", {})
        if state.get("coverage") != "complete":
            blockers.append(f'PR #{row["number"]}: request coverage unknown '
                            f'({", ".join(state.get("gaps") or ["not collected"])})')
        if state.get("unhandled") != 0:
            waiting = [f'{r["event_id"]} -> {r["target"]}' for r in state.get("requests", [])
                       if r.get("disposition") == "unhandled"]
            blockers.append(f'PR #{row["number"]}: {state.get("unhandled", "unknown")} unhandled request(s)'
                            + (f' ({"; ".join(waiting)})' if waiting else ""))
    return blockers


def keep_relations(items, rid, history):
    """Rebuilding the round's assessments file drops relations `relate` wrote into it. Carry each relation an
    earlier record in this round made at the same head onto the new entry, unless the entry already relates
    to that PR. Returns (items, number kept)."""
    earlier = {}
    for a in history:
        if a.get("round") == rid:
            earlier[(a["number"], a["head"])] = a.get("relations", [])
    kept, out = 0, []
    for item in items:
        have = {r["pr"] for r in item.get("relations", [])}
        extra = [r for r in earlier.get((item["number"], item["head"]), []) if r["pr"] not in have]
        kept += len(extra)
        out.append({**item, "relations": item.get("relations", []) + extra} if extra else item)
    return out, kept


def relation_blockers(pairs, recorded, scope=None):
    """Each related pair with a PR in the round's scope needs a relation on either PR's assessment from this
    round. A pair of two PRs that both joined after the scope was saved is outside the round."""
    if scope is not None:
        pairs = [pair for pair in pairs if set(scope) & set(pair["prs"])]
    latest = {a["number"]: a for a in recorded}
    judged = lambda n, other: any(r["pr"] == other for r in (latest.get(n) or {}).get("relations", []))
    return [f'PRs #{a} and #{b}: related ({", ".join(pair["files"][:3] + pair["mentions"]) or "named"}) '
            f"but neither assessment records a relation to the other"
            for pair in pairs for a, b in [pair["prs"]] if not (judged(a, b) or judged(b, a))]


def round_end(rid, prs, repo=None, *, reconciliation):
    """Close only a fully accounted round; incomplete reviews stay explicit."""
    if len(reconciliation) != len(prs) or {r["number"] for r in reconciliation} != set(prs):
        raise ValueError("reconcile every scoped PR before closing the round")
    blockers = round_blockers(reconciliation)
    for name in os.listdir(state_dir(repo)):
        match = re.fullmatch(r"pending-(review|land|branch)-(\d+)(?:-[a-f0-9]{40})?\.json", name)
        if match and int(match[2]) in prs:
            blockers.append(f"PR #{match[2]}: reconcile pending {match[1]} before closing")
    if blockers:
        raise ValueError(blockers[0] + "; round remains unfinished")
    rounds = _read("rounds", repo)
    for r in rounds:
        if r.get("round") == rid:
            r["ended_at"] = _now()
            r["prs"] = prs
    with open(_path("rounds", repo), "w") as f:
        for r in rounds:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
    from round_snapshot import close
    close(repo, rid)


def last_round(base=None, repo=None):
    """The most recent completed round. Its `ended_at` is the honest lower
    bound for "what merged during this round" -- a fixed clock window catches
    PRs that landed before the round opened."""
    done = [r for r in _read("rounds", repo)
            if r.get("ended_at") and (base is None or r.get("base") == base)]
    return sorted(done, key=lambda r: instant(r["ended_at"]))[-1] if done else None


# -------------------------------------------------------------- findings

def record(rid, findings, repo=None):
    """findings: list of dicts with at least {pr, head, summary, status}.
    Optional: file, line, tier, severity, unblock."""
    n = 0
    for f in findings:
        if f.get("status") not in STATUSES:
            raise SystemExit(f"bad status {f.get('status')!r}; use one of {STATUSES}")
        rec = {"round": rid, "recorded_at": _now()}
        rec.update(f)
        _append("findings", rec, repo)
        n += 1
    return n


def open_findings(repo=None):
    """Latest status per (pr, file, line, summary), keeping only `open`.
    This is what step 3 checks at head first."""
    latest = {}
    for f in _read("findings", repo):
        key = (f.get("pr"), f.get("file"), f.get("line"), f.get("summary"))
        latest[key] = f
    out = {}
    for f in latest.values():
        if f.get("status") == "open":
            out.setdefault(f["pr"], []).append(f)
    return out


def heads(repo=None, before=None):
    """Head SHA each PR carried the last time it was reviewed. With `before`, only what was
    recorded earlier than that time: a round's own records are not an earlier look."""
    earlier = lambda record: before is None or instant(record.get("recorded_at")) < instant(before)
    out = {}
    for f in _read("findings", repo):
        if f.get("pr") and f.get("head") and earlier(f):
            out[f["pr"]] = f["head"]
    for assessment in assessment_history(repo):
        if earlier(assessment):
            out[assessment["number"]] = assessment["head"]
    return out


def precision(repo=None):
    """Per-tier counts of resolved findings. A tier with a high overstated rate
    is being reviewed at the wrong depth -- that is the risk table's problem,
    not the author's."""
    agg = {}
    for f in _read("findings", repo):
        st = f.get("status")
        if st in ("open", "withdrawn"):
            continue
        t = agg.setdefault(f.get("tier") or "?", {s: 0 for s in STATUSES})
        t[st] += 1
    return agg


# ------------------------------------------------------------------ cli

def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd = sys.argv[1]

    if cmd == "start":
        if len(sys.argv) != 3:
            sys.exit("usage: ledger.py start <base>")
        pending = open_round(sys.argv[2])
        if pending:
            print(f'note: round {pending["round"]} on {sys.argv[2]} was started and never closed', file=sys.stderr)
        print(round_start(sys.argv[2]))
        return

    if cmd == "record":
        if len(sys.argv) != 4:
            sys.exit("usage: ledger.py record <round-id> <assessments.json>")
        rid, repo = sys.argv[2], repo_slug()
        if not repo:
            sys.exit(no_repo())
        try:
            with open(sys.argv[3]) as f:
                bundle = json.load(f)
        except (OSError, ValueError) as error:
            sys.exit(f"could not read the assessments: {error}")
        if (not isinstance(bundle, dict) or bundle.get("repository") != repo
                or not isinstance(bundle.get("assessments"), list)):
            sys.exit(f'expected {{"repository": "{repo}", "assessments": [...]}}; nothing recorded')
        if not round_known(rid, repo):
            sys.exit(f"unknown round {rid!r}; run `ledger.py start <base>` and pass the id it prints. Nothing recorded")
        ended = next((r.get("ended_at") for r in _read("rounds", repo) if r.get("round") == rid), None)
        if ended:
            sys.exit(f"round {rid} closed at {ended}; run `ledger.py start <base>` and record into the round it "
                     "prints. Nothing recorded")
        try:
            enabled = list(review_config(os.getcwd(), bundle.get("review_config"))["references"])
        except (ValueError, OSError) as error:
            sys.exit(f"review configuration error: {error}; nothing recorded")
        # Validate every assessment before writing any, so a bad one records nothing.
        history = assessment_history(repo)
        for item in bundle["assessments"]:
            try:
                validate_assessment(item)
                check_origin(item, rid, history)
                gaps = reference_gaps(item, enabled)
                if any(d["kind"] == "ready" for d in item["decisions"]):
                    gaps += use_check.gaps(item)
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                number = item.get("number") if isinstance(item, dict) else "?"
                sys.exit(f"PR #{number}: {error}; nothing recorded")
            if gaps:
                sys.exit(f'PR #{item["number"]}: ' + "; ".join(gaps) + "; nothing recorded")
        bundle["assessments"], kept = keep_relations(bundle["assessments"], rid, history)
        for item in bundle["assessments"]:
            record_assessment(rid, item, repo)
        if kept:
            with open(sys.argv[3], "w") as f:
                json.dump(bundle, f, indent=2)
        print(f'recorded {len(bundle["assessments"])} assessment(s) in round {rid}'
              + (f"; kept {kept} relation(s) recorded earlier this round and wrote them back to {sys.argv[3]}"
                 if kept else ""))
        return

    if cmd in ("waiting", "decide"):
        import argparse
        parser = argparse.ArgumentParser(prog=f"ledger.py {cmd}")
        if cmd == "decide":
            parser.add_argument("key", help='the decision\'s subject, such as "adr:183", or "<pr>/<decision id>"')
            parser.add_argument("--answer", required=True, choices=ANSWERS)
            parser.add_argument("--decision-id", required=True, help="answered decision-needed ask, e.g. D12")
            parser.add_argument("--scope", help="follow-up named in the owner's rescope reply")
            parser.add_argument("--actor", help="who answered; defaults to each decision's owner")
        parser.add_argument("--assessments", help="the round's assessments file; decide updates it in place")
        args = parser.parse_args(sys.argv[2:])
        repo = repo_slug()
        if not repo:
            sys.exit(no_repo())
        bundle = None
        if args.assessments:
            try:
                with open(args.assessments) as f:
                    bundle = json.load(f)
            except (OSError, ValueError) as error:
                sys.exit(f"could not read the assessments: {error}")
            if not isinstance(bundle, dict) or bundle.get("repository") != repo:
                sys.exit(f'expected {{"repository": "{repo}", "assessments": [...]}}')
        if cmd == "waiting":
            blocker = publication_blocker()
            if blocker:
                sys.exit(blocker)
            groups = waiting(bundle["assessments"] if bundle else assessments(repo).values(), me())
            mine, others = [g for g in groups if g["mine"]], [g for g in groups if not g["mine"]]
            print(f"Waiting on you: {len(mine)} decision(s)" if mine else "Waiting on you: nothing")
            for line in waiting_lines(mine):
                print("  " + line)
            if others:
                print(f"Waiting on someone else: {len(others)} decision(s); the round does not ask you these")
                for g in others:
                    print(f'  {g["key"]} · ' + ", ".join(f"#{n}" for n in g["prs"]) + f' · {g["owner"]}: {g["question"]}')
            return
        try:
            entry = owner_answer(args.decision_id, args.key, args.answer, args.scope)
            instruction = entry["ruling"]["text"]
            results = decide(args.key, args.answer, instruction, args.scope, args.actor, repo, bundle, entry)
        except (decisions.Refusal, OSError, ValueError) as error:
            sys.exit(str(error))
        if bundle is not None:
            with open(args.assessments, "w") as f:
                json.dump(bundle, f, indent=2)
        print(f'{args.key}: {args.answer}, from {entry["id"]} "{instruction}"')
        saved = assessments(repo)  # the head each answer applies to; decide does not read the live head
        for number, blockers in results:
            print(f"  #{number} " + ("still blocked: " + "; ".join(
                f'{d["owner"]}: {d["unblock"]} ({decision_key(number, d)}'
                + (", rejected" if d.get("rejected") else "") + ")" for d in blockers) if blockers
                                    else f'clear at {saved[number]["head"][:9]}: nothing unresolved in its saved '
                                         "assessment of that head; if the PR's head has moved, review or carry it "
                                         "first, otherwise, with approvals on, approve it with review_write.py approve"))
        return

    if cmd == "relate":
        import argparse
        parser = argparse.ArgumentParser(prog="ledger.py relate")
        parser.add_argument("pr", type=int)
        parser.add_argument("kind", choices=list(RELATIONS))
        parser.add_argument("other", type=int)
        parser.add_argument("--evidence", required=True)
        parser.add_argument("--assessments", required=True)
        args = parser.parse_args(sys.argv[2:])
        try:
            with open(args.assessments) as f:
                bundle = json.load(f)
            item = next(a for a in bundle["assessments"] if a["number"] == args.pr)
        except (OSError, ValueError, KeyError, TypeError, StopIteration):
            sys.exit(f"no assessment for #{args.pr} in {args.assessments}; assess it first. Nothing written")
        updated = {**item, "relations": [r for r in item.get("relations", []) if r.get("pr") != args.other]
                   + [{"pr": args.other, "kind": args.kind, "evidence": args.evidence}]}
        try:
            validate_assessment(updated)
        except ValueError as error:
            sys.exit(f"#{args.pr}: {error}. Nothing written")
        bundle["assessments"] = [updated if a is item else a for a in bundle["assessments"]]
        with open(args.assessments, "w") as f:
            json.dump(bundle, f, indent=2)
        print(f'#{args.pr} {RELATIONS[args.kind].lower()} #{args.other}')
        return

    if cmd == "end":
        rid, rest = (sys.argv[2] if len(sys.argv) > 2 else None), sys.argv[3:]
        options = dict(zip(rest[::2], rest[1::2]))
        if not rid or len(rest) != 4 or set(options) != {"--scope", "--report"}:
            sys.exit("usage: ledger.py end <round-id> --scope <scope.json> --report <round.json>")
        repo = repo_slug()
        if not repo:
            sys.exit(no_repo())
        try:
            with open(options["--scope"]) as f:
                scope = json.load(f)
            with open(options["--report"]) as f:
                report = json.load(f)
        except (OSError, ValueError) as error:
            sys.exit(f"could not read the scope or report: {error}")
        if (not isinstance(scope, list) or any(type(n) is not int for n in scope) or not isinstance(report, list)
                or any(not isinstance(r, dict) or r.get("repository") != repo for r in report)):
            sys.exit(f"expected a JSON list of PR numbers and round_report.py output for {repo}; round remains unfinished")
        if not round_known(rid, repo):
            sys.exit(f"unknown round {rid!r}; run `ledger.py rounds` for the ids on file")
        rows = {r.get("number"): r for r in report}
        blockers = [f"PR #{n}: not in the report; run round_report.py again with --scope" for n in scope if n not in rows]
        blockers += round_blockers([rows[n] for n in scope if n in rows])
        history = assessment_history(repo)
        blockers += reference_blockers([rows[n] for n in scope if n in rows], history, rid)
        from related import related_path
        try:
            pairs = json.loads(related_path(options["--scope"]).read_text())
        except (OSError, ValueError):
            blockers.append(f'related pairs unknown: {related_path(options["--scope"])} unreadable; '
                            "run queue.py <base> --scope <scope.json> again")
        else:
            blockers += relation_blockers(pairs, [a for a in history if a.get("round") == rid],
                                         scope)
        blocker = publication_blocker()
        if blocker:
            blockers.append(blocker)
        if not blockers:
            try:
                round_end(rid, scope, repo, reconciliation=[rows[n] for n in scope])
            except ValueError as error:
                blockers.append(str(error))
        if blockers:
            print(f"round {rid} remains unfinished: {len(blockers)} blocker(s)")
            for blocker in blockers:
                print("  " + blocker)
            sys.exit(1)
        print(f"round {rid} closed with {len(scope)} PR(s)")
        return

    if cmd == "open":
        o = open_findings()
        if not o:
            print("no open findings carried forward -- this is a first round, or "
                  "every prior finding was resolved")
            return
        print("Open findings from previous rounds. Verify each at the CURRENT head")
        print("before re-stating it; a finding is not live because it is recorded.\n")
        for pr in sorted(o):
            print(f"#{pr}")
            for f in o[pr]:
                loc = f.get("file") or ""
                if loc and f.get("line"):
                    loc += f":{f['line']}"
                print(f"   [{f.get('tier','?')}/{f.get('severity','?')}] {f.get('summary','')}")
                if loc:
                    print(f"      at {loc} (as of {f.get('head','?')[:9]})")
                if f.get("unblock"):
                    print(f"      unblock: {f['unblock']}")
        return

    if cmd == "heads":
        h = heads()
        if not h:
            print("no recorded heads yet")
            return
        print("Head SHA per PR at its last review. Matching head/base permits code reuse;")
        print("refresh discussion, issue evidence and accepted decisions before reusing a verdict.\n")
        for pr in sorted(h):
            print(f"  #{pr:<7} {h[pr]}")
        return

    if cmd == "precision":
        agg = precision()
        if not agg:
            print("no resolved findings yet -- precision needs a few rounds of "
                  "outcomes before it means anything")
            return
        print(f'{"TIER":<8}{"FIXED":<8}{"OVERSTATED":<12}{"PRE-EXIST":<11}RATE')
        for t in sorted(agg):
            c = agg[t]
            tot = sum(c.values())
            rate = f"{100 * c['overstated'] / tot:.0f}% overstated" if tot else "-"
            print(f'{t:<8}{c["fixed"]:<8}{c["overstated"]:<12}'
                  f'{c["pre-existing"]:<11}{rate}')
        print("\nA tier running consistently overstated is being reviewed at the")
        print("wrong depth. Adjust the risk table, not the authors.")
        return

    if cmd == "rounds":
        rs = sorted(_read("rounds"), key=lambda r: instant(r.get("started_at")), reverse=True)
        if not rs:
            print("no rounds recorded yet")
            return
        for r in rs[:20]:
            end = r.get("ended_at") or "(unfinished)"
            print(f'  {r.get("started_at")}  ->  {end:<22} base={r.get("base")} '
                  f'prs={len(r.get("prs") or [])}')
        return

    if cmd == "where":
        print(state_dir())
        return

    sys.exit(f"unknown command {cmd!r}\n\n{__doc__}")


if __name__ == "__main__":
    main()
