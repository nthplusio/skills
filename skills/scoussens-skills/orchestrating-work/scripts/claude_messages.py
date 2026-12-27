"""Read what the person typed and what the lead showed from a Claude Code session file. Never guess an unknown shape."""

from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re

from persistence import Refusal


def transcript(session):
    home = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    found = list(home.glob(f"projects/*/{session}.jsonl")) if re.fullmatch(r"[0-9a-fA-F-]{36}", session) else []
    if len(found) != 1:
        raise Refusal("cannot find one Claude Code session file for this lead; check that session saving is on "
                      "and that --writer is this session's CLAUDE_CODE_SESSION_ID")
    try:
        *lines, unfinished = found[0].read_bytes().split(b"\n")
        rows = [json.loads(line) for line in lines if line.strip()]
    except (OSError, ValueError):
        raise Refusal("cannot read the whole Claude Code session file; retry claude-sources") from None
    if not all(isinstance(row, dict) for row in rows):
        raise Refusal("cannot read the whole Claude Code session file; retry claude-sources")
    return [row for row in rows if isinstance(row.get("uuid"), str) and row.get("isSidechain") is not True]


def active(rows):
    """The IDs behind the latest row. A message the person rewound is still in the file, but not here."""
    by_id = {row["uuid"]: row for row in rows}
    found, ref = set(), rows[-1]["uuid"] if rows else None
    while ref in by_id and ref not in found:
        found.add(ref)
        ref = by_id[ref].get("parentUuid") or by_id[ref].get("logicalParentUuid")
    return found


def typed(row):
    """The exact words of one message a person typed, or None for everything else Claude Code stores as a prompt."""
    if row.get("type") == "user":
        origin, message = row.get("origin"), row.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if row.get("turnOrigin", "human") != "human":
            return None
    elif row.get("type") == "attachment" and isinstance(row.get("attachment"), dict):
        # A message sent while the lead was busy.
        queued = row["attachment"]
        origin, content = queued.get("origin"), queued.get("prompt")
        if (queued.get("type"), queued.get("commandMode"), queued.get("humanTurn")) != ("queued_command", "prompt", True):
            return None
    else:
        return None
    if (not isinstance(origin, dict) or origin.get("kind") != "human" or row.get("userType") != "external"
            or row.get("isMeta") or row.get("isCompactSummary")):
        return None
    if isinstance(content, list) and len(content) == 1 and isinstance(content[0], dict) and content[0].get("type") == "text":
        content = content[0].get("text")
    return content if isinstance(content, str) and content.strip() else None


def display(row, author):
    """One row in the message shape amp_cards.timeline reads, or None when the row is not part of the conversation."""
    message = row.get("message") if isinstance(row.get("message"), dict) else {}
    shared = {"protocolMessageID": row["uuid"], "createdAt": row.get("timestamp")}
    if row.get("type") == "assistant":
        done = message.get("stop_reason") in ("end_turn", "tool_use") and not row.get("isApiErrorMessage")
        return {**shared, "role": "assistant", "content": message.get("content"),
                "state": {"type": "complete" if done else "incomplete"}}
    if (words := typed(row)) is not None:
        # A queued message keeps the time it was typed, so it cannot answer a card shown before its delivery.
        return {**shared, "role": "user", "protocolMessageVersion": 0, "meta": {"fromUserID": author},
                "content": [{"type": "text", "text": words}]}
    if row.get("type") == "user":
        # Tool results are skipped. Any other prompt only marks a boundary.
        return {**shared, "role": "user", "meta": {"relay": True}, "content": message.get("content")}


def conversation(session, author):
    """The person's messages, and the timeline that ties each answer to the cards shown before it."""
    import amp_cards

    rows = transcript(session)
    current, seen, observed = active(rows), Counter(row["uuid"] for row in rows), datetime.now(timezone.utc).isoformat()
    rows = [row for row in rows if row["uuid"] in current and row.get("sessionId") == session]
    originals = [{"conversation": session, "id": row["uuid"], "author": author, "revision": "0", "at": row.get("timestamp"),
                  "observedAt": observed, "text": words, "edited": False}
                 for row in rows if seen[row["uuid"]] == 1 and (words := typed(row)) is not None]
    shown = [message for row in rows if (message := display(row, author))]
    return originals, amp_cards.timeline(shown, seen, author, session)
