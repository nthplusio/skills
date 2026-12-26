"""Synthetic regressions based on the audit, not fresh PR assessments."""
import os
os.environ["NTHPLUSIO_SKILLS_CONFIG"] = os.devnull  # read no personal config; a test that needs one patches this
import authority as authority_script
from review_config import resolve

HEAD = "a" * 40
BASE = "b" * 40
TARGET = {"ref": "main", "sha": BASE}
REVISION = "2026-11-11T20:00:00Z"


def references():
    """A checked result for each reference the profile resolved from the working directory enables."""
    return [{"ref": name, "status": "checked", "note": "Synthetic check"} for name in resolve(".")["references"]]


def assessment(number=17, kind="ready", owner="Reviewer", **changes):
    changes.setdefault("references", references())
    changes.setdefault("use_check", {"writer": "a person", "checker": "Example Model 1", "by": "separate-agent",
                                     "head": changes.get("head", HEAD), "tried": ["ran the workflow -> it finished"]})
    return {"number": number, "head": HEAD, "base": BASE, "assessed_at": REVISION,
            "evidence_inputs": {"forge": REVISION, "issues": "issue-revision-1", "policy": resolve(".")["revision"], "target": TARGET},
            "decisions": [{"id": "criterion-1", "kind": kind, "axis": "Spec", "severity": "blocking", "reference": "verification",
                           "criterion": "Demonstrate the live workflow", "summary": "Live workflow acceptance",
                           "owner": owner, "unblock": "Run the live workflow and attach its result" if kind != "ready" else "Check mutable forge gates",
                           "effort": "one workflow", "proposed_action": "comment" if kind != "ready" else "approve",
                           "evidence": {"source": "https://example.test/evidence", "at": REVISION,
                                        "observation": "Synthetic observed result"}}], **changes}


def bundle(item=None):
    return {"repository": "owner/repo", "assessments": [item or assessment()]}


def authority(grants=("enqueue", "dismiss-human"), prs=(17,), **answers):
    """An authority file as authority.py writes it: review with approvals, plus one-PR grants on each PR."""
    record = authority_script.build("owner/repo", list(prs), {"level": "review", "approvals": True,
                                    "instruction": "Test-only explicit authority", **answers}, {})
    for number in prs:
        for action in grants:
            record = authority_script.grant(record, number, action, "Test-only grant", at=REVISION)
    return record
