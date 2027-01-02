"""Lead-only intake. The trusted host adapter supplies a local snapshot, never a worker's attachment."""

from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

import harness_facts
import lifecycle
import persistence as store
from persistence import Refusal


recorded_view = ContextVar("recorded_view", default=False)
NUMBERED_REPLY = "Offer one ready-made reply listing every numbered answer, such as D7a, D8b."
CLAUDE = "Claude Code"
TYPIST = "local-user"  # Claude Code records that a person typed a message, not which person.
# Where a lead looks up its originals, and the reference that lists the exact forms.
LOOKUP = {"Amp": ("amp-sources", "references/amp.md"), CLAUDE: ("claude-sources", "references/claude-code.md")}
LAUNCH_CARD = ("In the lead conversation, show a new launch card and offer the exact option as a ready-made reply with "
               "its goal ID.")


def all_recommended(words):
    return words.strip().removesuffix(".").casefold().split() == ["all", "recommended"]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def text(value):
    return isinstance(value, str) and bool(value.strip())


def moment(value):
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if at.tzinfo and at <= datetime.now(timezone.utc):
            return at
    except (ValueError, AttributeError, TypeError):
        pass
    raise Refusal("host observation needs an original timestamp with offset, not in the future")


def owner_control(words, goal, member):
    """The whole owner message supplies the scope. Recorder arguments never fill in missing terms."""
    if words == f"Cancel goal {goal}":
        return {"kind": "cancel", "goal": goal, "scope": "goal"}
    if match := re.fullmatch(r"(?:Pause goal (\S+)(?: run (\S+))? until (\S.*)|Resume goal (\S+)(?: run (\S+))?)", words):
        paused, paused_run, release, resumed, resumed_run = match.groups()
        if (paused or resumed) != goal:
            return None
        scope = {"goal": goal, "scope": paused_run or resumed_run or "goal"}
        return {"kind": "pause", **scope, "release": release} if paused else {"kind": "resume", **scope}
    match = re.fullmatch(r"(?:(Allow|Deny) (\S+) on (\S+)|Revoke (\S+)) for goal (\S+)"
                         r"(?: run (\S+))?(?: to (\S+))?(?: until (\S+))?", words)
    if not match:
        return None
    effect, action, target, grant, named, scope, recipient, until = match.groups()
    if named != goal or scope not in (None, member):
        return None
    if grant:
        if recipient or until:
            return None
        return {"kind": "revoke", "goal": goal, "scope": scope or "goal", "grant": grant}
    if action not in (*lifecycle.GUARDED, "*") or (action == "transfer") != bool(recipient):
        return None
    if until:
        try:
            if not datetime.fromisoformat(until.replace("Z", "+00:00")).tzinfo:
                return None
        except ValueError:
            return None
    return {"kind": "grant", "goal": goal, "scope": scope or "goal", "effect": effect.lower(),
            "action": action, "target": target, "recipient": recipient, "until": until}


def control_part(run, words, at):
    """A resume names no message ID. It releases the latest pause recorded for its scope before it was sent."""
    control = owner_control(words, run.goal["id"], run.workspace.name)
    if not control or control["kind"] not in ("pause", "resume"):
        return control
    if control["scope"] not in ("goal", *run.goal["members"]):
        return None
    if control["kind"] == "pause":
        return control
    held = [e for e in run.goal.get("directives", []) if e["kind"] == "pause"
            and e.get("scope", "goal") == control["scope"] and control_time(e) <= moment(at)]
    return {**control, "pauseRef": max(held, key=control_time)["source"]} if held else None


def message_origin(message, owner=None):
    """Keep unsigned requests in the inbox, but never take authority from them."""
    markers = ("fromExecutorThreadID", "threadSend", "fromToolUseID", "fromSubagentToolUseID", "fromAutomation",
               "automationType", "scheduleID", "fromScheduleID", "fromPlugin", "watchdog", "relay")
    meta = message.get("meta", {})
    if not isinstance(meta, dict) or any(info.get(k) is not None for info in (message, meta) for k in markers):
        return "excluded"
    if any(k in info for info in (message, meta)
           for k in ("fromPersonalAccessToken", "fromPersonalAccessTokenID", "fromExternalPlatform")):
        return "unverified"
    if owner and message.get("role") == "user" and meta.get("fromUserID") != owner:
        return "excluded" if meta.get("fromUserID") is not None else "unverified"
    return "original"


EXPORT_SECONDS = 180  # A long lead thread can take over 30 seconds to export beside another command.


def amp_originals(thread, owner, since):
    """Read the current export and retain only the filtered originals."""
    try:
        result = subprocess.run(["amp", "threads", "export", thread], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                check=True, timeout=EXPORT_SECONDS)
        export = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        raise Refusal(f"the export of the lead conversation did not finish in {EXPORT_SECONDS} seconds; nothing was "
                      "verified. A long conversation needs about 2 GB of free memory to export. Stop heavy jobs or move "
                      "large files out of temporary storage that is held in memory, then retry") from None
    except (OSError, subprocess.SubprocessError, ValueError):
        raise Refusal("cannot verify the owner or the full export of the lead conversation; restore access and retry the "
                      "source lookup your adapter reference names") from None
    return classify_amp(export, thread, owner, since)


_read_originals = ContextVar("read_originals", default=lambda reader, *key: reader(*key))


@contextmanager
def invocation():
    """Share one lead lookup, or its failure, across this command's member views. Outside a command, always read fresh."""
    @lru_cache(maxsize=1)
    def attempt(reader, *key):
        try:
            return reader(*key), None
        except Refusal as err:
            return None, str(err)

    def read(*key):
        found, fault = attempt(*key)
        if fault:
            raise Refusal(fault)
        return found

    token = _read_originals.set(read)
    try:
        yield
    finally:
        _read_originals.reset(token)


def wordless(message):
    """Whether a user message holds no words of the owner: tool results alone, or visible tool results beside hidden
    text in a message that names no sender and is not from a voice call, as a host writes by itself. The card reader
    still sees the latter and keeps its place, so no reply already recorded changes."""
    content, meta = message["content"], message.get("meta", {})
    others = [c for c in content if c.get("type") != "tool_result"]
    if not others:
        return True
    return (len(others) < len(content) and isinstance(meta, dict) and message_origin(message) == "original"
            and meta.get("fromVoiceCall", False) is False
            and all(info.get("fromUserID") is None for info in (message, meta))
            and all(c.get("hidden") is not True for c in content if c.get("type") == "tool_result")
            and all(c.get("type") == "text" and c.get("hidden") is True and text(c.get("text")) for c in others))


