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
        raise Refusal("cannot find one session file for this lead; check that session saving is on and that --writer "
                      "is this session's own ID, as your adapter reference says")
    try:
        *lines, unfinished = found[0].read_bytes().split(b"\n")
        rows = [json.loads(line) for line in lines if line.strip()]
    except (OSError, ValueError):
        raise Refusal("cannot read the whole session file; retry the source lookup your adapter reference names") from None
    if not all(isinstance(row, dict) for row in rows):
        raise Refusal("cannot read the whole session file; retry the source lookup your adapter reference names")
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


def prompt(row, author):
    """One request in the owner's conversation, or None. Only a lone message a person typed can carry a control."""
    if (words := typed(row)) is not None:
        # A slash command arrives as one tagged block, not as sentences.
        return {"text": words, "author": author, "control": True, "whole": words.startswith("<command-")}
    if row.get("isMeta") or row.get("isCompactSummary") or row.get("userType") != "external":
        return None
    human = {"kind": "human"}
    if row.get("type") == "user" and isinstance(row.get("message"), dict):
        origin, content = row.get("origin"), row["message"].get("content")
        person = origin == human and row.get("turnOrigin", "human") == "human"
        # `claude -p` and the Agent SDK carry someone's prompt, but nothing shows who wrote it.
        if not person and (origin is not None or row.get("promptSource") != "sdk"):
            return None
    elif row.get("type") == "attachment" and isinstance(row.get("attachment"), dict):
        queued = row["attachment"]
        person, content = queued.get("origin") == human and queued.get("humanTurn") is True, queued.get("prompt")
        if not person or (queued.get("type"), queued.get("commandMode")) != ("queued_command", "prompt"):
            return None
    else:
        return None
    blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else [{"type": "text", "text": content}]
    if any(b.get("type") == "tool_result" for b in blocks):
        return None
    words = "\n".join(b["text"] for b in blocks if b.get("type") == "text" and isinstance(b.get("text"), str) and b["text"].strip())
    return {"text": words or "[Message without text]", "author": author if person else None, "control": False, "whole": False}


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
    """The owner's prompts, every prompt ID in order, the rewound ones, and the timeline of cards and answers."""
    import amp_cards

    rows = transcript(session)
    current, seen, observed = active(rows), Counter(row["uuid"] for row in rows), datetime.now(timezone.utc).isoformat()
    asked = [(row, found) for row in rows if row.get("sessionId") == session and (found := prompt(row, author))]
    prompts = [row["uuid"] for row, _ in asked]
    originals = [{"conversation": session, "id": row["uuid"], "revision": "0", "at": row.get("timestamp"),
                  "observedAt": observed, "edited": False, **found}
                 for row, found in asked if row["uuid"] in current and seen[row["uuid"]] == 1]
    shown = [message for row in rows if row["uuid"] in current and row.get("sessionId") == session
             and (message := display(row, author))]
    return (originals, prompts, [ref for ref in prompts if ref not in current],
            amp_cards.timeline(shown, seen, author, session))
