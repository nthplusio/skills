"""Immutable reports, append-only dispositions and the work they imply now."""

from datetime import datetime
import json
from pathlib import Path
import re

from persistence import Refusal


PROPOSAL = ("id", "question", "holds", "why")  # what a handoff says of a decision it proposes


class Invalid(ValueError):
    pass


def text(value):
    return isinstance(value, str) and bool(value.strip())


def exact(result):
    if not isinstance(result, dict):
        return False
    if result.get("kind") == "revision":
        return (text(result.get("of")) and text(result.get("ref"))
                and bool(re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", result["ref"])))
    if result.get("kind") == "receipt":
        if not text(result.get("source")) or not text(result.get("observedAt")):
            return False
        try:
            return datetime.fromisoformat(result["observedAt"].replace("Z", "+00:00")).tzinfo is not None
        except ValueError:
            return False
    return (result.get("kind") == "file" and text(result.get("path")) and Path(result["path"]).is_absolute()
            and text(result.get("digest")) and bool(re.fullmatch(r"[a-f0-9]{64}", result["digest"])))


def parse(raw, *, check=None, failed=False):
    try:
        reports = json.loads(raw)
    except ValueError as err:
        raise Invalid(f"Findings: expected a JSON array ({err})")
    if not isinstance(reports, list):
        raise Invalid("Findings: expected a JSON array")
    seen = set()
    for item in reports:
        if not isinstance(item, dict) or not all(text(item.get(k)) for k in ("id", "claim", "evidence", "role")):
            raise Invalid("each finding needs id, claim, evidence and responsible role")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", item["id"]) or item["id"] in seen:
            raise Invalid("give each finding a distinct stable local id (letters, numbers, dot, dash, underscore)")
        seen.add(item["id"])
        if item.get("severity") not in ("defect", "advisory"):
            raise Invalid("finding severity must be defect or advisory")
        if check:
            item.setdefault("result", check["result"])
            item.setdefault("criteria", list(check["criteria"]))
        if not exact(item.get("result")):
            raise Invalid("a finding needs an exact result: file path and digest, revision of a scope or dated receipt")
        if item["severity"] == "advisory":
            item.setdefault("criteria", [])  # advice may concern none of them
        elif not item.get("criteria"):
            raise Invalid("a defect needs affected criteria")
        for field in ("criteria", "tasks"):
            values = item.get(field, [])
            if not isinstance(values, list) or not all(map(text, values)):
                raise Invalid(f"finding {field} must be a list of IDs")
        if check and (item["result"] != check["result"] or not set(item["criteria"]) <= check["criteria"].keys()):
            raise Invalid("a check's findings must name its exact result and criteria")
        if "recurs" in item and not text(item["recurs"]):
            raise Invalid("recurs must name an earlier finding")
        if "guarantee" in item and not text(item["guarantee"]):
            raise Invalid("guarantee must name the invariant the defect breaks")
    if failed and not any(r["severity"] == "defect" for r in reports):
        raise Invalid("a failed verification needs a structured defect under Findings:")
    return reports


def handoff(body, failed):
    lines = re.findall(r"^Findings:[ \t]*(.*)$", body, re.M)
    if len(lines) != 1:
        raise Invalid("include exactly one Findings: JSON array line; use Findings: [] for no reports")
    return parse(lines[0], failed=failed)


def proposals(body):
    """The decisions a handoff proposes on its optional `Decisions:` line. Text after the label that is not JSON is
    prose for the lead to read, as in handoffs written before the line had a format."""
    lines = re.findall(r"^(?:[-*] )?Decisions:\s*([\[{].*)$", body, re.M)
    if not lines:
        return []
    if len(lines) > 1:
        raise Invalid("include at most one Decisions: JSON array line")
    try:
        found = json.loads(lines[0])
    except ValueError as err:
        raise Invalid(f"Decisions: expected a JSON array on one line ({err})")
    if not isinstance(found, list):
        raise Invalid("Decisions: expected a JSON array")
    for item in found:
        if not isinstance(item, dict) or not all(text(item.get(k)) for k in PROPOSAL):
            raise Invalid(f"each proposed decision needs {', '.join(PROPOSAL)}")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", item["id"]):
            raise Invalid("a proposed decision's id takes letters, numbers, dot, dash and underscore")
    if len({item["id"] for item in found}) < len(found):
        raise Invalid("give each proposed decision a distinct id")
    return [{key: item[key].strip() for key in PROPOSAL} for item in found]


def attempts(run):
    for name, row in run.rows.items():
        for entry in row["history"]:
            if entry.get("handoffPath"):
                yield f"{name}@{entry['attempt']}", row, entry


def pending(run):
    return {key: value for _, _, entry in attempts(run) for key, value in entry.get("pendingFindings", {}).items()}


def additions(run, record, source, reports):
    known = record.get("findings", {})
    criteria = {c["id"] for c in record["criteria"]}
    new = {}
    task, _, number = source.partition("@")
    row = run.rows.get(task)
    if number and row and row["type"] == "verifier":
        import quality
        reviewer = next(e["agentId"] for e in row["history"] if str(e["attempt"]) == number)
    else:
        reviewer = None
    for report in reports:
        key = f"{source}:{report['id']}"
        if key in known:
            if known[key]["report"] != report:
                raise Invalid(f"{key} already exists with a different report; preserve the original")
            continue
        if not set(report["criteria"]) <= criteria or not set(report.get("tasks", [])) <= run.tasks.keys():
            raise Invalid(f"{key} names unknown criteria or tasks")
        if report["result"]["kind"] == "revision" and report["result"]["of"] not in record["scopes"]:
            raise Invalid(f"{key} names an unknown result scope")
        if report.get("recurs") and report["recurs"] not in known:
            raise Invalid(f"{key} must link to a recorded recurrence source")
        new[key] = {"source": source, "report": report, "history": []}
        if reviewer and reviewer not in quality.producers(run, record, set(report["criteria"])):
            new[key]["reviewer"] = reviewer
        if prior := report.get("recurs"):
            if report["severity"] != "defect" or known[prior]["report"]["severity"] != "defect":
                raise Invalid("recurs links defects, not advice")
            if "guarantee" in report and guarantee(known, prior) != report["guarantee"].strip().casefold():
                raise Invalid("recurs must refer to the same guarantee")
    return new


def guarantee(items, key):
    seen = set()
    while prior := items[key]["report"].get("recurs"):
        if prior in seen or prior not in items:
            raise Invalid("restore the original finding chain before classifying a recurrence")
        seen.add(key)
        key = prior
    return items[key]["report"]["guarantee"].strip().casefold() if "guarantee" in items[key]["report"] else key


def repeated(record):
    """One review can supply several defects, a handoff and checks. Count the reviewer only once."""
    items = record.get("findings", {})
    checks = {c["id"]: c["reviewer"] for c in record.get("checks", []) if c["reviewer"] not in c["producers"]}
    classes = {key: guarantee(items, key) for key, item in items.items() if item["report"]["severity"] == "defect"}
    reviewers = {}
    for key, label in classes.items():
        item = items[key]
        if reviewer := checks.get(item["source"], item.get("reviewer")):
            reviewers.setdefault(label, set()).add(reviewer)
    return {key: {"guarantee": label, "reviewers": sorted(reviewers[label])}
            for key, label in classes.items() if len(reviewers.get(label, ())) >= 2}


def repair(record, key, basis):
    escalation = repeated(record).get(key)
    if not escalation:
        return {}
    try:
        design = json.loads(basis or "{}")
    except ValueError:
        raise Invalid("a repeated defect needs a redesign as JSON in --basis")
    control = design.get("negativeControl") if isinstance(design, dict) else None
    if (not isinstance(control, dict) or not all(text(control.get(k)) for k in ("generator", "expected", "observed"))
            or not text(design.get("invariant")) or not text(design.get("counterexample"))):
        raise Invalid("a repeated defect needs --basis with a revised invariant, counterexample and generated "
                      "negativeControl (generator, expected and observed)")
    return {"redesign": {**design, **escalation}}


def require_redesign(record, key):
    escalation = repeated(record).get(key)
    if escalation:
        latest = next((d for d in reversed(record["findings"][key]["history"]) if d.get("task")), {})
        if latest.get("redesign", {}).get("reviewers") != escalation["reviewers"]:
            raise Invalid(f"{key} needs a revised invariant and generated control in triage before repair proof")


def correction(item, check):
    """Require different bytes or a new observation of the same subject, not a passing unrelated result."""
    report, result = item["report"], check["result"]
    old = report["result"]
    subject, version = {"revision": ("of", "ref"), "file": ("path", "digest"),
                        "receipt": ("source", "observedAt")}[old["kind"]]
    if (not exact(result) or old["kind"] != result["kind"] or old[subject] != result[subject]
            or old[version] == result[version]):
        raise Invalid("proof must identify the corrected result of the same subject")
    if old["kind"] == "receipt":
        before, after = (datetime.fromisoformat(r[version].replace("Z", "+00:00")) for r in (old, result))
        if after <= before or (old.get("digest") and (not result.get("digest") or old["digest"] == result["digest"])):
            raise Invalid("proof needs a newer receipt of the corrected content")
    if not set(report["criteria"]) <= check["criteria"].keys():
        raise Invalid("proof must cover the finding's affected criteria")
    if report["role"].strip().casefold() == "verifier" and len({pair[0].strip() for pair in check["controls"]}) < 2:
        raise Invalid("a verifier repair needs distinct --control observations for a valid case and a real failure")


def legacy_reviews(record, observed, cover):
    """A current independent failure with a report already has a triage action. It is not missing review."""
    checks = {c["id"]: c for c in record.get("checks", [])}
    reported = {(item["source"], ident) for item in record.get("findings", {}).values()
                if item["report"]["severity"] == "defect" for ident in item["report"]["criteria"]}
    scopes = {}
    for c in record["criteria"]:
        if c["id"] in cover:
            scopes.setdefault(c["scope"], set()).add(c["id"])
    for key, source in observed.get("legacy", {}).items():
        if source["unreportedFailure"]:
            yield key
            continue
        if not source["needed"]:
            continue
        name = source["task"]
        linked = [checks[i] for i in source["checks"] if checks[i].get("verifier") == name]
        reviewed = {ident for c in linked for ident in c["criteria"] if ident in cover}
        required = scopes.get(name) or reviewed or scopes.get("run")

        def covered(ident):
            status = cover[ident]
            if status["state"] != "pass" and not (status["state"] == "fail" and (status["check"], ident) in reported):
                return False
            check = checks[status["check"]]
            if check["reviewer"] in check["producers"]:
                return False
            if check["id"] in source["checks"]:
                return True
            # A later verifier replaces the review, not the contribution. Keep the exact producer attempts.
            return any(c["result"] == check["result"] and c["criteria"].get(ident) == check["criteria"][ident]
                       and all(check["attempts"].get(t) == n for t, n in c["attempts"].items() if t != name)
                       for c in linked)

        if not required or not all(map(covered, required)):
            yield key


def view(record, observed, cover, proofs):
    """Recompute from source identities on every read. A migration never rewrites an old report or check."""
    findings, blockers = {}, []
    escalations = repeated(record)
    active = {c["id"]: c["digest"] for c in record["criteria"] if c["status"] == "active"}
    for key, item in record.get("findings", {}).items():
        report = item["report"]
        decision = item["history"][-1] if item["history"] else {}
        state = decision.get("disposition", "untriaged")
        if state == "resolve" and not proofs.get(decision["proof"]):
            state = "reopened"
        if state == "limitation" and key not in observed.get("limitations", ()):
            state = "reopened"
        if key in escalations and state in ("fix", "investigate"):
            if decision.get("redesign", {}).get("reviewers") != escalations[key]["reviewers"]:
                state = "reopened"
        if state in ("fix", "investigate") and (decision["task"] not in observed["liveTasks"]
                                              or not decision["checks"].items() <= active.items()):
            state = "reopened"
        blocked = (state in ("untriaged", "reopened") or
                   (report["severity"] == "defect" and state not in ("resolve", "reject", "limitation")))
        if blocked:
            blockers.append(key)
            for ident in report["criteria"]:
                if ident in cover:
                    cover[ident].setdefault("blockingFindings", []).append(key)
        findings[key] = {**item, "state": state, "blocks": blocked}
    legacy = observed.get("legacy", {})
    reviews = list(legacy_reviews(record, observed, cover))
    failures = [key for key in reviews if legacy[key]["unreportedFailure"]]
    count = len(reviews) - len(failures)
    return {"findings": findings, "findingBlockers": blockers, "recurrences": escalations,
            "legacy": legacy, "legacyReviews": reviews, "legacyFailures": failures,
            "legacyCoverage": {"count": count, "what": f"{count} legacy contribution(s) lack independent coverage"}
            if count else None}


def record_history(run, top, revision, head, records, generated):
    """Check each transition. A net diff would hide a result or ruling that a later commit restored."""
    import decisions
    import quality
    from run import git

    def blob(commit, name):
        value = git(records.root, "--no-replace-objects", "cat-file", "blob", f"{commit}:./{name}")
        return value.encode() if value is not None else None

    def same_rulings(commit):
        data = blob(commit, records.ledger)
        if not data:
            return False
        ledger = json.loads(data)
        if decisions.split(ledger):
            found = [blob(commit, name) for name in sorted(records.rulings)]
            if not found or not all(found):
                return False
            found = [json.loads(record) for record in found]
            broken = any(map(decisions.record_problems, found))
            ledger = {"entries": [] if broken else [decisions.entry_from(record) for record in found]}
        else:
            broken = decisions.ledger_problems(ledger)
        return not broken and all(
            quality.fingerprint(ledger, i) == quality.fingerprint(run.ledger, i) for i in records.ids)

    def ledger_file(name):
        """Whether name is part of the ledger. At version 8 that includes the records of decisions this run does
        not cite, as one file holds every entry at version 7."""
        return name == records.ledger or bool(
            records.rulings and Path(name).parent == Path(records.ledger).with_suffix("")
            and decisions.RECORD_NAME.match(Path(name).name))

    if records.current != generated and not records.consolidated and records.current != blob(head, records.plan):
        return False
    if head == revision:
        return not records.consolidated
    chain = git(top, "--no-replace-objects", "rev-list", "--parents", "--first-parent", f"{revision}..{head}", "--")
    if not chain or any(blob(head, name) != records.read(name) for name in records.files if ledger_file(name)):
        return False
    prefix = records.root.relative_to(top).as_posix()
    prefix = "" if prefix == "." else prefix + "/"
    paths = {(records.root / name).relative_to(top).as_posix(): name for name in records.files}
    expected = head
    saw_outcome = False
    for line in chain.splitlines():
        parts = line.split()
        if len(parts) != 2 or parts[0] != expected:
            return False
        commit, parent = parts
        diff = git(top, "--no-replace-objects", "diff-tree", "-r", "--raw", "-z", "--no-renames",
                   "--ignore-submodules=none", parent, commit, "--")
        if not diff or not diff.endswith("\0"):
            return False
        parts = diff[:-1].split("\0")
        if len(parts) % 2:
            return False
        changed = {}
        for header, path in zip(parts[::2], parts[1::2]):
            fields = header.split()  # old mode, new mode, old blob, new blob, status
            name = paths.get(path) or (path[len(prefix):] if path.startswith(prefix) and ledger_file(path[len(prefix):])
                                       else None)
            if len(fields) != 5 or fields[0] not in (":000000", ":100644") or fields[1] != "100644" or not name:
                return False
            if name in records.adrs and fields[4] != "A":
                return False
            changed[name] = blob(commit, name)
        if any(map(ledger_file, changed)) and not same_rulings(commit):
            return False
        if records.plan in changed and changed[records.plan] != generated:
            # Only one transition from a committed active plan to its outcome, with new ADRs alongside it.
            if (saw_outcome or not records.consolidated or changed[records.plan] != records.current
                    or changed.keys() - {records.plan} - records.adrs or blob(parent, records.plan) != generated
                    or (records.ledger and not same_rulings(parent))
                    or any(blob(parent, name) != records.read(name) for name in records.notes)
                    or any(blob(commit, name) != records.read(name) for name in records.adrs)):
                return False
            saw_outcome = True
        else:
            if any(name != records.plan and not ledger_file(name) for name in changed.keys() - records.notes):
                return False
            if any(changed[name] != records.read(name) for name in changed.keys() & records.notes):
                return False
        expected = parent
    return expected == revision


def stop_receipt(run, decision, *, revalidating=False):
    """Rebuild the owner's exception from the original, never from a standing ledger note or a prior receipt."""
    import decisions
    import directives
    import quality
    import repo_plan
    import run as recorder

    member = run.workspace.name
    active = set(run.goal["members"]) - {w["run"] for w in run.goal.get("withdrawn", [])}
    if active != {member} or run.plan_edited() or run.quality_fault or not run.quality or run.ledger_fault:
        raise Refusal("a stop rule needs one current contributing run and its frozen criteria and ledger")
    entry = quality.entry(run.ledger, decision)
    if not entry or decisions.in_force(entry) != "ruling":
        raise Refusal("link a current answered owner ruling for this goal's stop condition")
    proof = directives.authority(run, decision, "limitation", scope="goal")
    rule = proof["permission"]
    condition, exceptions = rule.get("condition"), rule.get("exceptions")
    if (rule.get("run") != member or not isinstance(condition, dict) or set(condition) != {"after", "repair", "review"}
            or not all(map(text, condition.values())) or not isinstance(exceptions, dict) or not exceptions
            or not all(map(text, exceptions.values()))):
        raise Refusal("the owner must name this run, the after, repair and review attempts and each documented exception")
    history = {key: (row, attempt) for key, row, attempt in attempts(run)}
    if not all(key in history for key in condition.values()):
        raise Refusal("the stop condition names a missing handoff")
    prior, before = history[condition["after"]]
    task, fix = history[condition["repair"]]
    final, review = history[condition["review"]]
    between = {key for key, (row, attempt) in history.items()
               if before["finishedAt"] <= attempt["startedAt"] < review["startedAt"]
               and (run.final(row) or row["type"] != "verifier")}
    if (not run.final(prior) or not run.final(final) or run.superseded(final["name"])
            or final["history"][-1] != review or final["verification"] != "verifier-failed"
            or task["type"] == "verifier" or task["history"][-1] != fix or not run.passed(task)
            or task["name"] not in final["dependsOn"] or run.superseded(task["name"])
            or between != {condition["repair"]} or fix["finishedAt"] > review["startedAt"]):
        raise Refusal("the final review must follow the specified repair of an earlier failed review")
    for attempt in (before, review):
        path = run.workspace / attempt["handoffPath"]
        if path.resolve().parent != run.workspace.resolve() / "handoffs" or not path.is_file():
            raise Refusal("restore the original review handoffs before accepting limits")
        parsed = recorder.read_handoff(path.read_text(encoding="utf-8"), verifier=True)
        if parsed["verification"] != "verifier-failed" or parsed["problems"]:
            raise Refusal("the stop condition needs two recorded failed reviews")
    revision = rule.get("reviewedRevision")
    result = {"kind": "revision", "of": "run", "ref": revision}
    evidence = run.evidence(final)
    top = recorder.top_of(run.meta["root"])
    head = top and recorder.commit_of(top, "HEAD")
    if (not exact(result) or not head or not evidence
            or evidence["candidate"]["commit"] != revision or evidence["checked"] != revision
            or parsed["checked"] != revision
            or run.edited_since(top, evidence["candidate"])
            or review["reservation"].get("staleBrief") or quality.verifier_change(run, final)
            or (not revalidating and head != revision)):
        raise Refusal("the stop rule must name the full current revision checked by the final verifier")
    try:
        records = repo_plan.Records(run, decision)
        generated = repo_plan.render(run, records.entries)
        if not record_history(run, top, revision, head, records, generated):
            raise Refusal("the stop rule permits only the reviewed result and its closing records")
        notes = {name: quality.sha(records.read(name)) for name in records.notes}
    except (OSError, ValueError) as err:
        raise Refusal(f"check the closing records: {err}") from err
    summary = quality.summary(run.quality, run.plan, quality.observe(run), quality.live_scopes(run), details=True)
    if summary["issues"] or summary["legacyReviews"] or set(summary["findingBlockers"]) != set(exceptions):
        raise Refusal("document exactly the remaining findings and reconcile any other open reviews")
    failed = set()
    for key in exceptions:
        item = summary["findings"][key]
        report = item["report"]
        if (item["source"] != condition["review"] or item.get("reviewer") != review["agentId"]
                or report not in parsed["findings"]
                or report["severity"] != "defect" or report["result"] != result
                or not set(report["criteria"]) <= summary["coverage"].keys()):
            raise Refusal(f"{key} is not an independent defect of this review, revision and scope")
        failed.update(report["criteria"])
    return {"goal": run.goal["id"], "run": member, "decision": decision, "source": proof["id"],
            "sourceRevision": proof["revision"], "ruling": quality.fingerprint(run.ledger, decision),
            **({"notes": notes} if notes else {}),
            "plan": run.meta["planDigest"], "inputs": quality.final_inputs(run), "condition": condition,
            "reviewedRevision": revision, "exceptions": exceptions, "failedCriteria": sorted(failed)}


def accept_limits(run, args):
    """cmd_intake owns the writer check, lock and journal. Preserve every failing check and disposition."""
    out = run.overview()
    if (run.pauses or out["running"] or out["reserved"] or out.get("pendingEffects") or out.get("intake")
            or any(not run.passed(row) for row in run.rows.values() if row["type"] != "verifier"
                   and row["status"] != "pruned" and not run.superseded(row["name"]))
            or out.get("directiveGaps") or out["toIntegrate"] or out["unlocated"]):
        raise Refusal("settle outstanding work and owner instructions before accepting limits")
    receipt = stop_receipt(run, args.decision)
    run.goal["status"] = "accepted-with-limits"
    run.goal["acceptedLimits"] = receipt
    return receipt


def current_limits(run):
    saved = run.goal.get("acceptedLimits")
    if run.goal["status"] != "accepted-with-limits" or not isinstance(saved, dict) or not text(saved.get("decision")):
        return None
    try:
        current = stop_receipt(run, saved["decision"], revalidating=True)
    except (Refusal, OSError, ValueError):
        return None
    return current if current == saved else None