def classify_amp(export, thread, owner, since):
    """A human-shaped prompt needs routing even if the export cannot prove its author."""
    import amp_cards

    if (not isinstance(export, dict) or export.get("id") != thread or export.get("creatorUserID") != owner
            or export.get("truncated", False) is not False or export.get("complete", True) is not True
            or export.get("hasMore", False) is not False or not isinstance(export.get("meta", {}), dict)
            or export.get("meta", {}).get("deleted")
            or not isinstance(export.get("messages"), list) or not all(isinstance(m, dict) for m in export["messages"])):
        raise Refusal("cannot verify the owner or the full export of the lead conversation")
    created, observed = moment(since), datetime.now(timezone.utc)
    ids = Counter(m["protocolMessageID"] for m in export["messages"] if text(m.get("protocolMessageID")))
    messages = []
    prompts = []
    silent_calls = set()
    for message in export["messages"]:
        if message.get("role") != "user":
            continue
        ref, version = message.get("protocolMessageID"), message.get("protocolMessageVersion")
        meta, content = message.get("meta", {}), message.get("content")
        if not isinstance(content, list) or not content or not all(isinstance(c, dict) for c in content):
            raise Refusal("incomplete prompt body")
        if wordless(message):
            continue
        if not text(ref) or ids[ref] != 1 or not isinstance(meta, dict):
            raise Refusal("incomplete or ambiguous prompt identity")
        prompts.append(ref)
        origin = message_origin(message, owner)
        if origin == "excluded":
            continue
        at = moment(message.get("createdAt"))
        if at >= created and (type(version) is not int or version < 0 or message.get("deleted")
                              or message.get("truncated") or at > observed):
            raise Refusal("incomplete or ambiguous original in the lead conversation; retry the source lookup your "
                          "adapter reference names")
        visible = [c for c in content if c.get("hidden") is not True]
        if meta.get("fromVoiceCall") is True:
            if any(c.get("type") != "text" or not isinstance(c.get("text"), str) for c in content):
                raise Refusal("inspect the non-text original in the lead conversation")
            if origin == "original" and not visible:
                # Cover the event without routing its hidden text. The card reader still needs its position.
                silent_calls.add(ref)
                continue
        if at < created:
            continue
        if any(c.get("type") == "text" and not isinstance(c.get("text"), str) for c in visible):
            raise Refusal("incomplete visible text")
        words = "\n".join(c["text"] for c in visible if c.get("type") == "text" and text(c.get("text")))
        if words.startswith(("[orchestrating-work:watchdog] ", "Orchestration watchdog: ")):
            continue
        if not words:
            raise Refusal("inspect the non-text original in the lead conversation")
        # Track visible revisions for routing. Controls need the same delivery evidence as card replies.
        context = len(content) - len(visible)
        delivered = bool(meta.get("quickReply") and meta.get("quickReplyPending") is True
                         and meta.get("quickReplyAfterDelivery") is True)
        revision = max(0, version - context - delivered)
        edited = message.get("editedAt") is not None
        author = owner if origin == "original" else None
        messages.append({"conversation": thread, "id": ref, "author": author, "revision": str(revision),
                         "at": message["createdAt"], "observedAt": observed.isoformat(), "text": words,
                         "edited": edited or revision != 0, "explicitEdit": edited,
                         "control": origin == "original" and amp_cards.unedited(message, thread)
                                    and len(visible) == 1 and not amp_cards.visibility_error(message, visible)})
    return messages, prompts, amp_cards.timeline(export["messages"], ids, owner, thread, silent_calls)


def leads(run, handle):
    """Whether this conversation is the active lead of the run's goal, under a known ownership revision."""
    if not hasattr(run, "lead"):
        raise Refusal("restore the lead and goal before looking up owner messages")
    lead = run.lead
    return (text(handle) and handle == lead["handle"] and handle == run.meta["writer"] and lead["status"] == "active"
            and run.goal["lead"] == lead["id"] and run.workspace.name in run.goal["members"]
            and text(lead.get("lineage")) and type(lead.get("ownershipRevision")) is int
            and lead["ownershipRevision"] >= 1)


def request_parts(goal, words, edited, whole=False):
    """Delimit parts, never infer a disposition or permission from the words."""
    starts = [0] if whole else [0, *(m.end() for m in re.finditer(r"(?<=[?;.!])\s+(?=\S)|\n+\s*(?=\S)", words.rstrip()))]
    return {str(i): {"kind": "request", "goal": goal, "scope": "goal", "offset": offset, "purpose": "design",
                     "changed": False, "edited": edited} for i, offset in enumerate(starts, 1)}


def claude_snapshot(run):
    """Read the lead's whole session file. Only a lone message that a person typed can supply a control."""
    import claude_messages

    session = os.getenv("CLAUDE_CODE_SESSION_ID")
    if not leads(run, session):
        raise Refusal("original host observation requires the active lead in its own session")
    lead, goal = run.lead, run.goal["id"]
    originals, prompts, rewound, timeline = _read_originals.get()(claude_messages.conversation, session, TYPIST)
    messages = [m.copy() for m in originals if moment(m["at"]) >= moment(lead["createdAt"])]
    for message in messages:
        control = (control_part(run, message["text"], message["at"])
                   if message["control"] and moment(message["at"]) >= moment(run.goal["createdAt"]) else None)
        message["parts"] = {"1": control} if control else request_parts(goal, message["text"], False, message["whole"])
    return {"host": CLAUDE, "lead": lead["id"], "lineage": lead["lineage"],
            "ownershipRevision": lead["ownershipRevision"], "owners": {goal: [TYPIST]}, "messages": messages,
            "prompts": prompts, "through": prompts[-1] if prompts else None, "rewound": rewound, "ampTimeline": timeline}


