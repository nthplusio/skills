"""Reserve one outstanding review or landing per PR head before calling the forge."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path

import ledger


def path(repo, number, head, lane):
    return Path(ledger.state_dir(repo)) / f"pending-{lane}-{number}-{head}.json"


def begin(target, action, identity=""):
    try:
        with target.open("x") as stream:
            json.dump({"action": action, "at": ledger._now(), "identity": digest(identity)}, stream)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        raise ValueError(f"prior write still pending: reconcile {target.name} before retrying") from None


def digest(identity):
    return hashlib.sha256(identity.encode()).hexdigest()


def review_seen(target, identity, args, result, accepted):
    if target.exists() and json.loads(target.read_text())["identity"] == digest(identity):
        url = result.get("html_url")
        if not url or not any(w.get("url") == url and w["action"] == args.action for w in ledger.writes(args.repo)):
            ledger.record_write(args.repo, args.number, args.action, args.head, url, accepted)
        target.unlink(missing_ok=True)


def landing_seen(repo, number, state):
    head = state.get("headRefOid")
    if not head or not repo:
        return
    target = path(repo, number, head, "land")
    if state.get("state") == "MERGED" or state.get("queue_state") == "queued":
        target.unlink(missing_ok=True)
    elif state.get("autoMergeRequest") and target.exists() and json.loads(target.read_text())["action"] in (
            "enable-auto-merge", "sweep-auto-merge", "land-own-pr"):
        target.unlink(missing_ok=True)


def reconcile(repo, number, head, lane, outcome, evidence):
    target = path(repo, number, head, lane)
    intent = json.loads(target.read_text())
    if not evidence.strip():
        raise ValueError("cite the forge rejection or observed result")
    ledger._append("reconciled", {"number": number, "head": head, "intent": intent, "at": ledger._now(),
                                  "outcome": outcome, "evidence": evidence}, repo)
    target.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Record separately verified proof for a pending write. Never sends a request.")
    parser.add_argument("lane", choices=("review", "land"))
    parser.add_argument("number", type=int)
    parser.add_argument("head")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--outcome", required=True, choices=("observed", "rejected"))
    parser.add_argument("--evidence", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo) or not re.fullmatch("[a-f0-9]{40}", args.head) or args.number < 1:
        parser.error("expected owner/repo, positive PR number and full reviewed SHA")
    try:
        reconcile(**vars(args))
    except (ValueError, OSError) as error:
        parser.error(str(error))
