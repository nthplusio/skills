"""Immutable reports, append-only dispositions and the work they imply now."""

from datetime import datetime
import json
from pathlib import Path
import re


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
        if not item.get("criteria"):
            raise Invalid("a finding needs affected criteria")
        for field in ("criteria", "tasks"):
            values = item.get(field, [])
            if not isinstance(values, list) or not all(map(text, values)):
                raise Invalid(f"finding {field} must be a list of IDs")
        if check and (item["result"] != check["result"] or not set(item["criteria"]) <= check["criteria"].keys()):
            raise Invalid("a check's findings must name its exact result and criteria")
        if "recurs" in item and not text(item["recurs"]):
            raise Invalid("recurs must name an earlier finding")
    if failed and not any(r["severity"] == "defect" for r in reports):
        raise Invalid("a failed verification needs a structured defect under Findings:")
    return reports


def handoff(body, failed):
    lines = re.findall(r"^Findings:[ \t]*(.*)$", body, re.M)
    if len(lines) != 1:
        raise Invalid("include exactly one Findings: JSON array line; use Findings: [] for no reports")
    return parse(lines[0], failed=failed)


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
    return new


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


def view(record, observed, cover, proofs, rulings):
    """Recompute from source identities on every read. A migration never rewrites an old report or check."""
    findings, blockers, reviews = {}, [], []
    active = {c["id"]: c["digest"] for c in record["criteria"] if c["status"] == "active"}
    for key, item in record.get("findings", {}).items():
        report = item["report"]
        decision = item["history"][-1] if item["history"] else {}
        state = decision.get("disposition", "untriaged")
        if state == "resolve" and not proofs.get(decision["proof"]):
            state = "reopened"
        if state == "limitation" and rulings.get(decision["decision"]) != decision["ruling"]:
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
    for key, source in observed.get("legacy", {}).items():
        if source["unreportedFailure"]:
            reviews.append(key)
            continue
        if not source["needed"]:
            continue
        required = [c["id"] for c in record["criteria"] if c["scope"] == source["task"] and c["id"] in cover]
        if not required:
            required = [c["id"] for c in record["criteria"] if c["scope"] == "run" and c["id"] in cover]
        if not required or not all(cover[i]["state"] == "pass" and cover[i]["check"] in source["checks"] for i in required):
            reviews.append(key)
    return {"findings": findings, "findingBlockers": blockers, "legacy": observed.get("legacy", {}),
            "legacyReviews": reviews}