def amp_snapshot(run):
    """Ordinary requests carry no permission. Only a whole, unedited message can supply a control."""
    thread, owner = os.getenv("AMP_CURRENT_THREAD_ID"), os.getenv("AMP_USER_ID")
    if not leads(run, thread) or not text(owner):
        raise Refusal("original host observation requires the active lead in its own authenticated conversation")
    lead, goal = run.lead, run.goal["id"]
    owners = {p["principal"] for p in lead["principals"] if p["host"] == "Amp" and p["goal"] == goal}
    if owners and owner not in owners:
        raise Refusal("the current account does not own this goal")
    host = {"host": "Amp", "lead": lead["id"], "lineage": lead["lineage"], "ownershipRevision": lead["ownershipRevision"],
            "owners": {goal: [owner]}}
    if recorded_view.get():
        return {**host, "messages": []}
    originals, prompts, timeline = _read_originals.get()(amp_originals, thread, owner, lead["createdAt"])
    prior = {r["source"]: r for r in lead.get("intake", {}).values() if r.get("direct") and not r.get("replaced")
             and r["conversation"] == thread and r["host"] == "Amp"}
    messages = [m.copy() for m in originals]
    for message in messages:
        words = message["text"]
        if old := prior.get(message["id"]):
            if old["digest"] != hashlib.sha256(words.encode()).hexdigest():
                message.update(edited=True, revision=str(int(old["revision"]) + 1), control=False)
            elif old["edited"]:
                message.update(edited=True, revision=old["revision"], control=False)
            elif not message["explicitEdit"] and (not old["author"] or old.get("bylineAdded")) and message["author"]:
                message.update(edited=False, revision=old["revision"])
        control = None
        if message["control"] and moment(message["at"]) >= moment(run.goal["createdAt"]):
            control = control_part(run, words, message["at"])
        if control:
            message["parts"] = {"1": control}
        else:
            message["parts"] = request_parts(goal, words, message["edited"])
    return {**host, "messages": messages, "prompts": prompts, "through": prompts[-1] if prompts else None,
            "ampTimeline": timeline}


class IncompleteRange(Refusal):
    """The adapter reports a lead range but cannot account for all its messages."""


def lead_page(lead, host):
    """Older adapters supply only specialist ranges. A claimed lead range must be complete before any use."""
    conversation = lead["handle"]
    cursor = lead.get("cursors", {}).get("lead", {})
    pages = [r for r in host.get("ranges", []) if r.get("conversation") == conversation]
    if not pages and not cursor:
        return None
    page = pages[0] if len(pages) == 1 else {}
    ids = page.get("messages")
    originals = [m.get("id") for m in host.get("messages", []) if m.get("conversation") == conversation]
    if (page.get("complete") is not True or page.get("after") not in (None, cursor.get("through"))
            or not isinstance(ids, list) or not all(map(text, ids)) or len(set(ids)) != len(ids)
            or page.get("through") != (ids[-1] if ids else page.get("after"))
            or not all(map(text, originals)) or len(set(originals)) != len(originals) or not set(ids) <= set(originals)):
        raise IncompleteRange("incomplete lead range")
    return page


READERS = {CLAUDE: claude_snapshot, "Amp": amp_snapshot}


def lead_host(run):
    """The host whose own record of the lead conversation this command can read, or None."""
    return session_host(getattr(run, "lead", {}).get("handle"))


def session_host(handle):
    if text(handle):
        if os.getenv("CLAUDE_CODE_SESSION_ID") == handle:
            return CLAUDE
        if os.getenv("AMP_CURRENT_THREAD_ID") == handle:
            return "Amp"


def adapter_file(root, lead):
    """(what the file ORCHESTRATE_OBSERVATIONS names holds, None) when it is this lead's, (None, what is wrong with it)
    when it cannot be used, and (None, None) when the variable names no file."""
    named = os.getenv("ORCHESTRATE_OBSERVATIONS")
    if not named:
        return None, None
    path = Path(named)
    try:
        if not path.is_absolute():
            fault = "is not an absolute path"
        elif not path.is_file():
            fault = "does not exist or is not a file"
        elif Path(root).resolve() in path.resolve().parents:
            fault = "is inside the repository"
        else:
            host = json.loads(path.read_bytes())
            if not (isinstance(host, dict) and text(host.get("host")) and isinstance(host.get("owners"), dict)):
                fault = "does not hold a host name and the goals' owners"
            elif host.get("lead") != lead:
                fault = "is for another lead"
            else:
                return host, None
    except (OSError, ValueError, TypeError):
        fault = "cannot be read as JSON"
    return None, f"ORCHESTRATE_OBSERVATIONS names a file that {fault}"


def own_adapter(root, lead):
    """The file the lead's adapter names, when it is this lead's; else None. adapter() checks the rest of it before
    anything is read from it."""
    return adapter_file(root, lead)[0]


def adapter_fault(run):
    """What is wrong with the file named for this run's lead, or None."""
    return adapter_file(run.meta.get("root"), getattr(run, "lead", {}).get("id"))[1]


def built_in(harness, saved):
    """The reader of this recorder's own that the harness name means, by the names discovery saved, or None."""
    key = harness_facts.find(saved, harness)
    known = {harness_facts.slug(harness), *(harness_facts.names(key, saved[key]) if key else ())}
    return next((name for name in READERS if harness_facts.slug(name) in known), None)


def adapter_fact(saved, harness):
    """(the saved key that name means, what discovery records there as evidence.adapter), either None when it has none."""
    key = harness_facts.find(saved, harness)
    facts = saved[key] if key else None
    evidence = facts.get("evidence") if isinstance(facts, dict) else None
    return key, evidence.get("adapter") if isinstance(evidence, dict) else None


def set_up_for(run):
    """The built-in reader of the harness init recorded, or None for another harness. A run that recorded no name,
    as one set up without --harness, means Amp's: its reader was tried before runs recorded one."""
    harness = run.meta.get("harness")
    try:
        if harness is None:  # the lead's one inbox reads a view of its runs, which carries no harness
            harness = json.loads((Path(run.workspace) / "state.json").read_bytes())["run"]["harness"]
    except (OSError, ValueError, KeyError, TypeError):
        return "Amp"
    if harness == "unknown":
        return "Amp"
    try:
        saved = (harness_facts.load(run.meta["root"]) or {}).get("harnesses", {})
    except ValueError:
        saved = {}
    return built_in(harness, saved)


def reader_for(harness, saved, writer, adapter=None):
    """What init records as the run's reader: whether the lead's conversation can be read there, by this recorder or
    through the harness's adapter, which adapter is when init found its file. None, which takes nothing on the lead's
    word, when init was not told the harness."""
    if adapter or session_host(writer):  # one can read it now, whatever the harness was called
        return True
    if harness == "unknown":
        return None
    if text(adapter_fact(saved, harness)[1]):
        return True
    return built_in(harness, saved) is not None


def takes_leads_word(run):
    """Whether delivery and design rulings rest on the lead's word here. The run decided it when it was set up, and
    nothing in the environment loosens that: a named adapter file only tightens it, and one that cannot be used never
    falls back to the word. A run with no record takes neither."""
    return run.meta.get("reader") is False and not os.getenv("ORCHESTRATE_OBSERVATIONS")


# What rests on the lead's word is recorded under this host. It never carries a grant, control or limit.
LEDGER = "ledger"
NEVER_SENT = "absent"  # as a receipt: the claimed message was never sent


def listed(claim, ref):
    """The delivery entry for a claim when the receipt is all there is."""
    return {"id": ref, "claim": claim["id"], "to": claim["destination"], "card": claim["card"], "at": claim["at"],
            "where": ref, "state": "absent" if ref == NEVER_SENT else "delivered", "complete": True}


def ledger_proof(run, entry, principal, conversation, part, source):
    """The ledger's own record of an answer or a veto, for --purpose design and nothing else."""
    ruling = entry["ruling"]
    conversation = conversation or run.lead["handle"]
    source = ruling["where"] or source  # an import or veto may not say where
    return {"id": identity(LEDGER, conversation, source, part), "host": LEDGER, "conversation": conversation,
            "source": source, "part": part, "author": principal, "at": ruling["at"],
            "observedAt": datetime.now(timezone.utc).isoformat(), "revision": "0",
            "digest": hashlib.sha256(ruling["text"].encode()).hexdigest(),
            "ownershipRevision": run.lead["ownershipRevision"], "restrictions": None,
            "permission": {"kind": "veto" if entry["status"] == "vetoed" else "ruling", "goal": run.goal["id"],
                           "scope": "goal", "purpose": "design", "decision": entry["id"]}}


def adapter(run):
    """Only the lead's adapter sets this environment. No command accepts a path or a claim of authorship."""
    live = lead_host(run)
    # A variable another conversation left behind sends no run of another harness to that harness's reader.
    inherited = not live and os.getenv("AMP_CURRENT_THREAD_ID") and set_up_for(run) == "Amp"
    if "ORCHESTRATE_OBSERVATIONS" not in os.environ and (live or inherited):
        return READERS[live or "Amp"](run)
    host, fault = adapter_file(run.meta["root"], run.lead["id"])
    try:
        if host is None:
            raise ValueError
        for key in ("ampTimeline", "prompts", "rewound"):  # Only a built-in reader can supply these.
            host.pop(key, None)
        if (host.get("lineage") != run.lead["lineage"]
                or host.get("ownershipRevision") != run.lead["ownershipRevision"]
                or not isinstance(host["owners"].get(run.goal["id"], []), list)):
            raise ValueError
        for key in ("messages", "rules", "ranges", "deliveries", "destinations"):
            if not isinstance(host.get(key, []), list) or not all(isinstance(m, dict) for m in host.get(key, [])):
                raise ValueError
    except (OSError, ValueError, TypeError):
        raise Refusal("original host observation unavailable for this ownership revision; retain the proposal "
                      "with intake and ask once for confirmation through a verifiable channel"
                      + (f". {fault}" if fault else ""))
    # A file never speaks for a lead conversation that can be read, whatever host it names.
    if live := live or next((name for name in READERS if name.casefold() == host["host"].casefold()), None):
        # Keep specialist evidence, but never let a saved control outlive its original.
        fresh = READERS[live](run)
        saved = [m for m in host.get("messages", []) if isinstance(m.get("parts"), dict)
                 and not any(isinstance(p, dict) and p.get("kind") in ("grant", "revoke", "cancel")
                             for p in m["parts"].values())]
        for message in fresh["messages"]:
            # A separate adapter may supply richer part semantics, never a substitute for the original.
            matches = [m for m in saved if all(m.get(k) == message[k] for k in
                       ("conversation", "id", "author", "revision", "at", "text"))]
            if (message["author"] and len(matches) == 1 and message_origin(matches[0]) == "original"
                    and matches[0]["parts"] and not message["edited"]
                    and not any(isinstance(p, dict) and p.get("kind") in ("pause", "resume") for p in matches[0]["parts"].values())
                    and message["parts"]["1"]["kind"] == "request"):
                message["parts"] = matches[0]["parts"]
        host["messages"] = [m for m in saved if m.get("conversation") != run.lead["handle"]] + fresh["messages"]
        host["owners"].update(fresh["owners"])
        host.update(host=live, through=fresh.get("through"), prompts=fresh.get("prompts", []))
        host.update({key: fresh[key] for key in ("ampTimeline", "rewound") if key in fresh})
    elif page := lead_page(run.lead, host):
        host["through"] = page["through"]
        known = {r["source"] for r in run.lead.get("intake", {}).values() if r.get("direct")}
        known.update(page["messages"])
        host["messages"] = [m for m in host.get("messages", []) if m.get("conversation") != run.lead["handle"]
                            or m["id"] in known]
    else:
        host.pop("through", None)
    return host


def identity(host, conversation, source, part):
    if not all(map(text, (host, conversation, source, part))):
        raise Refusal("missing stable source identity; inspect the original before routing")
    return digest([host, conversation, source, part])[:24]


def earlier_observations(goal):
    """Owner messages recorded before intake cited message IDs. Their revision holds the ID."""
    routes = goal.get("routes", {}).values()
    links = [*goal.get("rulings", {}).values(), *goal.get("directives", []), *routes]
    found = [*(link.get("observation") for link in links), *(r.get("answer") for r in routes),
             *goal.get("deferrals", {}).values(), goal.get("parallel")]
    for old in {proof["id"]: proof for proof in found if proof}.values():
        if (old["host"] == "Amp" and re.fullmatch(r"M-\w+:\d+", old["revision"])
                and old["permission"]["kind"] not in ("grant", "revoke", "cancel")):
            yield old


def earlier_original(run, host, key):
    """Return the unedited message behind an earlier reference, with the terms its receipt recorded."""
    old = next((o for o in earlier_observations(run.goal) if o["id"] == key), None)
    if not old:
        return []
    receipt = run.lead.get("originals", {}).get(digest([old[k] for k in ("host", "conversation", "source")]), {})
    if (any(receipt.get(k) != old[k] for k in ("author", "revision", "digest", "at"))
            or receipt["parts"].get(old["part"]) != digest([old["permission"], old["restrictions"]])):
        return []
    return [{**m, "id": old["source"], "revision": old["revision"], "parts": {old["part"]: old["permission"]}}
            for m in host.get("messages", []) if m.get("id") == old["revision"].split(":")[0]
            and m.get("conversation") == old["conversation"] and m.get("edited") is False and m["at"] == old["at"]
            and hashlib.sha256(m["text"].encode()).hexdigest() == old["digest"]]


class LeadGap(Refusal):
    """The lead's own messages are incomplete, so no answer in them can be rechecked yet."""


def observe(run, source, conversation, part, principal, *, rule=False, words=None, host=None, member=None):
    if host is None:
        host = adapter(run)
    conversation = "host-rule" if rule else conversation or run.lead["handle"]
    key = identity(host["host"], conversation, source, part)
    if recorded_view.get() and host["host"] == "Amp" and conversation == run.lead["handle"]:
        if not run.lead.get("cursors", {}).get("lead", {}).get("gap", True):
            for item in run.lead.get("intake", {}).values():
                proof = item.get("projection")
                if (proof and not item.get("replaced") and proof["id"] == key and proof["author"] == principal
                        and proof["permission"].get("purpose") != "budget"
                        and proof["ownershipRevision"] == run.lead["ownershipRevision"] and words is None):
                    return proof
            for proof in run.lead.get("earlierProofs", []):
                if (proof["id"] == key and proof["author"] == principal and words is None
                        and proof["permission"]["goal"] == run.goal["id"]
                        and proof["permission"]["scope"] in ("goal", member or run.workspace.name)
                        and proof["ownershipRevision"] == run.lead["ownershipRevision"]):
                    return proof
        raise Refusal("refresh the lead's original observations with resume")
    matches = [m for m in host.get("rules" if rule else "messages", []) if m.get("id") == source
               and (rule or m.get("conversation") == conversation)]
    if not matches and not rule and host["host"] == "Amp" and conversation == run.lead["handle"]:
        matches = earlier_original(run, host, key)
    if len(matches) != 1:
        if host["host"] in LOOKUP:
            command, forms = LOOKUP[host["host"]]
            raise Refusal(f"run intake.py {command} <workspace> in the lead conversation; use --source-ref with the "
                          "unedited owner's message ID and --principal with its author. For missing scope, ask for "
                          f"one direct confirmation in the form in {forms}")
        raise Refusal("need one matching original host observation; reconcile missing or conflicting sources")
    original = matches[0]
    if message_origin(original) != "original" or original.get("truncated") or original.get("deleted"):
        raise Refusal("a relay or incomplete observation cannot authorize an action")
    if not text(original.get("revision")) or not text(original.get("text")):
        raise Refusal("the original host observation needs exact words and a stable revision")
    if words is not None and original["text"] != words:
        raise Refusal("the words differ from the observed original; reconcile the edit")
    observed = moment(original.get("observedAt"))
    if moment(original.get("at")) > observed:
        raise Refusal("the observation predates the original")
    if not text(principal) or original.get("author") != principal:
        raise Refusal("the principal is not the observed author; verify the byline or ask for a fresh direct message")
    if not rule and principal not in host["owners"].get(run.goal["id"], []):
        raise Refusal("the observed author does not own this goal")
    parts = original.get("parts")
    permission = parts.get(part) if isinstance(parts, dict) else None
    if host["host"] in LOOKUP and isinstance(permission, dict) and permission.get("purpose") == "budget":
        raise Refusal(LAUNCH_CARD)
    if member and member != "goal" and member not in run.goal["members"]:
        raise Refusal("the observed source belongs to another goal")
    if (not isinstance(permission, dict) or "ampStamp" in permission
            or not text(permission.get("kind")) or permission.get("goal") != run.goal["id"]
            or permission.get("scope") not in ("goal", member or run.workspace.name)):
        raise Refusal("the observed source part does not authorize this goal or run")
    if permission["kind"] == "ruling" and all_recommended(original["text"]):
        link = run.goal.get("rulings", {}).get(permission.get("decision"))
        if not link or link["observation"]["id"] != key:
            raise Refusal(NUMBERED_REPLY)
    if rule and (original.get("active") is not True or not text(original.get("restrictions"))
                 or original.get("requiresOwner") is not False or permission.get("action") not in ("archive", "launch")):
        raise Refusal("revoked or restricted host rule; a rule cannot supply owner consent")
    return {"id": key, "host": host["host"], "conversation": conversation, "source": source, "part": part,
            "author": principal, "at": original["at"], "observedAt": original["observedAt"],
            "revision": original["revision"], "digest": hashlib.sha256(original["text"].encode()).hexdigest(),
            "ownershipRevision": run.lead["ownershipRevision"], "permission": permission,
            "restrictions": original.get("restrictions") if rule else None}


def same(left, right):
    return {**left, "observedAt": None} == {**right, "observedAt": None}


def require(proof, **fields):
    if any(proof["permission"].get(key) != value for key, value in fields.items()):
        why = "the original observation does not authorize this action, target or scope"
        if proof["host"] in LOOKUP and fields.get("kind") in ("grant", "revoke", "cancel", "pause", "resume"):
            command, forms = LOOKUP[proof["host"]]
            why += (f"; run intake.py {command} <workspace> to check the original and scope. If missing, "
                    f"ask for a fresh direct message in the exact form in {forms}")
        raise Refusal(why)


def grant_source(run, args):
    if not args.authenticated or args.source_channel not in lifecycle.AUTHORITATIVE:
        raise Refusal("a quotation is not a grant. Supply the original with --source-channel owner-direct "
                      "--authenticated --source-ref <message-id> --principal <owner-id> and matching scope")
    proof = observe(run, args.source_ref, args.conversation, args.part, args.principal,
                    rule=args.source_channel == "host-rule")
    if args.revoke:
        require(proof, kind="revoke", grant=args.revoke)
    else:
        require(proof, kind="grant", action=args.action, target=args.target, recipient=args.recipient,
                until=args.until, effect="deny" if args.deny else "allow")
    return proof


def picked(run, proof):
    """The option of the card an answer picks, or None."""
    import amp_cards
    import decisions
    import quality
    permission = proof["permission"]
    entry = quality.entry(run.ledger, permission.get("decision"))
    if permission["kind"] != "ruling" or not entry or decisions.in_force(entry) != "ruling":
        return None
    letter = permission.get("choice")
    if letter is None and proof["host"] == LEDGER:
        chosen = decisions.details(run.ledger, entry["id"])["choice"]
        letter = None if chosen is None else decisions.letter(chosen)
    elif letter is None:  # an adapter that names no option: only a reply that is nothing but choices picks one
        try:
            letter = amp_cards.choices(entry["ruling"]["text"]).get(entry["id"])
        except Refusal:
            return None
    return next((o for i, o in enumerate(entry["options"]) if decisions.letter(i) == letter), None)


def option_text(option):
    """An option's own words, without what the card prints after them."""
    return getattr(option, "parts", {}).get("text", option)


def letter_terms(run, proof):
    """The grant stored on the option an answer picks, or None. The card printed it, so the owner read it."""
    return getattr(picked(run, proof), "parts", {}).get("grant")


def on_leads_word(run, proof):
    """Whether nothing here shows the owner gave this answer, so it can carry no permission."""
    return run.meta.get("reader") is False or proof["host"] in LOOKUP and "ampStamp" not in proof["permission"]


def typed_line(run, terms):
    return (f"`Allow {terms['action']} on {terms['target']} for goal {run.goal['id']}"
            + (f" until {terms['until']}`" if "until" in terms else "`"))


def check_letter_card(run, entry):
    """Refuse a card whose letter could give nothing here, before the owner sees it."""
    lines = [typed_line(run, option.parts["grant"]) for option in (entry or {}).get("options", [])
             if getattr(option, "parts", {}).get("grant")]
    if lines and run.meta.get("reader") is False:
        raise Refusal(f"{entry['id']}: this run cannot read the owner's messages, so a letter gives no permission here. "
                      f"Leave the grant out of the card and ask the owner to send this line alone: {' or '.join(lines)}")


def grant_by_letter(run, data, proof):
    """Record in data the grant a verified answer gives, as the owner's typed line would. Returns what to report."""
    if not (terms := letter_terms(run, proof)):
        return {}
    action, target, until = terms["action"], terms["target"], terms.get("until")
    if until and lifecycle.moment(until) <= datetime.now(timezone.utc):
        return {"noGrant": f"{action} on {target} was allowed until {until}, which has passed; ask again if it is still needed"}
    if on_leads_word(run, proof):
        raise Refusal("the recorder cannot check this answer in the owner's own message, so the letter gives no permission. "
                      f"Ask the owner to send this line alone and record it with grant: {typed_line(run, terms)}. To settle "
                      f"the question itself, ask it on a card without the grant and supersede {proof['permission']['decision']}")
    source = {"channel": "owner-direct", "ref": proof["source"], "observation": proof}
    return {"grant": lifecycle.record_grant(data, proof["author"], action, target, source, until=until,
                                            authenticated=True)[1]}


def current_grants(run, data):
    """Verify whichever observation permits acting: the grant itself or the release of a prohibition."""
    host = None
    for grant in data["grants"]:
        denial = grant["effect"] == "deny"
        if denial and not grant["revoked"]:
            yield grant
            continue
        source = grant["source"]
        record = grant["revoked"] if denial else source
        valid = False
        if old := record.get("observation"):
            ref = record["source"] if denial else source["ref"]
            try:
                if old["permission"]["kind"] == "ruling":  # given by a card's letter
                    import presentation
                    proof = presentation.refresh(run, old)
                    terms = letter_terms(run, proof) or {}
                    if any(terms.get(k) != grant[held] for k, held in
                           (("action", "action"), ("target", "target"), ("until", "validUntil"))):
                        raise Refusal("the answer no longer gives this grant")
                else:
                    host = host or adapter(run)
                    proof = observe(run, ref, old["conversation"], old["part"], grant["principal"],
                                    rule=source["channel"] == "host-rule", host=host)
                    if denial:
                        lifecycle.check_revocation(grant, proof)
                    else:
                        require(proof, kind="grant", action=grant["action"], target=grant["target"],
                                recipient=grant["scope"], until=grant["validUntil"], effect=grant["effect"])
                valid = same(old, proof)
            except (Refusal, lifecycle.LifecycleError):
                valid = False
        if valid:
            yield grant
        elif denial:
            yield {**grant, "revoked": None}


def require_command_grant(run, proof):
    """A different grant for the same action cannot answer this card. All denials still apply."""
    grants = list(current_grants(run, lifecycle.load(run.workspace)))
    for grant in grants:
        source = grant["source"]
        original = source.get("observation", {})
        if (grant["effect"] == "allow" and source["channel"] == "owner-direct"
                and all(original[k] == proof[k] for k in ("host", "conversation", "source", "author", "at", "digest"))):
            matching = [g for g in grants if g["effect"] == "deny" or g == grant]
            if lifecycle.authorize(None, grant["action"], grant["target"], matching)[0]:
                return
    raise Refusal("The command card needs a live grant from this exact owner message.")


def recorded_instruction(goal, proof, *, decline=False):
    """A withdrawn proposal may still be declined, but it no longer authorizes work."""
    import directives
    events = directives.instructions(goal).values() if decline else directives.obligations(goal)
    return any(d["id"] == proof["id"] and same(d["observation"], proof) for d in events)


def launch_holds(run, data):
    """Only hold the dependent assignment. A discussion or a quotation never authorizes production."""
    held = {}
    grants = list(current_grants(run, data))
    for name, task in run.tasks.items():
        if grants and (why := lifecycle.launch_denial(grants, name, run.at.isoformat())):
            held[name] = why
            continue
        if rule := task.get("launchRule"):
            matching = [g for g in grants if g["source"]["channel"] == "host-rule" and g["source"]["ref"] == rule]
            if not lifecycle.authorize(None, "launch", name, matching, run.at.isoformat())[0]:
                held[name] = f"Recheck the kickoff rule {rule} and its effective restrictions before launching {name}."
        if request := task.get("request"):
            import routing
            item = getattr(run, "lead", {}).get("intake", {}).get(request, {})
            if item.get("direct"):
                route = routing.effective_route(run.workspace.parent, run.lead, run.goal, item,
                                                {run.workspace.name: run.tasks})
            else:
                route = getattr(run, "goal", {}).get("routes", {}).get(request)
                if route and (route["ownershipRevision"] != run.lead["ownershipRevision"]
                              or route.get("observation", {}).get("permission", {}).get("intent") != "implement"):
                    route = None
            if (not route or route["disposition"] != "attach" or route["link"] != name
                    or item.get("run") != run.workspace.name):
                held[name] = f"Verify and route implementation request {request} before launching {name}."
                continue
            if route.get("internal"):
                if not routing.internal_current(run, route):
                    held[name] = f"Recheck the unverified request {request} before launching {name}."
                continue
            proof = route["observation"]
            if not item.get("direct") and not recorded_instruction(run.goal, proof):
                held[name] = (f"The instruction for {request} is missing or superseded. Retire {name} or attach "
                              "a current implementation request and sync the plan.")
                continue
            try:
                fresh = observe(run, proof["source"], proof["conversation"], proof["part"], proof["author"])
                if not same(proof, fresh):
                    raise Refusal("the implementation request changed; reconcile it before launching")
            except Refusal as err:
                held[name] = str(err)
    return held


def control_time(event):
    return moment((event.get("observation") or event)["at"])


def pauses(run, live=True):
    """Replay the owner's order, keeping record order only for equal timestamps. Without live, a release counts as the
    run recorded it, unless that run noticed since that it no longer holds: a lead below cannot read the owner's messages
    to the lead above, which adapter gives to that lead alone."""
    held = {}
    host = None
    controls = (e for e in run.goal.get("directives", []) if e["kind"] in ("pause", "resume"))
    for event in sorted(controls, key=control_time):
        scope = event.get("scope", "goal")
        if event["kind"] == "pause":
            held[scope] = event
        elif held.get(scope, {}).get("source") == event["pauseRef"]:
            held[scope] = {**held[scope], "disputedRelease": event["source"]}
            if not (old := event.get("observation")):
                continue
            if not live:
                if event["source"] not in noticed(*goal_runs(run)):
                    held.pop(scope)
                continue
            try:
                host = host or adapter(run)
                fresh = observe(run, event["source"], old["conversation"], old["part"], event["principal"],
                                host=host, member=scope)
                require(fresh, kind="resume", scope=scope, pauseRef=event["pauseRef"])
            except Refusal:
                continue
            if same(old, fresh):
                held.pop(scope)
    return held


def goal_runs(run):
    """The workspace of every run of this run's goal, its own first."""
    found = store.runs_of(store.records_of(run.workspace), {run.goal["id"]})[0] if hasattr(run, "goal") else []
    return [run.workspace, *(path for path in found if path.resolve() != run.workspace.resolve())]


def noticed(*workspaces):
    """The releases and S4 answers these runs found changed or gone when they last read the owner's messages."""
    found = set()
    for path in (Path(workspace) / "noticed.json" for workspace in workspaces):
        try:
            found.update(json.loads(path.read_bytes())["releases"])
        except FileNotFoundError:
            continue
        except (ValueError, KeyError, TypeError):
            raise Refusal(f"{path} cannot be read; its lead deletes it, then runs next")
    return found


def notice(workspace, load):
    """Keep, for the runs below, which releases of a pause or prohibition no longer hold here, and whether the newest
    answer to S4 on a card does. A command that cannot read the owner's messages notices nothing. One that reads only what
    the last resume saved adds releases, and never takes back.
    The file stands apart from the run's token, so noticing makes no --seen stale."""
    lifted = [g for g in lifecycle.load(workspace)["grants"] if g["effect"] == "deny" and g["revoked"]]
    goal = store.lineage(workspace)[0]
    released = lifted or any(e["kind"] == "resume" for e in goal.get("directives", []))
    if not released and not goal.get("rulings"):
        return
    import directives
    import stack
    run = load(workspace)
    if not (answer := stack.newest_answer(run)) and not released:
        return
    saved_only = adapter(run)["host"] == "Amp" and recorded_view.get()
    found = {held["disputedRelease"] for held in pauses(run).values() if "disputedRelease" in held}
    standing = {g["id"] for g in current_grants(run, {"grants": lifted}) if not g["revoked"]}
    found |= {g["revoked"]["source"] for g in lifted if g["id"] in standing}
    if answer and not saved_only:
        try:
            directives.authority(run, answer, "design")
        except Refusal:
            found.add(run.goal["rulings"][answer]["observation"]["source"])
    before = noticed(run.workspace)
    if saved_only:
        found |= before
    if found != before:
        store.atomic_write(run.workspace / "noticed.json", store.encode({"schemaVersion": 1, "releases": sorted(found)}), False)


def event_for(run, args, host):
    proof = observe(run, args.source_ref, args.conversation, args.part, args.principal, words=args.text, host=host)
    if proof["permission"]["kind"] == "request" and args.kind == "directive" and host["host"] in LOOKUP:
        require(proof, edited=False, scope=args.scope)
    else:
        require(proof, kind=args.kind, scope=args.scope)
    event = {"kind": args.kind, "source": args.source_ref, "principal": args.principal, "text": args.text,
             "scope": args.scope, "observation": proof, "id": proof["id"]}
    if args.kind == "resume":
        if not args.pause_ref:
            raise Refusal("resume requires --pause-ref naming the pause's source message")
        require(proof, pauseRef=args.pause_ref)
        current = run.pauses.get(args.scope)
        if current and current["source"] == args.pause_ref and moment(proof["at"]) < control_time(current):
            raise Refusal("the release predates the pause it names")
        event["pauseRef"] = args.pause_ref
    elif args.pause_ref:
        raise Refusal("--pause-ref belongs only to record --kind resume")
    if args.kind == "pause":
        condition = proof["permission"].get("release")
        if not text(condition):
            raise Refusal("a pause requires the observed release condition")
        event["release"] = condition
    if args.kind in ("directive", "correction"):
        event["changed"] = args.kind == "correction" or proof["permission"].get("changed") is not False
    if args.kind in ("delivery", "cancel", "release-lead") and args.scope != "goal":
        raise Refusal("this action requires goal-wide authority")
    if args.kind == "withdraw":
        event["run"] = run.workspace.name
    return event


def remember(run, proof):
    """An edit to any part of the same original requires inspection before a second use."""
    originals = run.lead.setdefault("originals", {})
    key = digest([proof[k] for k in ("host", "conversation", "source")])
    signature = {k: proof[k] for k in ("author", "revision", "digest", "at")}
    receipt = originals.setdefault(key, {**signature, "parts": {}})
    part = digest([proof["permission"], proof["restrictions"]])
    if (any(receipt[k] != v for k, v in signature.items())
            or receipt["parts"].setdefault(proof["part"], part) != part):
        raise Refusal("conflicting source revision; reconcile the edit before acting")
    if proof["host"] == "Amp" and "ampStamp" in proof["permission"]:
        run.lead.setdefault("ampReplies", {})[proof["source"]] = proof["permission"]["ampStamp"]
    if proof["conversation"] != "host-rule":
        owner = {"host": proof["host"], "principal": proof["author"], "goal": run.goal["id"],
                 "ownershipRevision": proof["ownershipRevision"]}
        if owner not in run.lead["principals"]:
            run.lead["principals"].append(owner)


def save(run, label, *, data=None):
    records = store.records_of(run.workspace)
    writes = []
    for path, record in ((store.lead_path(records, run.lead["id"]), run.lead),
                         (store.goal_path(records, run.goal["id"]), run.goal),
                         (run.workspace / lifecycle.SIDECAR, data)):
        if record is None:
            continue
        if path.exists() and json.loads(path.read_bytes()) == record:
            continue
        if record is not data:
            record["revision"] += 1
        writes.append((path, store.file_sha(path), store.encode(record)))
    if writes:
        store.commit(records, label, writes)
        store.changed(run.workspace)
    return bool(writes)


def save_first_range(records, run, goals, before):
    """Pin the first complete Amp projection. Never hold the writer lock across a host lookup."""
    lead = run.lead
    with store.records_lock(records):
        current, path, fault = store.find_lead(records, lead["handle"])
        if (fault or store.pending(records) or digest(current) != before
                or store.goals_of(records, lead["id"]) != (goals, [])):
            raise Refusal("the recorder advanced during lookup; check intake again")
        store.require_binding(records, current)
        store.check_members(records, current)
        store.check_store_history(records, current, os.getenv(store.STORE_ENV))
        lead["revision"] += 1
        store.commit(records, "first-intake", [(path, store.file_sha(path), store.encode(lead))])
        store.saved(run.workspace)


def pending_state(args):
    """Recorded checks and fresh looks after the initial Amp boundary are read-only."""
    import routing

    result = {"state": "not-lead", "requests": [], "held": [], "unverified": []}
    records = args.root.resolve() / ".orchestrate"
    store.require_consistent_history(records)
    lead, _, fault = store.find_lead(records, args.handle)
    if fault or store.pending(records):
        raise Refusal("recover the lead first")
    if not lead or lead["status"] != "active":
        return result
    goals, faults = store.goals_of(records, lead["id"])
    if faults or not goals:
        raise Refusal("restore the goal records")
    if args.tool is not None:
        import amp_gate
        run = routing.open_reader(records, lead, goals)
        if not run:
            return result
        if amp_gate.allowed(records.parent, json.loads(args.tool)):
            return {**result, "state": "clear"}
        cursor = lead.get("cursors", {}).get("lead", {})
        if args.recorded and not cursor.get("gap") and args.message_id and args.message_id != cursor.get("through"):
            return {**result, "state": "unknown", "beforeResume": True}
    else:
        run = routing.lead_reader(records, lead, goals)
    first = not args.recorded and "untracked" not in lead.get("cursors", {}).get("lead", {})
    before = digest(lead) if first else None
    if not args.recorded and not routing.capture(run):
        raise Refusal("no lead range")
    cursor = lead.get("cursors", {}).get("lead", {})
    if (cursor.get("gap", True) or cursor.get("ownershipRevision") != lead["ownershipRevision"]
            or (args.recorded and not args.message_id) or (args.message_id and args.message_id != cursor["through"])):
        raise Refusal("resume to verify the current event")
    if first and "untracked" in cursor:
        save_first_range(records, run, goals, before)
    todo = routing.direct_pending(records, lead, goals)
    pending = [item["id"] for item in todo if not item.get("waiting")]
    held = [item["id"] for item in todo if item.get("waiting")]
    if pending and args.tool is not None:
        result["message"] = amp_gate.rejection(run, pending[0])
    return {**result, "state": "pending" if pending else "clear", "requests": pending, "held": held,
            "unverified": [item["id"] for item in todo if item["unverified"]]}


@invocation()
def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="Inspect owner intake without printing the owner's words.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("amp-sources").add_argument("workspace", type=Path)
    commands.add_parser("claude-sources", help="list the messages typed and the cards shown in this session"
                        ).add_argument("workspace", type=Path)
    confirm = commands.add_parser("confirm", help="render earlier design cards and rulings for the owner")
    confirm.add_argument("workspace", type=Path)
    confirm.add_argument("decisions", nargs="+")
    query = commands.add_parser("pending", help="0 clear or not-lead, 1 pending, 2 unknown")
    query.add_argument("--root", type=Path, required=True)
    query.add_argument("--handle", required=True)
    query.add_argument("--message-id", help="require coverage through this host event")
    query.add_argument("--recorded", action="store_true", help="local only after resume; requires --message-id")
    query.add_argument("--tool", help="passed by an adapter's hook: whether pending work blocks this command or these paths")
    args = parser.parse_args(argv)
    if args.command == "pending":
        try:
            result = pending_state(args)
        except (Refusal, OSError, ValueError, KeyError, TypeError, AttributeError):
            result = {"state": "unknown", "requests": [], "held": [], "unverified": []}
        print(json.dumps(result))
        raise SystemExit({"pending": 1, "unknown": 2}.get(result["state"], 0))

    import amp_cards
    import run as recorder
    try:
        run = recorder.Run(args.workspace)
        live = {"claude-sources": CLAUDE, "amp-sources": "Amp"}.get(args.command) or lead_host(run)
        if not live:
            raise Refusal("run confirm in the active lead's own conversation")
        snapshot = READERS[live](run)
        if args.command == "confirm":
            print(amp_cards.confirmation(run, args.decisions, snapshot["ampTimeline"]["latest"]))
            parser.exit()
    except (Refusal, recorder.Refusal) as error:
        parser.error(str(error))
    sources = [{**{key: m[key] for key in ("id", "author", "revision", "at")}, "kind": m["parts"]["1"]["kind"]}
               for m in snapshot["messages"]]
    print(json.dumps(sources + list(amp_cards.sources(run, snapshot))))


if __name__ == "__main__":
    import intake  # Use the same invocation context as the recorder modules that import intake.
    intake.main()
