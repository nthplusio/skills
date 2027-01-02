#!/usr/bin/env python3
"""Record an orchestrated run: check the plan, say what may launch, record what did.

Usage:
  run.py init <workspace> --writer ID [--run-id ID] [--harness NAME] [--root DIR] [--depth N] [--watchdog]
  run.py check <workspace> [--root DIR] [--depth N]
  run.py sync <workspace> --writer ID [--refresh-settings [--models FILE]] [--root DIR] [--watchdog | --no-watchdog]
              [--model-event primary-limited|backup-limited|primary-restored|backup-restored --evidence TEXT]
  run.py next <workspace>
  run.py reassess <workspace> --writer ID --seen TOKEN --task NAME --evidence TEXT --approach TEXT [--capability-failure]
  run.py keep-citation <workspace> --writer ID --seen TOKEN --line ID --decision ID --reason TEXT
  run.py review-decisions <workspace> --writer ID --seen TOKEN --impact TEXT [--area ID KIND DETAIL ...]
              [--change ID DIGEST ACTION REASON ...] [--reconsider ID ACTION REASON ...]
  run.py accept-limits <workspace> --writer ID --seen TOKEN --decision ID
  run.py claim-card <workspace> --writer ID --seen TOKEN --decision ID ... [--role ROLE]
  run.py reconcile-card <workspace> --writer ID --seen TOKEN --claim ID --receipt ID
  run.py reply-card <workspace> --writer ID --seen TOKEN --source-ref ID --principal ID --text TEXT [--conversation ID]
  run.py plan-record <workspace> --writer ID --seen TOKEN
  run.py backup <workspace> --writer ID --remote NAME --branch BRANCH --commit SHA
  run.py stop-check <workspace> [--local-command TEXT]... [--wake report|wait|schedule [--until MOMENT]
                            [--authorized-by TEXT]]
  run.py reserve <workspace> --writer ID --task NAME [--reuse HANDLE]
  run.py release <workspace> --writer ID --task NAME [--evidence TEXT]
  run.py dispatch <workspace> --writer ID --task NAME --handle-id ID [--handle-kind KIND] [--model M] [--branch B]
                  [--start-commit SHA] [--where TEXT] [--route shared|push|transfer] [--collect report|wait|check]
                  [--brief FILE] [--candidate-ref REF] [--evidence TEXT] [--reason TEXT]
  run.py inspect <workspace> --writer ID --task NAME... --state working|idle|blocked|unreachable [--note TEXT]
  run.py complete <workspace> --writer ID --task NAME --result finished|error|cancelled [--handoff FILE]
  run.py receipt <workspace> --task NAME [--ref REF | --in-place | --merged SHA [--after SHA]]
  run.py integrate <workspace> --writer ID --task NAME (--commit SHA [--ref REF] | --in-place |
                   --merged SHA [--after SHA])
  run.py note <workspace> --writer ID --message TEXT
  run.py status <workspace> [--out FILE] [--link-prefix URL]
  run.py takeover <workspace> --writer NEW --from OLD
  run.py adopt <workspace> --writer ID --handle-id ID --note TEXT [--handle-kind KIND]
  run.py close <workspace> --writer ID --handle-id ID [--owner-agreed]
  run.py report <workspace>
  run.py reconcile <workspace> [--entry --writer ID]
  run.py observe <workspace> --writer ID --source TEXT --file FILE [--partial] [--scope workers|handle:ID]
                 [--fresh-minutes N] [--observed-at TIME] [--pages N]
  run.py record-close <workspace> --writer ID --seen TOKEN --evidence OBSERVATION
  run.py grant <workspace> --writer ID --seen TOKEN --principal P --source-channel C --source-ref REF --authenticated
               (--action A --target T [--deny] [--until TIME] | --revoke GRANT)
  run.py effect <workspace> --writer ID (--intend ACTION --target T [--base BRANCH] [--detail TEXT] |
                --settle OP --outcome done|absent|failed --evidence TEXT)
  run.py classify <workspace> --writer ID --handle-id ID --as related|unrelated|unknown|retained --note TEXT
                  [--until task:NAME|decision:ID|follow-up:ID]... [--review TEXT]
  run.py except <workspace> --writer ID --task NAME --reason TEXT
  run.py transfer <workspace> --writer NEW --from OLD --grant GRANT --checkpoint DIGEST

The last eight keep the run's worker lifecycle and authority in lifecycle.json beside state.json, through
scripts/lifecycle.py: see references/lifecycle.md.
  run.py leads --root DIR [--handle ID] [--paths | --watchdog | --pause-watchdog] [--store DIR] [--hook HARNESS]
  run.py diagnostic <workspace> --writer ID --seen TOKEN --action ID --input-digest DIGEST
                    (--failed COMMAND [--reason refused|exception|timeout] | --repaired CHECK)
  run.py resume --root DIR --handle ID [--store DIR] [--hook HARNESS] [--page N]
  run.py checkpoint --root DIR --handle ID
  run.py restore --handle ID [--root DIR] [--store DIR]
  run.py import --root DIR [--handle ID]
  run.py handoff check FILE [--verifier] [--target TASK] [--candidate COMMIT]
  run.py handoff write --out FILE (--status S --branch B | --no-branch) --verification V --did TEXT ...
                       (or --verifier --target T --at REF --ran TEXT --finding TEXT ...)

The workspace holds plan.json, which the lead writes, and state.json,
decision-weights.json, report.md, status.json, report-cursor.json, handoffs/ and briefs/, which only this script
writes. Every save refreshes report.md and status.json, the run's one generated view (references/status.md);
report-cursor.json keeps the owner's cursor and the link prefix, which a refresh never moves. It never launches, messages or stops
an agent: the lead does that with the harness's own tools and records the
result here. A running task was dispatched. A fresh host listing or a direct
inspection shows whether its agent is at work. Every writing command but init takes --seen TOKEN, the token the
latest next printed; a write, or an edit to plan.json, makes the token stale.
stop-check reads only. Run it before you end a turn, and after each interruption: it says continue,
awaiting_event, awaiting_owner, blocked or complete, what to do next and, when you wait, how you come back and by
when. It exits 1 for continue. Check canEndTurn even on exit 0: a bounded wait keeps this turn open.
See references/coordination.md for repairs and pauses. checkpoint saves the lead's records to its store.
Every command but leads, resume, checkpoint, restore, import and handoff prints JSON that ends with `rules`, the
standing rules a lead must keep after losing the skill's text. leads prints
plain text for a harness hook to put in front of the lead: a pointer to resume for
a lead with a record, idle or not, a recovery fault for one whose record failed,
and nothing when the handle leads nothing here. A refusal prints one line starting
"error:" on stderr, says what to do next, and exits 1.

The shape of both files is defined once, in assets/plan.schema.json and
assets/state.schema.json, and this script reads those files to check them.
KIND is an agent kind the run's harness has, as harness-discovery saved it in
<root>/.nthplusio-skills/discovery.json, or `lead` for work the lead does
itself. Git is called only to read: commits, changed paths and status.

The repository's ledger of owner decisions (default .nthplusio-skills/decisions.json)
at the root of the Git repository that holds the run's root, is the one every
skill there writes with decision-needed's scripts/decisions.py; this skill
ships a copy. This script only reads it, through that copy: a task of this run
named in an open ask's `blocks` as <rootSlug>/<task> does not launch until the
ask is answered or withdrawn, and the token covers the ledger too. A
decisions.json left in the workspace is not read; next says to move it.
Every save also writes decision-weights.json: for each task with an attempt
still to make, whether only an owner decision could keep it from starting and
which such tasks wait behind it. decisions.py reads it to put open asks in
priority order, and this script lists them in the order decisions.py gives.

init also writes the run's parent link (parent.json) and the lead and goal records it belongs to, beside
the workspace in .orchestrate/leads/ and .orchestrate/goals/, and every save checkpoints them to the lead's
store when it has one; scripts/persistence.py owns those records and references/recovery.md explains them.
resume prints the lead's card from them, also with no run open; restore and import repair and link them.

A final check (a verifier with no verifies) in a Git repository is bound to the integration candidate: dispatch
records the commit its brief names, and its pass counts only while that commit, followed through --candidate-ref
(HEAD by default), still holds everything the run changed. `handoff` is for workers: it writes a handoff with
the recorder's own parser and checks one before it is sent, touching no run. A handoff the recorder cannot read
is resent, not run again: it takes no launch.

Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from contextlib import contextmanager
from copy import copy, deepcopy
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from functools import cached_property, lru_cache, partial
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
sys.dont_write_bytecode = True
import binding  # noqa: E402
import harness_facts  # noqa: E402
import intake  # noqa: E402

DECLARATION = SKILL / "config" / "orchestrate.section.json"
ASSETS = SKILL / "assets"
SCHEMA_VERSION = 11
RESULT_STATUS = {"finished": "handed-off", "error": "error", "cancelled": "cancelled"}  # a task's status for each result
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
PASSED = ("live-ui-verified", "unit-test-verified", "type-check-only")
VERDICTS = PASSED + ("verifier-blocked", "verifier-failed", "not-verified")
STATUSES = ("success", "partial", "blocked")
INSPECTED = ("working", "scheduled", "idle", "blocked", "unreachable")  # what the lead saw of a running task's agent
STALLED = INSPECTED[2:]  # the agent is not at work, so the task is not running whatever its status says
CHECK_MINUTES = 30  # limits.check_minutes for a run whose saved settings predate it
# The handoff headings the recorder reads, which every first brief must therefore hold: a worker's, then a verifier's.
READ_HEADINGS = {False: ("Status", "Branch", "Verification"), True: ("Verification", "Target")}
RESEND = "Ask the agent to resend its handoff in the handoff format; do not edit it yourself."
TERMS = ("delegate", "helper")  # the pack's own names for an agent a lead can start
# Accepted when harness-discovery saved no agents for the run's harness. Nothing is known about them.
FALLBACK_KINDS = {"thread": "delegate", "subagent": "helper"}
LEDGER = "decisions.json"  # a workspace ledger from before the repository's; next says to move its entries
CURSOR = "report-cursor.json"  # the owner's cursor and the link prefix; refreshing report.md never moves them
WEIGHTS = "decision-weights.json"  # what decisions.py reads of this run to order the open asks
AUTHORITY_HINT = ('add "authority": {"pushBranches": true|false, "openPullRequest": true|false, '
                  '"offLimits": ["<system>", ...]} to plan.json with what the owner allowed')


class Refusal(Exception):
    """A request this script will not record; the message says what to do next.
    A report, when given, is printed as the command's JSON before the error line."""

    def __init__(self, message, report=None):
        super().__init__(message)
        self.report = report


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def read_json(path, what):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Refusal(f"{what} not found at {path}")
    except json.JSONDecodeError as err:
        raise Refusal(f"{what} at {path} is not valid JSON: {err}")


# --------------------------------------------------------------------------
# Shapes: assets/*.schema.json, read by a JSON Schema interpreter small
# enough to hold the keywords those two files use and no others
# --------------------------------------------------------------------------

KEYWORDS = {"$schema", "$defs", "$ref", "title", "description", "errorMessage", "type", "const", "enum", "pattern",
            "minLength", "format", "minimum", "minItems", "required", "properties", "additionalProperties", "items",
            "anyOf", "allOf", "if", "then", "else"}
TYPE_NAMES = {"object": "an object", "array": "a list", "string": "a string", "boolean": "true or false",
              "null": "null", "integer": "a whole number", "number": "a number"}
_schemas = {}


def schema(name):
    if name not in _schemas:
        try:
            _schemas[name] = json.loads((ASSETS / name).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as err:
            raise Refusal(f"this skill's assets/{name} cannot be read ({err}); install the skill again")
    return _schemas[name]


def is_type(value, name):
    if name == "integer":
        return type(value) is int  # stricter than the standard, which also takes 1.0; this script writes none
    if name == "number":
        return type(value) in (int, float)
    return isinstance(value, {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}[name])


def same(a, b):
    return type(a) is type(b) and a == b


def show(value):
    return value if isinstance(value, str) else json.dumps(value)


def is_moment(text):
    try:
        return datetime.fromisoformat(text).tzinfo is not None
    except ValueError:
        return False


def problems(value, rule, home, path=()):
    """Every way value breaks rule, as (path, message) pairs. home names the schema file the rule
    came from, so a $ref with no file name stays inside it. errorMessage, where a rule has one,
    replaces the message for that rule's own type, pattern, length and range."""
    unknown = rule.keys() - KEYWORDS
    if unknown:
        raise Refusal(f"this skill's assets/{home} uses the keyword {sorted(unknown)[0]}, which run.py does not read; "
                      "install the skill again")
    found = []
    if "$ref" in rule:
        file, _, pointer = rule["$ref"].partition("#")
        target = schema(file or home)
        for part in filter(None, pointer.split("/")):
            target = target[part]
        found += problems(value, target, file or home, path)
    own = []
    kinds = rule.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        if not any(is_type(value, kind) for kind in kinds):
            own.append("must be " + " or ".join(TYPE_NAMES[kind] for kind in kinds))
    if "const" in rule and not same(value, rule["const"]):
        own.append(f"must be {show(rule['const'])}")
    if "enum" in rule and not any(same(value, option) for option in rule["enum"]):
        own.append("must be one of " + ", ".join(show(option) for option in rule["enum"]))
    if isinstance(value, str):
        if "pattern" in rule and not re.search(rule["pattern"], value):
            own.append(f"must match the pattern {rule['pattern']}")
        if len(value) < rule.get("minLength", 0):
            own.append("must not be empty" if rule["minLength"] == 1 else f"must have {rule['minLength']} or more characters")
        if rule.get("format") == "date-time" and not is_moment(value):
            own.append("must be a time with its offset, such as 2026-01-31T09:00:00+00:00")
    if type(value) in (int, float) and value < rule.get("minimum", value):
        own.append(f"must be {rule['minimum']} or more")
    if isinstance(value, list) and len(value) < rule.get("minItems", 0):
        own.append(f"must hold at least {rule['minItems']} item(s)")
    if own:
        found.append((path, rule.get("errorMessage") or own[0]))
    if isinstance(value, dict):
        known, extra = rule.get("properties", {}), rule.get("additionalProperties")
        for key in rule.get("required", []):
            if key not in value:
                found.append((path + (key,), "is required"))
        for key in value:
            if key in known:
                found += problems(value[key], known[key], home, path + (key,))
            elif extra is False:
                found.append((path + (key,), "is not a known field"))
            elif isinstance(extra, dict):
                found += problems(value[key], extra, home, path + (key,))
    if isinstance(value, list) and "items" in rule:
        for index, item in enumerate(value):
            found += problems(item, rule["items"], home, path + (index,))
    for part in rule.get("allOf", []):
        found += problems(value, part, home, path)
    if "anyOf" in rule:
        tries = [problems(value, part, home, path) for part in rule["anyOf"]]
        if all(tries):
            # Report the alternative the value came closest to: one whose own type it has.
            inside = [attempt for attempt in tries if all(where != path for where, _ in attempt)]
            if inside:
                found += min(inside, key=len)
            else:
                said = dict.fromkeys(message for attempt in tries for where, message in attempt if where == path)
                found.append((path, rule.get("errorMessage") or ", or ".join(said)))
    if "if" in rule:
        branch = "else" if problems(value, rule["if"], home, path) else "then"
        if branch in rule:
            found += problems(value, rule[branch], home, path)
    return found


def dotted(path):
    out = ""
    for part in path:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out


def state_problems(state):
    """What makes a state.json one this script did not write, each as `field message`."""
    found = problems(state, schema("state.schema.json"), "state.schema.json")
    if not found:  # the two rules the schema's description says live here
        names = [row["name"] for row in state["tasks"]]
        for index, row in enumerate(state["tasks"]):
            if names.index(row["name"]) != index:
                found.append((("tasks", index, "name"), f"repeats {row['name']}"))
            if row["attempts"] != len(row["history"]):
                found.append((("tasks", index, "attempts"),
                              f"is {row['attempts']}, but history holds {len(row['history'])} dispatch(es)"))
    return [f"{dotted(path) or 'the file'} {message}" for path, message in found]


def upgrade(state):
    """Bring a state.json written at an earlier schemaVersion to today's shape, in memory. Returns
    the version it was written at, or None when it is already current. Anything else that is wrong
    is left for the schema to name."""
    meta = state.get("run") if isinstance(state, dict) else None
    if not isinstance(meta, dict) or "schemaVersion" not in meta:
        return None
    version = meta["schemaVersion"]
    if same(version, SCHEMA_VERSION):
        return None
    if not any(same(version, old) for old in range(1, SCHEMA_VERSION)):
        raise Refusal(f"state.json run.schemaVersion is {json.dumps(version)}, and this script reads 1 to "
                      f"{SCHEMA_VERSION}; unsupported version: use the matching runtime and whole-generation recovery")
    rows = state.get("tasks")
    rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    if same(version, 1):
        for key, value in (("root", None), ("authority", None), ("baseline", None),
                           ("agents", {"source": "default", "kinds": fallback_kinds()})):
            meta.setdefault(key, value)
        for row in rows:
            row.setdefault("startCommit", None)
            row.setdefault("integration", None)
            history = row.get("history")
            # Version 1 had no kind for the lead's own work: a dispatch whose handle is the writer was the lead.
            for entry in [row] + (history if isinstance(history, list) else []):
                if not isinstance(entry, dict) or not isinstance(entry.get("handleKind"), str):
                    continue
                mine = entry.get("agentId") == meta.get("writer")
                term = "lead" if mine else FALLBACK_KINDS.get(entry["handleKind"])
                if mine:
                    entry["handleKind"] = "lead"
                if term:
                    entry.setdefault("handleTerm" if entry is row else "term", term)
            row.setdefault("handleTerm", None)
    # Version 2 to 3: how each kind reports, the plan's digest, reservations, kept paths and per-launch choices.
    meta["schemaVersion"] = SCHEMA_VERSION
    meta.setdefault("planDigest", None)
    agents = meta.get("agents")
    kinds = agents.get("kinds") if isinstance(agents, dict) else None
    kinds = [kind for kind in kinds if isinstance(kind, dict)] if isinstance(kinds, list) else []
    for kind in kinds:
        for key in ("completion", "follow_up", "launch"):
            kind.setdefault(key, None)
    by_native = {kind.get("native"): kind for kind in kinds}
    for row in rows:
        # Version 4 to 5: what the lead saw of a running agent, and the commit a handoff named.
        for key in ("reserved", "paths", "whereabouts", "inspected", "headCommit"):
            row.setdefault(key, None)
        history = row.get("history")
        for entry in history if isinstance(history, list) else []:
            if not isinstance(entry, dict):
                continue
            for key in ("where", "route", "collect"):
                entry.setdefault(key, None)
            entry.setdefault("onLeadModel", entry.get("term") == "lead"
                             or by_native.get(entry.get("handleKind"), {}).get("model") is False)
            # Version 3 to 4: whether the lead closed the attempt's agent.
            entry.setdefault("closed", None)
            entry.setdefault("briefPath", None)  # version 4 to 5: the brief each attempt was sent
    meta.setdefault("closing", {"how": None, "retain": None})
    meta.setdefault("inspecting", None)
    state.setdefault("adopted", [])  # version 5 to 6: agents the run did not dispatch, recorded for closing
    # Version 6 to 7 fills in nothing. Two recorders wrote version 6: one kept lead, goal, lifecycle and quality
    # records beside state.json and seat settings in it, the other added the watchdog, the wait fact and a final
    # check's evidence. Every field either added is optional, so a file from either reads as it is.
    delegate_terms(state)  # version 8 to 9
    seat_keys(state)  # version 9 to 10
    # Version 10 to 11 fills in nothing: retired titles are packed when saved, which an older recorder would miscount.
    return version


def delegate_terms(state):
    """Version 8 to 9: the addressable agent kind is a delegate; "owner" now means only the person.
    Every path that brings a state.json to the current version calls this."""
    meta = state.get("run") if isinstance(state.get("run"), dict) else {}
    agents = meta.get("agents") if isinstance(meta.get("agents"), dict) else {}
    rows = [row for row in state.get("tasks") or [] if isinstance(row, dict)]
    entries = [k for k in agents.get("kinds") or [] if isinstance(k, dict)] + rows
    entries += [e for row in rows if isinstance(row.get("history"), list) for e in row["history"] if isinstance(e, dict)]
    for entry in entries:
        for key in ("term", "handleTerm"):
            if entry.get(key) == "owner":
                entry[key] = "delegate"
    if "ownerWait" in meta:
        meta["delegateWait"] = meta.pop("ownerWait")


def seat_keys(state):
    """Version 9 to 10: the frozen settings name seats by the work they do, so `worker` means only the agent
    holding a task, and the watchdog's limit counts wakes. Every path that brings a state.json to the current
    version calls this. A policy revision that matched the old keys is recomputed, so the rename is not a
    policy change."""
    meta = state.get("run") if isinstance(state.get("run"), dict) else {}
    settings = meta.get("settings")
    if not isinstance(settings, dict):
        return
    try:
        matched = meta.get("policyRevision") == binding.policy_revision(meta)
    except (KeyError, TypeError, AttributeError):
        matched = False
    for key in ("seats", "backup_seats"):
        seats = settings.get(key)
        if isinstance(seats, dict):
            settings[key] = {lifecycle().RENAMED_SEATS.get(name, name): model for name, model in seats.items()}
    limits = settings.get("limits")
    if isinstance(limits, dict) and "watchdog_continuations" in limits:
        limits["watchdog_wakes"] = limits.pop("watchdog_continuations")
    if matched:
        meta["policyRevision"] = binding.policy_revision(meta)


def read_state(workspace):
    """(state, whether it was upgraded in memory). Refuses a file this script did not write."""
    path = Path(workspace) / "state.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Refusal(f"state.json not found at {path}; run init first")
    except (json.JSONDecodeError, UnicodeDecodeError) as err:
        raise Refusal(f"state.json at {path} is not valid JSON ({err}); only run.py writes this file, so restore "
                      "the verified generation with the matching runtime")
    upgraded = upgrade(state)
    found = state_problems(state)
    if found:
        more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
        raise Refusal(f"state.json {found[0]}{more}; {path} is not as run.py wrote it, so restore the copy "
                      "from before it was edited")
    return lifecycle().unpack_releases(state), upgraded


def write_state(workspace, state, quality=None, life=None):
    found = state_problems(state)
    if found:
        raise Refusal(f"nothing was saved: state.json {found[0]}, which run.py would refuse to read back; "
                      "correct the value you passed, or report this as a fault in run.py")
    # Keeps the copy before this save as state.json.bak, for a file later edited or cut short.
    store = sibling("persistence")
    path = Path(workspace) / "state.json"
    if quality is None and life is None:
        return store.atomic_write(path, encode_state(state))
    writes = []
    if quality is not None:
        quality["revision"] += 1
        evidence = sibling("quality").record_path(workspace)
        writes.append((evidence, store.file_sha(evidence), store.encode(quality)))
    if life is not None:
        sidecar = Path(workspace) / lifecycle().SIDECAR
        writes.append((sidecar, store.file_sha(sidecar), store.encode(life)))
    writes.append((path, store.file_sha(path), encode_state(state)))
    store.commit(store.records_of(workspace), "findings" if quality is not None else "dispatch", writes)


def encode_state(state):
    return (json.dumps(lifecycle().pack_releases(state), indent=2) + "\n").encode("utf-8")


# --------------------------------------------------------------------------
# The repository: Git read-only, path globs, and the saved agent kinds
# --------------------------------------------------------------------------

def git(root, *args):
    """Standard output of a Git command that only reads, or None when it fails or Git is absent."""
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    except OSError:
        return None
    return done.stdout.decode("utf-8", "surrogateescape") if done.returncode == 0 else None


def top_of(root):
    if not root:
        return None
    # Outside a checkout Git can only discover a .git entry or a bare repository
    # in the physical ancestry. Leave explicit overrides and all candidates to Git.
    if "GIT_DIR" not in os.environ:
        try:
            here = Path(root).resolve(strict=True)
            if not any((p / marker).exists() for p in (here, *here.parents) for marker in (".git", "HEAD")):
                return None
        except (OSError, RuntimeError):
            pass  # Let Git handle inaccessible paths and symlink loops.
    found = git(root, "rev-parse", "--show-toplevel")
    return found.rstrip("\n") if found else None


def commit_of(top, ref):
    if not ref or ref.startswith("-"):
        return None
    found = git(top, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    return found.strip() if found else None


def dirty(top):
    """Every path that differs from HEAD or is untracked, ignored files left out."""
    found = git(top, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all") or ""
    return {entry[3:] for entry in found.split("\0") if entry}


def digest(top, path):
    full = Path(top) / path
    if full.is_symlink():
        return "link:" + os.readlink(full)
    if full.is_dir():
        return "directory"
    try:
        return hashlib.sha256(full.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def run_files(top, workspace):
    """The prefix of paths that are the run's own records, which no task changes."""
    try:
        return Path(workspace).resolve().relative_to(Path(top).resolve()).as_posix() + "/"
    except ValueError:
        return None


def record_file(top, workspace, path):
    """Whether path is the run's own record or the repository's decision ledger with its backup, scratch file,
    rendered page, rendered notes page and notes files (the directory named as the ledger without .json), which
    the lead writes in the checkout while tasks work in it."""
    own = run_files(top, workspace)
    ledger, _ = ledger_path(top)
    names, notes = set(), None
    if ledger is not None:
        decisions = sibling("decisions")
        relative = ledger.relative_to(Path(top).resolve())
        rel = relative.as_posix()
        names = {rel, rel + ".bak", rel + ".tmp", relative.with_name(decisions.RENDERED_NAME).as_posix(),
                 relative.with_name(decisions.NOTES_PAGE_NAME).as_posix()}
        notes = relative.with_suffix("").as_posix() + "/"
    records = own and own.rsplit("/", 2)[0] + "/"  # the lead, goal and journal records beside the workspace
    kept = bool(records) and any(path.startswith(records + name + "/") for name in sibling("persistence").RESERVED)
    kept = kept or bool(records and path == records + ".records.lock")
    return bool(own and path.startswith(own)) or kept or path in names or bool(notes and path.startswith(notes))


def take_baseline(root, workspace):
    """What the working tree already held, so a later receipt counts only what changed since."""
    top = top_of(root)
    head = commit_of(top, "HEAD") if top else None
    if head is None:
        return None
    return {"head": head, "at": now(),
            "files": {path: digest(top, path) for path in sorted(dirty(top)) if not record_file(top, workspace, path)}}


def changed_since(top, baseline, run):
    """Paths whose content differs from what the baseline recorded, committed since or not."""
    head, committed = commit_of(top, "HEAD"), set()
    if head != baseline["head"]:
        found = git(top, "diff", "--name-only", "-z", "--no-renames", baseline["head"], head or "HEAD")
        if found is None:
            raise Refusal(f"the baseline commit {baseline['head'][:12]} is no longer in {top}; the changed paths "
                          "cannot be worked out, so check them by hand and tell the owner the receipt was not taken")
        committed = {path for path in found.split("\0") if path}
    before = baseline["files"]
    changed = dirty(top) | committed | set(before)
    plan = f"docs/plans/{run.state['rootSlug']}.md"
    if plan in changed and sibling("repo_plan").inspect(run, git)["state"] in ("current", "stale"):
        changed.remove(plan)
    return [path for path in sorted(changed)
            if not record_file(top, run.workspace, path)
            and (path not in before or digest(top, path) != before[path])]


def changed_paths(top, workspace, old, new):
    """The paths that differ between two commits, leaving out the run's own records and the ledger, or None
    when Git cannot compare them."""
    if old == new:
        return []
    found = git(top, "diff", "--name-only", "-z", "--no-renames", old, new)
    if found is None:
        return None
    return sorted(path for path in found.split("\0") if path and not record_file(top, workspace, path))


ELSEWHERE = "elsewhere:"  # marks edits in a checkout that was not on the candidate when its check was sent


def worktree_digest(top, workspace, globs):
    """A digest of the uncommitted files a task may change, so an edit made after a check was sent shows; None
    when there are none. Files no task owns are nobody's work and do not count."""
    mine = sorted(path for path in dirty(top) if matches(globs, path) and not record_file(top, workspace, path))
    if not mine:
        return None
    both = hashlib.sha256()
    for path in mine:
        both.update(f"{path}\0{digest(top, path)}\0".encode("utf-8", "surrogateescape"))
    return both.hexdigest()[:16]


def glob_pattern(glob):
    """A path glob as a regular expression. `**` crosses directories and `**/` also matches none;
    `*` and `?` stay inside one name. Every other character, brackets included, stands for itself."""
    out, at = "", 0
    while at < len(glob):
        if glob.startswith("**/", at) and (at == 0 or glob[at - 1] == "/"):
            out, at = out + "(?:.*/)?", at + 3
        elif glob.startswith("**", at):
            out, at = out + ".*", at + 2
        elif glob[at] == "*":
            out, at = out + "[^/]*", at + 1
        elif glob[at] == "?":
            out, at = out + "[^/]", at + 1
        else:
            out, at = out + re.escape(glob[at]), at + 1
    return re.compile(out, re.S)


def matches(globs, path):
    return any(glob_pattern(glob).fullmatch(path) for glob in globs)


def plan_digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode("utf-8")).hexdigest()


def assignment_digest(plan):
    """Criteria have their own issued digest. A later amendment must not change the rest of the assignment."""
    tasks = [{k: v for k, v in task.items() if k != "acceptance"} for task in plan["tasks"]]
    return plan_digest({**plan, "acceptanceCriteria": [], "tasks": tasks})


def on_lead_model(kind):
    """The lead itself, or a kind the launcher cannot give a model, which runs on the lead's."""
    return kind["term"] == "lead" or kind.get("model") is False


def lead_bound(task):
    """Work that must not land on the lead's model by accident: it changes files or leads a slice."""
    return task.get("type") == "subplanner" or (task.get("type") != "verifier" and bool(task.get("pathsAllowed")))


def fallback_kinds():
    return [{"native": native, "term": term, "tool": None, "model": None, "effort": None, "workspace": "unknown",
             "completion": None, "follow_up": None, "launch": None} for native, term in FALLBACK_KINDS.items()]


def discovered(root):
    """What harness-discovery saved in the repository, or None. A file this recorder cannot read is refused."""
    try:
        return harness_facts.load(root)
    except ValueError as err:
        raise Refusal(f"{root}: {err}, then sync")


def reader_again(run):
    """A new writer whose conversation can be read makes the run stricter. Nothing here makes it looser."""
    if run.meta.get("reader") is not False:
        return False
    intake = sibling("intake")
    saved = (discovered(run.meta["root"]) or {}).get("harnesses", {})
    adapter = intake.own_adapter(run.meta["root"], getattr(run, "lead", {}).get("id"))
    if not intake.reader_for(run.meta["harness"], saved, run.meta["writer"], adapter):
        return False
    run.meta["reader"] = True
    return True


def keep_reader(workspace):
    """Once a run's writer is a session this command can read, or an adapter file for its lead is there, the run has
    a reader from then on. Called before a command reads the run, so the token and checkpoint it prints are of the run
    as saved."""
    path = Path(workspace) / "state.json"
    try:
        meta, intake = json.loads(path.read_bytes())["run"], sibling("intake")
        if meta.get("reader") is not False or not (
                "ORCHESTRATE_OBSERVATIONS" in os.environ or intake.session_host(meta["writer"])):
            return
        with Lock(workspace):
            run = Run(workspace)
            if (intake.session_host(run.meta["writer"])
                    or intake.own_adapter(run.meta["root"], getattr(run, "lead", {}).get("id"))):
                run.meta["reader"] = True
                run.save()
    except (Refusal, sibling("persistence").Refusal, OSError, ValueError, KeyError, TypeError, AttributeError):
        pass  # a run the command cannot read either; the command says why


def notice_releases(workspace, recorded=False):
    """After a command, tell the runs below which of the owner's releases no longer hold here."""
    view = intake.recorded_view.set(recorded)
    try:
        intake.notice(workspace, Run)
    except (Refusal, lifecycle().LifecycleError, sibling("persistence").Refusal, OSError, ValueError, KeyError, TypeError,
            AttributeError):
        pass  # a run with no goal, or one whose messages this command cannot read
    finally:
        intake.recorded_view.reset(view)


def saved_facts(root, harness):
    """Snapshot the delegate operations from one harness-discovery entry."""
    harnesses = (discovered(root) or {}).get("harnesses", {})
    entry = harnesses.get(harness_facts.find(harnesses, harness))
    entry = entry if isinstance(entry, dict) else {}

    def fact(group, name):
        value = entry.get(group, {}).get(name) if isinstance(entry.get(group), dict) else None
        return value if isinstance(value, str) and value.strip() else None

    return {"closing": {"how": fact("delegates", "close"), "retain": fact("evidence", "retain_before_close")},
            "inspecting": fact("delegates", "inspect"), "delegateWait": fact("monitoring", "wait")}


def read_agents(root, harness):
    """(the run's agent kinds, a warning or None), from what harness-discovery saved in the repository."""
    path = Path(root) / harness_facts.SAVED
    fallback = {"source": "default", "kinds": fallback_kinds()}
    accepted = ("so --handle-kind accepts thread and subagent and no rule about their model or workspace applies; "
                "run harness-discovery, then sync")
    saved = discovered(root)
    if saved is None:
        return fallback, f"harness-discovery has not been run: {path} does not exist, {accepted}"
    key = harness_facts.find(saved["harnesses"], harness)
    entry = saved["harnesses"].get(key)
    terms = entry.get("terms") if isinstance(entry, dict) else None
    if not isinstance(terms, dict) or not any(terms.get(term) for term in TERMS):
        return fallback, f"harness-discovery has not been run for {harness}: {path} maps none of its agents, {accepted}"
    kinds = []
    for term in TERMS:
        where = f"discovery.json harnesses.{key}.terms.{term}"
        entries = terms.get(term) or []
        if not isinstance(entries, list):
            raise Refusal(f"{where} must be a list; run harness-discovery again")
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                raise Refusal(f"{where}[{index}] must be an object; run harness-discovery again")
            kind = {"native": entry.get("native"), "term": term, "tool": entry.get("tool"), "model": entry.get("model"),
                    "effort": entry.get("effort"), "workspace": entry.get("workspace"),
                    "completion": entry.get("completion"), "follow_up": entry.get("follow_up"),
                    "launch": entry.get("launch")}
            for field, message in problems(kind, {"$ref": "#/$defs/agentKind"}, "state.schema.json"):
                raise Refusal(f"{where}[{index}].{dotted(field)} {message}; run harness-discovery again")
            if kind["native"] == "lead" or kind["native"] in [known["native"] for known in kinds]:
                raise Refusal(f"{where}[{index}].native is {kind['native']}, which "
                              + ("this script keeps for the lead's own work" if kind["native"] == "lead"
                                 else "another agent of this harness already uses") + "; run harness-discovery again")
            kinds.append(kind)
    return {"source": "discovery", "kinds": kinds}, None


# --------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------

def needs(task):
    """The tasks that must finish before this one starts. A verifier waits for its target."""
    wanted = list(task.get("dependsOn") or [])
    if task.get("type") == "verifier" and task.get("verifies") and task["verifies"] not in wanted:
        wanted.append(task["verifies"])
    return wanted


def changes_files(task):
    """A task with no pathsAllowed is treated as writing no code, so it has nothing to integrate."""
    return task.get("type") != "verifier" and bool(task.get("pathsAllowed"))


def check_plan(plan, settings, depth, kinds=None, run=None):
    """Return (errors, warnings). An error stops init and sync; a warning does not. The shape comes
    from assets/plan.schema.json; the rules below it are the ones a schema cannot state. kinds are the
    run's agent kinds, or None when none are known yet."""
    errors, warnings = [], []
    rules = schema("plan.schema.json")
    shape = problems(plan, rules, "plan.schema.json")
    tasks = plan.get("tasks") if isinstance(plan, dict) else None
    for path, message in shape:
        if path[:1] == ("tasks",) and len(path) > 1:
            name = tasks[path[1]].get("name") if isinstance(tasks[path[1]], dict) else None
            label = name if isinstance(name, str) and name else f"tasks[{path[1]}]"
            field = dotted(path[2:])
            errors.append(f"{label}: {field + ' ' if field else ''}{message}")
        elif path[:1] == ("authority",):
            errors.append(f"plan.{dotted(path)} {message}; {AUTHORITY_HINT}")
        else:
            errors.append(f"plan.{dotted(path) or 'json'} {message}")
    if not isinstance(plan, dict):
        return errors, warnings
    for key in sorted(plan.keys() - rules["properties"].keys()):
        warnings.append(f"plan.{key} is not a field this skill reads")
    if not plan.get("acceptanceCriteria"):
        warnings.append("plan.acceptanceCriteria is empty; the final check has nothing to check against")
    if any(path[:1] in (("tasks",), ("outcomes",), ("leadModel",)) for path, _ in shape):
        return errors, warnings
    seat_errors, seat_warnings, _ = sibling("planning").check_seats(plan, settings, lifecycle(), run)
    errors.extend(seat_errors)
    warnings.extend(seat_warnings)
    if any(t.get("seat") for t in tasks) and (not all(t.get("seat") for t in tasks) or not plan.get("acceptanceCriteria")):
        errors.append("every task needs a configured seat and the goal needs acceptanceCriteria")
    names = [task["name"] for task in tasks]
    by_name = {task["name"]: task for task in tasks}
    for task in tasks:
        label = task["name"]
        if names.count(label) > 1:
            errors.append(f"{label}: name is used by more than one task")
        seat = task.get("seat")
        if seat in lifecycle().RENAMED_SEATS:
            warnings.append(f"{label}: seat {seat} is now {lifecycle().RENAMED_SEATS[seat]}; rename it in plan.json")
            seat = lifecycle().RENAMED_SEATS[seat]
        seat = lifecycle().SEATS.get(seat, (seat,))[0]
        model = task.get("model")
        if fit := task.get("fit"):
            if not seat or set(fit.get("independentOf", [])) - by_name.keys():
                errors.append(f"{label}: fit requires a seated task and independentOf must name existing tasks")
        if task.get("support") and (not seat or task["type"] != "worker" or task.get("pathsAllowed")
                                    or task.get("openPR") or task.get("agent", "delegate") != "delegate"):
            errors.append(f"{label}: support needs a seated, read-only worker without publication rights")
        if task.get("playbook") and task["type"] == "subplanner":
            errors.append(f"{label}: a subplanner follows no playbook; name one on the tasks it plans")
        for field in ("group", "hardToUndo", "evidence"):
            if field in task and task["type"] == "verifier":
                errors.append(f"{label}: set {field} on the work; a check takes it from the tasks it covers")
        if seat:
            allowed = {"worker": ("general", "judgment", "mechanical"),
                       "verifier": ("verifier", "general", "judgment"), "subplanner": ("sublead",)}
            if seat not in allowed[task["type"]]:
                errors.append(f"{label}: seat {seat} does not match {task['type']}")
            if not task.get("seatReason"):
                errors.append(f"{label}: explain why this job needs {seat} in seatReason")
            configured = settings["seats"].get(seat)
            if model and model != configured:
                errors.append(f"{label}: model disagrees with the configured {seat} seat")
            model = configured
            if model and not re.fullmatch(r"[^@\s]+@[^@\s]+", model):
                errors.append(f"{label}: configure {seat} with a model and effort")
        problem = model_problem(model)
        if problem:
            errors.append(f"{label}: model {problem}; name the seat's model from the orchestrate settings")
        elif "@" not in model:
            warnings.append(f"{label}: model {model} names no effort; add @<effort> where the harness accepts one")
        for wanted in task.get("dependsOn") or []:
            if wanted == label:
                errors.append(f"{label}: depends on itself")
            elif wanted not in by_name:
                errors.append(f"{label}: dependsOn names {wanted}, which is not a task")
        if task["type"] == "verifier" and "verifies" in task:
            target = by_name.get(task["verifies"])
            if target is None:
                errors.append(f"{label}: verifies must name the task it checks")
            elif target["type"] == "verifier":
                errors.append(f"{label}: verifies names another verifier; check the work, not the check")
        elif task["type"] == "verifier":
            if not task.get("dependsOn"):
                errors.append(f"{label}: a verifier names one task in verifies, or, as the check of the "
                              "integrated result, lists every task it waits on in dependsOn")
        elif "verifies" in task:
            errors.append(f"{label}: only a verifier may set verifies")
        for other in task.get("supersededBy") or []:
            if other == label:
                errors.append(f"{label}: supersededBy names the task itself")
            elif other not in by_name:
                errors.append(f"{label}: supersededBy names {other}, which is not a task")
            elif (by_name[other]["type"] == "verifier") != (task["type"] == "verifier"):
                errors.append(f"{label}: supersededBy names {other}, and a check can only replace a check, "
                              "work only work")
        if len(set(task.get("supersededBy") or [])) < len(task.get("supersededBy") or []):
            errors.append(f"{label}: supersededBy names a replacement more than once")
        if task.get("supersededBy") and "hold" in task:
            warnings.append(f"{label}: hold has no effect on a superseded task, which never launches again; delete it")
        if task["type"] == "worker" and not task.get("pathsAllowed"):
            warnings.append(f"{label}: no pathsAllowed, so it is treated as writing no code")
        if task["type"] == "subplanner" and depth >= settings["limits"]["depth"]:
            errors.append(f"{label}: this run is at depth {depth} of {settings['limits']['depth']}; "
                          "split the slice into tasks in this plan instead of adding another lead")
        wanted = task.get("agent")
        if wanted in ("helper", "lead") and lead_bound(task):
            what = "a second-level lead" if task["type"] == "subplanner" else "file-changing work"
            helpers_fixed = kinds is None or any(kind["term"] == "helper" and kind.get("model") is False for kind in kinds)
            if wanted == "lead" or helpers_fixed:
                how = "the lead does it itself" if wanted == "lead" else "a helper here cannot be given a model"
                warnings.append(f"{label}: agent {wanted} puts {what} on the lead's own model, the run's most expensive "
                                f"seat, because {how}; keep it to work small enough to be worth that, or remove agent "
                                "and launch a kind that can be given the seat")
    if not shape:
        quality = run.quality if run else None
        active_ids = {c["id"] for c in sibling("quality").active(quality, {"run"})} if quality else None
        errors += sibling("planning").check(plan, active_ids)
        errors += sibling("routing").check(plan, settings)
    if not errors:
        cycle = find_cycle(by_name)
        if cycle:
            errors.append("tasks depend on each other in a loop (dependsOn, verifies or supersededBy): "
                          + " -> ".join(cycle))
        for task in tasks:
            target = by_name.get(task.get("verifies"))
            if task["type"] == "verifier" and target and target.get("supersededBy") and not task.get("supersededBy"):
                errors.append(f"{task['name']}: verifies {target['name']}, which is superseded by "
                              f"{', '.join(target['supersededBy'])}; make the check supersededBy the replacement's "
                              "verifier, or remove it from the plan")
        coded = [task["name"] for task in tasks if changes_files(task) and not task.get("supersededBy")]
        finals = [task for task in tasks if task["type"] == "verifier" and "verifies" not in task]
        if coded and not finals:
            warnings.append(f"no final check: add a verifier with no verifies whose dependsOn lists {', '.join(coded)}, "
                            "so the integrated result is checked once, on the whole")
        elif coded:
            gaps = min(([name for name in coded if name not in covered(by_name, final)], final["name"]) for final in finals)
            if gaps[0]:
                warnings.append(f"no final check covers {', '.join(gaps[0])}: add them to {gaps[1]}'s dependsOn")
        apart = {}
        for task in tasks:
            target = by_name.get(task.get("verifies"), {})
            if target.get("group") and not target.get("hardToUndo") and not task.get("supersededBy"):
                apart.setdefault(target["group"], []).append(task["name"])
        for group, checks in apart.items():
            if len(checks) > 1:
                warnings.append(f"group {group} has separate checks ({', '.join(checks)}); consider one verifier with no "
                                "verifies whose dependsOn lists the group's tasks, so the merged change is checked once")
        for check, loose in ungrouped(by_name, run):
            warnings.append(f"{check} covers {loose}, which have no group, so its advice cannot wait for related work "
                            f"it does not list; {GROUPING}")
        if not errors:
            warnings += sibling("planning").self_checked(plan, settings, lifecycle(), partial(covered, by_name), run)
    return errors, warnings


GROUPING = "in plan.json, give those that ship together the same group and the rest a group of their own"


def ungrouped(tasks, run=None):
    """Each check that covers several unfinished tasks with no group, with their names. The check of the whole run joins
    unrelated work on purpose, so it is left out."""
    checks = {name: task for name, task in tasks.items() if task["type"] == "verifier" and not task.get("supersededBy")}
    reads = {name: {n for n in covered(tasks, task) | {task.get("verifies")} if changes_files(tasks.get(n, {}))}
             for name, task in checks.items()}
    for name, task in checks.items():
        if "verifies" not in task and not any(reads[name] < reads[n] for n, t in checks.items() if "verifies" not in t):
            continue
        loose = [n for n in tasks if n in reads[name] and not tasks[n].get("group")
                 and not (run and n in run.rows and run.passed(run.rows[n]))]
        if len(loose) > 1:
            yield name, ", ".join(loose[:6]) + (f" and {len(loose) - 6} more" if len(loose) > 6 else "")


def covered(tasks, final):
    """What a final check covers. One that waits on a superseded task covers whatever replaces it."""
    return {leaf for wanted in final.get("dependsOn") or [] for leaf in stand_in(tasks, wanted)}


def model_problem(model):
    if not isinstance(model, str) or not model.strip():
        return "is missing"
    if model.strip().lower() in ("inherit", "default"):
        return f"is {model}, which names no model"
    return None


def stand_in(tasks, name, seen=()):
    """The tasks that stand in for name: itself, or, when plan.json supersedes it, the tasks that replace it, down
    through any replacement that is superseded too. A loop, which check refuses, ends at the task that closes it."""
    by = tasks.get(name, {}).get("supersededBy")
    if not by or name in seen:
        return [name]
    out = []
    for other in by:
        out += [leaf for leaf in stand_in(tasks, other, seen + (name,)) if leaf not in out]
    return out


def find_cycle(by_name):
    seen, stack = set(), []

    def visit(name):
        if name in stack:
            return stack[stack.index(name):] + [name]
        if name in seen or name not in by_name:
            return None
        seen.add(name)
        stack.append(name)
        for wanted in needs(by_name[name]) + list(by_name[name].get("supersededBy") or []):
            found = visit(wanted)
            if found:
                return found
        stack.pop()
        return None

    for name in by_name:
        found = visit(name)
        if found:
            return found
    return None


# --------------------------------------------------------------------------
# The run
# --------------------------------------------------------------------------

LEAD_KIND = {"native": "lead", "term": "lead", "tool": None, "model": False, "effort": None, "workspace": "shared",
             "completion": None, "follow_up": None, "launch": None}


COMMANDS = binding.invocation()
CLI = COMMANDS["run"]
DECISIONS_CLI = COMMANDS["decisions"]
SKILL_TEXT = SKILL / "SKILL.md"


def shell_word(value):
    return shlex.quote(str(value))


def hours_since(moment, at):
    return (at - datetime.fromisoformat(moment)).total_seconds() / 3600


def task_paths(task):
    return list(task.get("pathsAllowed") or []), list(task.get("pathsForbidden") or [])


def shares_checkout(kind, route):
    """Whether an agent may be writing in the lead's checkout. The lead and a `shared` route do; a
    `push` or `transfer` route and an `isolated` kind do not. A `shared`, `selectable` or `unknown`
    kind with no route is taken as sharing, since nothing on record rules it out."""
    if kind["term"] == "lead" or route == "shared":
        return True
    if route in ("push", "transfer"):
        return False
    return kind.get("workspace") != "isolated"


def resolved_task(task, settings):
    if isinstance(task.get("seat"), str):
        seat = lifecycle().resolve_seat(task, settings)
        if not seat["model"]:
            reason = ("Both model profiles reached their usage limits" if lifecycle().model_profile(settings) == "blocked"
                      else f"Primary usage limit; no backup_seats.{seat['key']} configured")
            return {**task, "model": settings["seats"][seat["key"]], "modelHold": reason}
        return {**task, "model": seat["model"]}
    return task


def new_row(task, plan):
    return {"name": task["name"], "type": task["type"],
            "offer": launch_terms(task),
            "branch": f"orch/{plan['rootSlug']}/{task['name']}",
            "startingRef": task.get("startingRef") or plan.get("baseBranch", "workspace"), "startCommit": None,
            "dependsOn": needs(task), "model": task["model"], "agentId": None, "handleKind": None,
            "handleTerm": None, "status": "pending", "resultStatus": None, "handoffPath": None, "startedAt": None,
            "finishedAt": None, "lastUpdate": None, "note": None, "attempts": 0, "prNumber": None,
            "verification": None, "verifiedAttempt": None, "integration": None, "reserved": None, "paths": None,
            "whereabouts": None, "inspected": None, "headCommit": None, "history": []}


def briefed_with(run, row):
    """The run's goal, this task's starting ref and the criteria it answers, as they stand now. A task put back in the
    plan keeps its result only while these hold. None when the frozen criteria cannot be read."""
    if run.quality_fault:
        return None
    quality, name = sibling("quality"), row["name"]
    record = run.quality or quality.freeze(None, run.plan)[0]
    criteria = quality.block(record, run.plan, run.ledger, name)
    if not run.final(row):  # a final check answers to every criterion, as at binding
        criteria = quality.own_criteria(criteria)
    ref = run.tasks[name].get("startingRef") or run.plan.get("baseBranch")
    return plan_digest([run.plan.get("goal"), ref, criteria])


def launch_terms(task):
    return {**{k: task[k] for k in ("seat", "model", "fit", "pathsAllowed", "pathsForbidden") if k in task},
            "definition": plan_digest(task)}


def issued_brief(run, row, first=False):
    issued = (run.quality or {}).get("briefs", {}).get(row["name"], {})
    if first:
        issued = issued.get("first", issued)
    if (issued.get("attempt") == row["attempts"] + 1 and issued.get("plan") == run.meta["planDigest"]
            and issued.get("writer") == run.meta["writer"] and not issued.get("blockOnly")):
        return {k: v for k, v in issued.items() if k not in ("first", "previous")}
    return {}


def remember_issues(run, row, slot):
    """Keep the issue terms that a later draft for the next title would overwrite."""
    binding = slot["assignment"]
    for issued in (issued_brief(run, row, first=True), issued_brief(run, row)):
        if (issued and issued["title"] == slot["title"] and issued != binding.get("issued")
                and issued not in binding.get("drafts", [])):
            binding.setdefault("drafts", []).append(issued)


def inbox_issue(run, row, slot, state):
    """A listing bounds when the brief could have been sent. Only the inbox identifies it."""
    inbox = state.get("inbox")
    if not inbox:
        return {}
    binding = slot.get("assignment", {})
    history = (run.quality or {}).get("issuedBriefs", {}).get(row["name"], {})
    candidates = [binding.get("issued"), *binding.get("drafts", []), issued_brief(run, row, first=True),
                  issued_brief(run, row), *(b for drafts in history.values() for b in drafts)]
    started = lifecycle().moment(state["gate"]["startedAt"])
    eligible = [b for b in candidates if b and b["title"] == slot["title"]
               and b["attempt"] == row["attempts"] + 1 and b["plan"] == binding.get("plan", run.meta["planDigest"])
               and b["writer"] == run.meta["writer"] and lifecycle().moment(b["at"]) <= started]
    # A correction has no matching draft. Keep the reserved issue (or an
    # unambiguous earlier issue), never a draft generated after the start.
    matches = [b for b in eligible if b["digest"] == inbox["digest"]]
    if not matches and inbox["digest"] not in history:
        matching_terms = [b for b in eligible if b.get("criteria") == inbox.get("criteria")] or eligible
        matches = [binding["issued"]] if binding.get("issued") in matching_terms else matching_terms
    # Identical text can still have different final inputs. Do not break a tie by draft order.
    # The block format is not a difference: a block without rulings reads the same in each. Neither is a change to a
    # quoted decision past the point where the brief cut it.
    terms = [{k: v for k, v in b.items() if k not in ("at", "assignmentDigest", "blockFormat", "snapshot")} for b in matches]
    return matches[0] if matches and all(t == terms[0] for t in terms) else {}


class Run:
    """plan.json and state.json of one workspace, with the rules that read them."""

    def __init__(self, workspace, at=None, *, migrating=False):
        self.at = at or datetime.now(timezone.utc)
        self.workspace = Path(workspace)
        self.plan = read_json(self.workspace / "plan.json", "plan.json")
        if not isinstance(self.plan, dict):
            raise Refusal("plan.json must hold one JSON object; correct it, then run check")
        self.state, self.upgraded_from = read_state(self.workspace)
        self.upgraded = self.upgraded_from is not None
        self.meta = self.state["run"]
        self.settings = self.meta["settings"]
        if self.settings.get("seatPlan") and "model_ranks" not in self.settings:
            # Migrated seat plans predate model ranks. Keep their frozen seats, even if local settings changed.
            config = sibling("skills_config")
            self.settings["model_ranks"] = config.defaults(config.load_declaration(DECLARATION)["properties"]["model_ranks"])
        self.tasks = self.resolved_tasks()
        self.rows = {r["name"]: r for r in self.state["tasks"]}
        self.adopted = self.state["adopted"]
        self.ledger_file, fault = ledger_path(self.meta["root"])
        self.token = run_token(self.workspace, self.ledger_file)
        self.ledger, self.ledger_fault = (None, fault) if fault else read_ledger(self.ledger_file)
        if self.ledger is None and not self.ledger_fault and self.settings.get("ledgerRequired"):
            self.ledger_fault = f"expected decision ledger missing at {self.ledger_file}"
        self.quality, self.quality_fault = sibling("quality").load(self.workspace, self.rows)
        sibling("quality").apply_vetoes(self.quality, self.ledger)
        self.tracks_closeout = bool(self.settings.get("seatPlan"))
        if self.quality and (self.workspace / "lifecycle.json").is_file():
            self.goal, self.lead = sibling("persistence").lineage(self.workspace)
            self.tracks_closeout = self.tracks_closeout or self.goal["imported"]
            if self.tracks_closeout and self.lead["handle"] != self.meta["writer"]:
                raise Refusal("recovery fault: writer and lead disagree; resume to finish any transfer")
        elif self.tracks_closeout:
            raise Refusal("recovery fault: restore quality.json and lifecycle.json before continuing")
        elif (self.workspace / "parent.json").is_file():
            self.goal, self.lead = sibling("persistence").lineage(self.workspace)
        if not migrating:
            store = sibling("persistence")
            records = store.records_of(self.workspace)
            store.require_consistent_history(records)
            if hasattr(self, "lead"):
                store.require_binding(records, self.lead, None if self.upgraded else self.meta)
            if self.upgraded_from == 7:
                raise Refusal("schema 7 requires recover.py migrate for the whole lead; do not sync a single run")
        self.pauses = sibling("intake").pauses(self) if hasattr(self, "goal") else {}
        self.pause = self.pauses.get("goal") or self.pauses.get(self.workspace.name)
        # In the ledger's priority order, which every list of asks below keeps.
        self.asks = sibling("decisions").open_asks(self.ledger, self.ledger_file) if self.ledger else []
        # Answered in the owner's own words and not yet read back to them: a task waits on one as on an open ask.
        self.to_confirm = [{"id": e["id"], "question": e["question"], "blocks": e["blocks"], "toConfirm": True}
                           for e in (self.ledger or {}).get("entries", []) if sibling("decisions").to_confirm(e)]
        slug = self.plan.get("rootSlug")
        self.prefix = f"{slug}/" if isinstance(slug, str) else None  # a block names this run's task after it
        self.limits = None
        if getattr(self, "goal", {}).get("status") == "accepted-with-limits":
            self.limits = sibling("findings").current_limits(self)
            if self.limits is None:
                self.goal["status"] = "open"

    def resolved_tasks(self):
        tasks = self.plan.get("tasks")
        return {t["name"]: resolved_task(t, self.settings) for t in (tasks if isinstance(tasks, list) else [])
                if isinstance(t, dict) and isinstance(t.get("name"), str)}

    def ledger_path(self):
        """The ledger for this run's authorized workspace."""
        return self.ledger_file

    def decisions_cli(self, command, *rest):
        where = ["--ledger", shell_word(self.ledger_file)] if self.ledger_file else []
        return " ".join([DECISIONS_CLI, command, *rest, *where])

    def holds(self, name):
        """The open asks, and the decisions to confirm, whose blocks name this run's task name, as
        <rootSlug>/<name>."""
        return [ask for ask in self.asks + self.to_confirm if self.prefix and self.prefix + name in ask["blocks"]]

    def decision_hold(self, row):
        """The open asks that hold row back: each one whose blocks names it, while it has an attempt still to
        make. A running task is not held, having no retry reason: the lead decides whether to stop it."""
        return self.holds(row["name"]) if self.holdable(row) else []

    def holdable(self, row):
        """Whether row has an attempt still to make, so that an open ask or a plan hold can hold it. A superseded
        task has none: its replacements do the work."""
        return (not self.superseded(row["name"])
                and (row["status"] == "pending" or self.retry_reason(row) is not None))

    def superseded(self, name):
        """Whether plan.json names replacements for this task, so it never launches again."""
        return bool(self.tasks.get(name, {}).get("supersededBy"))

    def leaves(self, name):
        return stand_in(self.tasks, name)

    def cleared(self, name):
        """Whether a task that stands in for a superseded one has passing integrated evidence: it passed, and
        when it changes files, its work is recorded as integrated; a verdict is not stale."""
        row = self.rows.get(name)
        if row is None or row["status"] == "pruned" or self.superseded(name):
            return False
        return self.passed(row) and not self.stale(row) and \
            (not changes_files(self.tasks.get(name, {})) or self.integrated(row))

    def uncleared(self, name):
        """The tasks the replacements of a superseded task still wait on."""
        return [leaf for leaf in self.leaves(name) if not self.cleared(leaf)]

    def plan_hold(self, row):
        """A plan or model gate holds only future attempts, never a running worker."""
        task = self.tasks.get(row["name"], {})
        hold = task.get("modelHold") or task.get("hold")
        if hold is None or not self.holdable(row):
            return None
        if isinstance(hold, dict):
            parts = (hold.get(key, "").strip() for key in ("party", "release"))
            return ": ".join(filter(None, parts)) or "unspecified gate"
        return hold.strip()

    def plan_holds(self):
        external, lead = {}, {}
        for name, row in self.rows.items():
            if not (reason := self.plan_hold(row)):
                continue
            task = self.tasks[name]
            hold = task.get("hold")
            outside = (isinstance(hold, dict) and hold.get("release", "").strip()
                       and hold.get("party", "").strip().casefold() not in ("", "lead", "the lead", self.meta["writer"].casefold()))
            if task.get("modelHold") or outside:
                external[name] = reason
            else:
                lead[name] = reason
        return {"externalHolds": external, "leadHolds": lead}

    def decision_weights(self):
        """What decisions.py reads of this run to order the open asks: each task with an attempt still to make,
        with whether only an owner decision could keep it from starting now (`ready`) and the other such tasks
        that wait on it, directly or through another task (`behind`)."""
        live = {name for name, row in self.rows.items() if self.holdable(row)}
        waits = {}
        for row in self.rows.values():
            for need in row["dependsOn"]:
                for leaf in self.leaves(need):  # a superseded task's dependents wait on its replacements
                    waits.setdefault(leaf, []).append(row["name"])
        tasks = {}
        for name in sorted(live):
            row, seen, queue = self.rows[name], set(), [name]
            while queue:
                for other in waits.get(queue.pop(), []):
                    if other != name and other not in seen:
                        seen.add(other)
                        queue.append(other)
            tasks[name] = {"ready": not (self.unmet(row) or self.final_hold(row) or self.plan_hold(row)), "behind": sorted(seen & live)}
        return {"schemaVersion": 1, "rootSlug": self.state["rootSlug"], "runId": self.meta["runId"], "tasks": tasks}

    def write_weights(self):
        path = self.workspace / WEIGHTS
        scratch = path.with_name(path.name + ".tmp")
        scratch.write_text(json.dumps(self.decision_weights(), indent=2) + "\n", encoding="utf-8")
        os.replace(scratch, path)

    def decisions(self):
        """What next says of the ledger: None without one."""
        if self.ledger is None and self.ledger_fault is None:
            return None
        path = str(self.ledger_file) if self.ledger_file else None
        if self.ledger_fault:
            return {"ledger": path, "fault": self.ledger_fault, "summary": None, "counts": None, "details": path,
                    "outsidePlan": {}, "holdingThisRun": [], "priority": []}
        decisions = sibling("decisions")
        outside = {}  # a block with this run's prefix that names no task in the plan: probably a mistake
        for ask in self.asks:
            for name in ask["blocks"]:
                if self.prefix and name.startswith(self.prefix) and name[len(self.prefix):] not in self.tasks:
                    outside.setdefault(name, []).append(ask["id"])
        holding = [ask["id"] for ask in self.asks
                   if self.prefix and any(self.prefix + name in ask["blocks"] for name in self.tasks)]
        owed, missing = decisions.follow_ups(self.ledger)
        publication = decisions.publication_status(self.ledger, self.ledger_file)
        return {"ledger": path, "fault": None, "summary": decisions.summary_line(self.ledger, path),
                "followUps": owed, "missingLinks": missing, "publication": publication,
                "counts": decisions.counts(self.ledger), "details": publication["url"] or publication["path"],
                "outsidePlan": outside, "holdingThisRun": holding, "priority": [ask["id"] for ask in self.asks]}

    def decision_queue(self, members=None):
        if self.ledger_fault or self.quality_fault:
            return {"fault": self.ledger_fault or self.quality_fault}
        try:
            entries = sibling("repo_plan").decisions(self)
        except ValueError as err:
            return {"fault": str(err)}
        scoped = {e["id"]: e for e in entries}
        opened = {a["id"] for a in self.asks}
        pending = [scoped[a["id"]] for a in self.asks if a["id"] in scoped]
        waiting = {e["id"]: sorted(opened.intersection(e["after"])) for e in pending}
        routes = self.plan.get("decisionRoutes", [])
        revisit = [r["topic"] for r in routes if not opened.intersection(r["after"])]
        prior = self.meta.get("decisionReview", {})
        planning = sibling("planning")
        areas = {f"A{i}": topic for i, topic in enumerate(self.plan.get("decisionAreas", []), 1)}
        if self.settings.get("seatPlan"):
            if self.quality:
                areas.update({c["id"]: c["text"] for c in sibling("quality").active(self.quality, {"run"})})
            else:
                areas.update({f"R{i}": text for i, text in enumerate(self.plan.get("acceptanceCriteria", []), 1)})
        parents = {r["topic"]: r["after"] for r in routes}
        if len(parents) != len(routes):
            return {"fault": "Use distinct conditional topics; list all prerequisites together for each topic."}
        research = [name for name, row in self.rows.items() if row["status"] in ("pending", "running")]
        labels = self.meta.get("planKeys", {}).get("labels", {})
        coordination = sibling("coordination")
        proposals = {name: row["handoffPath"] for name, row in self.rows.items()
                     if self.tasks.get(name, {}).get("support") and not self.superseded(name)
                     and not coordination.is_monitor(self.tasks[name])
                     and row["status"] == "handed-off" and row["handoffPath"]}
        # A handoff cannot write the ledger, so each decision it proposes waits here for the lead to record or reject.
        proposals.update({f"{source}:{item['id']}": {**item, "handoff": entry["handoffPath"]}
                          for source, _, entry in sibling("findings").attempts(self)
                          for item in entry.get("proposedDecisions", [])})
        # The ledger preserves the original words. An edited source must invalidate the same descendants as an edit there.
        review_run = self
        rulings = getattr(self, "goal", {}).get("rulings", {})
        disputed = {e["id"] for e in (self.ledger or {}).get("entries", [])
                    if e["id"] in rulings and not e.get("supersededBy")
                    and not sibling("presentation").current_permission(self, rulings[e["id"]]["observation"])}
        if disputed:
            review_run = copy(self)
            review_run.ledger = {**self.ledger, "entries": [dict(e, disputed=True) if e["id"] in disputed else e
                                                          for e in self.ledger["entries"]]}
        try:
            snapshot, changes, affected, unresolved = planning.review(
                review_run, entries, areas, labels, proposals, sibling("directives").inputs(self), plan_digest)
        except ValueError as err:
            return {"fault": str(err)}
        # A new ruling may replace decisions it never linked, so the review reconsiders the likely ones with it.
        # An answered ask cannot be edited, so a change to a decision that holds a ruling is that ruling arriving.
        ruled = {e["id"] for e in (self.ledger or {}).get("entries", []) if e.get("ruling") and not e.get("supersededBy")}
        # They are only listed: a likeness in words holds no card or task, as something the change affects would.
        for change in changes:
            if prior and change["id"] in ruled:  # the first review lists nothing to reconsider
                likely = sibling("decisions").link_candidates(self.ledger, self.ledger_file, change["id"])
                change["candidates"] = [ident for ident, _ in likely]
        ids = {c["id"] for c in changes}
        due, recorded, fresh = [], {}, set()
        for change in changes:
            if change.pop("routine"):
                kind = change["id"].partition(":")[0]
                recorded[kind] = recorded.get(kind, 0) + 1
                if change["before"] is None:
                    fresh.add(change["id"])
            else:
                due.append(change)
        due_ids = {c["id"] for c in due}
        reached = {key for c in due for key in c["affected"]} if prior else set()
        likely = {key for c in due for key in c.get("candidates", [])}
        moved = sorted(key[len(planning.PROGRESS):] for key in ids if key.startswith(planning.PROGRESS) and prior)
        unread = {name: path for name, path in proposals.items() if "proposal:" + name in ids}
        display = {value: key for key, value in labels.items()}
        coverage = {}
        for stored, item in prior.get("coverage", {}).items():
            key = display.get(stored, stored)
            if key not in areas or stored in affected:
                continue
            kind, detail = item["kind"], item["detail"]
            if kind == "decision" and detail in affected:
                continue
            if kind == "conditional" and (detail not in parents or affected.intersection(parents[detail])):
                continue
            if kind == "research" and detail not in research:
                continue
            coverage[key] = item
        unbroken = planning.unbroken(self.plan, areas, coverage)
        for key in unbroken:
            if key in coverage and coverage[key]["kind"] in ("decision", "conditional"):
                del coverage[key]
        gaps = [key for key in areas if key not in coverage]
        ready = [e["id"] for e in pending if not waiting[e["id"]]]
        repo_plan, decisions = sibling("repo_plan"), sibling("decisions")
        shown = [e["id"] for e in pending if decisions.delivered(e)]
        review = bool(due or gaps or revisit or unresolved)
        # A card waits for the first review, then only for a change to something it rests on.
        held_cards = {}
        for key, entry in scoped.items():
            if entry["status"] in ("open", "standing") and not decisions.delivered(entry):
                causes = [c["id"] for c in due if key in c["affected"]] if prior else ["the first review"] if review else []
                if causes:
                    held_cards[key] = causes
        review_ids = sorted(i for i in due_ids | reached if planning.DECISION.fullmatch(i))
        goal_ids = set(scoped)
        if ready and hasattr(self, "goal"):
            if members is None:
                members = {}
            withdrawn = {item["run"] for item in self.goal.get("withdrawn", [])}
            for name in self.goal["members"]:
                if name == self.workspace.name or name in withdrawn:
                    continue
                try:
                    if name not in members:
                        members[name] = Run(self.workspace.parent / name, self.at)
                    other = members[name]
                    other.plan_current()
                    if other.ledger_fault or other.quality_fault:
                        raise Refusal(other.ledger_fault or other.quality_fault)
                    goal_ids.update(e["id"] for e in repo_plan.decisions(other) if not other.pause or decisions.delivered(e))
                except (ValueError, OSError, Refusal, sibling("persistence").Refusal):
                    # goal_wide diagnoses the member. A broken sibling cannot authorize another send.
                    ready = []
                    break
        held = sorted({b[len(self.prefix):] for e in entries if e["id"] in due_ids | reached and e["status"] != "open"
                       for b in e["blocks"] if self.prefix and b.startswith(self.prefix)}) if prior else []
        return {"snapshot": snapshot, "changes": due, "reconsider": sorted((reached | likely) - due_ids - fresh),
                "recorded": recorded, "heldCards": held_cards,
                "directiveLinks": snapshot["links"], "unresolvedDirectives": unresolved,
                "reviewRequired": review, "proposals": unread,
                "areas": areas, "areaKeys": {k: labels.get(k, k) for k in areas},
                "coverage": coverage, "gaps": gaps, "researchTasks": research,
                "progressed": moved, "unbroken": unbroken,
                "decisions": [i for i, entry in scoped.items()
                              if entry["status"] == "open" or decisions.in_force(entry)],
                "heldForReview": held,
                "planChanged": snapshot["goal"] != prior.get("goal"),
                "changed": sorted(i for i in ids if planning.DECISION.fullmatch(i)), "reviewIds": review_ids,
                "lastImpact": prior.get("impact"), "routes": routes, "revisit": revisit,
                "open": list(waiting), "waitingOn": {i: ids for i, ids in waiting.items() if ids},
                "toConfirm": [{"id": e["id"], "holds": e["reading"]["holds"]} for e in entries
                              if decisions.to_confirm(e)],
                "awaitingReply": shown, "ready": ready,
                **sibling("presentation").queue(self, scoped, goal_ids, ready, held_cards)}

    def plan_edited(self):
        """Whether plan.json changed after init or the last sync."""
        recorded = self.meta["planDigest"]
        return recorded is not None and recorded != plan_digest(self.plan)

    def plan_current(self):
        """Refuse when plan.json changed after init or the last sync: the run does not hold the edit yet."""
        if self.plan_edited():
            raise Refusal(f"plan.json has changed since the last sync, and the run still holds the plan it synced; "
                          f"run sync --writer {self.meta['writer']} to check the edit and bring the run up to it, "
                          "then repeat this command")

    def row(self, name):
        if name not in self.rows:
            raise Refusal(f"{name} is not a task in state.json; add it to plan.json and run sync")
        return self.rows[name]

    def kind_of(self, native):
        if native == "lead":
            return LEAD_KIND
        return next((kind for kind in self.meta["agents"]["kinds"] if kind["native"] == native), None)

    def new_input(self, row):
        """Checking revised work is not another attempt at the same failure."""
        if row["type"] != "verifier" or row["status"] != "handed-off":
            return False
        if self.final(row):
            if row["resultStatus"] == "failed":
                return self.fixed_since(row) and not self.unintegrated(row)
            if row["resultStatus"] == "success":
                ev = self.evidence(row)
                checked = (ev and ev["checked"] and not self.wrong_commit(row)) or (not ev and self.tracks_closeout)
                return bool(self.stale(row) or (checked and self.moved(row)))
            return False
        target = self.rows.get(self.tasks.get(row["name"], {}).get("verifies"))
        return bool(target and row["verifiedAttempt"] is not None and target["attempts"] > row["verifiedAttempt"]
                    and target["resultStatus"] == "success") or bool(self.stale(row))

    def limit(self, row):
        """Next reassessment boundary, measured from the last change of approach or input."""
        task = self.tasks.get(row["name"], {})
        window = task.get("maxAttempts") or 1 + self.settings["retry"]["rounds"]
        if self.new_input(row):
            return row["attempts"] + window
        for attempt in reversed(row["history"]):
            if attempt.get("reassessment"):
                return attempt["attempt"] + window
            if attempt.get("newInput"):
                return attempt["attempt"] - 1 + window
        return window

    def final(self, row):
        """The check of the integrated result: a verifier with no verifies."""
        return row["type"] == "verifier" and not self.tasks.get(row["name"], {}).get("verifies")

    def verifiers(self, name):
        return [r for r in self.rows.values() if r["type"] == "verifier"
                and self.tasks.get(r["name"], {}).get("verifies") == name and r["status"] != "pruned"]

    def passed(self, row):
        """Finished with a success handoff, and every verifier of it has passed this attempt."""
        if row["status"] != "handed-off" or row["resultStatus"] != "success":
            return False
        if row["verification"] == "verifier-failed":
            return False
        return all(v["status"] == "handed-off" and v["resultStatus"] == "success"
                   and v["verifiedAttempt"] == row["attempts"] for v in self.verifiers(row["name"]))

    def stale(self, row):
        """For a check that passed: the tasks that finished after it started, which its verdict does not cover. A final
        check answers for every task. A check of one task answers for the others it lists; verifiedAttempt says
        whether it covers that task."""
        if row["type"] != "verifier" or row["resultStatus"] != "success" or not row["startedAt"]:
            return []
        reads = self.rows if self.final(row) else sibling("verification").covers(self, row["name"]) - {
            self.tasks[row["name"]]["verifies"]}
        began = datetime.fromisoformat(row["startedAt"])
        coordination = sibling("coordination")
        return [r["name"] for r in self.rows.values()
                if r["name"] in reads and r["type"] != "verifier" and r["status"] != "pruned"
                and not self.superseded(r["name"]) and not coordination.is_monitor(self.tasks.get(r["name"]))
                and r["finishedAt"] and datetime.fromisoformat(r["finishedAt"]) > began]

    def overruled(self, row):
        """Whether a failed check reported defects and the lead rejected every one with evidence. Nothing is left to
        fix, but the verdict stays failed: only another check can pass the work."""
        if row["type"] != "verifier" or row["status"] != "handed-off" or row["resultStatus"] != "failed":
            return False
        known = (self.quality or {}).get("findings", {})
        found = [known.get(key) for key in row["history"][-1].get("findingIds", [])]
        defects = [item for item in found if item is None or item["report"]["severity"] == "defect"]
        return bool(defects) and all(item and item["history"] and item["history"][-1]["disposition"] == "reject"
                                     for item in defects)

    def failed_checks(self, row):
        """The checks whose latest verdict on this attempt of a task is a failure."""
        return [v for v in self.verifiers(row["name"]) if v["resultStatus"] == "failed"
                and v["verifiedAttempt"] == row["attempts"]]

    def fixed_since(self, row):
        """Whether a task this failed final check waits on passed after it failed."""
        ended = datetime.fromisoformat(row["finishedAt"])
        deps = (self.rows.get(leaf) for wanted in row["dependsOn"] for leaf in self.leaves(wanted))
        return any(dep and self.passed(dep) and dep["finishedAt"] and datetime.fromisoformat(dep["finishedAt"]) > ended
                   for dep in deps)

    def final_hold(self, row):
        """Why a failed final check may not run again yet, or None. It waits for a fix, unless every defect it
        reported was rejected."""
        if not self.final(row) or row["status"] != "handed-off" or row["resultStatus"] != "failed":
            return None
        if self.fixed_since(row) or self.overruled(row):
            return None
        return ("failed, and no task it waits on has passed since; add a fix task to its dependsOn, run sync, and it "
                "runs again once the fix passes and is integrated")

    def integrated(self, row):
        """The lead recorded that this attempt's work is in the result. Rework clears it."""
        return row["integration"] is not None and row["integration"]["attempt"] == row["attempts"]

    def unintegrated(self, row):
        """For the check of the integrated result (a verifier with no verifies): the file-changing
        tasks it waits on that passed and are not yet recorded as integrated."""
        if not self.final(row):
            return []
        return [name for name in dict.fromkeys(leaf for wanted in row["dependsOn"] for leaf in self.leaves(wanted))
                if name in self.rows and changes_files(self.tasks.get(name, {}))
                and self.passed(self.rows[name]) and not self.integrated(self.rows[name])]

    def unread(self, row):
        """Handed off, but nothing in the handoff could be read. Its agent resends it; that takes no launch."""
        return row["status"] == "handed-off" and row["resultStatus"] is None

    def evidence(self, row):
        """What a final check was sent to check, or None: not a final check, or a run recorded before candidates."""
        return row.get("evidence") if self.final(row) else None

    def wrong_commit(self, row):
        """The commit a final check's handoff named when it is not the candidate the check was sent."""
        ev = self.evidence(row)
        if not ev or ev["checked"] is None or ev["candidate"]["commit"].startswith(ev["checked"]):
            return None
        return ev["checked"]

    def moved(self, row):
        if hasattr(self, "candidate_gaps"):
            return self.candidate_gaps.get(row["name"])
        return self.observe_candidate(row)

    def observe_candidate(self, row, observed=None):
        """Why a final check that passed no longer covers the integration candidate, or None. Its pass belongs to
        the commit it checked: a commit of the lead's that changed anything outside the run's own records, an
        edit to a task's files in place, or a handoff that names another commit all take it away."""
        ev = self.evidence(row)
        if not self.final(row) or row["status"] != "handed-off" or row["resultStatus"] != "success":
            return None
        if row["history"][-1].get("reservation", {}).get("staleBrief"):
            return "the verifier started under earlier criteria or rulings; verify against the current brief"
        if self.tracks_closeout:
            quality = sibling("quality")
            observed = observed or quality.observations(self)
            if why := quality.verifier_change(self, row, observed):
                return why
        if ev is None:
            return "no candidate commit was recorded" if top_of(self.meta["root"]) else None
        cand, top = ev["candidate"], top_of(self.meta["root"])
        short, wrong = cand["commit"][:12], self.wrong_commit(row)
        if wrong:
            return (f"its handoff names {wrong[:12]}, not the candidate {short} it was sent, so its pass covers "
                    "another commit")
        if ev["checked"] is None:
            return "its handoff names no commit, so its pass belongs to no candidate"
        if top is None:
            return "the candidate checkout is unavailable"
        head = commit_of(top, cand["ref"])
        if head is None:
            return f"{cand['ref']}, the ref of the candidate {short}, no longer names a commit"
        closing = (observed and observed["closing"].get(row["name"]) == cand["commit"]
                   and observed["revisions"]["run"] == head)
        changed = [] if closing else changed_paths(top, self.workspace, cand["commit"], head)
        if changed is None:
            return f"candidate {short} cannot be compared with {cand['ref']} at {head[:12]}"
        if changed:
            return (f"{cand['ref']} moved from the candidate {short} to {head[:12]} after this check was sent, and "
                    f"{len(changed)} path(s) changed ({', '.join(changed[:3])}{', ...' if len(changed) > 3 else ''})")
        if self.edited_since(top, cand):
            return f"files a task may change were edited in the checkout after the check of {short} was sent"
        if row["name"] in self.tasks and (behind := self.lacking(top, cand["commit"], self.unanswered(row["name"]))):
            return f"candidate {short} lacks {', '.join(behind)}, and no wider final check covers that work"
        return None

    def candidate_globs(self):
        return [glob for task in self.tasks.values() for glob in task.get("pathsAllowed") or []]

    def candidate_for(self, top, name, ref, brief):
        """What a final check is sent to check, as dispatch records it. Refuses a candidate the brief does not
        name, and one that lacks work recorded as integrated, unless a wider final check answers for that work."""
        ref = ref or "HEAD"
        commit = commit_of(top, ref)
        if commit is None:
            raise Refusal(f"--candidate-ref {ref} is not a commit in {top}; pass the integration branch the check "
                          "was sent to check")
        if brief is not None and commit[:12] not in brief.lower():
            raise Refusal(f"the brief for {name} does not name the integration candidate {commit}, and a final check's "
                          "pass belongs to the commit it checked; send it a brief that names the full commit (its "
                          "first 12 characters are enough here), have it write that commit under ## Target as "
                          "`<integration branch> at <commit>`, and pass the brief with --brief")
        mine = covered(self.tasks, self.tasks[name])
        behind = self.lacking(top, commit, [n for n in self.rows if n in mine] + self.unanswered(name))
        if behind:
            raise Refusal(f"candidate {commit[:12]} ({ref}) does not contain the integration commit of "
                          f"{', '.join(behind)}, so a pass would not cover that work; pass the integration branch "
                          "with --candidate-ref" + ("" if mine.issuperset(behind) else
                          ", or, for a check of one group, keep a final check whose dependsOn lists the group's tasks "
                          "and the rest"))
        worktree = worktree_digest(top, self.workspace, self.candidate_globs())
        if worktree and commit != commit_of(top, "HEAD"):
            worktree = ELSEWHERE + worktree
        return {"commit": commit, "ref": ref, "worktree": worktree, "at": now()}

    def unanswered(self, name):
        """Tasks outside this final check's reach that no wider final check covers, so its candidate must hold their
        work. A superseded task is covered through the tasks that replace it."""
        mine = covered(self.tasks, self.tasks[name])
        wider = [reach for row in self.rows.values() if self.final(row) and row["name"] in self.tasks
                 and not self.superseded(row["name"]) and mine < (reach := covered(self.tasks, self.tasks[row["name"]]))]
        return [other for other in self.rows if other not in mine and (
                mine.intersection(leaves := self.leaves(other)) or not any(reach.issuperset(leaves) for reach in wider))]

    def lacking(self, top, commit, names):
        """Which of these tasks were integrated at a commit that this one does not contain."""
        return [n for n in names if self.integrated(self.rows[n]) and (landed := self.rows[n]["integration"]["commit"])
                and commit_of(top, landed) and git(top, "merge-base", "--is-ancestor", landed, commit) is None]

    def edited_since(self, top, candidate):
        """Whether files a task may change were edited after the check was sent. Edits count only while the checkout is
        on the candidate. Those already there while it was elsewhere were never the check's, so undoing them is no edit."""
        if commit_of(top, candidate["ref"]) != commit_of(top, "HEAD"):
            return False
        before, current = candidate["worktree"], worktree_digest(top, self.workspace, self.candidate_globs())
        if before and before.startswith(ELSEWHERE):
            return current not in (None, before.removeprefix(ELSEWHERE))
        return current != before

    def acceptance(self, quality, observed):
        """Closing records preserve acceptance of the original result, never release of a new candidate."""
        live = [r for r in self.rows.values() if r["status"] != "pruned" and not self.superseded(r["name"])]
        files = [r for r in live if changes_files(self.tasks.get(r["name"], {}))]
        finals = [r for r in live if self.final(r)]
        blockers = [f"{r['name']} has not passed" for r in live if r["type"] != "verifier" and not self.passed(r)]
        blockers += [f"finding {key} remains open" for key in (quality or {}).get("findingBlockers", [])]
        blockers += [f"{key} reported a failure that needs triage" for key in (quality or {}).get("legacyFailures", [])]
        if coverage := (quality or {}).get("legacyCoverage"):
            blockers.append(coverage["what"])
        blockers += [f"{r['name']} passed but is not integrated" for r in files
                     if self.passed(r) and not self.integrated(r)]
        if files and not finals:
            blockers.append("no final check covers the integrated result")
        legacy = False
        for r in finals:
            ev = r.get("evidence")
            if r["status"] != "handed-off" or r["resultStatus"] != "success":
                blockers.append(f"the final check {r['name']} has not passed")
            elif self.stale(r):
                blockers.append(f"{', '.join(self.stale(r))} finished after the final check {r['name']} started")
            elif self.moved(r):
                blockers.append(f"the final check {r['name']} no longer covers the candidate: {self.moved(r)}")
            legacy = legacy or (ev is None and r["resultStatus"] == "success")
        candidate = None
        for r in sorted(finals, key=lambda r: len(covered(self.tasks, self.tasks.get(r["name"], {})))):  # the widest wins
            if r.get("evidence"):
                candidate = {"commit": r["evidence"]["candidate"]["commit"], "ref": r["evidence"]["candidate"]["ref"],
                             "checked": r["evidence"]["checked"], "task": r["name"]}
        state = "not-accepted" if blockers else "accepted" if files else "investigated"
        release = state == "accepted" and not (observed and observed["closing"])
        return {"state": state, "release": release, "blockers": blockers, "candidate": candidate,
                "legacyFinalCheck": legacy}

    def check_advice(self, name, quality, free):
        """When this check is worth running. Advice only: no launch rule reads it."""
        return sibling("verification").advise(self, name, free, (quality or {}).get("findings"))

    def vouches(self, row):
        """Whether a check's pass lets the tasks that wait on it start."""
        return row["status"] != "pruned" and self.passed(row) and sibling("verification").current(self, row["name"])

    def unmet(self, row):
        task = self.tasks.get(row["name"], {})
        target = task.get("verifies") if row["type"] == "verifier" else None
        out = []
        for wanted in row["dependsOn"]:
            dep = self.rows.get(wanted)
            if dep is None:
                out.append(wanted)
            elif self.superseded(wanted):  # it waits for what replaces it, passed and integrated
                out += [leaf for leaf in self.leaves(wanted) if not (
                    self.vouches(self.rows[leaf]) if leaf in self.rows and self.rows[leaf]["type"] == "verifier"
                    else self.cleared(leaf))]
            elif wanted == target:
                if dep["status"] != "handed-off" or dep["resultStatus"] != "success":
                    out.append(wanted)
            elif not (self.vouches(dep) if dep["type"] == "verifier" else self.passed(dep)):
                out.append(wanted)
        return list(dict.fromkeys(out + self.unintegrated(row)))

    def retry_reason(self, row):
        """Why a task that already ran should run again, or None."""
        if row["status"] in ("error", "cancelled"):
            return f"the last attempt ended as {row['status']}"
        if row["status"] != "handed-off" or self.unread(row):
            return None  # an unread handoff is resent, not run again: a resend takes no launch
        if row["type"] == "verifier":
            target = self.rows.get(self.tasks.get(row["name"], {}).get("verifies"))
            if target and row["verifiedAttempt"] is not None and target["attempts"] > row["verifiedAttempt"]:
                return f"{target['name']} was reworked after this verdict"
            if row["verification"] in ("verifier-blocked", "not-verified"):
                return "the verifier could not run its checks"
            if row["resultStatus"] == "blocked":
                return f"it reported {row['verification']}, which is weaker than what it checks needs"
            if self.overruled(row):
                return "every defect it reported was rejected with evidence; check the same work again"
            if self.final(row) and row["resultStatus"] != "success":
                return "the integrated result did not pass; run it again once the fixes are integrated"
            moved = self.moved(row)
            if moved:
                return f"{moved}; run the check again on the current candidate"
            late = self.stale(row)
            if late:
                return f"{', '.join(late)} finished after this check started, so its pass does not cover them"
            return None
        # A verifier that could not run its checks found nothing wrong with the work: it is not sent back.
        if row["verification"] == "verifier-failed":
            failed = self.failed_checks(row)
            if failed and all(map(self.overruled, failed)):
                return None  # the check runs again, not the work
            return "its verifier reported verifier-failed"
        if row["resultStatus"] != "success":
            return f"its handoff reported {row['resultStatus']}"
        return None

    def suggested_model(self, row, task=None):
        """Only a capability diagnosis on the last attempt can justify a step on its seat ladder."""
        if task is None:
            task = self.tasks.get(row["name"], {})
        if task.get("modelHold"):
            return None
        last = row["history"][-1]
        if (not last.get("reassessment", {}).get("capabilityFailure") or row["type"] == "verifier"
                or last.get("reservation", {}).get("seat") != task.get("seat")
                or last.get("modelProfile", "primary") != lifecycle().model_profile(self.settings)):
            return task.get("model", row["model"])
        model, step_up = row["model"], lifecycle().active_seats(self.settings).get("step_up")
        name, _, effort = model.partition("@")
        if model != step_up and name != task["model"].partition("@")[0]:
            return task["model"]
        ceiling = EFFORTS.index(self.settings["retry"]["effort_ceiling"])
        offered = self.settings.get("models", {}).get("efforts", {}).get(name) or EFFORTS
        higher = [e for e in EFFORTS[EFFORTS.index(effort) + 1:ceiling + 1] if e in offered] if effort in EFFORTS else []
        if higher:
            return f"{name}@{higher[0]}"
        group = "seats" if lifecycle().model_profile(self.settings) == "primary" else "backup_seats"
        return step_up if step_up != model and not sibling("models").fault(self.settings, "step_up", group) else None

    def launch_model(self, row):
        if row["status"] == "pending":
            return self.tasks[row["name"]]["model"]
        return self.suggested_model(row) or row["model"]

    def running(self):
        return [r for r in self.rows.values() if r["status"] == "running"]

    def observed_rows(self, host):
        """Project the current entry's observations without saving them as direct inspections."""
        inspections = host["inspections"] if host else {}
        for row in self.rows.values():
            if row["name"] in inspections:
                yield {**row, "inspected": inspections[row["name"]]}
            else:
                yield row

    def sighting(self, row):
        """What the lead can say of a running task's agent now. stalled: the lead last saw it not at work.
        unknown: never inspected or last seen too long ago. Helpers and the lead are not inspectable."""
        look = row["inspected"]
        if look and look["state"] in STALLED:
            return "stalled"
        check = self.settings["limits"].get("check_minutes", CHECK_MINUTES) or 0
        if row["handleTerm"] == "delegate" and (not look or (check and hours_since(look["at"], self.at) * 60 >= check)):
            return "unknown"
        return "working"

    @cached_property
    def starts(self):
        members = getattr(self, "goal", {}).get("members", [self.workspace.name])
        return lifecycle().StartIndex({name: lifecycle().load(self.workspace.parent / name) for name in members})

    @cached_property
    def allocation(self):
        return lifecycle().Allocation(self.starts, self.workspace.name, self.meta["runId"], self.rows.values())

    @property
    def slots(self):
        return self.allocation.slots

    @property
    def still_working(self):
        return self.allocation.still_working

    def reserved(self, skip=None):
        return [{**self.rows[name], "reserved": slot} for name, slot in self.slots.items() if name != skip]

    def spent(self):
        used = sum(r["attempts"] for r in self.rows.values())
        if self.settings.get("seatPlan"):
            store = sibling("persistence")
            siblings, faults = store.runs_of(store.records_of(self.workspace), {self.goal["id"]})
            if faults:
                raise Refusal(faults[0])
            for ws in siblings:
                if ws.resolve() != self.workspace.resolve():
                    state = read_json(ws / "state.json", "state.json")
                    used += sum(t["attempts"] for t in state["tasks"])
        return used

    def busy(self):
        """Every allocated worker owns its original paths, including detached starts."""
        out = []
        for name, entry in self.allocation.active.values():
            row = self.rows[name]
            paths = entry.get("reservation", {}).get("paths")
            if paths is None:
                paths = ((row["paths"]["allowed"], row["paths"]["forbidden"]) if row["paths"]
                         else task_paths(self.tasks.get(name, {})))
            kind = self.kind_of(entry["handleKind"]) or {"term": None, "workspace": "unknown"}
            out.append((name, paths, shares_checkout(kind, entry["route"])))
        for name, slot in self.allocation.pending.values():
            send = slot.get("send")
            shared = not send or shares_checkout(self.kind_of(send["kind"]), send["route"])
            paths = slot.get("assignment", slot).get("paths")
            if paths is None:
                paths = task_paths(self.rows[name].get("offer", self.tasks.get(name, {})))
            out.append((name, paths, shared))
        return out

    def closed_handles(self):
        return {entry["agentId"] for r in self.rows.values() for entry in r["history"] if entry["closed"]} | \
               {entry["agentId"] for entry in self.adopted if entry["closed"]}

    def close_check(self, handle, retained=None):
        """(what is on record for handle, why its agent may not be closed yet or None). The record is
        None when no dispatch used the handle and adopt did not record it. An adopted agent no dispatch
        used has no task here to wait for, and its record holds the note adopt was given."""
        kept = (self.retention() if retained is None else retained).get(handle)
        hold = f"retained until {', '.join(kept['pending'])}" if kept and kept["pending"] else None
        if handle in self.still_working.values():
            hold = "still working after completion; observe it inactive first"
        if any(r["reserved"].get("reuse") == handle for r in self.reserved()):
            hold = "reserved for reuse; reconcile delivery first"
        uses = [(r, entry) for r in self.rows.values() for entry in r["history"] if entry["agentId"] == handle]
        if not uses:
            mine = next((entry for entry in self.adopted if entry["agentId"] == handle), None)
            if mine is None:
                return None, None
            return {"task": None, "agentId": handle, "handleKind": mine["handleKind"], "attempt": None,
                    "adopted": mine["note"]}, hold
        row, entry = max(uses, key=lambda use: use[1]["startedAt"])
        record = {"task": row["name"], "agentId": handle, "handleKind": entry["handleKind"], "attempt": entry["attempt"]}
        kind = self.kind_of(entry["handleKind"]) or {}
        if kind.get("term") == "lead":
            return record, "it is you, the lead"
        if kind.get("term") != "delegate":
            return record, (f"a {entry['handleKind']} is a helper, which ends by itself when it returns its result"
                            if kind.get("term") == "helper" else
                            f"{entry['handleKind']} is not an agent kind on record for this run")
        for r, _ in uses:
            # An agent a later attempt replaced with another handle is needed no more.
            if r["history"][-1]["agentId"] == handle:
                why = self.done_with(r)
                if why:
                    return record, f"{r['name']}: {why}"
        return record, hold

    def retired_for_cleanup(self):
        return self.withdrawn() or getattr(self, "goal", {}).get("status") in ("cancelled", "accepted-with-limits")

    def done_with(self, row):
        """Why the agent of row's latest attempt is still needed, or None: the recorder will not offer
        the task again and its work, when it changes files, is in the result."""
        if row["status"] == "running":
            return "it is still running"
        if self.retired_for_cleanup():
            return None
        if row["status"] in ("pruned", "cancelled") or self.superseded(row["name"]):
            return None
        if self.unread(row):
            return "its handoff cannot be read, so its agent has to resend it"
        if row["status"] == "handed-off" and self.retry_reason(row) is None:
            if row["type"] == "verifier":
                return None
            if self.passed(row):
                if changes_files(self.tasks.get(row["name"], {})) and not self.integrated(row):
                    return "its work passed but is not recorded as integrated yet; integrate it first"
                return None
            return "its check has not passed yet, so it may be sent back to the same agent"
        if self.settings.get("seatPlan"):
            return None  # a retry can use another handle; retaining the failed worker needs a condition
        if row["attempts"] >= self.limit(row):
            return "reassess the failed approach or supersede the task before closing its agent"
        return "a retry is still possible, and a follow-up to the same agent keeps what it has read"

    def to_close(self, retained=None):
        """Each delegate that may be closed now, once per handle."""
        if retained is None:
            retained = self.retention()
        closed, out = self.closed_handles(), []
        handles = dict.fromkeys([entry["agentId"] for r in self.rows.values() for entry in r["history"]]
                                + [entry["agentId"] for entry in self.adopted])
        for handle in handles:
            if handle in closed:
                continue
            record, why = self.close_check(handle, retained)
            if why is None:
                out.append(record)
        return out

    def finished(self, name):
        """Whether a task of this run will carry no more work: it cleared, it was pruned, or it was superseded and
        every task that stands in for it cleared."""
        row = self.rows.get(name)
        if row is None:
            return False
        if self.superseded(name):
            return not self.uncleared(name)
        return row["status"] == "pruned" or self.cleared(name)

    def local_tasks(self, links):
        """A task belongs to this run by its prefix, even before the lead puts it in the plan."""
        return [link[len(self.prefix):] for link in links if self.prefix and link.startswith(self.prefix)]

    def owed_work(self):
        """This run's share of what the ledger still owes after a ruling, each with what it asks of the lead:
        only a missing action link inherits the ruling's blocks. An explicit link to another run always wins."""
        if not self.ledger or not self.prefix:
            return []
        out = []
        owed, missing = sibling("decisions").follow_ups(self.ledger)
        links = {m["consequence"]: m["blocks"] for m in missing if m["consequence"]}
        for m in missing:
            if not m["consequence"]:
                owed.append({"id": m["decision"], "decision": m["decision"], "kind": "ruling", "stage": "missing-action",
                             "tasks": m["blocks"], "what": m["question"], "party": None})
        for item in owed:
            mine = self.local_tasks(links.get(item["id"], item["tasks"]))
            if not mine or item["kind"] == "none":
                continue
            unplanned = [name for name in mine if name not in self.tasks]
            asks = sorted({ask["id"] for name in mine for ask in self.holds(name)})
            if item["kind"] == "referral":
                state = "referred"
            elif unplanned:
                state = "actionable"
            elif not all(self.finished(name) for name in mine):
                state = "deferred"
            else:
                state = "blocked" if asks else "actionable"
            out.append({"id": item["id"], "decision": item["decision"], "kind": item["kind"], "stage": item["stage"],
                        "what": item["what"], "tasks": mine, "party": item["party"], "state": state, "asks": asks,
                        "unplanned": unplanned, "missingLink": item["id"] in links or item["kind"] == "ruling",
                        "gatesGoal": state in ("actionable", "blocked")})
        return out

    def unfollowed_rulings(self):
        """The rulings recorded by this run that have no live follow-up, each with what clears it. A resume or a
        change of lead releases none: a message can bring either before the turn that recorded one has ended."""
        here = self.workspace.resolve().name
        links = getattr(self, "goal", {}).get("rulings", {})
        out = {}
        for entry in (self.ledger or {}).get("entries", []):
            ident = entry["id"]
            if (links.get(ident, {}).get("recordedIn", {}).get("run") != here
                    or sibling("decisions").in_force(entry) != "ruling"
                    or any(c["state"] != "dropped" for c in entry.get("consequences") or [])):
                continue
            work, referral, nothing = (f"`{self.decisions_cli('consequence', ident, flags)}`" for flags in (
                "--kind work --what <what it starts> --task <rootSlug/task>",
                "--kind referral --what <the hand-off> --party <who> --next <their next step>",
                "--kind none --what <why nothing follows>"))
            out[ident] = (f"Record what follows the owner's ruling {ident} before you end your turn: {work}, "
                          f"{referral}, or {nothing}.")
        return out

    def leads_word(self):
        """The line the owner and the lead are shown in a run that takes the lead's word, or None."""
        if not sibling("intake").takes_leads_word(self):
            return None
        approval = getattr(self, "goal", {}).get("approval") or {}
        what = "delivery and design rulings" if approval.get("verifiedBy") else "delivery, design rulings and goal approval"
        return sibling("persistence").LEADS_WORD.format(run=self.workspace.name, what=what)

    def link_command(self, ident, where):
        """The command that links an answer or a veto on the lead's word, to run as printed."""
        return (f"{CLI} link-ruling {shell_word(self.workspace.resolve())} --writer {shell_word(self.meta['writer'])} "
                f"--seen {self.token} --decision {ident} --purpose design --source-ref "
                f"{shell_word(where) if where else '<message>'} --principal <owner>")

    def unlinked_rulings(self):
        """In a run that takes the lead's word, each answered ask and vetoed choice of this run still to be linked: the
        command that links it, and what holds its tasks until then."""
        goal = getattr(self, "goal", {})
        if not sibling("intake").takes_leads_word(self) or goal.get("status") != "open":
            return {}
        try:
            scoped = sibling("repo_plan").decisions(self)
        except ValueError:  # the decision queue reports it
            return {}
        out = {}
        for entry in scoped:
            ident, veto = entry["id"], entry["status"] == "vetoed" and not entry.get("supersededBy")
            if ident in goal.get("rulings", {}) or not (veto or sibling("decisions").in_force(entry) == "ruling"):
                continue
            out[ident] = (f"Link the owner's {'veto' if veto else 'answer'} {ident}: "
                          f"`{self.link_command(ident, entry['ruling']['where'])}`.",
                          sibling("directives").unlinked(self, ident, "design"))
        return out

    def citations(self):
        """What this run rests on that a later decision superseded: ({"<line>:<decision>": item} for each criterion,
        acceptance line or amendment to amend or keep with a reason, [notices for decisions superseded in part])."""
        if not self.ledger or self.ledger_fault or self.quality_fault:
            return {}, []
        quality, record = sibling("quality"), self.quality
        lines = []  # (id, name, text, the criterion to amend or None for plan.json, the one decision read for)
        if record:
            current = {c["id"]: c for c in quality.active(record)}
            lines += [(ident, f"criterion {ident}", c["text"], ident, None) for ident, c in current.items()]
            latest = {a["criterion"]: a for a in record["amendments"] if not a.get("void")}
            lines += [(a["id"], f"amendment {a['id']} of {key}", f"{a['decision']} {a['to'] or ''}", key, a["decision"])
                      for key, a in latest.items() if key in current and a.get("decision")]
        for scope, texts in quality.plan_criteria(self.plan).items():
            if not record or scope not in record["scopes"]:  # not frozen yet, so plan.json holds the only copy
                idents = [f"R{i}" if scope == "run" else f"{scope}.{i}" for i in range(1, len(texts) + 1)]
                lines += [(ident, f"acceptance line {ident}", text, None, None) for ident, text in zip(idents, texts)]
        read = sibling("decisions").citation_reader(self.ledger)
        kept, stale, partial = self.meta.get("keptCitations", {}), {}, []
        for line, name, text, amend, only in lines:
            for ident, whole, became in read(text):
                if only and ident != only:
                    continue  # the criterion's own line reports the others
                why = f"{name} cites {ident}, {became}"
                of = quality.sha([text, became])[:16]  # a reworded line or a later replacement is asked again
                if not whole:
                    partial.append(why)
                elif kept.get(f"{line}:{ident}", {}).get("of") != of:
                    stale[f"{line}:{ident}"] = {"line": line, "decision": ident, "why": why, "of": of, "amend": amend}
        return stale, partial

    def citation_step(self, item):
        ws, writer = shell_word(self.workspace.resolve()), shell_word(self.meta["writer"])
        keep = (f"{CLI} keep-citation {ws} --writer {writer} --seen {self.token} --line {item['line']} --decision "
                f"{item['decision']} --reason <why>")
        fix = (f"Amend {item['amend']} under the current ruling with quality.py amend, then match plan.json and sync"
               if item["amend"] else "Reword the line in plan.json and run sync")
        return f"{item['why']}. {fix}, or record why the citation stands: `{keep}`."

    def follow_up_step(self, item):
        ident = item["id"]
        if item["kind"] == "ruling":
            return (f"Record what follows with `{self.decisions_cli('consequence', ident, '--kind <work|referral|none> --what <why>')}`. "
                    "For work, add --task for each task that carries it.")
        if item["missingLink"]:
            return ("Link the ruling to the work it actually requires with "
                    f"`{self.decisions_cli('update', ident, '--task <rootSlug/task>')}`, then check the result.")
        if item["unplanned"]:
            return (f"Add {', '.join(item['unplanned'])} to plan.json and run sync. If the link is wrong, correct it "
                    f"with `{self.decisions_cli('update', ident, '--task <rootSlug/task>')}` for all applicable tasks.")
        step = "Check the integrated result and record "
        if item["stage"] != "awaiting-proof":
            step = ("Check whether the finished work covers it. If not, add a task for it and sync. Otherwise record "
                    f"`{self.decisions_cli('implemented', ident, '--evidence <the change>')}`, then ")
        return (step + f"`{self.decisions_cli('verified', ident, '--evidence <a check that is not the change>')}`. "
                f"If the owner ruled it out, `{self.decisions_cli('drop', ident, '--reason <their words>')}`.")

    def pending_conditions(self, condition, owed):
        """A task hold follows the live successors. Retiring work releases context, never proof."""
        kind, _, value = condition.partition(":")
        if kind == "task":
            return [f"task:{name}" for name in self.leaves(value) if name in self.tasks
                    and (self.rows[name]["status"] == "running" or
                         (not self.retired_for_cleanup() and not self.finished(name)))]
        if self.ledger_fault:
            return [condition]
        if kind == "decision":
            entry = next((e for e in (self.ledger or {}).get("entries", []) if e["id"] == value), None)
            return [condition] if entry and entry["status"] == "open" else []
        return [condition] if value in owed else []

    def retention(self):
        """Each finished worker still open that the lead keeps on purpose: the conditions it is kept until, those
        still pending, and whether every one has cleared, when the lead looks at it again. A record from before
        conditions has none, so it keeps nothing: a review time wakes nobody."""
        records = lifecycle_data(self)["retained"]
        if not records:
            return {}
        owed = {item["id"] for item in self.owed_work()}
        closed, out = self.closed_handles(), {}
        for record in records:
            if record["handle"] in closed:
                continue
            until = list(record.get("until") or [])
            pending = list(dict.fromkeys(c for condition in until for c in self.pending_conditions(condition, owed)))
            out[record["handle"]] = {"handle": record["handle"], "reason": record.get("reason"), "until": until,
                                     "pending": pending, "cleared": bool(until) and not pending, "review": record.get("review")}
        return out

    def asks_first(self, record, *, archive=False):
        """Adoption never confers archive authority, even after the worker takes another task.
        Legacy manual close still follows the last dispatch."""
        if not self.may_close() or record.get("adopted") is not None:
            return True
        return (archive or self.tracks_closeout) and any(a["agentId"] == record["agentId"] for a in self.adopted)

    def closure_block(self, item):
        """Identify one worker in the shared ledger without publishing its private handle."""
        if item["task"]:
            target = f"{item['task']}/{item['attempt']}"
        else:
            index = next(i for i, entry in enumerate(self.adopted, 1) if entry["agentId"] == item["agentId"])
            target = f"adopted-{index}"
        return f"close:{self.state['rootSlug']}/{target}"

    def holding(self, reuse=None):
        """The finished agents the lead may close on its own and has not. Each holds one of the run's
        worker slots, so the number of open workers stays within limits.concurrent. reuse names one the
        next task goes to, which then takes the slot its agent already holds."""
        active = self.allocation.active.keys() | self.allocation.handles
        if self.settings.get("seatPlan"):
            delegates = {e["agentId"] for r in self.rows.values() for e in r["history"] if e["term"] == "delegate"}
            held = (delegates | {a["agentId"] for a in self.adopted}) - self.closed_handles()
        else:  # a released start holds its slot until closed, though only the owner can agree to that
            held = {item["agentId"] for item in self.to_close(retained={}) if not self.asks_first(item)}
            held |= lifecycle().released_handles(self.rows.values()) - self.closed_handles()
        return sorted(held - active - {reuse})

    def located(self, row):
        return row["whereabouts"] != "unknown"

    def to_integrate(self):
        return [r["name"] for r in self.rows.values()
                if r["status"] != "pruned" and not self.superseded(r["name"])
                and changes_files(self.tasks.get(r["name"], {}))
                and self.passed(r) and not self.integrated(r) and self.located(r)]

    def hours_left(self):
        """None without an hours budget; otherwise the hours the run has left, never below 0."""
        budget = self.settings["limits"]["hours"]
        return max(0.0, budget - hours_since(self.meta["startedAt"], self.at)) if budget else None

    def overview(self, across=True, members=None):
        """What next prints. Reuse each member's snapshot for card priority and goalWide without recursive views."""
        if members is None:
            members = {self.workspace.name: self}
        limits = self.settings["limits"]
        observed = sibling("quality").observations(self) if self.quality else None
        self.candidate_gaps = {r["name"]: self.observe_candidate(r, observed) for r in self.rows.values() if self.final(r)}
        data = lifecycle_data(self)
        quality = self.quality_summary(observed)
        queue = self.decision_queue(members)
        review_inputs = queue.pop("snapshot", None)
        view = sibling("eligibility").read(self, data, queue)
        budget = view.budget
        host = None
        if self.tracks_closeout:
            storage = sibling("persistence").run_health(self.workspace)
            host = reconcile_host(self, data, storage, view)
        running = [r for r in self.observed_rows(host) if r["status"] == "running"]
        reserved = self.reserved()
        kept = self.retention()
        to_close, spent = self.to_close(kept), self.spent()
        holding, pool, free = self.holding(), view.pool, view.free
        tasks = view.sort()
        ready, retry, held, preflight = tasks["ready"], tasks["retry"], tasks["held"], tasks["preflight"]
        waiting, exhausted, awaiting = tasks["waiting"], tasks["exhausted"], tasks["awaitingDecision"]
        superseded = {name: {"by": list(self.tasks[name]["supersededBy"]), "waitingOn": self.uncleared(name)}
                      for name, row in self.rows.items() if row["status"] != "pruned" and self.superseded(name)}
        holds = self.plan_holds()
        external = holds["externalHolds"]
        fixes = {}
        if not self.withdrawn() and getattr(self, "goal", {}).get("status", "open") == "open":
            fixes = {name: final_fix_advice(self.rows[name]) for name in held if self.final_hold(self.rows[name])}
        advice = {name: self.check_advice(name, quality, pool["free"]) for name in ready + [r["task"] for r in retry]
                  if self.rows[name]["type"] == "verifier"}
        # A check advised to wait takes a slot only when no other work wants it.
        batch = view.batch(sorted(ready + [r["task"] for r in retry],
                                  key=lambda n: n in advice and advice[n]["advice"] != "run"))
        serialized = batch["serialized"]
        elapsed = round(hours_since(self.meta["startedAt"], self.at), 2)
        live = [r for r in self.rows.values() if r["status"] != "pruned"]
        active = [r for r in live if not self.superseded(r["name"])]  # a superseded task's replacements carry its work
        leads_word = self.leads_word()
        notices = [leads_word] if leads_word else []
        if self.meta.get("reader") is False and (fault := sibling("intake").adapter_fault(self)):
            notices.append(f"{fault}, so this run takes nothing on the lead's word until the adapter names a usable one.")
        if budget and budget["reason"]:
            notices.append(budget["reason"] + " Record the owner's ruling with budget --decision D#.")
        if self.upgraded:
            add = "Add authority to plan.json and run" if self.meta["authority"] is None else "Run"
            notices.append(f"state.json was written at schemaVersion {self.upgraded_from}. {add} sync --writer "
                           f"{self.meta['writer']} to bring it to schemaVersion {SCHEMA_VERSION}; every other writing "
                           "command is refused until then.")
        together = {}
        for r in running:
            kind = self.kind_of(r["handleKind"])
            if kind is None or kind["term"] == "lead":
                continue
            if kind["completion"] == "together":
                together.setdefault(kind["native"], []).append(r["name"])
            elif kind["completion"] in ("pull", None):
                why = "reports nothing when it finishes" if kind["completion"] == "pull" else \
                    "has no completion on record, so nothing says it will report"
                notices.append(f"{r['name']} runs as a {kind['native']}, which {why}; nothing will tell you it "
                               "finished, so check it yourself with the harness's tools.")
        for native, names in together.items():
            if len(names) > 1:
                notices.append(f"{', '.join(names)} run as {native}s, whose results arrive together: none reaches "
                               "you until the last of them has finished.")
        for name, by in superseded.items():
            if self.rows[name]["status"] == "running":
                notices.append(f"{name} is running, and plan.json supersedes it with {', '.join(by['by'])}. It will not "
                               "launch again, and nothing waits on its result; whether to stop it is your call.")
        for r in running:
            asks = [ask["id"] for ask in self.holds(r["name"])]
            if asks:
                notices.append(f"{r['name']} is running, and open decision {', '.join(asks)} names it in blocks. The "
                               "recorder lets it run and holds only its next launch; whether to stop it until the "
                               "owner answers is your call.")
            if self.quality and not self.ledger_fault:
                briefs = sibling("quality")
                if changes := briefs.quote_changes(self.ledger, briefs.attempt_brief(self.quality, r).get("snapshot", {})):
                    notices.append(f"{r['name']} is running on a brief that quotes {changes}. Its agent cannot see "
                                   "that, so tell it what changed.")
        ledger = self.decisions()
        linked = set(queue.get("decisions", []))
        moment = sibling("decisions").parse_moment
        recent = {e["id"] for e in (self.ledger or {}).get("entries", [])
                  if e["added"] and moment(e["added"]) >= moment(self.meta["startedAt"])}
        loose = [a["id"] for a in self.asks if a["id"] in recent - linked and not any("/" in b for b in a["blocks"])]
        if loose and not queue.get("fault"):
            notices.append(f"Open {', '.join(loose)} is not linked to this run, so claim-card refuses it and no review "
                           "covers it. If it belongs here, add it to plan.decisionIds or block a task with it, then sync.")
        for name, ids in (ledger or {}).get("outsidePlan", {}).items():
            notices.append(f"Open decision {', '.join(ids)} blocks {name}, which starts with this run's "
                           f"{self.prefix} but names no task in plan.json, so it holds nothing: probably a "
                           f"mistake. Correct it with `{self.decisions_cli('edit', ids[0], '--block <rootSlug>/<task>')}`"
                           f" (--block replaces the whole list).")
        if os.path.lexists(self.workspace / LEDGER):
            notices.append(f"{(self.workspace / LEDGER).resolve()} is not read: the recorder reads the repository's "
                           f"ledger now, {self.ledger_file or 'which needs the run root in a Git repository'}. Move "
                           "each entry there by hand: print a form with "
                           f"`{self.decisions_cli('new', '--template <name>')}`, fill it, writing each block of a task as "
                           f"{self.prefix or '<rootSlug>/'}<task>, save it with "
                           f"`{self.decisions_cli('submit', '<the form>')}`, then delete the old file.")
        for r in reserved:
            reason = preflight[r["name"]]["fresh"]
            if reason["kind"] != "reserved" or "operation" in reason:
                notices.append(reason["message"])
                continue
            if self.settings.get("seatPlan"):
                target = r["reserved"].get("reuse") or r["reserved"]["title"]
                notices.append(f"{r['name']} is reserved for {target}. Confirm the idle seat without task work, then check next.")
                continue
            notices.append(f"{r['name']} was reserved at {r['reserved']['at']} and has no handle on record, so its "
                           f"launch is unknown: look for an agent titled `{r['reserved']['title']}` with the harness's "
                           "tools, then record it with dispatch, or release it when nothing was launched.")
        attempts = [entry for r in self.rows.values() for entry in r["history"]]
        task_hours = limits.get("task_hours") or 0
        check_minutes = limits.get("check_minutes", CHECK_MINUTES) or 0

        def unseen(r):  # minutes since something showed the agent at work: its dispatch, or the lead's last look
            last = r["inspected"]["at"] if r["inspected"] else r["startedAt"]
            return int(hours_since(last, self.at) * 60)

        def look(r):
            return {"task": r["name"], "agentId": r["agentId"], "handleKind": r["handleKind"],
                    "brief": r["history"][-1]["briefPath"] if r["history"] else None}
        sightings = {r["name"]: self.sighting(r) for r in running}
        stalled = [{**look(r), **r["inspected"]} for r in running if sightings[r["name"]] == "stalled"]
        to_inspect = [{**look(r), "minutes": unseen(r), "lastInspected": (r["inspected"] or {}).get("at")}
                      for r in running if sightings[r["name"]] == "unknown" and check_minutes and unseen(r) >= check_minutes]
        resend = [{"task": r["name"], "attempt": r["attempts"], "agentId": r["agentId"], "handleKind": r["handleKind"],
                   "handoff": r["handoffPath"]} for r in self.rows.values() if self.unread(r)]
        settled = not (running or reserved or ready or retry or exhausted or waiting or held or awaiting or any(holds.values()) or resend)
        owed = self.owed_work()
        candidates = [n for n in ready + [r["task"] for r in retry] if n not in serialized]
        if candidates and not (free or running or reserved or to_close or self.ledger_fault) and self.hours_left() != 0:
            for handle, record in kept.items():
                if handle in holding and record["pending"]:
                    record["reconsider"] = (f"{handle} holds a slot needed by {', '.join(candidates)}. Preserve its evidence, "
                                            f"then reconsider retention with `classify --handle-id {shell_word(handle)} "
                                            "--as related --note <why>`. Follow the normal closure and approval steps "
                                            "before launching an independent worker.")
                    break
        if holding:
            notices.append(f"{len(holding)} finished agent(s) are still open ({', '.join(holding)}) and hold "
                           f"{len(holding)} of the run's {limits['concurrent']} worker slots. Close only workers listed in toClose.")
        out = {
            "runId": self.meta["runId"], "writer": self.meta["writer"], "harness": self.meta["harness"],
            "determination": self.settings.get("policy"),
            "modelProfile": lifecycle().model_profile(self.settings), "modelLimits": self.settings.get("modelLimits", {}),
            "activeSeats": lifecycle().active_seats(self.settings),
            "modelHolds": {name: why for name, why in external.items() if self.tasks[name].get("modelHold")},
            "watchdog": self.watchdog_enabled(),
            "monitoring": {"wait": self.meta.get("delegateWait")},
            "root": self.meta["root"], "depth": self.meta["depth"],
            "authority": self.may(), "agents": self.meta["agents"],
            "elapsedHours": elapsed, "hoursBudget": limits["hours"] or None, "taskHours": task_hours or None,
            "running": [{"task": r["name"], "agentId": r["agentId"], "handleKind": r["handleKind"],
                         "completion": (self.kind_of(r["handleKind"]) or {}).get("completion"),
                         "since": r["startedAt"], "inspected": r["inspected"]} for r in running],
            "inspecting": {"how": self.meta["inspecting"], "everyMinutes": check_minutes or None},
            "toInspect": to_inspect, "stalled": stalled,
            "overdue": [{"task": r["name"], "since": r["startedAt"], "hours": round(hours_since(r["startedAt"], self.at), 2)}
                        for r in running if task_hours and hours_since(r["startedAt"], self.at) > task_hours],
            "reserved": [{"task": r["name"], "title": r["reserved"]["title"], "since": r["reserved"]["at"],
                          **{k: r["reserved"][k] for k in ("reuse", "claim", "send", "unbound") if k in r["reserved"]}}
                         for r in reserved],
            "workers": {"atOnce": limits["concurrent"], "running": len(running), "reserved": len(self.allocation.pending),
                        "finishedStillOpen": len(holding)},
            # workers.running is every dispatched task still open, each holding a slot. This splits it by what the
            # lead has seen: working, unconfirmed, or stalled.
            "agentStates": {state: list(sightings.values()).count(state) for state in ("working", "unknown", "stalled")},
            "launches": {"used": spent},
            "launchBudget": budget,
            "policyRevision": self.meta.get("policyRevision"),
            **holds, "superseded": superseded,
            "preflight": preflight,
            "free": free, **batch,
            "ready": ready, "retry": retry, "waiting": waiting, "needsIntegration": tasks["needsIntegration"],
            "verification": list(advice.values()),
            "held": held, "exhausted": exhausted, "decisions": ledger, "awaitingDecision": awaiting,
            "awaitingResend": resend,
            "leadModel": {"tasks": [r["name"] for r in self.rows.values() if any(e["onLeadModel"] for e in r["history"])],
                          "dispatches": sum(1 for entry in attempts if entry["onLeadModel"]), "of": len(attempts)},
            "toIntegrate": self.to_integrate(),
            "unlocated": [r["name"] for r in live if changes_files(self.tasks.get(r["name"], {})) and self.passed(r)
                          and not self.superseded(r["name"]) and not self.integrated(r) and not self.located(r)],
            "integrated": {r["name"]: r["integration"]["commit"] or "in-place" for r in live if self.integrated(r)},
            "toClose": [{**item, "askOwner": self.asks_first(item),
                         **({"retained": kept[item["agentId"]]} if item["agentId"] in kept else {})}
                        for item in to_close],
            "obligations": {"followUps": owed, "retained": list(kept.values()), "fixes": fixes},
            "adopted": self.adopted,
            "closing": {**self.meta["closing"], "closeWorkers": self.may_close()},
            "settled": settled,
            "allPassed": bool(active) and all(self.passed(r) if r["type"] != "verifier"
                                             else r["resultStatus"] == "success" and not self.stale(r)
                                             and not self.moved(r) for r in active)
            and (self.settings.get("seatPlan") or quality is None or quality.get("allCovered") is True),
            "acceptance": self.acceptance(quality, observed),
            "attention": self.state["attention"], "notices": notices, "leadsWord": leads_word,
        }
        for item in out["toClose"]:
            if self.tracks_closeout or item["askOwner"]:
                block = item["closureBlock"] = self.closure_block(item)
                item["closureAsks"] = [e["id"] for e in (self.ledger or {}).get("entries", [])
                                       if e["status"] == "open" and sibling("decisions").delivered(e) and block in e["blocks"]]
        if quality is not None:
            out["quality"] = quality
        waiting_on = {criterion for key in (quality or {}).get("findingBlockers", [])
                      if quality["findings"][key]["state"] in ("wait", "defer")
                      for criterion in quality["findings"][key]["report"]["criteria"]}
        gaps = [key for key in (quality or {}).get("gaps", {}) if key not in waiting_on]
        out["decisionQueue"] = queue
        out["planning"] = sibling("planning").evaluate(self)
        if self.tracks_closeout:
            out["storage"] = storage
            out["lifecycle"] = host
            checks = {}
            for issue in host["discrepancies"] + host["modelUnverified"]:
                if issue.get("task") not in sightings or issue.get("handle") != self.rows[issue["task"]]["agentId"]:
                    continue
                if issue.get("kind") == "model-mismatch":
                    reason = f"expected {issue['recorded']}, observed {issue['observed']}"
                    action = "Reassign it to the recorded seat or record an exception with its reason."
                else:
                    reason = issue["why"]
                    action = "Check the worker on the host, observe its current model and state, then reconcile."
                checks[issue["task"]] = {"what": f"{issue['handle']}: {reason}", "do": action}
            out["obligations"]["workerChecks"] = checks
            if settled and out["allPassed"] and gaps and not self.retired_for_cleanup():
                out["obligations"]["evidence"] = (f"Record the independent checks for {', '.join(gaps)} "
                                                  "with quality.py check. If the evidence is stale, have a verifier "
                                                  "check the current result first.")
            out["delivery"] = self.goal["status"]
            out["goalId"] = self.goal["id"]
            if limits := sibling("goal_gate").limits(self.goal):
                out["goalLimits"] = limits
            out["ownershipRevision"] = self.lead["ownershipRevision"]
            out["workers"]["finishedStillOpen"] = host["counts"]["finishedStillOpen"]
            out["capacity"] = pool
            out["backup"] = backup_status(self, data)
            if not out["storage"].get("current"):
                notices.append("Private recovery is not current. Check intent recovery before filling the worker pool; "
                               "a Git backup alone cannot recover grants or pending effects.")
            if out["capacity"]["free"] <= 1:
                notices.append("At most one shared slot remains. Review archive grants, retained evidence and "
                               "recovery across runs now; idle workers still hold slots.")
            out["pendingEffects"] = [op["id"] for op in data["operations"] if op["status"] in ("intended", "uncertain")]
            out["unmatchedWorkers"] = [w["handle"] for w in host["unmatched"] if w["class"] != "unrelated"]
            out["closureApprovals"] = [w["handle"] for w in host["pendingApprovals"]]
            out["withdrawn"] = self.withdrawn()
        elif self.withdrawn():
            out["withdrawn"] = True
            out["closeout"] = not (running or reserved or to_close)
        if (self.workspace / "watchdog.paused").exists():
            out["monitoring"]["paused"] = True
            notices.append(sibling("persistence").MONITORING_PAUSED)
        if self.pause:
            ref = self.pause["source"]
            scope = self.pause.get("scope", "goal")
            recovery = "After the owner releases this pause, record the authenticated message"
            if disputed := self.pause.get("disputedRelease"):
                recovery = f"Restore the original release {disputed} or record a fresh owner release"
            out["pause"] = {"kind": "pause", "source": ref, "party": "the owner", "scope": scope,
                            "condition": f"the owner paused this {scope} in {ref}: " + self.pause.get("release", "until released"),
                            "recovery": f"{recovery} with record --kind resume --pause-ref {shell_word(ref)} "
                                        f"--scope {shell_word(scope)}."}
        if hasattr(self, "goal"):
            out["delivery"] = self.goal["status"]
            if self.limits:
                out["acceptedLimits"] = self.limits
            out["directiveGaps"] = sibling("directives").pending(self, quality)
            out["intakeRanges"] = sibling("routing").ranges(self)
            out["intake"] = sibling("routing").pending(self, out["intakeRanges"])
        if not self.tracks_closeout and gaps and settled and not out["toIntegrate"]:
            out["obligations"]["evidence"] = f"Record independent checks for {', '.join(gaps)} with quality.py check."
        if out["obligations"].get("evidence"):
            out["obligations"]["evidenceCriteria"] = gaps
        since = self.since_report(out)
        out["sinceReport"] = since
        if since:
            notices.append(f"Since the last report ({self.report_time() or 'none written yet'}): "
                           f"{'; '.join(item['event'] for item in since)}. Whether the owner hears about it now is "
                           "your judgment; report writes the report.")
        snapshot = self.work_snapshot(out, running, holding, review_inputs, data if self.tracks_closeout else {})
        out.update(sibling("coordination").evaluate(snapshot, self.at))
        # Advice never removes a launch the rules allow: a check held back by it stays launchable.
        out["launchable"] = [name for name in out["launchable"] if name in out["heldChecks"]
                             or any(item["type"] == "launch" and item["subject"] == name for item in out["actions"])]
        if across and (self.tracks_closeout or len(getattr(self, "goal", {}).get("members", [])) > 1):
            wide = out["goalWide"] = self.goal_wide(out, members)
            out["actions"] = wide["obligations"]
            out["gates"] = wide["gates"]
            if self.goal["status"] == "delivered" and not wide["accepted"]:
                notices.append("The goal was delivered on evidence that is no longer current: "
                               f"{'; '.join(wide['blockers'])}. Do not report it as delivered until new "
                               "independent checks pass in every run.")
        out["doNow"] = self.do_now(out)
        return out

    def work_snapshot(self, out, running, holding, review_inputs, data):
        """Capture command arguments and source identities before evaluating. Do not hash view text or clocks."""
        ws, writer = shell_word(self.workspace.resolve()), self.meta["writer"]
        queue = out["decisionQueue"]
        cards = ([queue["askNext"]] if queue.get("askNext") else []) + queue.get("disclose", [])
        checks = sibling("quality").plan_criteria(self.plan)
        repair_scopes = {name for item in out.get("quality", {}).get("issues", []) if item["kind"] != "additive"
                         for name in item["scopes"]}
        operations = {op["id"]: [op["status"], op["target"], op["action"]] for op in data.get("operations", [])
                      if op["status"] in ("intended", "uncertain")}
        tasks = {name: [self.tasks.get(name), row["attempts"], row["agentId"], row["status"], row["headCommit"],
                        row["verification"], (row["reserved"] or {}).get("reuse"), (row["inspected"] or {}).get("state")]
                 for name, row in self.rows.items()}
        follow = out["obligations"]["followUps"]
        unfollowed, unlinked = self.unfollowed_rulings(), self.unlinked_rulings()
        stale, partial = self.citations()
        out["notices"] += [f"{why}. It stays in force for the rest; check the line against the part." for why in partial]
        snapshot = {
            "view": out, "scope": {"goal": getattr(self, "goal", {}).get("id"), "run": self.workspace.name},
            "plan": self.meta["planDigest"], "tasks": tasks, "checks": checks, "prefix": self.prefix,
            "holding": holding, "seated": self.settings.get("seatPlan"), "spent": self.hours_left() == 0,
            "review": review_inputs, "repairAsk": bool(repair_scopes.intersection(out["awaitingDecision"])),
            "running": [{**item, "name": row["name"], "handleTerm": row["handleTerm"], "gap": report_gap(self, row),
                         "collect": row["history"][-1]["collect"]} for item, row in zip(out["running"], running)],
            "effects": operations, "effectTargets": {target for _, target, _ in operations.values()},
            "followUps": {i["id"]: self.follow_up_step(i) for i in follow if i["state"] == "actionable"},
            "unfollowed": unfollowed, "reader": not sibling("intake").takes_leads_word(self),
            "unlinked": {key: step for key, (step, _) in unlinked.items()},
            "citations": {key: {**item, "do": self.citation_step(item)} for key, item in stale.items()},
            "linking": {held for _, held in unlinked.values()},
            "referrals": {i["id"]: f"Record the answer with `{self.decisions_cli('resolve', i['id'], '--outcome <answer>')}`."
                          for i in follow if i["state"] == "referred"},
            "steps": self.steps(out), "ledgerCheck": self.decisions_cli("check"),
            "retireHold": recovery_hold(self, out.get("storage")),
            **{key: f"{CLI} {command} {ws} --writer {shell_word(writer)} --seen {self.token}" for key, command in (
                ("inspect", "inspect"), ("close", "close"), ("reviewDecisions", "review-decisions"))},
            "reconcile": f"{CLI} reconcile {ws}",
            "freeze": f"python3 -B {shell_word(SKILL / 'scripts' / 'quality.py')} freeze {ws} --writer {shell_word(writer)} --seen {self.token}",
            "reserve": f"{CLI} reserve {ws} --writer {shell_word(writer)} --seen {self.token}",
            "claimCard": f"{CLI} claim-card {ws} --writer {shell_word(writer)} --seen {self.token}" +
                         "".join(f" --decision {key}" for key in cards),
            "reconcileCard": f"{CLI} reconcile-card {ws} --writer {shell_word(writer)} --seen {self.token}",
            "card": self.decisions_cli("card", *cards), "next": f"{CLI} next {ws}", "report": f"{CLI} report {ws}",
            "holdRecovery": MODEL_RECOVERY if out["modelHolds"] else "When the gate clears, remove the hold in plan.json and run sync.",
        }
        health = sibling("health")
        snapshot.update(faults=health.snapshot(self.workspace, writer), suppress=health.suppress)
        return snapshot

    def withdrawn(self):
        """Whether the owner withdrew this run from its goal: it neither blocks nor delivers the goal."""
        return any(w["run"] == self.workspace.name for w in getattr(self, "goal", {}).get("withdrawn", []))

    def goal_wide(self, out, members):
        """Whether every run that contributes to this run's goal is accepted on current evidence. Runs of other
        goals are unrelated and never read. A run the owner withdrew neither blocks nor counts."""
        store = sibling("persistence")
        runs, faults = store.runs_of(store.records_of(self.workspace), {self.goal["id"]})
        withdrawn = {w["run"] for w in self.goal.get("withdrawn", [])}
        entries, blockers = [], [f"recovery fault: {fault}" for fault in faults]
        coordination = sibling("coordination")
        actions, gates = list(out["actions"]), list(out["gates"])
        collection = out["collection"]
        closed = True
        for ws in runs:
            entry = {"run": ws.name, "workspace": str(ws)}
            entries.append(entry)
            here = ws.resolve() == self.workspace.resolve()
            if here:
                view = out
            else:
                try:
                    if ws.name not in members:
                        members[ws.name] = Run(ws, self.at)
                    other = members[ws.name]
                    other.plan_current()
                    view = other.overview(across=False, members=members)
                except Exception as err:  # A failed member is unknown, never a reason to drop the other members.
                    entry.update(state="unchecked", blockers=[f"it cannot be checked now: {err}"])
                    blockers.append(f"{ws.name}: {entry['blockers'][0]}")
                    actions.append(coordination.action({"goal": self.goal["id"], "run": ws.name}, "member-fault", ws.name,
                                                      f"{ws.name} cannot be checked", f"Resolve {ws}: {err}", ws.name))
                    closed = False
                    continue
            closed = closed and bool(view.get("closeout") and not view.get("closureApprovals")
                                     and not view.get("lifecycle", {}).get("holds"))
            if not here:
                actions.extend({**item, "do": f"Continue {ws}: {item['do']}"}
                               for item in view["actions"] if item["type"] != "report")
                gates.extend({**item, "run": ws.name} for item in view["gates"]
                             if item["kind"] != "pause" or item["scope"] != "goal")
                other_wait = view["collection"]
                collection["workers"].extend({**item, "task": f"{ws.name}/{item['task']}"} for item in other_wait["workers"])
                collection["referrals"].extend(other_wait["referrals"])
                deadlines = [d for d in (collection["deadline"], other_wait["deadline"]) if d]
                collection["deadline"] = min(deadlines, key=datetime.fromisoformat, default=None)
            if ws.name in withdrawn:
                entry.update(state="withdrawn", blockers=[])
                continue
            if "goalAccepted" not in view:
                reason = ("model-only run: move its work to a configured seat plan, verify it independently "
                          "and obtain owner approval to withdraw this run")
                entry.update(state="unchecked", blockers=[reason])
                blockers.append(f"{ws.name}: {reason}")
                if not self.pause and self.goal["status"] == "open":
                    actions.append(coordination.action(view["scope"], "member-fault", ws.name, reason, f"{ws}: {reason}", ws.name))
                continue
            accepted = view["goalAccepted"] and view["acceptance"]["state"] != "not-accepted"
            entry.update(state="accepted" if accepted else "open", blockers=[] if accepted else run_gaps(view))
            blockers += [f"{ws.name}: {why}" for why in entry["blockers"]]
        if not any(e["state"] == "accepted" for e in entries):
            blockers.append("no run of the goal is accepted")
        ranked = coordination.rank(item for item in actions if item["type"] != "report" or not blockers)
        return {"goal": self.goal["id"], "accepted": not blockers, "runs": entries, "blockers": blockers,
                "actions": [item["do"] for item in ranked if item["run"] != self.workspace.name],
                "obligations": ranked, "gates": gates, "closeout": closed and not faults}

    def quality_summary(self, observed):
        """What next says of the frozen criteria and their evidence: None before quality.py froze any."""
        if self.quality_fault:
            return {"fault": self.quality_fault, "issues": sibling("quality").issues(None, self.plan, self.quality_fault)}
        quality = sibling("quality")
        if self.quality is None:
            return quality.unfrozen(self)
        return quality.summary(self.quality, self.plan, quality.observe(self, observed), quality.live_scopes(self))

    def may(self):
        """plan.json's authority as it holds now, which is never on record: see stack.now."""
        return sibling("stack").now(self).authority

    def may_close(self):
        """Whether the lead closes a finished worker without asking the owner: yes, unless authority
        says closeWorkers false. A run with no authority on record asks."""
        authority = self.meta["authority"]
        return authority is not None and authority.get("closeWorkers") is not False

    def report_path(self):
        return self.workspace / "report.md"

    def status_path(self):
        return self.workspace / "status.json"

    def progress(self, out):
        """Milestones, excluding dispatches, timestamps, plan edits and repeated failures."""
        queue = out["decisionQueue"]
        scoped = set(queue.get("decisions", []))
        return {
            "accepted": sorted(name for name, row in self.rows.items() if self.cleared(name) and not self.moved(row)),
            "integrated": sorted((name, row["integration"]["commit"]) for name, row in self.rows.items()
                                 if self.integrated(row)),
            "covered": sorted(c["id"] for c in (self.quality or {}).get("criteria", [])
                              if c["status"] == "active" and c["id"] not in out.get("quality", {}).get("gaps", {})),
            "decided": sorted(e["id"] for e in (self.ledger or {}).get("entries", [])
                              if e["id"] in scoped and e["status"] != "open"),
            "closed": sorted(self.closed_handles()),
            "followUps": sorted([c["id"], c["state"]] for e in (self.ledger or {}).get("entries", [])
                                for c in e.get("consequences") or [] if c["state"] != "open"
                                and self.local_tasks(c["tasks"] or (e["blocks"] if c["kind"] == "work" else []))),
        }

    def watchdog_limit(self):
        return self.settings["limits"].get("watchdog_wakes", 3) or 0

    def watchdog_enabled(self):
        return self.watchdog_blocker() is None

    def watchdog_blocker(self):
        """Why the turn-end hook may not resume this run's writer now, or None. The hook acts with no owner present,
        so it holds only while the run is opted in and not paused or finished, its writer still owns it (not fenced
        out by a transfer, and still the active lead of an open goal), and its hours are not spent."""
        if self.meta.get("watchdog") is not True or self.watchdog_limit() <= 0:
            return "the run is not opted in"
        if self.pause:
            return "the owner paused the goal"
        if (self.workspace / "watchdog.paused").exists():
            return "the watchdog is paused"
        if "finishedRevision" in self.cursor():
            return "the owner has the final report"
        if self.hours_left() == 0:
            return "the hour budget is spent"
        writer = self.meta["writer"]
        try:
            if (self.workspace / "lifecycle.json").exists():
                ownership = lifecycle_data(self)
                if writer in ownership["ownership"]["fenced"] or ownership["epoch"]["needsEntry"]:
                    return "ownership changed; the writer has to enter the run again"
            store = sibling("persistence")
            if store.parent_path(self.workspace).exists():
                goal, lead = store.lineage(self.workspace)
                if lead["handle"] != writer or lead["status"] != "active" or goal["status"] != "open":
                    return "the writer no longer leads an open goal here"
        except Exception as err:  # an unreadable record proves no ownership, so the hook stays out
            return f"ownership cannot be confirmed: {err}"
        return None

    def cursor(self):
        """The owner's report time, link prefix and optional revision retired by the watchdog.
        Older workspaces use report.md's own time."""
        try:
            saved = json.loads((self.workspace / CURSOR).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = None
        if not isinstance(saved, dict):
            path = self.report_path()
            at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="milliseconds") \
                if path.exists() and not (self.workspace / CURSOR).exists() else None
            return {"reportedAt": at, "linkPrefix": None}
        at, prefix = saved.get("reportedAt"), saved.get("linkPrefix")
        cursor = {"reportedAt": at if isinstance(at, str) and is_moment(at) else None,
                  "linkPrefix": prefix if isinstance(prefix, str) and prefix else None}
        if "finishedRevision" in saved:
            cursor["finishedRevision"] = saved["finishedRevision"]
        return cursor

    def report_time(self):
        """When the owner was last given the report: the explicit report command, never an automatic refresh."""
        return self.cursor()["reportedAt"]

    def write_cursor(self, cursor):
        scratch = self.workspace / (CURSOR + ".tmp")
        scratch.write_text(json.dumps(cursor, indent=2) + "\n", encoding="utf-8")
        os.replace(scratch, self.workspace / CURSOR)

    def write_views(self, link_prefix=None, reported=False, status_out=None):
        """Write report.md and status.json from the run as it is on disk, each atomically, the one view every
        reader takes. The owner's cursor and the link prefix live in report-cursor.json and are changed only by
        what the caller passes: a refresh after a write passes nothing, the report command passes reported, the
        status command passes its --link-prefix. The cursor is read before the files are written, so the report
        the owner is given still lists what happened since the report before it."""
        cursor = self.cursor()
        out = self.overview()
        if reported:
            out["actions"] = [item for item in out["actions"] if item["type"] != "report"]
        texts = ((self.report_path(), report_text(self, out)),
                 (Path(status_out) if status_out else self.status_path(),
                  json.dumps(status_record(self, out, link_prefix or cursor["linkPrefix"]), indent=2) + "\n"))
        changed = {**cursor, **({"linkPrefix": link_prefix} if link_prefix else {}),
                   **({"reportedAt": now()} if reported else {})}
        # A later checkout change must not revive a run whose final report the owner already received.
        if reported and out["watchdog"] and stop_check(self, out)["verdict"] == "complete":
            changed["finishedRevision"] = self.meta["revision"]
        if changed != cursor or not (self.workspace / CURSOR).exists():
            self.write_cursor(changed)  # first, so a report.md from before the file is not read as newer
        for path, text in texts:
            scratch = path.with_name(path.name + ".tmp")
            scratch.write_text(text, encoding="utf-8")
            os.replace(scratch, path)
        return out

    def since_report(self, out):
        """What the owner would want to hear about that happened after report.md was last written."""
        events = []
        for r in self.rows.values():
            if self.integrated(r):
                events.append((r["integration"]["at"], f"{r['name']} was integrated"))
            if self.final(r) and r["status"] == "handed-off" and r["resultStatus"] and r["finishedAt"]:
                events.append((r["finishedAt"], f"the final check {r['name']} reported {r['verification']}"))
        for item in out["exhausted"]:
            r = self.rows[item["task"]]
            if r["finishedAt"]:
                events.append((r["finishedAt"], f"{r['name']} needs review after attempt {r['attempts']}"))
        ends = [r["finishedAt"] for r in self.rows.values() if r["finishedAt"]]
        if out["settled"] and ends:
            events.append((max(ends, key=datetime.fromisoformat), "the run settled"))
        written = self.report_time()
        cutoff = datetime.fromisoformat(written) if written else None
        return [{"at": at, "event": event} for at, event in sorted(events, key=lambda e: datetime.fromisoformat(e[0]))
                if cutoff is None or datetime.fromisoformat(at) > cutoff]

    def steps(self, out):
        """The lead's step for each task whose wording needs the run's own records, by action type and task."""
        ws, writer = shell_word(self.workspace.resolve()), self.meta["writer"]
        seated = self.settings.get("seatPlan")

        def cli(command, *rest, writes=True):
            return " ".join([CLI, command, ws] + (["--writer", shell_word(writer), "--seen", self.token] if writes else [])
                            + list(rest))
        steps = {kind: {} for kind in ("reservation", "reassess", "stalled-worker", "resend", "launch", "integrate",
                                       "confirm-reading")}
        decisions = sibling("decisions")
        for item in out["decisionQueue"].get("toConfirm", []):
            ident = item["id"]
            shown = self.decisions_cli("shown", ident, "--where <link to your message>")
            line = decisions.read_line(sibling("quality").entry(self.ledger, ident)) if item["holds"] else None
            steps["confirm-reading"][ident] = (
                f'Show the owner once: "{line}" Then record where '
                f"with `{shown}`. If they say no, record it with "
                f"`{self.decisions_cli('veto', ident, '--ruling <their words>')}`."
                if item["holds"] else
                f"Write what {ident} now holds in one sentence of at most {decisions.HOLDS_CAP} words with "
                f"`{self.decisions_cli('answer', ident, '--holds <sentence>')}`, then show it to the owner once.")
        for item in out["reserved"]:
            name, row = item["task"], self.rows[item["task"]]
            if item.get("reuse"):
                steps["reservation"][name] = (
                    f"Inspect {item['reuse']} for delivery of {name}'s new brief and verify its "
                    "model and effort before dispatch. A queued model change is not a restart. "
                    "Release only after confirming non-delivery. Do not launch another worker.")
                continue
            model = self.suggested_model(row) if row["status"] != "pending" and row["model"] else None
            seat = f" --model {shell_word(model)}" if model else ""  # a retry keeps the seat retry suggested
            steps["reservation"][name] = (
                f"Find the agent titled `{item['title']}` with the harness's tools. Record it with "
                f"`{cli('dispatch', '--task', name, '--handle-id <its handle> --handle-kind <kind>')}"
                f"{seat} --brief <the file holding the brief you sent it>`"
                f", or `{cli('release', '--task', name)}` when nothing was launched.")
        for item in out["exhausted"]:
            name = item["task"]
            steps["reassess"][name] = (
                f"Reassess {name}: {item['reason']}. Compare the failed attempts. Record a different "
                f"approach with `{cli('reassess', '--task', name)} --evidence <finding> --approach <change>` "
                "or replan. Apply determination before escalating.")
        for item in out["stalled"]:
            name, who = item["task"], f"its {item['handleKind']} {item['agentId']}"
            if seated:
                steps["stalled-worker"][name] = (
                    f"{name} is stalled: {who} was {item['state']}. Inspect the original assignment "
                    "and collect its handoff. Before replacing it, confirm it stopped, recover changes and "
                    "record complete --result error. Retry through reserve and dispatch --prepare.")
                continue
            note = f" ({item['note']})" if item["note"] else ""
            again = cli("inspect", "--task", name, "--state working")
            brief = f", whose brief is {item['brief']}," if item["brief"] else ""
            if item["state"] == "idle":
                step = (f"{name} is stalled, not running: {who} was idle with no handoff when you "
                        f"inspected it at {item['at']}{note}. Say so to the owner if you report now. Send it the "
                        f"task again{brief} with what is left and ask for its handoff; once you see it at work, "
                        f"`{again}`. When it will not go on, record it with complete --result error instead.")
            elif item["state"] == "blocked":
                step = (f"{name} is stalled, not running: {who} was blocked when you inspected it at "
                        f"{item['at']}{note}. Say so to the owner if you report now. Clear what blocks it; once "
                        f"you see it at work, `{again}`. When it cannot go on, record it with complete --result "
                        "error instead.")
            else:
                step = (f"{name} is stalled, not running: {who} could not be reached when you inspected "
                        f"it at {item['at']}{note}. Find out what it changed before you replace it, then record "
                        f"it with complete --result error; if you reach it after all and see it at work, "
                        f"`{again}`.")
            steps["stalled-worker"][name] = step
        for item in out["awaitingResend"]:
            name = item["task"]
            assignment = f" --attempt {item['attempt']} --handle-id {shell_word(item['agentId'])}" if seated else ""
            steps["resend"][name] = (
                f"{name}'s handoff ({item['handoff']}) cannot be read. Ask its {item['handleKind']} "
                f"{item['agentId']} to fix it and resend it, checking the file first with "
                f"`{CLI} handoff check <file>`; then record the resend with "
                f"`{cli('complete', '--task', name)}{assignment} --result finished --handoff <the resent file>`. "
                "A resend takes no launch, so do not dispatch the task again. If its agent is gone, record "
                "complete --result error instead, and the task becomes a retry.")
        seats = {item["task"]: item["suggestedModel"] for item in out["retry"]}
        for name in out["launchable"]:
            # One write per step: the reserve changes the token, so the dispatch comes from the next that follows.
            pin = ""
            if self.final(self.rows[name]) and top_of(self.meta["root"]):
                pin = (" It checks an integration candidate: write the full commit (`git rev-parse HEAD`, or the one "
                       "--candidate-ref names) into its brief, and tell it to put `<branch> at <that commit>` under "
                       "## Target; dispatch refuses a brief that does not name it.")
            if seated:
                steps["launch"][name] = (
                    f"Reserve {name}: save its brief to a file, `{cli('reserve', '--task', name)}`. "
                    "Use the reserved title for an acknowledgement without task work. Observe the effective "
                    "seat before dispatch --prepare --collect report. Send only after that check." + pin)
                continue
            seat = f", adding --model {shell_word(seats[name])}" if seats.get(name) else ""
            steps["launch"][name] = (
                f"Launch {name}: save its brief with a report-back request to a file, "
                f"`{cli('reserve', '--task', name)}`, start the agent with that brief under the title it prints, "
                f"then run `{cli('next', writes=False)}` and record the launch with the dispatch "
                f"command its doNow prints{seat}." + pin)
        for name in out["toIntegrate"]:
            row = self.rows[name]
            top = top_of(self.meta["root"])
            in_place = (f"`{cli('receipt', '--task', name, '--in-place', writes=False)}`", f"`{cli('integrate', '--task', name, '--in-place')}`")
            if row["whereabouts"] == "in-place":
                step = f"Integrate {name}: {in_place[0]}, then {in_place[1]}."
            elif row["whereabouts"] == "local-branch" and not (top and commit_of(top, row["branch"])):
                # The branch exists only where its agent worked; a worktree of this repository would show it here.
                at = f" at {row['headCommit']}" if row["headCommit"] else ""
                step = (f"Integrate {name}: its branch {row['branch']}{at} is not pushed and is not in your "
                        "checkout. Bring its work over with the harness's file transfer, copying in only the "
                        f"task's paths, then {in_place[0]} and {in_place[1]}.")
            else:
                branch = shell_word(row["branch"])
                landed = self.plan.get("prBase") or self.plan.get("baseBranch")
                step = (f"Integrate {name}: `{cli('receipt', '--task', name, '--ref', branch, writes=False)}`, "
                        f"merge {branch} into your integration branch keeping its commits, then "
                        f"`{cli('integrate', '--task', name, '--commit <merge commit>')}`. When a pull request "
                        f"already landed it on {landed} squashed or rebased, pass `--merged <the commit it "
                        "landed as>` to both commands in place of --ref and --commit.")
            steps["integrate"][name] = step
        return steps

    def do_now(self, out):
        """The step of each action, in order, then the reminders and waits no action asks for."""
        ws, writer = shell_word(self.workspace.resolve()), self.meta["writer"]

        def cli(command, *rest, writes=True):
            return " ".join([CLI, command, ws] + (["--writer", shell_word(writer), "--seen", self.token] if writes else [])
                            + list(rest))
        actions = out["actions"]
        steps = list(dict.fromkeys(item["do"] for item in actions if item["type"] != "report"))
        faults = [gate for gate in out["gates"] if gate["kind"] in ("pause", "recorder-fault")]
        if faults or self.retired_for_cleanup():
            steps = [item["do"] for item in actions]
            steps += [f"{gate['condition']}. {gate['party']}: {gate['recovery']}" for gate in faults]
            return steps or ["No further work is authorized for this run."]
        local = {item["type"] for item in actions if item["run"] == self.workspace.name}
        ledger = out["decisions"]
        if out["watchdog"] and (out["launchable"] or out["reserved"]):
            steps.append("Request --collect report for new workers, including --route transfer. The watchdog does not "
                         "replace a live monitor. Preserve existing collection records.")
        for item in out["overdue"]:
            steps.append(f"Check {item['task']}: it has run {item['hours']} hours, past limits.task_hours. Inspect "
                         "its agent with the tool that launched it before deciding anything.")
        for item in out["toClose"]:
            if "lifecycle" not in out and item["askOwner"]:
                what = item["task"] or f"adopted: {item['adopted']}"
                steps.append(f"Once the owner has agreed, close {item['agentId']} ({what}): fetch what closing.retain "
                             "names, close it with the harness's own tool as closing.how says, then "
                             f"`{cli('close', '--handle-id', shell_word(item['agentId']) + ' --owner-agreed')}`.")
        for kept in out["obligations"]["retained"]:
            if kept["pending"] and not kept.get("reconsider"):
                steps.append(f"Keep {kept['handle']} open until {', '.join(kept['pending'])} clears.")
        steps.extend(f"{gate['condition']}. {gate['party']}: {gate['recovery']}" for gate in out["gates"]
                     if gate["kind"] in ("capacity", "budget"))
        for item in out["verification"]:
            if item["check"] in out["heldChecks"]:
                steps.append(f"Leave {item['check']} for now: {item['reason']}. This is advice; reserve it if the owner "
                             "is waiting for the answer or you know better.")
        queue = out["decisionQueue"]
        if (out.get("delivery", "open") == "open" and not queue.get("fault") and not queue["reviewRequired"]
                and "present" not in local):
            if queue["presentedAt"]:
                links = ", ".join(f"{key}: {where}" for key, where in queue["presentedAt"].items())
                steps.append(f"Link to {links} without repeating the question. Continue independent work.")
            elif queue["waitingOn"]:
                steps.append("Check the upstream run for the open prerequisites in decisionQueue.waitingOn.")
        order = [ask["id"] for ask in self.asks]
        holds = {}
        for name, asks in out["awaitingDecision"].items():
            for ident in set(asks).intersection(order):  # one to confirm has its own action
                holds.setdefault(ident, []).append(name)
        if holds and not (out["running"] or out["reserved"] or out["launchable"]):
            waits = "; ".join(f"{ident} holds {', '.join(names)}"
                              for ident, names in sorted(holds.items(), key=lambda held: order.index(held[0])))
            record = f"`{cli('reply-card')} --principal <owner> --source-ref <message> --text <their words>`"
            if sibling("intake").takes_leads_word(self):
                answer = self.decisions_cli("answer", "<id>", "--source owner --where <message> --ruling <their words>")
                record = (f"`{answer}` and then `{cli('link-ruling')} --decision <id> --purpose design "
                          "--source-ref <message> --principal <owner>`")
            steps.append(f"Nothing else can start until the owner answers, in priority order: {waits}. Give the owner the summary line "
                         f"({ledger['summary']}) and record each answer in their words with {record}, or withdraw an ask "
                         "that no longer matters.")
        if (out.get("launchBudget") or {}).get("reason") and (out["ready"] or out["retry"]):
            steps.append(out["launchBudget"]["reason"] + f" Use `{cli('budget')} --decision D#` with --ceiling N or --unlimited.")
        if out["externalHolds"] and not (out["leadHolds"] or out["running"] or out["reserved"] or out["launchable"]):
            gates = "; ".join(f"{name}: {why}" for name, why in out["externalHolds"].items())
            steps.append(f"Nothing else can start until an outside gate clears: {gates}. "
                         + (MODEL_RECOVERY if out["modelHolds"] else "When the gate clears, remove the hold in plan.json and run sync."))
        once = (f" --seen {self.token} holds for one write only: after each write, run `{cli('next', writes=False)}` "
                "again and take the next command, with its new token, from the doNow it prints.")
        if (out["settled"] and not out["gates"] and not (local - {"report"}) and out.get("goalWide", {}).get("accepted", True)
                and not (queue.get("fault") or queue["reviewRequired"] or queue["open"] or queue["disclose"]
                         or queue["toConfirm"])):
            steps.append(f"The run is settled: `{cli('report', writes=False)}` writes the base of your final report."
                         + (once if steps else ""))
        elif steps:
            steps.append(f"Then run `{cli('next', writes=False)}` again." + once)
        elif actions:
            steps.extend(item["do"] for item in actions)
        else:
            steps.append(stop_check(self, out)["next"]["do"])
        if out["settled"] and not out["acceptance"]["release"]:
            accept = out["acceptance"]
            what = ("an investigation: its tasks passed and nothing changed files, so there is nothing to release"
                    if accept["state"] == "investigated" else
                    "accepted at the reviewed revision only; the later closing records were not checked for release"
                    if accept["state"] == "accepted" else
                    "not accepted for release: " + "; ".join(accept["blockers"]))
            steps.append(f"Report this run as {what}. A task passing is not release acceptance, which needs every "
                         "file-changing task integrated and a final check that passed on the candidate as it stands now.")
        # Last, so it never stands for what blocks a task or replaces the guidance on ending a turn.
        for check, loose in ungrouped(self.tasks, self):
            steps.append(f"{check} covers {loose}, which have no group: {GROUPING}, then `{cli('sync')}`. Without one, "
                         "advice on that check cannot wait for related work.")
        return steps

    def save(self, *, with_findings=False, life=None):
        self.meta["revision"] += 1
        if self.ledger is not None:
            self.settings["ledgerRequired"] = True
        self.state["tasks"] = list(self.rows.values())
        write_state(self.workspace, self.state, self.quality if with_findings else None, life)
        sibling("persistence").changed(self.workspace)

    def attention(self, message):
        self.state["attention"].append({"at": now(), "message": message})


def finish_writes(workspaces):
    """Bring the generated files of each changed run up to its records, then checkpoint. The writes have happened
    and stay, so a file that cannot be written is a warning, not a refusal. The checkpoint holds the weights and
    the cursor, so they come before it. The views say whether the checkpoint is current, so they come after it."""
    store = sibling("persistence")
    failures = (Refusal, OSError, ValueError, KeyError, lifecycle().LifecycleError, store.Refusal)
    recorded = intake.recorded_view.set(True)  # as next reads the run: a refresh never waits on a host export
    try:
        for workspace in workspaces:
            try:
                run = Run(workspace)
                run.write_weights()
                if not (run.workspace / CURSOR).exists():
                    run.write_cursor(run.cursor())
            except failures as err:
                print(f"warning: {WEIGHTS} was not refreshed ({err}); the next write tries again", file=sys.stderr)
        for workspace in workspaces:
            store.saved(workspace)
        for workspace in workspaces:
            try:
                Run(workspace).write_views()
            except failures as err:
                print(f"warning: report.md and status.json were not refreshed ({err}); run report and status",
                      file=sys.stderr)
    finally:
        intake.recorded_view.reset(recorded)


@contextmanager
def Lock(workspace):
    """Serialize ownership, reservations and capacity across all runs in this boundary. Releasing it finishes what
    the command wrote, also when the command was refused after a first write."""
    store = sibling("persistence")
    records = store.records_of(workspace)
    try:
        with store.records_lock(records), store.locked(Path(workspace) / ".run.lock"):
            store.recover(records)
            try:
                yield
            finally:
                if workspaces := store.take_changed():
                    finish_writes(workspaces)
    except store.Refusal as err:
        raise Refusal(str(err)) from err


def writer_check(run, writer):
    if writer != run.meta["writer"]:
        raise Refusal(f"this run's only writer is {run.meta['writer']}, not {writer}; report your result to the lead "
                      f"instead of recording it. A lead that restarted with a new handle takes the run over with "
                      f"takeover --writer {writer} --from {run.meta['writer']}")


def run_token(workspace, ledger=None):
    """A short digest of state.json, plan.json and, when there is one, the repository's decision ledger, as they
    are now, in every file that holds the ledger. A decision's notes file is not one. Any recorder write, plan edit or ledger change changes it, another skill's included, so a writing
    command that passes the token next printed proves it read the run as it stands. Without a ledger it is the
    digest of the first two alone, so tokens from before the ledger existed stay valid."""
    digest = hashlib.sha256()
    for name in ("state.json", "plan.json"):
        try:
            digest.update((Path(workspace) / name).read_bytes())
        except OSError:
            pass
        digest.update(b"\0")
    for name in ("lifecycle.json", "quality.json"):
        sidecar = Path(workspace) / name
        if sidecar.exists():
            digest.update(sidecar.read_bytes() + b"\0")
    if (Path(workspace) / "parent.json").exists():
        goal, lead = sibling("persistence").lineage(workspace)
        if goal.get("launchPolicy"):
            digest.update(sibling("persistence").encode(goal["launchPolicy"]))
        if (goal.get("directives") or lead.get("originals") or lead.get("intake") or goal.get("mandates")
                or lead.get("presentations")):
            digest.update(sibling("persistence").encode([goal["revision"], lead["revision"]]))
    if (Path(workspace) / "lifecycle.json").exists() and (Path(workspace) / "quality.json").exists():
        for parent in sibling("persistence").lineage(workspace):
            digest.update(sibling("persistence").encode(parent))
    if ledger is not None and os.path.lexists(ledger):
        for file in sibling("decisions").ledger_files(ledger):
            if file != ledger:
                digest.update(file.name.encode() + b"\0")
            try:
                digest.update(file.read_bytes())
            except OSError as err:
                digest.update(f"unreadable: {err}".encode())
            digest.update(b"\0")
    return digest.hexdigest()[:10]


def seen_check(run, seen):
    """Refuse a write whose caller has not read a next that ran after the run last changed."""
    if seen == run.token:
        return
    step = (f"run `{CLI} next {shell_word(run.workspace.resolve())}`, then repeat this command with --seen and the "
            "token that next prints. Every write changes the run, so run next again before each write")
    if seen is None:
        raise Refusal(f"this command changes the run, and it needs proof that you read the run as it is now: {step}")
    raise Refusal(f"--seen {seen} is from before the run last changed (a recorder write, an edit to plan.json or a "
                  f"change to the decision ledger), so "
                  f"what you know of the run may be out of date: {step}")


def open_run(args, plan=True):
    """The run, for a command that changes it: the caller is its writer, state.json is in today's shape,
    plan.json is the one the run last synced (with plan False, only when it was edited since), and --seen
    holds the token of the run as it is now."""
    run = Run(args.workspace)
    writer_check(run, args.writer)
    if run.upgraded or run.meta["authority"] is None:
        add = "add authority to plan.json, " if run.meta["authority"] is None else ""
        raise Refusal(f"state.json was written at schemaVersion {run.upgraded_from or 1}; {add}run sync --writer "
                      f"{args.writer} once to bring the run to schemaVersion {SCHEMA_VERSION}, then repeat this command")
    if plan or run.plan_edited():  # next refuses an edited plan, so no token could be had: say to sync
        run.plan_current()
    seen_check(run, args.seen)  # after the checks above, whose advice says what to run instead
    return run


def sibling(name):
    """The module setup already put this script's directory on the import path."""
    return __import__(name)


def ledger_path(root):
    """(ledger path, resolution fault): the ledger at the run's own root, under the name the decisions settings
    give. Never crosses an explicit workspace boundary by searching parent repositories."""
    if not root:
        return None, None
    decisions = sibling("decisions")
    try:
        return decisions.workspace_path(root), None
    except decisions.Refusal as err:
        return None, str(err)


def read_ledger(path):
    """(the decision ledger, why it cannot be trusted). Both are None when there is none."""
    decisions = sibling("decisions")
    if path is None or not (os.path.lexists(path) or decisions.record_paths(path)):
        return None, None
    try:
        return decisions.load(path), None
    except decisions.Refusal as err:
        return None, str(err)


def load_settings(root, notes=None, listed=None, known=None):
    """(settings, revision). A key saved under its old name resolves as the new one; with `notes`, each is
    added there as a warning naming the key to rename. `listed` is the file holding the harness's model list, and
    `known` the run's earlier model choices, which stand when there is no new list."""
    skills_config, models = sibling("skills_config"), sibling("models")
    try:
        found = skills_config.resolve(root, "orchestrate", DECLARATION)
    except ValueError as err:
        raise Refusal(f"the orchestrate settings do not resolve: {err}")
    if notes is not None:
        notes += [f"the {item['layer']} settings name orchestrate.{item['from']}; rename it to "
                  f"orchestrate.{item['to']}, which this run reads it as" for item in found["renamed"]]
    settings = found["values"]
    for key, value in settings.get("backup_seats", {}).items():
        if not re.fullmatch(r"[^@\s]+@[^@\s]+", value) or model_problem(value.partition("@")[0]):
            raise Refusal(f"configure backup_seats.{key} with a model@effort")
    try:
        found_notes = models.resolve(settings, models.read_list(listed) if listed else None, known)
    except models.ModelError as err:
        raise Refusal(str(err))
    if notes is not None:
        notes += found_notes
    settings["determinationSource"] = found["sources"].get("determination", "default")
    settings["sources"] = found["sources"]
    settings["context"] = {"root": str(Path(root).resolve()), "layers": [item["layer"] for item in found["layers"]]}
    return settings, found["revision"]


def snapshot_policy(settings, plan, root):
    settings["policy"] = {"version": 1, "level": plan.get("determination", settings.get("determination", "balanced")),
                          "source": "run" if "determination" in plan else settings.get("determinationSource", "default")}
    ledger, _ = ledger_path(root)
    settings["ledgerRequired"] = bool(plan.get("ledgerRequired") or (ledger is not None and ledger.exists()))


def agent_kind(run, wanted):
    """The run's record of the agent kind a dispatch names. `lead` is the lead's own work."""
    kinds, harness = run.meta["agents"]["kinds"], run.meta["harness"]
    names = ", ".join([kind["native"] for kind in kinds] + ["lead"])
    if wanted is None:
        delegates = [kind for kind in kinds if kind["term"] == "delegate"]
        if len(delegates) != 1:
            raise Refusal(f"pass --handle-kind: {harness} has {len(delegates)} delegate kinds on record, so none is "
                          f"the default. Use one of {names}")
        return delegates[0]
    if wanted == "lead":
        return LEAD_KIND
    for kind in kinds:
        if kind["native"] == wanted:
            return kind
    saved = "" if run.meta["agents"]["source"] == "discovery" else \
        "; when this harness names its agents differently, run harness-discovery and then sync"
    raise Refusal(f"--handle-kind {wanted} is not an agent kind on record for {harness}; use one of {names}{saved}")


# --------------------------------------------------------------------------
# Handoffs
# --------------------------------------------------------------------------

def handoff_status(row):
    if row["status"] != "handed-off":
        return None
    return "needs-resend" if row["resultStatus"] is None else "accepted"


def values(text, heading):
    """Every value given under a `## heading`: the first non-empty line after each one, without code
    ticks or emphasis around it."""
    pattern = rf"^##[ \t]+{re.escape(heading)}[ \t]*\r?\n(?:[ \t]*\r?\n)*([^\r\n]*)"
    return [found.strip().strip("`*_").strip() for found in re.findall(pattern, text, re.M | re.I)]


def read_handoff(text, verifier=False, target=None, bound=False):
    """What a handoff says, and `problems`: each reason its values cannot be taken as written. A value
    counts only when the whole line is one allowed value and every repeat of its heading agrees. `checked` is
    the commit a verifier's ## Target names after `at`; with bound, a passing verdict that names none is a
    problem, since a final check's pass belongs to the commit it checked."""
    problems = []

    def one(heading, allowed):
        given = values(text, heading)
        if not given:
            if heading == "Status" or verifier:
                problems.append(f"no ## {heading} line")
            return None
        template = next((value for value in given if "|" in value), None)
        if template is not None:
            problems.append(f"## {heading} still holds the template line `{template}`")
        elif len({value.lower() for value in given}) > 1:
            problems.append(f"## {heading} appears {len(given)} times with different values ({', '.join(given)})")
        elif given[0].lower() not in allowed:
            problems.append(f"## {heading} is `{given[0]}`, not one of {', '.join(allowed)}")
        else:
            return given[0].lower()
        return None

    status = None if verifier else one("Status", STATUSES)
    verdict = one("Verification", VERDICTS if verifier else PASSED + ("not-verified",))
    branch = commit = None
    unpushed = False
    given = values(text, "Branch")
    if given:
        # One branch name; or, for work its agent did not push, the name, `at` its head commit and (not pushed).
        local = re.fullmatch(r"([^\s<>|*()]+)(?:\s+at\s+([0-9a-fA-F]{7,40}))?(?:\s*\(([^()]*)\))?",
                             given[0].replace("`", ""))
        if len(set(given)) > 1:
            problems.append(f"## Branch appears {len(given)} times with different values ({', '.join(given)})")
        elif re.fullmatch(r"[^\s<>|`*]+", given[0]):
            branch = given[0]
        elif local and (local.group(3) is None or re.fullmatch(r"(?:local only,\s*)?not pushed", local.group(3), re.I)):
            branch, commit, unpushed = local.group(1), local.group(2), local.group(3) is not None
        elif given[0].lower() != "(no branch)":
            problems.append(f"## Branch is `{given[0]}`, not a branch name, `<branch> at <commit> (not pushed)` "
                            "or (no branch)")
    if verifier and target:
        for value in values(text, "Target"):
            named = re.match(r"[`\s]*([^`\s]*)", value).group(1)
            if named != target:
                problems.append(f"## Target names `{named}`, but this verifier checks {target}")
                verdict = None
                break
    checked = None
    if verifier:
        named = re.search(r"\bat\s+[`*_\s]*([0-9a-fA-F]{7,64})\b", (values(text, "Target") or [""])[0])
        checked = named.group(1).lower() if named else None
        if bound and verdict in PASSED and checked is None:
            problems.append("## Target names no commit, and a final check's pass belongs to the commit it checked: "
                            "write it as `<integration branch> at <full commit>`, the commit the brief named")
            verdict = None
    reports = []
    findings = sibling("findings")
    try:
        reports = findings.handoff(text, verdict == "verifier-failed")
    except findings.Invalid as err:
        problems.append(str(err))
    proposed = []
    try:
        proposed = findings.proposals(text)
    except findings.Invalid as err:
        problems.append(str(err))
    pull = re.search(r"/pull/(\d+)", text)
    return {"findings": reports, "decisions": proposed, "status": status, "verification": verdict, "branch": branch, "commit": commit, "unpushed": unpushed,
            "checked": checked, "prNumber": int(pull.group(1)) if pull else None, "problems": problems}


# --------------------------------------------------------------------------
# Receipts: what a task changed, against what it was allowed to change
# --------------------------------------------------------------------------

def take_receipt(run, name, ref=None, in_place=False, merged=None, after=None):
    """Compare what a task changed with its pathsAllowed and pathsForbidden. `ok` is True, False,
    or None with a `reason` when nothing on disk can be compared. merged names the commit a pull
    request landed the work as, squashed or rebased, on the branch the run delivers to."""
    row, task = run.row(name), run.tasks.get(name)
    if task is None:
        raise Refusal(f"{name} is no longer in plan.json, so its paths are unknown; restore it there and run sync")
    allowed, forbidden = task.get("pathsAllowed") or [], task.get("pathsForbidden") or []
    mode = "in-place" if in_place else "merged" if merged else "branch"
    top = top_of(run.meta["root"])
    if top is None:
        return {"task": name, "mode": mode, "ok": None,
                "reason": f"{run.meta['root'] or 'the repository root, which this run has not recorded,'} "
                          "is not a Git repository"}
    if in_place:
        baseline = run.meta["baseline"]
        if baseline is None:
            return {"task": name, "mode": mode, "ok": None,
                    "reason": "this run recorded no baseline of the working tree"}
        changed = changed_since(top, baseline, run)
        siblings = [glob for other in run.tasks.values() if other["name"] != name
                    for glob in other.get("pathsAllowed") or []]
        # A shared tree cannot say which task wrote a path, so a path a sibling may change is the sibling's.
        report = {"task": name, "mode": mode, "since": baseline["at"], "baseline": baseline["head"],
                  "changed": [path for path in changed if matches(allowed, path)],
                  "forbidden": [path for path in changed if matches(forbidden, path) and not matches(siblings, path)],
                  "unowned": [path for path in changed if not matches(allowed + siblings, path)]}
        report["ok"] = not (report["forbidden"] or report["unowned"])
        return report
    if merged:
        return merged_receipt(run, top, name, merged, after, allowed, forbidden)
    ref = ref or row["branch"]
    tip = commit_of(top, ref)
    if tip is None:
        raise Refusal(f"{ref} is not a commit in {top}; fetch {name}'s branch, pass --ref with the ref that holds its "
                      "work, or pass --in-place when it worked in this checkout with no branch")
    note = None
    if row["startCommit"]:
        start = commit_of(top, row["startCommit"])
        if start is None:
            raise Refusal(f"{name}'s starting commit {row['startCommit'][:12]} is not in {top}; fetch it, then repeat this command")
        descends = git(top, "merge-base", "--is-ancestor", start, tip) is not None
        base = start if descends else (git(top, "merge-base", start, tip) or "").strip() or None
    else:
        descends, onto = None, commit_of(top, row["startingRef"])
        base = ((git(top, "merge-base", onto, tip) or "").strip() or None) if onto else None
        if base is None:
            raise Refusal(f"{name} has no starting commit on record and {ref} shares no history with "
                          f"{row['startingRef']} in {top}; compare its changed paths by hand")
        note = (f"no starting commit is on record for {name}, so paths are compared from where {ref} left "
                f"{row['startingRef']} ({base[:12]}) and descent was not checked")
    found = git(top, "diff", "--name-only", "-z", "--no-renames", base, tip) if base else ""
    changed = sorted(path for path in (found or "").split("\0") if path)
    report = {"task": name, "mode": mode, "ref": ref, "tip": tip, "startCommit": row["startCommit"],
              "descends": descends, "changed": changed,
              "outside": [path for path in changed if not matches(allowed, path)],
              "forbidden": [path for path in changed if matches(forbidden, path)]}
    if note:
        report["note"] = note
    report["ok"] = descends is not False and not report["outside"] and not report["forbidden"]
    return report


def merged_receipt(run, top, name, merged, after, allowed, forbidden):
    """The receipt for work a pull request landed as its own commit or commits: what `after`..`merged`
    changed, `after` being merged's first parent unless given. No commit there contains the task's
    branch, so this cannot show that all of the branch landed; the lead reads the pull request for that."""
    row = run.row(name)
    tip = commit_of(top, merged)
    if tip is None:
        raise Refusal(f"--merged {merged} is not a commit in {top}; fetch the branch the pull request landed on, "
                      "then repeat this command")
    landed = run.plan.get("prBase") or run.plan.get("baseBranch")
    home = next((ref for ref in (landed, f"origin/{landed}") if commit_of(top, ref)
                 and git(top, "merge-base", "--is-ancestor", tip, commit_of(top, ref)) is not None), None)
    if home is None:
        raise Refusal(f"commit {tip[:12]} is on neither {landed} nor origin/{landed} in {top}. --merged records work "
                      f"a pull request landed there: fetch {landed} first, or pass --commit for a merge on your own "
                      "integration branch")
    start = commit_of(top, row["startCommit"]) if row["startCommit"] else None
    if start and git(top, "merge-base", "--is-ancestor", tip, start) is not None:
        raise Refusal(f"commit {tip[:12]} was already in the commit {name} started from ({start[:12]}), so it cannot "
                      "hold this attempt's work; pass the commit its pull request landed as")
    if after:
        base = commit_of(top, after)
        if base is None:
            raise Refusal(f"--after {after} is not a commit in {top}; pass the commit just before the first one the "
                          "pull request landed")
        if base == tip or git(top, "merge-base", "--is-ancestor", base, tip) is None:
            raise Refusal(f"--after {base[:12]} does not come before --merged {tip[:12]}; pass the commit just before "
                          "the first one the pull request landed")
    else:
        base = commit_of(top, f"{tip}^1")
        if base is None:
            raise Refusal(f"commit {tip[:12]} has no parent to compare with; pass --after with the commit just "
                          "before the first one the pull request landed")
    found = git(top, "diff", "--name-only", "-z", "--no-renames", base, tip)
    changed = sorted(path for path in (found or "").split("\0") if path)
    if not changed:
        raise Refusal(f"commit {tip[:12]} changed no path since {base[:12]}, so it holds none of {name}'s work; pass "
                      "the commit its pull request landed as")
    report = {"task": name, "mode": "merged", "commit": tip, "after": base, "on": home, "changed": changed,
              "outside": [path for path in changed if not matches(allowed, path)],
              "forbidden": [path for path in changed if matches(forbidden, path)]}
    report["ok"] = not report["outside"] and not report["forbidden"]
    return report


def receipt_refusal(report):
    """The refusal for a receipt that failed, with the report as the command's JSON."""
    parts = []
    if report.get("descends") is False:
        parts.append(f"{report['ref']} does not descend from its starting commit {report['startCommit'][:12]}")
    for key, what in (("outside", "outside its pathsAllowed"), ("forbidden", "in its pathsForbidden"),
                      ("unowned", "that no task in plan.json allows")):
        paths = report.get(key) or []
        if paths:
            parts.append(f"{len(paths)} changed path(s) {what} ({', '.join(paths[:3])}{', ...' if len(paths) > 3 else ''})")
    widen = (" If the pull request landed more than one commit, or the commit is not this task's, pass the right "
             "--merged and --after.") if report.get("mode") == "merged" else ""
    return Refusal(f"the receipt for {report['task']} failed: {'; '.join(parts)}. Send the list back to the worker, or, "
                   f"when a change is wanted, give its path to a task in plan.json and run sync.{widen}", report)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def plan_or_refuse(plan, settings, depth, kinds=None, run=None):
    errors, warnings = check_plan(plan, settings, depth, kinds, run)
    if errors:
        raise Refusal("plan.json has problems:\n  " + "\n  ".join(errors + warnings))
    return warnings


class Values(argparse.Action):
    """A repeatable option of several values, none of them a flag. Some Python versions hand such an option the flag
    that follows its earlier values, which would then be stored as the last."""

    def __call__(self, parser, namespace, values, option_string=None):
        if any(value.startswith("--") or value.startswith("-") and " " not in value for value in values):
            parser.error(f"{option_string} takes {len(values)} values, {', '.join(self.metavar)}, and none is a flag")
        setattr(namespace, self.dest, [*(getattr(namespace, self.dest) or []), values])


def cmd_init(args):
    workspace = Path(args.workspace)
    plan = read_json(workspace / "plan.json", "plan.json")
    if (workspace / "state.json").exists():
        raise Refusal("state.json already exists; this workspace holds a run. Use sync after editing plan.json")
    kept = sorted(path.name for path in (workspace / "handoffs").glob("*")) if (workspace / "handoffs").is_dir() else []
    if kept:
        raise Refusal(f"{workspace / 'handoffs'} already holds {len(kept)} handoff(s) ({', '.join(kept[:3])}), so this "
                      "workspace held a run whose state.json is gone; do not restore state.json from state.json.bak "
                      "alone. Restore the verified generation before continuing")
    renamed = []
    settings, revision = load_settings(args.root, renamed, args.models)
    sibling("kickoff").apply(settings, plan)
    root = Path(args.root).resolve()
    agents, warning = read_agents(root, args.harness)
    persistence = sibling("persistence")
    lead = persistence.find_lead(persistence.records_of(workspace), args.writer)[0]
    adapter = sibling("intake").own_adapter(root, lead["id"] if lead else persistence.lead_id(args.writer))
    saved = (discovered(root) or {}).get("harnesses", {})
    reader = sibling("intake").reader_for(args.harness, saved, args.writer, adapter)
    # A misspelt name must not pass for a harness without a reader.
    if not (args.harness == "unknown" or sibling("intake").built_in(args.harness, saved)
            or harness_facts.find(saved, args.harness) is not None):
        names = f" ({', '.join(saved)})" if saved else ""
        raise Refusal(f"discovery has no harness named {args.harness!r}, so nothing was set up: run harness-discovery "
                      f"for this harness, or pass --harness with the name it saved{names}")
    key, fact = sibling("intake").adapter_fact(saved, args.harness)
    if not isinstance(fact, (str, type(None))):  # read as no adapter, it would leave the run on the lead's word
        raise Refusal(f"discovery.json harnesses.{key}.evidence.adapter must be the adapter's name or null, so nothing "
                      "was set up; run harness-discovery again")
    warnings = plan_or_refuse(plan, settings, args.depth, agents["kinds"]) + renamed
    snapshot_policy(settings, plan, root)
    settings["seatPlan"] = any(t.get("seat") for t in plan["tasks"])
    if warning:
        warnings.append(warning)
    if settings["seatPlan"] and args.depth == 1 and not args.goal and not plan.get("setup"):
        warnings.append("plan.setup is missing: a new goal starts with the setup questions; run kickoff.py questions "
                        "and record what apply prints")
    baseline = take_baseline(root, workspace)
    if baseline is None:
        warnings.append(f"{root} is not a Git repository with a commit, so no baseline of the working tree was "
                        "recorded and no receipt can be taken for work done in place")
    stack, records = sibling("stack"), persistence.records_of(workspace)
    answers, link, fault = {flag: True for flag in stack.FLAGS.values() if plan["authority"].get(flag)}, {}, None
    if args.goal:  # The owner answered for the goal, so another run of it starts within those answers.
        first, link = stack.goal_record(records, args.goal, args.parent_run)
        answers = None if first is None else {flag: True for flag in answers if first.get(flag)}
    if args.depth > 1:  # The owner answered the run above, so this one records only the tie to it, or its goal's.
        (own, fault), answers = stack.tie(args.parent_run, args.writer), {}
        link = link or own
    elif args.parent_run:
        raise Refusal("--parent-run names the run above a second-level lead's; it goes with --depth 2")
    state = {"rootSlug": plan["rootSlug"],
             "run": {"schemaVersion": SCHEMA_VERSION, "runId": args.run_id or f"{plan['rootSlug']}-{now()[:10]}",
                     "writer": args.writer, "harness": args.harness, "depth": args.depth,
                     "startedAt": now(), "revision": 0, "settings": settings, "settingsRevision": revision,
                     "root": str(root), "authority": plan["authority"], "agents": agents, "baseline": baseline,
                     "planDigest": plan_digest(plan), **({} if answers is None else {"kickoffAuthority": answers}),
                     **link,
                     **saved_facts(root, args.harness),
                     **({} if reader is None else {"reader": reader})},
             "tasks": [new_row(resolved_task(t, settings), plan) for t in plan["tasks"]], "adopted": [], "attention": []}
    sibling("planning").assign_keys(state["run"], plan)
    state["run"]["policyRevision"] = binding.policy_revision(state["run"])
    if args.watchdog:
        state["run"]["watchdog"] = True
    found = state_problems(state)
    if found:
        raise Refusal(f"nothing was saved: state.json {found[0]}; report this as a fault in run.py")
    (workspace / "handoffs").mkdir(exist_ok=True)
    # A lead below the first works inside a goal already approved. --goal needs that goal's own criteria unchanged.
    approve = partial(sibling("goal_gate").require, workspace, plan, args.writer) if args.depth == 1 else None
    lead, goal, approval = sibling("persistence").init_run(workspace, encode_state(state), plan, args.writer, args.goal,
                                                           args.store, approve)
    with Lock(workspace):
        sibling("persistence").changed(workspace)
        authority = plan["authority"]
        if args.goal or args.depth > 1:
            run = Run(workspace)
            held = stack.now(run)
            authority = held.authority
            if left := stack.left_out(run, held):
                card = "If a card already answered S4 for this goal, run resume, then sync" if args.goal else ""
                warnings.append(f"{left}. {fault or card}".rstrip())
                run.attention(f"init: {warnings[-1]}")
                run.save()
    return {"ok": True, "runId": state["run"]["runId"], "lead": lead, "goal": goal, "tasks": len(state["tasks"]),
            "approval": approval and {key: approval[key] for key in ("code", "source", "verifiedBy")},
            "warnings": warnings,
            "limits": settings["limits"], "seats": settings["seats"], "authority": authority,
            "determination": settings["policy"],
            "handleKinds": [kind["native"] for kind in agents["kinds"]] + ["lead"],
            "baseline": baseline and baseline["head"]}


def cmd_check(args):
    workspace = Path(args.workspace)
    plan = read_json(workspace / "plan.json", "plan.json")
    if (workspace / "state.json").exists():
        run = Run(workspace)
        settings, depth, kinds = run.settings, run.meta["depth"], run.meta["agents"]["kinds"]
    else:
        settings, depth, kinds = sibling("kickoff").apply(load_settings(args.root, listed=args.models)[0], plan), args.depth, None
        run = None
    return {"ok": True, "warnings": plan_or_refuse(plan, settings, depth, kinds, run)}


MODEL_RECOVERY = ("Refresh approved backup_seats with sync --refresh-settings or confirm quota recovery and "
                  "run sync --model-event primary-restored or backup-restored with --evidence.")
MODELS_HELP = "the harness's model list as JSON, so each seat uses the latest version of its family"
MODEL_EVENTS = ("primary-limited", "backup-limited", "primary-restored", "backup-restored")


def cmd_sync(args):
    with Lock(args.workspace):
        run = Run(args.workspace)
        writer_check(run, args.writer)
        # next refuses a plan edited since the last sync, so sync takes no token then: it would deadlock.
        if not run.plan_edited():  # next refuses an edited plan, so sync takes it without a token
            seen_check(run, args.seen)
        root = Path(args.root or run.meta["root"] or ".").resolve()
        limits = {"before": dict(run.settings["limits"])}
        frozen = {"settings": json.loads(json.dumps(run.settings)), "revision": run.meta["settingsRevision"],
                  "plan": run.meta["planDigest"]}
        previous_policy = run.settings.get("policy")
        required = run.settings.get("ledgerRequired", False)
        seat_plan = run.settings.get("seatPlan", False)
        limited = run.settings.get("modelLimits", {})
        if seat_plan and run.plan_edited():
            if any("offer" not in r and r["status"] != "pruned" for r in run.rows.values()):
                raise Refusal("restore and sync the last plan once to preserve its original launch terms before editing")
            prior = {s.get("assignment", {}).get("plan") for s in run.slots.values() if s.get("releasedAt")}
            if (any(r["reserved"] for r in run.rows.values()) or any(not s.get("releasedAt") for s in run.slots.values())
                    or prior and plan_digest(run.plan) not in prior):
                raise Refusal("save the edits separately and restore the last synced plan; reconcile reservations before editing")
        if seat_plan and run.reserved() and (args.model_event or args.refresh_settings):
            raise Refusal("reconcile every reservation with dispatch or release before changing plan or model settings")
        if args.model_event or args.evidence is not None:
            if not seat_plan or not args.model_event or not (args.evidence or "").strip():
                raise Refusal("a model switch needs a seated run, --model-event and --evidence from the host")
            if run.plan_edited():
                raise Refusal("sync the edited plan first, then use the new token for the model switch")
            profile, event = args.model_event.split("-")
            if (event == "limited") == (profile in limited):
                raise Refusal(f"{args.model_event} does not apply to the recorded usage limits; read next")
            full, _ = lifecycle().complete_view(lifecycle_data(run))
            proof = (full or {}).get("profiles", {}).get(profile, {})
            if proof.get("state") != event or proof.get("evidence") != args.evidence.strip():
                raise Refusal(f"observe {args.model_event} and cite its exact host evidence; a predicted reset is not recovery")
            if event == "limited":
                limited[profile] = args.evidence.strip()
            else:
                del limited[profile]
            run.attention(f"Model profile {args.model_event}: {args.evidence.strip()}")
        renamed = []
        if run.plan.get("setup") != run.settings.get("setup") and not args.refresh_settings:
            raise Refusal("plan.setup changed; add --refresh-settings so its models and worker count take effect")
        if args.models and not args.refresh_settings:
            raise Refusal("--models changes the run's seats; add --refresh-settings")
        if args.refresh_settings:
            seats = run.settings["seats"]
            run.meta["settings"], run.meta["settingsRevision"] = load_settings(
                root, renamed, args.models, run.settings.get("models"))
            run.settings = sibling("kickoff").apply(run.meta["settings"], run.plan)
            moved = [f"{key} from {seats[key]} to {model}" for key, model in run.settings["seats"].items()
                     if key in seats and seats[key] != model]
            if moved:
                run.attention(f"sync --refresh-settings: seats changed for future launches: {'; '.join(moved)}")
            limits["after"] = run.settings["limits"]
            if limits["after"] != limits["before"]:
                run.attention(f"sync --refresh-settings: limits changed from {json.dumps(limits['before'])} to "
                              f"{json.dumps(limits['after'])}, read from {root}")
        if limited:
            run.settings["modelLimits"] = limited
        agents, warning = read_agents(root, run.meta["harness"])
        if agents["source"] == "discovery" or run.meta["agents"]["source"] == "default":
            run.meta["agents"] = agents
        else:
            warning = (f"discovery.json no longer maps the agents of {run.meta['harness']}; the run keeps the kinds "
                       "it recorded earlier")
        if args.model_event or args.refresh_settings:
            run.tasks = run.resolved_tasks()
        warnings = plan_or_refuse(run.plan, run.settings, run.meta["depth"], run.meta["agents"]["kinds"], run) + renamed
        snapshot_policy(run.settings, run.plan, root)
        run.settings["ledgerRequired"] |= required
        run.settings["seatPlan"] = seat_plan
        if seat_plan and not all(t.get("seat") for t in run.plan["tasks"]):
            raise Refusal("every task needs a configured seat")
        if previous_policy and previous_policy != run.settings["policy"]:
            run.attention(f"Determination changed from {previous_policy} to {run.settings['policy']}; applies to new choices only")
        if warning:
            warnings.append(warning)
        run.meta["root"] = str(root)
        facts = saved_facts(root, run.meta["harness"])
        closing = facts["closing"]
        if any(closing.values()) or not any(run.meta["closing"].values()):
            run.meta["closing"] = closing
        run.meta["inspecting"] = facts["inspecting"] or run.meta["inspecting"]
        run.meta["delegateWait"] = facts["delegateWait"]
        stack, before = sibling("stack"), run.may()
        if args.parent_run:
            stack.tie_again(run, args.parent_run)
        run.meta["authority"] = run.plan["authority"]
        held = stack.now(run)
        if before is not None and before != held.authority:
            run.attention(f"sync: authority changed from {json.dumps(before)} to {json.dumps(held.authority)}")
        if left := stack.left_out(run, held):
            warnings.append(left)
            run.attention(f"sync: {warnings[-1]}")
        if run.meta["baseline"] is None:
            run.meta["baseline"] = take_baseline(root, run.workspace)
            if run.meta["baseline"]:
                late = (f"the baseline of the working tree was recorded at this sync, not when the run began; a "
                        f"receipt for work done in place counts only what changed after {run.meta['baseline']['at']}")
                run.attention(late)
                warnings.append(late)
        added, pruned, kept, restored = [], [], [], []
        # Host listings can arrive after a sync. Retire the old title with its original
        # terms before replacing the offer, even if the worker started before reserve.
        # An unchanged task that nobody was briefed on keeps its title: a late start gets the same terms.
        if run.plan_edited():
            for row in run.rows.values():
                if row["reserved"] or row["status"] in ("running", "pruned"):
                    continue
                title, task = lifecycle().launch_title(run.meta["runId"], row), run.tasks.get(row["name"])
                # An unreadable record may hold a brief for this title.
                briefed = run.quality_fault or (
                    (run.quality or {}).get("briefs", {}).get(row["name"], {}).get("title") == title)
                if task and not briefed and row.get("offer") == launch_terms(task):
                    continue
                terms = row.get("offer", {"model": row["model"]})
                model = terms["model"] if row["status"] == "pending" else run.suggested_model(row, terms) or row["model"]
                offer = {"title": title, "task": terms,
                         "model": model, "paths": task_paths(terms), "issued": issued_brief(run, row, first=True)}
                if "fit" in terms:
                    offer["claim"] = terms["fit"]
                slot = reservation(run, row, offer)
                row.setdefault("releases", []).append({**slot, "releasedAt": slot["at"], "unbound": True})
        for name, task in run.tasks.items():
            row = run.rows.get(name)
            if row is None:
                run.rows[name] = new_row(task, run.plan)
                added.append(name)
                continue
            offered, row["offer"] = row.get("offer"), launch_terms(task)
            briefed = briefed_with(run, row) if row["history"] else None
            if row["status"] == "pruned":
                # A seat's model may have moved while the task was away; that is not a change to its entry.
                same = offered and offered == launch_terms({**task, "model": offered.get("model")} if "seat" in task else task)
                if same and briefed and briefed == row.get("briefedWith"):  # what it recorded still stands, and its status is the one that record gave it
                    ended = row["history"][-1].get("result") if row["finishedAt"] else None
                    row.update(status=RESULT_STATUS.get(ended, "pending"), lastUpdate=now())
                else:
                    # Put back changed: it runs again, and the attempts it already spent still count.
                    row.update(status="pending", resultStatus=None, verification=None, verifiedAttempt=None,
                               integration=None, whereabouts=None, handoffPath=None, agentId=None, handleKind=None,
                               handleTerm=None, inspected=None, headCommit=None, startedAt=None, finishedAt=None,
                               lastUpdate=now())
                    row.pop("evidence", None)
                restored.append(name)
            if briefed:
                row["briefedWith"] = briefed
            if row["status"] == "pending":
                row.update(model=task["model"], dependsOn=needs(task), type=task["type"],
                           startingRef=task.get("startingRef") or run.plan.get("baseBranch", "workspace"))
            else:
                row["dependsOn"] = needs(task)
            if row["status"] == "running" and row["paths"] is None:
                allowed, forbidden = task_paths(task)
                row["paths"] = {"allowed": allowed, "forbidden": forbidden}
        for name, row in list(run.rows.items()):
            if name in run.tasks or row["status"] == "pruned":
                continue
            if name in run.slots:
                raise Refusal(f"restore {name} to the plan and reconcile its launch before removing it")
            if row["status"] == "running":
                kept.append(name)
            else:
                row.update(status="pruned", reserved=None)
                pruned.append(name)
        if kept:
            run.attention(f"sync kept {', '.join(kept)}: removed from plan.json while running")
        run.meta["planDigest"] = plan_digest(run.plan)
        sibling("planning").assign_keys(run.meta, run.plan)
        revision = binding.policy_revision(run.meta)
        if revision != run.meta.get("policyRevision"):
            run.meta.setdefault("policyHistory", []).append(frozen)
            run.meta["policyRevision"] = revision
        if args.watchdog is not None:
            run.meta["watchdog"] = args.watchdog
        run.save()
        if args.watchdog:
            (run.workspace / "watchdog.paused").unlink(missing_ok=True)
            cursor = run.cursor()
            if cursor.pop("finishedRevision", None) is not None:
                run.write_cursor(cursor)
        return {"ok": True, "added": added, "restored": restored, "pruned": pruned, "stillRunning": kept,
                "modelProfile": lifecycle().model_profile(run.settings), "activeSeats": lifecycle().active_seats(run.settings),
                **run.plan_holds(),
                "warnings": warnings, "schemaVersion": SCHEMA_VERSION, "upgradedFrom": run.upgraded_from,
                "authority": held.authority, "limits": limits if args.refresh_settings else run.settings["limits"],
                "handleKinds": [kind["native"] for kind in run.meta["agents"]["kinds"]] + ["lead"]}


def cmd_next(args):
    store = sibling("persistence")
    store.require_consistent_history(store.records_of(args.workspace))
    run = Run(args.workspace)
    run.plan_current()
    out = run.overview()
    if run.meta["root"] and top_of(run.meta["root"]):
        record = sibling("repo_plan").inspect(run, git)
        out["repositoryPlan"] = record
        retired = out.get("delivery") in ("cancelled", "accepted-with-limits")
        open_ids = {entry["id"] for entry in run.asks}
        record["readyToConsolidate"] = bool(
            not run.pause and record["state"] == "current" and record["committed"] and out.get("goalWide", {}).get("closeout")
            and (retired or (out["goalAccepted"] and out["goalWide"]["accepted"]
                             and not open_ids.intersection(record["decisionIds"]))))
        if record["readyToConsolidate"]:
            out["doNow"].insert(0, "Check all contributing runs before using consolidating-orchestration for the result and ADRs.")
        if record["state"] == "blocked":
            out["notices"].append(record["reason"])
        elif record["state"] in ("missing", "stale"):
            out["notices"].append(f"Repository plan {record['state']}: run plan-record before committing the work.")
        elif record["state"] == "current" and not record["committed"]:
            out["notices"].append("Review and commit the plan and its decision files with the work.")
    if "storage" not in out:
        out["storage"] = store.run_health(run.workspace)
    return {"token": run.token, **out}


def cmd_keep_citation(args):
    with Lock(args.workspace):
        run = open_run(args)
        stale, _ = run.citations()
        key = f"{args.line}:{args.decision}"
        if key not in stale:
            raise Refusal(f"{args.line} has no citation of {args.decision} that waits for a reason; inspect next")
        if len(args.reason.split()) < 3:
            raise Refusal("say why the citation stands")
        run.meta.setdefault("keptCitations", {})[key] = {"reason": args.reason.strip(), "of": stale[key]["of"]}
        run.attention(f"Citation kept: {stale[key]['why']}: {args.reason.strip()}")
        run.save()
        return {"ok": True}


def cmd_review_decisions(args):
    with Lock(args.workspace):
        run = open_run(args)
        queue = run.decision_queue()
        if queue.get("fault"):
            raise Refusal(queue["fault"])
        if queue["revisit"]:
            raise Refusal("resolve or re-link these topics in plan.json and sync: " + ", ".join(queue["revisit"]))
        if queue["unresolvedDirectives"]:
            raise Refusal("resolve-directive needs a current criterion link for: " + ", ".join(queue["unresolvedDirectives"]))
        impact = args.impact.strip()
        if not impact:
            raise Refusal("describe how the review affects the plan or why no choices remain")
        if set(args.defer) - set(queue["awaitingReply"]):
            raise Refusal("defer only an open question already shown in this run")
        if set(args.defer) - set(queue["deferred"]):
            raise Refusal("record the owner's deferral with reply-card first")
        coverage = queue["coverage"]
        links = {"decision": queue["decisions"], "research": queue["researchTasks"],
                 "conditional": [r["topic"] for r in queue["routes"]]}
        seen = set()
        for key, kind, detail in args.area:
            detail = detail.strip()
            if key not in queue["areas"] or key in seen:
                raise Refusal(f"unknown or repeated planning area: {key}")
            seen.add(key)
            if kind == "settled":
                if len(detail.split()) < 3:
                    raise Refusal(f"{key}: explain why no decision remains")
            elif kind == "fact":
                evidence, _, fact = detail.partition(": ")
                if not evidence.strip() or not fact.strip():
                    raise Refusal(f"{key}: cite the evidence and observation as 'source: fact'")
            elif detail not in links.get(kind, []):
                raise Refusal(f"{key}: cite a current decision, conditional topic, research task or settled reason")
            if kind == "decision":
                sibling("directives").design(run, detail)
            coverage[key] = {"kind": kind, "detail": detail}
        unbroken = sibling("planning").unbroken(run.plan, queue["areas"], coverage)
        missing_design = [key for key in unbroken if key in coverage and coverage[key]["kind"] in ("decision", "conditional")]
        if missing_design:
            raise Refusal(f"{', '.join(missing_design)}: a decision alone cannot plan a criterion; in plan.outcomes "
                          "describe each criterion's remaining work or why its design waits, then sync and review")
        if not queue["reviewRequired"] and "decisionReview" in run.meta:
            raise Refusal("the review is current; run next instead of repeating it")
        prior = run.meta.get("decisionReview", {})
        batch = prior and args.change and {c["id"] for c in queue["changes"]} - {c[0] for c in args.change}
        missing = [key for key in queue["gaps"] if key not in coverage]
        if missing and not batch:
            raise Refusal("review each planning area with --area ID KIND DETAIL: " + ", ".join(missing))
        dispositions, waiting = sibling("planning").dispositions(queue, args.change, args.reconsider, not prior)
        recorded = {e["id"] for e in (run.ledger or {}).get("entries", [])}
        for key, item in dispositions.items():
            proposed = queue["proposals"].get(key.removeprefix("proposal:")) if key.startswith("proposal:") else None
            if (isinstance(proposed, dict) and item["action"] != "retire"
                    and not recorded.intersection(sibling("decisions").MENTION.findall(item["reason"]))):
                raise Refusal(f"{key}: record the decision first and name it in the reason, as in 'recorded as D12', "
                              "or reject it with retire and say why")
        run.meta["decisionReview"] = {**sibling("planning").reviewed(queue, prior, waiting), "impact": impact,
                                      "changes": [c for c in queue["changes"] if c["id"] in dispositions],
                                      "dispositions": dispositions,
                                      "coverage": {queue["areaKeys"][k]: v for k, v in coverage.items()}}
        run.attention(f"Decision review ({', '.join(queue['changed']) or 'plan'}): {impact}")
        run.save()
        return {"ok": True, **({"stillToReview": len(waiting)} if waiting else {})}


def cmd_plan_record(args):
    with Lock(args.workspace):
        run = open_run(args)
        if not run.meta["root"] or not top_of(run.meta["root"]):
            raise Refusal("plan-record needs a Git repository; keep non-repository plans in the run workspace")
        record = sibling("repo_plan").inspect(run, git, write=True)
        if record["state"] != "current":
            raise Refusal(record.get("reason", "preserve the consolidated result; use a new slug for follow-up work"))
        return {"ok": True, "repositoryPlan": record}


# --------------------------------------------------------------------------
# Stop check: whether the lead may end its turn
# --------------------------------------------------------------------------

WAKES = ("report", "wait", "schedule")


def report_gap(run, row):
    """Why this running worker's result is not certain to reach a lead that ends its turn, or None. Only a
    kind that reports by itself, asked to report, brings the lead back; a result the lead must wait for or
    check never does."""
    entry = row["history"][-1]
    completion = (run.kind_of(row["handleKind"]) or {}).get("completion")
    if entry["collect"] == "wait":
        return ("it was dispatched to be collected by an explicit wait, which holds your turn open; a lead that ends "
                "its turn is not woken by it")
    if entry["collect"] == "check":
        return "it was dispatched with --collect check, so nothing reports its result"
    if entry["collect"] is None and run.tracks_closeout:
        return ("it has no collection on record, and in a seated run a report counts only when you asked for one: "
                "a report is an event its agent must send, not a timer")
    if completion == "pull":
        return f"a {row['handleKind']} reports nothing when it finishes"
    if completion is None:
        return f"nothing on record says a {row['handleKind']} reports when it finishes"
    return None


def stop_check(run, out, local=(), wake=None, until=None, authorized_by=None, automatic=False):
    return sibling("coordination").verdict(out, local, wake, until, authorized_by, automatic)


def run_gaps(out):
    """Why one run's overview is not accepted, in words the lead can act on."""
    quality = out.get("quality") or {}
    gaps = list(out["acceptance"]["blockers"])
    gaps += [f"{r['task']} is still running" for r in out["running"]]
    gaps += [f"criterion {ident} is {why}" for ident, why in (quality.get("gaps") or {}).items()]
    gaps += list(quality.get("drift") or []) + ([quality["fault"]] if quality.get("fault") else [])
    gaps += [f"{name} is not integrated" for name in out["toIntegrate"]]
    gaps += [f"{name} waits on the owner" for name in out["awaitingDecision"]]
    gaps += [f"follow-up {item['id']} is {item['state']}" for item in out["obligations"]["followUps"] if item["gatesGoal"]]
    gaps += [f"effect {op} is unsettled" for op in out.get("pendingEffects", [])]
    gaps += [item["what"] for item in out["actions"]]
    gaps += [item.get("what") or item["condition"] for item in out["gates"]]
    queue = out.get("decisionQueue", {})
    if any(queue.get(key) for key in ("reviewRequired", "open", "disclose", "toConfirm", "fault")):
        gaps.append("its decision queue is not settled")
    if (out.get("lifecycle") or {}).get("observationGap"):
        gaps.append("its workers have not been observed in this epoch")
    return list(dict.fromkeys(gaps)) or ["its goal is not accepted; run next on it"]


def cmd_stop_check(args):
    at = datetime.now(timezone.utc)
    if args.wake in ("wait", "schedule"):
        if not args.until:
            raise Refusal(f"--wake {args.wake} needs --until, the moment the {'wait times out' if args.wake == 'wait' else 'scheduled check fires'}, "
                          "such as 2026-01-31T09:00:00+00:00")
    elif args.until:
        raise Refusal("--until goes with --wake wait or --wake schedule")
    if args.until:
        if not is_moment(args.until):
            raise Refusal(f"--until {args.until} is not a time with its offset, such as 2026-01-31T09:00:00+00:00")
        if datetime.fromisoformat(args.until) <= at:
            raise Refusal(f"--until {args.until} has passed; give the deadline of the wait you are about to make")
    if args.wake == "schedule" and not (args.authorized_by or "").strip():
        raise Refusal("--wake schedule needs --authorized-by, the owner's words asking for monitoring or a scheduled "
                      "check: without that request, rely on reports with a live monitor or the owner")
    if args.authorized_by and args.wake != "schedule":
        raise Refusal("--authorized-by goes with --wake schedule")
    run = Run(args.workspace, at)
    run.plan_current()
    out = run.overview()
    window = out["inspecting"]["everyMinutes"]
    if args.wake == "wait" and window and \
            datetime.fromisoformat(args.until) > at + timedelta(minutes=window):
        raise Refusal(f"--until {args.until} is past the {window} minute check: a wait is bounded, so time it out "
                      "within limits.check_minutes, record what it shows, and run stop-check again")
    if args.wake == "schedule" and out["watchdog"]:
        raise Refusal("run sync --no-watchdog before using a scheduled wake; only one mechanism may resume the lead")
    if args.wake == "schedule":
        grants = sibling("intake").current_grants(run, lifecycle_data(run))
        matching = [g for g in grants if g["effect"] == "deny" or
                    g["source"]["observation"]["digest"] == hashlib.sha256(args.authorized_by.encode()).hexdigest()]
        if not lifecycle().authorize(None, "monitor", run.meta["runId"], matching, args.until)[0]:
            raise Refusal("a scheduled wake needs a current observed monitor grant for this run and its exact words")
    report = stop_check(run, out, local=[" ".join(text.split()) for text in args.local_command if text.strip()],
                                wake=args.wake, until=args.until, authorized_by=(args.authorized_by or None))
    if report["verdict"] == "continue":
        raise Refusal(f"do not end your turn: {report['next']['do']} ({len(report['refusals'])} reason(s) in refusals)", report)
    return report


def cmd_renamed_check(args):
    raise Refusal(f"continuation-check is now stop-check: run run.py stop-check {shlex.quote(args.workspace)} with the "
                  "same options. A continuation is a new run toward the same goal, not this check")


def launch_handles(run):
    """Handles whose work is already on record. Adoption alone is not an assignment, so an adopted worker seen at
    work under a task's title still proves that task started. A seated receipt also needs the worker's inbox."""
    return ({run.meta["writer"]} | {e["agentId"] for row in run.rows.values() for e in row["history"]}
            | sibling_handles(run))


def reservation_states(run, data):
    reserved = run.reserved()
    if not reserved:
        return {}
    known = launch_handles(run)
    seated = run.settings.get("seatPlan")
    states = {}
    for row in reserved:
        name, slot = row["name"], row["reserved"]
        fit = slot.get("claim") or run.tasks.get(name, {}).get("fit")
        states[name] = lifecycle().reservation_state(data, run.starts, name, slot, seated, run.at.isoformat(),
                                                     known - {slot.get("reuse")}, fit)
    for name, state in states.items():
        gate = state["gate"]
        if gate and gate["kind"] in ("launch-receipt", "unbound") and any(
                gate["handle"] in s["handles"] for other, s in states.items() if other != name):
            state.pop("settlement", None)
            state["state"] = "uncertain"
            gate.update(kind="launch-disputed", message=f"Reconcile competing reservations for {gate['handle']}. "
                                                        "Do not send work or launch again.")
    return states


def launch_gate(run, name, stage, handle=None, **sending):
    """The terms this launch step goes ahead under, from facts read now, under the lock."""
    refusal, terms = sibling("eligibility").read(run).check(name, stage, handle, **sending)
    if refusal:
        raise Refusal(refusal["message"], {"ok": False, "task": name, "handle": handle, "stage": stage, "reason": refusal}
                      if "kind" in refusal else None)
    return terms


def cmd_budget(args):
    with Lock(args.workspace):
        run = open_run(args)
        if hasattr(run, "goal") and sibling("intake").lead_host(run) and args.decision not in run.goal.get("rulings", {}):
            entry = sibling("quality").entry(run.ledger, args.decision)
            sibling("amp_cards").check_launch_card(entry, run.goal["id"])
        return sibling("launch_policy").record(run, args.decision, args.ceiling)


def reservation(run, row, assignment, reuse=None):
    issued = assignment["issued"]
    binding = {"run": run.meta["runId"], "task": row["name"], "attempt": row["attempts"] + 1,
               "plan": assignment.get("plan", run.meta["planDigest"]), "paths": assignment["paths"],
               "type": row["type"], "seatReason": assignment["task"].get("seatReason"),
               "seat": assignment["task"].get("seat"), "model": assignment["model"], "brief": issued.get("digest")}
    if issued:
        binding["issued"] = issued
    slot = {"at": now(), "title": assignment["title"], "assignment": binding}
    remember_issues(run, row, slot)
    if "claim" in assignment:
        slot["claim"] = assignment["claim"]
    if reuse:
        slot["reuse"] = reuse
    if proof := assignment.get("recovery"):
        binding["observation"] = proof["observation"]
    return slot


def cmd_reserve(args):
    with Lock(args.workspace):
        run = open_run(args)
        row, task = run.row(args.task), run.tasks.get(args.task)
        assignment = launch_gate(run, args.task, "reserve", args.reuse)
        errors, warnings, _ = sibling("planning").check_seats(run.plan, run.settings, lifecycle(), run)
        warnings.extend(errors)  # The gate refused new work already; what is left records a worker that started.
        if row["type"] == "verifier" and task:  # Retries may have moved the work to this check's own model.
            warnings += sibling("planning").self_checked(run.plan, run.settings, lifecycle(), partial(covered, run.tasks), run)
            free = shared_capacity(run, run.settings["limits"]["concurrent"])["free"] + bool(args.reuse)
            advice = run.check_advice(args.task, run.quality_summary(None), free)
            if advice["advice"] != "run":
                warnings.append(f"{args.task}: the advice is to {advice['advice']}: {advice['reason']}. It is reserved "
                                "all the same; release it if that was not your intent")
        row["reserved"] = reservation(run, row, assignment, args.reuse)
        row["lastUpdate"] = now()
        run.save()
        return {"ok": True, "task": args.task, "attempt": row["attempts"] + 1, "title": assignment["title"],
                "seat": task.get("seat"), "seatReason": task.get("seatReason"), "model": run.launch_model(row),
                "modelProfile": lifecycle().model_profile(run.settings), "warnings": warnings,
                "claim": assignment.get("claim"),
                "next": ("Rehearsal only. Do not launch or send. Check rollback on the original root."
                         if getattr(run, "lead", {}).get("rehearsal") else
                         f"Record dispatch on {args.reuse} only. Do not send work or launch again."
                         if assignment.get("recovery") else
                         "Acknowledge only, without task work. Observe the effective seat, then dispatch --prepare."
                         if run.settings.get("seatPlan") else "Launch the assigned worker and record dispatch."),
                "reserved": row["reserved"]["at"]}


def release_receipt(run, data, reservation, state, evidence):
    """Return the unused handle and observation, without changing its ownership."""
    claim = state["claim"]
    if claim and claim["status"] != "done":
        raise Refusal(f"settle {claim['id']} against the host before releasing its reservation")
    if state["state"] != "unstarted":
        raise Refusal(state["gate"]["message"])
    if not run.settings.get("seatPlan"):
        return None, None
    lc, at = lifecycle(), run.at.isoformat()
    full, _ = lc.complete_view(data, at)
    send = reservation.get("send")
    since = (send or reservation)["at"]
    if not full or lc.moment(full["at"]) < lc.moment(since):
        raise Refusal("observe all workers after reservation before release")
    matches = state["matches"]
    handle = send["handle"] if send else reservation.get("reuse")
    if not handle and len(matches) == 1 and matches[0] in {a["agentId"] for a in run.adopted}:
        handle = matches[0]
    if (matches or claim) and matches != [handle]:
        raise Refusal("reconcile the reserved title before release; adopt any unused acknowledgement worker first")
    if not handle:
        return None, full["id"]
    worker, obs, _ = lc.latest_view(data, handle, at, since=since)
    if not worker or not obs["complete"] or worker.get("state") not in ("idle", "blocked") or not (evidence or "").strip():
        raise Refusal(f"confirm {handle} is inactive and supply --evidence of observed non-delivery before release")
    return handle, obs["id"]


def release_witnessed(run, row, slot, state, evidence):
    """Release a title seen working that cannot be bound truthfully. Keeps only what the listing showed: the worker
    stays open and its start stays counted, while the task gets no attempt."""
    name, evidence, claim = row["name"], (evidence or "").strip(), state["claim"]
    if not evidence:
        raise Refusal(f"{state['gate']['message']} If its terms cannot hold, say why with release --evidence")
    if claim and claim["status"] != "done":
        raise Refusal(f"settle {claim['id']} against the host before releasing its reservation")
    handle = state["gate"]["handle"]
    if not sibling("eligibility").read(run).check(name, "reserve", handle)[0]:  # reserve would bind it now
        raise Refusal(state["gate"]["message"])
    first = run.starts.active[slot["title"]][handle]
    if slot not in row.setdefault("releases", []):  # sync has not retired this title yet
        row["releases"].append(slot)
    slot.update(releasedAt=now(), evidence=evidence,
                witnessed={"handle": handle, "observation": first["id"], "at": first["at"]})
    if handle not in {a["agentId"] for a in run.adopted}:
        delegates = [k["native"] for k in run.meta["agents"]["kinds"] if k["term"] == "delegate"]
        run.adopted.append({"agentId": handle, "handleKind": delegates[0] if len(delegates) == 1 else "unknown",
                            "note": evidence, "at": now(), "closed": None})
    run.attention(f"Released {name} on {handle} ({first['id']}): {evidence}")
    row["lastUpdate"] = now()
    run.save()
    return {"ok": True, "task": name}


def cmd_release(args):
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        row = run.row(args.task)
        if args.task not in run.slots:
            raise Refusal(f"{args.task} is not reserved; there is nothing to release")
        data = lifecycle_data(run)
        state = reservation_states(run, data)[args.task]
        reservation = run.slots[args.task]
        if state["state"] == "unbound":
            return release_witnessed(run, row, reservation, state, args.evidence)
        handle, receipt = release_receipt(run, data, reservation, state, args.evidence)
        if handle:
            send = reservation.get("send")
            if send and not reservation.get("reuse"):
                run.adopted.append({"agentId": handle, "handleKind": send["kind"], "note": args.evidence,
                                    "at": now(), "closed": None})
            reservation["reuse"] = handle
            run.attention(f"Released {args.task} on {handle} ({receipt}): {args.evidence}")
        if "assignment" in reservation:
            remember_issues(run, row, reservation)
        row.setdefault("releases", []).append({**reservation, "releasedAt": now(), "evidence": args.evidence,
                                                "receipt": receipt})
        row["reserved"] = None
        row["lastUpdate"] = now()
        run.save()
        return {"ok": True, "task": args.task}


def cmd_dispatch(args):
    with Lock(args.workspace):
        run = open_run(args)
        if getattr(run, "lead", {}).get("rehearsal"):
            raise Refusal("Rehearsal ends at reserve. Check rollback on the original root.")
        row, task = run.row(args.task), run.tasks.get(args.task)
        kind = agent_kind(run, args.handle_kind)
        seated = run.settings.get("seatPlan")
        assignment = launch_gate(run, args.task, "prepare" if args.prepare else "dispatch", args.handle_id, kind=kind,
                                 route=args.route, collect=args.collect, evidence=args.evidence)
        mine = assignment["paths"]
        warnings = [f"{args.task} may write {glob}, which running task {other} also owns; they work in "
                    "separate checkouts, so their branches may conflict when you integrate them"
                    for other, glob, _ in assignment["conflicts"]]
        if kind["term"] == "lead":
            if not args.model:
                raise Refusal(f"the lead runs on its own model, not on {args.task}'s seat {task['model']}; "
                              "pass --model with the model you run on")
        elif kind["model"] is False and not args.model:
            raise Refusal(f"a {kind['native']} cannot be given a model on {run.meta['harness']}, so it does not run on "
                          f"{args.task}'s seat {task['model']}; pass --model with the model it really runs on, "
                          "or launch an agent kind that can be given the seat")
        # Legacy unseated dispatch can reserve and bind in the same atomic write.
        reserved = run.slots.get(args.task) or reservation(run, row, assignment)
        change = assignment.get("deviation")
        reason = " ".join((args.reason or "").split())
        unexplained = "--reason records a confirmed difference at dispatch; it cannot authorize a send"
        if args.reason is not None and not change and (seated or not assignment.get("launchReceipt")):
            raise Refusal(unexplained)
        model = args.model or task["model"]
        if seated:
            model = change["actual"].get("model", assignment["model"]) if change else assignment["model"]
            if not args.prepare and reserved.get("reuse") and args.evidence:
                run.attention(f"Confirmed delivery of {args.task} on {args.handle_id}: {args.evidence}")
            if kind["term"] == "lead":
                raise Refusal("delegate the assignment to its configured seat")
            if (args.model is not None or model != assignment["model"]) and args.model != model:
                raise Refusal(f"expected {model}; record an effective switch with --model {model} and --reason. "
                              "A queued switch is not proof")
        problem = model_problem(model)
        if problem:
            raise Refusal(f"model {problem}; pass the model the agent actually runs on")
        send = reserved.get("send")
        launch = assignment.get("launchReceipt")
        brief = read_brief(run, row, task, args.brief, kind, recording=bool(send or launch))
        digest = hashlib.sha256(brief.rstrip().encode()).hexdigest() if brief is not None else None
        exact = hashlib.sha256(brief.encode()).hexdigest() if brief is not None else None
        inbox = assignment.get("inbox")
        if inbox and exact != inbox["brief"]:
            raise Refusal("recover the worker's exact saved inbox brief. Do not send another brief")
        stale = None
        if launch and not seated and brief is not None and digest != assignment["brief"]:
            change = received_brief(run, row, reserved, assignment, launch, brief)
        if args.reason is not None and not change:
            raise Refusal(unexplained)
        expected = assignment["brief"]
        if expected and not seated and not change and (launch or row["reserved"]) and digest != expected:
            raise Refusal("recover the exact issued brief for this attempt. Do not send another brief")
        if run.quality and brief is not None:
            quality = sibling("quality")
            stale = quality.brief_problem(run.quality, run.plan, run.ledger, args.task, brief, run.workspace,
                                          assignment["issued"] or None)
            if change and "brief" in change["planned"]:
                if problem := quality.correction_problem(run, row, assignment["issued"], brief, stale):
                    raise Refusal(problem)
            if seated and not (send or launch):
                if stale:
                    raise Refusal(stale)
                if row["history"] and (review := row["history"][-1].get("reassessment")):
                    if review["approach"] not in brief or review["evidence"] not in brief:
                        raise Refusal("regenerate the full brief after reassessment and send the revised approach")
                if digest != assignment["brief"]:
                    raise Refusal("generate and send the exact current brief for this attempt before dispatch")
            if stale and not (send or launch and expected):
                raise Refusal(f"{stale}; stop the agent you launched, send it that brief, then record the launch")
        if change and not reason:
            raise Refusal(f"explain the difference in {', '.join(change['planned'])} with --reason; do not resend")
        top = top_of(run.meta["root"])
        evidence = None
        if send:
            evidence = send["candidate"]
        elif launch and (original := assignment["issued"].get("candidate")):
            evidence = {"candidate": original, "checked": None}
        elif run.final(row) and top:  # a final check is bound to the candidate commit it was sent to check
            ref = args.candidate_ref or assignment["issued"].get("candidate", {}).get("ref")
            evidence = {"candidate": run.candidate_for(top, args.task, ref, brief), "checked": None}
        elif args.candidate_ref:
            raise Refusal("--candidate-ref goes with a final check (a verifier with no verifies) in a Git repository; "
                          f"{args.task} is not one")
        if args.prepare or send or inbox:
            binding = {"model": model, "handle": args.handle_id, "kind": kind["native"], "route": args.route,
                       "collect": assignment["collect"], "brief": exact,
                       "candidate": evidence, "candidateRef": args.candidate_ref, "start": args.start_commit,
                       "branch": args.branch}
            identity = {"run": run.meta["runId"], "task": args.task, "attempt": row["attempts"] + 1,
                        "title": reserved["title"]}
            if args.prepare:
                if args.start_commit and top and not commit_of(top, args.start_commit):
                    raise Refusal("confirm the starting commit before sending")
                reserved["assignment"].update(issued=assignment["issued"], brief=digest)
                send = reserved["send"] = {**identity, **binding, "at": now(), "observation": assignment["observation"],
                                            "id": lifecycle().short_id("send", reserved["title"], run.meta["revision"],
                                                                        assignment["observation"])}
                run.save()
                return {"ok": True, "send": send, "next": "Send this brief once. Observe delivery before dispatch."}
            if not send:
                send = {**identity, **binding, "at": launch["startedAt"], "observation": launch["observation"],
                        "id": inbox["id"]}
            else:
                if change:
                    send = {**send, **change["actual"]}
                if any(send[k] != value for k, value in binding.items()):
                    raise Refusal("dispatch must match the exact prepared assignment")
        if args.start_commit:
            start = commit_of(top, args.start_commit) if top else args.start_commit
            if start is None:
                raise Refusal(f"--start-commit {args.start_commit} is not a commit in {top}; pass the commit the "
                              "agent started from")
            row["startCommit"] = start
        elif row["startCommit"] is None and top:
            row["startCommit"] = commit_of(top, row["startingRef"])
        new_input = run.new_input(row)
        if row["type"] != "verifier":
            row["verification"] = None
            row["integration"] = None  # rework: what was integrated is no longer this task's latest attempt
            row["whereabouts"] = None
        elif task.get("verifies"):
            target = run.rows[task["verifies"]]
            if row["verifiedAttempt"] == target["attempts"] and all(map(run.overruled, [row, *run.failed_checks(target)])):
                target["verification"] = None  # no failure stands, so nothing sends the work back during the new check
            row["verifiedAttempt"] = target["attempts"]
        started = send["at"] if send else launch["startedAt"] if launch else now()
        if row["reserved"] and row["reserved"]["title"] != reserved["title"]:
            row.setdefault("releases", []).append({**row["reserved"], "releasedAt": now()})
        row.update(status="running", agentId=args.handle_id, handleKind=kind["native"], handleTerm=kind["term"],
                   model=model, attempts=row["attempts"] + 1, startedAt=started,
                   finishedAt=None, lastUpdate=now(),
                   resultStatus=None, handoffPath=None, reserved=None, inspected=None, headCommit=None,
                   paths={"allowed": mine[0], "forbidden": mine[1]})
        row.pop("evidence", None)  # evidence belongs to one attempt: an earlier attempt's no longer says anything
        if evidence:
            row["evidence"] = evidence
        if args.branch:
            row["branch"] = args.branch
        stored = None
        if brief is not None:
            stored = run.workspace / "briefs" / f"{args.task}.{row['attempts']}.md"
            stored.parent.mkdir(exist_ok=True)
            sibling("persistence").atomic_write(stored, brief.encode())
        row["history"].append({"attempt": row["attempts"], "agentId": args.handle_id, "handleKind": kind["native"],
                               "term": kind["term"], "model": model, "startedAt": row["startedAt"],
                               "reservation": {"title": reserved["title"], "at": reserved["at"],
                                               "seat": task.get("seat"), "brief": digest, "paths": mine},
                               "where": args.where, "route": args.route, "collect": assignment["collect"],
                               "onLeadModel": on_lead_model(kind), "closed": None,
                               "briefPath": str(stored.relative_to(run.workspace)) if stored else None})
        row["briefedWith"] = briefed_with(run, row)
        attempt = row["history"][-1]
        if digest and (digest == assignment["issued"].get("digest") or change):
            attempt["reservation"]["issued"] = assignment["issued"]
        if stale:
            attempt["reservation"]["staleBrief"] = True
        life = None
        if change:
            change["reason"] = reason
            attempt["reservation"]["deviation"] = change
            if "model" in change["planned"]:
                life = lifecycle_data(run)
                life["exceptions"].append({"task": args.task, "attempt": row["attempts"], "at": now(), "reason": reason,
                                           "recorded": change["planned"]["model"], "observed": model,
                                           "receipt": assignment["receipt"]})
        if seated:
            attempt["reservation"].update(type=row["type"], model=assignment["model"], seatReason=task.get("seatReason"))
            attempt["modelProfile"] = lifecycle().model_profile(run.settings)
            if send:
                attempt["send"] = {**send, "receipt": assignment["receipt"]}
            if "claim" in reserved:
                attempt["claim"] = reserved["claim"]
        if new_input:
            attempt["newInput"] = True
        run.save(life=life)
        return {"ok": True, "task": args.task, "attempt": row["attempts"], "of": run.limit(row), "model": model,
                **({"deviation": change} if change else {}),
                "brief": str(stored) if stored else None,
                "handleKind": kind["native"], "term": kind["term"], "onLeadModel": on_lead_model(kind),
                "completion": kind.get("completion"), "startCommit": row["startCommit"],
                "candidate": evidence["candidate"]["commit"] if evidence else None,
                "running": len(run.running()),
                "warnings": warnings}


def received_brief(run, row, slot, assignment, launch, text):
    """Without seats no inbox shows what an observed worker received, so the lead supplies it. Match it to the brief
    issued before the start and use that one's terms. Returns the deviation to explain when the text was corrected."""
    quality = sibling("quality")
    if not run.quality or run.ledger_fault:
        return None
    inbox = {"digest": quality.sha(text.rstrip().encode()), "criteria": quality.received_criteria(text)}
    issued = inbox_issue(run, row, slot, {"inbox": inbox, "gate": launch})
    if not issued or not (assignment["brief"] or quality.brief_problem(
            run.quality, run.plan, run.ledger, row["name"], text, run.workspace)):
        return None
    assignment.update(issued=issued, brief=issued["digest"])
    if inbox["digest"] == issued["digest"]:
        return None
    return {"planned": {"brief": issued["digest"]}, "actual": {"brief": inbox["digest"]},
            "receipt": launch["observation"]}


def read_brief(run, row, task, path, kind, recording=False):
    """The text of the brief the lead sent for this attempt, or None for the lead's own work with none. Refuses
    a launch with no brief, and a brief the agent could not report from: it names the task and the lead, and a
    task's first brief holds the handoff headings the recorder reads."""
    name, writer = row["name"], run.meta["writer"]
    if path is None:
        if kind["term"] == "lead":
            return None
        if recording:
            raise Refusal(f"{name} needs --brief FILE with the original brief. Do not send another brief")
        raise Refusal(f"{name} needs --brief FILE, the file holding the brief you sent its agent, unedited. Every task "
                      "goes to its agent as its own brief, also on an agent you already use: it names the task, names "
                      "you as the lead and gives the handoff format. If you only told the agent to carry on, send it "
                      "a brief now, then record the launch with that file")
    try:
        text = Path(path).read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as err:
        raise Refusal(f"cannot read the brief file: {err}")
    problems = []
    if not re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text):
        problems.append(f"it does not name the task, {name}")
    if kind["term"] != "lead" and writer not in text:
        problems.append(f"it does not name you, the lead {writer}, so its agent has nobody to report to")
    if row["attempts"] == 0 and kind["term"] != "lead":
        missing = [heading for heading in READ_HEADINGS[row["type"] == "verifier"]
                   if not re.search(rf"^##[ \t]+{re.escape(heading)}[ \t]*$", text, re.M | re.I)]
        if missing:
            problems.append(f"it lacks the handoff format, which the recorder reads: no line `## "
                            f"{'`, `## '.join(missing)}`")
    if problems:
        if recording:
            raise Refusal(f"recover the original brief for {name}: {'; '.join(problems)}. Do not send another brief")
        raise Refusal(f"the brief for {name} cannot be recorded: {'; '.join(problems)}. Send the agent a corrected "
                      "brief, save what you sent to a file unedited, and pass that file with --brief")
    return text


def cmd_inspect(args):
    note = " ".join((args.note or "").split()) or None
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        rows = [run.row(name) for name in dict.fromkeys(args.task)]
        for row in rows:
            if row["status"] != "running":
                raise Refusal(f"{row['name']} is {row['status']}, not running; inspect records what you saw of a "
                              "running task's agent")
            if row["handleTerm"] == "lead":
                raise Refusal(f"{row['name']} is your own work, so there is no agent to inspect; record its result "
                              "with complete when you finish it")
            if args.state == "scheduled" and not (sibling("coordination").is_monitor(run.tasks.get(row["name"])) and note):
                raise Refusal("--state scheduled is only for the standing monitor, asleep with its next check set, and "
                              "needs --note with the watch receipt it confirmed")
        if args.state in ("blocked", "unreachable") and not note:
            raise Refusal(f"--state {args.state} needs --note saying what you saw: what blocks the agent, or how you "
                          "tried to reach it")
        if run.tracks_closeout and not note:
            view = run.overview(across=False)
            inspections = view["lifecycle"]["inspections"]
            # A repeat of the listing must not advance the inspection clock or erase a later direct report.
            if all((seen := inspections.get(row["name"])) and seen != row["inspected"] and seen["state"] == args.state
                   and row["name"] not in view["obligations"]["workerChecks"]
                   and run.sighting({**row, "inspected": seen}) != "unknown" for row in rows):
                return {"ok": True, "unchanged": True, "tasks": [row["name"] for row in rows], "state": args.state,
                        "inspected": inspections[rows[0]["name"]]["at"], "advice": []}
        for row in rows:
            row["inspected"] = {"at": now(), "state": args.state, "note": note}
            row["lastUpdate"] = now()
        names = ", ".join(row["name"] for row in rows)
        advice = []
        if args.state in STALLED:
            run.attention(f"{names}: the agent was {args.state} when inspected{f' ({note})' if note else ''}")
            advice.append(f"{names}: not running, whatever the task's status says. Tell the owner it is stalled, not "
                          "that it is building, and run next for the step that restarts it.")
        run.save()
        return {"ok": True, "tasks": [row["name"] for row in rows], "state": args.state,
                "inspected": rows[0]["inspected"]["at"], "advice": advice}


def in_place(run, row):
    """Whether the task's latest attempt worked in the lead's checkout, by the kind and route on record."""
    entry = row["history"][-1]
    kind = run.kind_of(entry["handleKind"]) or {}
    return kind.get("term") == "lead" or entry["route"] == "shared" or \
        (kind.get("workspace") == "shared" and entry["route"] is None)


def completion_result(row, advice, **extra):
    status = handoff_status(row)
    return {"ok": True, "task": row["name"], "status": row["status"], "resultStatus": row["resultStatus"],
            "handoffStatus": status, "handoffAccepted": status == "accepted",
            "verification": row["verification"], "handoff": row["handoffPath"],
            "whereabouts": row["whereabouts"], "advice": advice, **extra}


def old_problem_advice(row):
    return (f"If the starting version fails the same way, triage that defect with reject and both runs as --contrary "
            f"instead of assigning a fix. Once every defect is rejected, {row['name']} may run again on the same work.")


def final_fix_advice(row):
    return (f"The integrated result failed. For each failed check in {row['handoffPath']}, add a fix task "
            f"for the code's owner, add those tasks to {row['name']}'s dependsOn, and run sync. "
            f"{row['name']} runs again once they pass and you have integrated them. {old_problem_advice(row)}")


def cmd_complete(args):
    if args.handoff is None and args.result == "finished":
        raise Refusal("--handoff is required with --result finished: save the agent's final message to a file, "
                      "unedited, and pass it. Leave it out only for error or cancelled when the agent left no message")
    text = None
    if args.handoff is not None:
        try:
            text = Path(args.handoff).read_text(encoding="utf-8")
        except OSError as err:
            raise Refusal(f"cannot read the handoff file: {err}")
    with Lock(args.workspace):
        run = open_run(args)
        row = run.row(args.task)
        last = run.workspace / row["handoffPath"] if row["handoffPath"] else None
        if run.settings.get("seatPlan") and (args.attempt != row["attempts"] or args.handle_id != row["agentId"]):
            raise Refusal("supply --attempt and --handle-id matching the current assignment; preserve late evidence separately")
        if run.settings.get("seatPlan") and row["status"] == "running" and args.result == "finished":
            data = lifecycle_data(run)
            worker, _, why = lifecycle().latest_view(data, row["agentId"], since=row["startedAt"])
            if not worker or not lifecycle().complete_view(data)[0]:
                raise Refusal(f"observe the current attempt before accepting it: {why or 'incomplete inventory'}")
            if lifecycle().full_model(worker) != row["model"] and not lifecycle().allows_model_change(
                    data, args.task, row["attempts"]):
                raise Refusal("worker model or effort unknown or mismatched; reassign or record an explicit exception")
        if row["status"] != "running" and text is not None and last and last.exists() \
                and last.read_text(encoding="utf-8") == text:
            return completion_result(row, [RESEND] if handoff_status(row) == "needs-resend" else [], unchanged=True)
        resend = run.unread(row)  # any result: its agent resends, or is gone and the task ends as an error
        if row["status"] != "running" and not resend:
            raise Refusal(f"{args.task} is {row['status']}, not running; record a dispatch before a result")
        stored = None
        if text is not None:
            stored = run.workspace / "handoffs" / f"{args.task}.{row['attempts']}.md"
            copy = 1
            while stored.exists():  # a resent handoff is kept beside the one it replaces
                copy += 1
                stored = run.workspace / "handoffs" / f"{args.task}.{row['attempts']}.{copy}.md"
            stored.parent.mkdir(exist_ok=True)
            sibling("persistence").atomic_write(stored, text.encode())
        task = run.tasks.get(args.task, {})
        target_name = task.get("verifies") if row["type"] == "verifier" else None
        found = read_handoff(text or "", verifier=row["type"] == "verifier", target=target_name,
                             bound=run.evidence(row) is not None)
        new = {}
        attempt = row["history"][-1]
        if found["findings"]:
            findings = sibling("findings")
            record = run.quality
            if record is None:
                record, _ = sibling("quality").freeze(None, run.plan)
                record["findings"] = findings.pending(run)
            try:
                new = findings.additions(run, record, f"{args.task}@{row['attempts']}", found["findings"])
            except findings.Invalid as err:
                found["problems"].append(str(err))
            if new:
                if run.quality is None:
                    attempt.setdefault("pendingFindings", {}).update(new)
                else:
                    run.quality["findings"].update(new)
        if text is not None:
            attempt.setdefault("findingIds", []).extend(new)
        status = RESULT_STATUS[args.result]
        unreadable = args.result == "finished" and found["problems"]
        if found["decisions"] and not unreadable:
            attempt["proposedDecisions"] = found["decisions"]
        row.update(status=status, finishedAt=now(), lastUpdate=now(),
                   handoffPath=str(stored.relative_to(run.workspace)) if stored else None,
                   prNumber=None if unreadable else found["prNumber"])
        if not unreadable and found["branch"]:
            row["branch"] = found["branch"]
        row["headCommit"] = None if unreadable else found["commit"]
        row["history"][-1].update(finishedAt=row["finishedAt"], result=args.result)
        if row["handoffPath"]:
            row["history"][-1]["handoffPath"] = row["handoffPath"]
        advice = []
        if unreadable:
            row.update(resultStatus=None, verification=None)
            run.attention(f"{args.task}: the handoff cannot be read as written: {'; '.join(found['problems'])}")
            advice.append(f"The handoff cannot be read: {'; '.join(found['problems'])}. Ask the agent to resend it in "
                          "the handoff format, with one allowed value on the line under each heading, and record the "
                          "resend with complete; do not edit it yourself.")
        elif row["type"] == "verifier":
            verdict = found["verification"]
            row["verification"] = verdict
            row["resultStatus"] = ("success" if verdict in PASSED else
                                   "blocked" if verdict in ("verifier-blocked", "not-verified") else "failed")
            target = run.rows.get(target_name)
            checks = sibling("verification")
            weak = checks.short(checks.needs(run, args.task), verdict) if verdict in PASSED else {}
            if args.result != "finished":
                row["resultStatus"] = None
            elif weak:
                row["resultStatus"] = "blocked"
                advice.append(f"The verifier reported {verdict}, but {checks.said(weak)}. It found nothing wrong with the "
                              f"work, so do not send the work back. Give the check what it needs to go that far, then "
                              f"dispatch {args.task} again.")
            elif verdict in ("verifier-blocked", "not-verified"):
                advice.append(f"The verifier reported {verdict}: it could not run its checks, and found nothing wrong "
                              f"with the work. Fix the environment problem it names, then dispatch {args.task} again"
                              + (f"; do not send {target['name']} back." if target else "."))
            elif target is None:
                if verdict == "verifier-failed":
                    advice.append(final_fix_advice(row))
            elif row["verifiedAttempt"] != target["attempts"]:
                run.attention(f"{args.task}: verdict is for attempt {row['verifiedAttempt']} of {target['name']}, now at {target['attempts']}")
            else:
                stands = any(not run.overruled(v) for v in run.failed_checks(target))
                target["verification"] = "verifier-failed" if stands else verdict  # a pass does not hide another failure
                if verdict == "verifier-failed":
                    advice.append(retry_advice(run, target, f"Send the failed checks from {row['handoffPath']} to the worker of {target['name']}")
                                  + f" {old_problem_advice(row)}")
            evidence = run.evidence(row)
            if evidence is not None:
                evidence["checked"] = found["checked"] if args.result == "finished" and not unreadable else None
                if run.wrong_commit(row) and verdict in PASSED:
                    run.attention(f"{args.task}: the check named {found['checked']}, not the candidate "
                                  f"{evidence['candidate']['commit'][:12]} it was sent")
                    advice.append(f"The check names {found['checked'][:12]} under ## Target, not the candidate "
                                  f"{evidence['candidate']['commit']} it was sent, so its pass covers another commit and does "
                                  f"not count. Dispatch {args.task} again with a brief that names the candidate.")
        else:
            row["resultStatus"] = found["status"] if args.result == "finished" else None
            row["verification"] = found["verification"]
            if args.result == "finished" and row["resultStatus"] != "success":
                advice.append(retry_advice(run, row, f"Give {args.task} the specific failure from {row['handoffPath']}"))
            if row["resultStatus"] == "success" and changes_files(task):
                if found["branch"] and found["unpushed"] and not in_place(run, row):
                    row["whereabouts"] = "local-branch"  # next says how to bring it over
                elif found["branch"]:
                    row["whereabouts"] = "branch"
                elif in_place(run, row):
                    row["whereabouts"] = "in-place"
                else:
                    row["whereabouts"] = "unknown"
                    run.attention(f"{args.task}: reported success with no branch, and it did not work in your checkout")
                    advice.append(f"{args.task} reported success with no branch, and nothing on record says it worked in "
                                  "your checkout, so nobody knows where its work is. Ask the agent or look in its "
                                  "workspace, bring the work over, then record it with integrate --commit or "
                                  "--in-place. Until then it stays out of toIntegrate.")
        if run.pause and row["resultStatus"] is not None:
            hold = f"The owner paused this scope in {run.pause['source']}. Launch nothing and send nothing back until the release is recorded."
            if row["type"] == "verifier":
                advice = [f"{hold} {item}" for item in advice]
            elif row["resultStatus"] != "success":
                advice = [f"{hold} Keep the handoff. After the release, put the first action on return in {args.task}'s "
                          "retryScope, sync, and send a fresh brief."]
        run.save(with_findings=bool(new))
        return completion_result(row, advice)


def retry_advice(run, row, lead_in):
    task = run.tasks.get(row["name"], {})
    if task.get("modelHold"):
        return f"{task['modelHold']}. {MODEL_RECOVERY}"
    left = run.limit(row) - row["attempts"]
    if left <= 0:
        return (f"{row['name']} has used its {run.limit(row)} attempts before review. Diagnose the failure and "
                "run reassess with evidence and a changed approach, or replan.")
    model = run.suggested_model(row)
    seat = f" on {model}" if model else "; no further model step is configured, so change the approach"
    return f"{lead_in}, then dispatch it again{seat}. {left} attempt(s) left."


def cmd_takeover(args):
    with Lock(args.workspace):
        run = Run(args.workspace)
        if not run.plan_edited():
            # next refuses an edited plan and only the writer may sync it, so a new lead takes over without a token
            seen_check(run, args.seen)
        old = run.meta["writer"]
        if args.from_writer != old:
            raise Refusal(f"--from must name the run's current writer, {old}, as next prints it; a takeover replaces "
                          "that writer, so name it to show you mean to")
        if args.writer == old:
            return {"ok": True, "writer": old, "unchanged": True}
        if run.settings.get("seatPlan"):
            raise Refusal("takeover requires an authenticated grant; use transfer")
        if args.writer in lifecycle_data(run)["ownership"]["fenced"]:
            raise Refusal(f"{args.writer} was fenced out when the run was transferred away from it; knowing the "
                          "writer's handle grants nothing. Ask the owner for a transfer grant to a new handle")
        run.meta["writer"] = args.writer
        run.meta.pop("watchdog", None)
        reader_again(run)
        run.attention(f"takeover: {args.writer} took the run over from {old}")
        run.save()
        return {"ok": True, "writer": args.writer, "from": old}


def cmd_receipt(args):
    run = Run(args.workspace)
    run.plan_current()
    if args.after and not args.merged:
        raise Refusal("--after goes with --merged: it names the commit just before the first one a pull request landed")
    report = take_receipt(run, args.task, args.ref, args.in_place, args.merged, args.after)
    if report["ok"] is None:
        raise Refusal(f"no receipt can be taken for {args.task}: {report['reason']}; compare its changed paths with "
                      "its pathsAllowed by hand", report)
    if not report["ok"]:
        raise receipt_refusal(report)
    return report


def remote_digest(top, remote):
    url = git(top, "remote", "get-url", "--all", remote)
    if url and len(url.splitlines()) == 1 and git(top, "remote", "get-url", "--push", "--all", remote) == url:
        return hashlib.sha256(url.encode("utf-8", "surrogateescape")).hexdigest()


def backup_status(run, data):
    """Local comparison only. A remote read belongs to an explicit backup command, never to resume."""
    top = top_of(run.meta["root"])
    if not top:
        return None
    head = commit_of(top, "HEAD")
    changes = git(top, "status", "--porcelain=v1", "--untracked-files=normal", "--", ".", ":(exclude).orchestrate")
    receipt = data.get("backup")
    return {"head": head, "uncommitted": bool(changes) if changes is not None else None,
            "lastVerified": receipt, "headMatches": bool(receipt and head and head == receipt["commit"]),
            "destinationMatches": bool(receipt and remote_digest(top, receipt["remote"]) == receipt["destinationDigest"])}


def check_product_commit(top, commit):
    if not top or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit) or commit_of(top, commit) != commit:
        raise Refusal("pass the full ID of an existing local commit")
    if git(top, "rev-list", "--full-history", "-1", commit, "--", ".orchestrate") != "":
        raise Refusal("private .orchestrate records must stay out of the repository backup history")


def verify_remote(run, remote, branch, commit):
    top = top_of(run.meta["root"])
    check_product_commit(top, commit)
    if commit_of(top, "HEAD") != commit:
        raise Refusal("backup needs the full commit ID of the checked out integration HEAD")
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", remote):
        raise Refusal("pass a configured remote name, never a URL")
    ref = f"refs/heads/{branch}"
    if git(top, "check-ref-format", ref) is None:
        raise Refusal("pass an exact branch name")
    destination = remote_digest(top, remote)
    if not destination:
        raise Refusal("backup requires one configured remote with the same fetch and push destination")
    for name, row in run.rows.items():
        if run.integrated(row):
            merged = row["integration"]["commit"]
            if merged and git(top, "merge-base", "--is-ancestor", merged, commit) is None:
                raise Refusal(f"HEAD does not contain the recorded integration of {name}")
    if git(top, "ls-remote", "--refs", "--exit-code", remote, ref) != f"{commit}\t{ref}\n":
        raise Refusal(f"could not verify {remote} {ref} at {commit}; check the remote before retrying any push")
    return {"remote": remote, "destinationDigest": destination, "branch": branch, "commit": commit}


def cmd_backup(args):
    with Lock(args.workspace):
        run = open_run(args)
        if not run.settings.get("seatPlan"):
            raise Refusal("backup receipts require a persistent seat plan")
        data = lifecycle_data(run)
        receipt = verify_remote(run, args.remote, args.branch, args.commit)
        record = sibling("repo_plan").inspect(run, git, revision=args.commit)
        receipt["planAndDecisionsIncluded"] = record.get("committed", False)
        data["backup"] = {**receipt, "verifiedAt": now()}
        lifecycle().save(run.workspace, data)
    return {"ok": True, "backup": backup_status(run, data), "delivery": run.goal["status"],
            "storage": sibling("persistence").run_health(run.workspace)}


def cmd_integrate(args):
    if args.ref and not args.commit:
        raise Refusal("--ref names the task's branch and goes with --commit; work done in place or landed by a pull "
                      "request is not read from a branch")
    if args.after and not args.merged:
        raise Refusal("--after goes with --merged: it names the commit just before the first one a pull request landed")
    with Lock(args.workspace):
        run = open_run(args)
        row, task = run.row(args.task), run.tasks.get(args.task)
        if task is None:
            raise Refusal(f"{args.task} is no longer in plan.json; run sync")
        if not changes_files(task):
            why = "is a verifier" if task.get("type") == "verifier" else "has no pathsAllowed"
            raise Refusal(f"{args.task} {why}, so it changes no files and has nothing to integrate")
        if not run.passed(row):
            raise Refusal(f"{args.task} has not passed: it is {row['status']} with status "
                          f"{row['resultStatus'] or 'none'}, or a verifier of its latest attempt has not passed. "
                          "Record only a task that next lists under toIntegrate")
        report = take_receipt(run, args.task, args.ref, args.in_place, args.merged, args.after)
        commit, top = None, top_of(run.meta["root"])
        mode = "in-place" if args.in_place else "merged" if args.merged else "commit"
        if mode == "merged":
            commit = report.get("commit") or args.merged
        elif mode == "commit":
            commit = commit_of(top, args.commit) if top else args.commit
            if commit is None:
                raise Refusal(f"--commit {args.commit} is not a commit in {top}; pass the commit on the integration "
                              f"branch that holds {args.task}'s work")
            if top and git(top, "merge-base", "--is-ancestor", report["tip"], commit) is None:
                raise Refusal(f"commit {commit[:12]} does not contain {report['ref']} ({report['tip'][:12]}); merge "
                              f"{args.task}'s branch keeping its commits, then record the merge commit")
        if report["ok"] is False:
            raise receipt_refusal(report)
        if mode == "commit" and top and (why := sibling("stack").integrate_fault(
                run, lifecycle_data(run), top, args.task, commit, report["tip"])):
            raise Refusal(why)
        if report["ok"] is None:
            run.attention(f"{args.task}: recorded as integrated with no receipt, because {report['reason']}; "
                          "its changed paths were not compared with its pathsAllowed")
        row["whereabouts"] = "in-place" if args.in_place else "branch"  # the lead found the work and brought it in
        if mode == "commit" and top:  # kept through rework, when these commits stay under the next merge
            entry = {"start": row["startCommit"], "tip": report["tip"], "commit": commit}
            row["landed"] = [*(e for e in row.get("landed", []) if e != entry), entry]
        row["integration"] = {"mode": mode, "commit": commit,
                              "ref": report.get("ref"), "tip": report.get("tip"), "attempt": row["attempts"],
                              "changed": len(report["changed"]) if report["ok"] else None, "at": now()}
        row["lastUpdate"] = now()
        run.save()
        return {"ok": True, "task": args.task, "integration": row["integration"],
                "receipt": report if report["ok"] else {"taken": False, "reason": report["reason"]},
                "toIntegrate": run.to_integrate()}


def cmd_close(args):
    with Lock(args.workspace):
        run = open_run(args)
        if run.tracks_closeout or (run.workspace / "lifecycle.json").exists() and any(
                lifecycle_data(run)[key] for key in ("grants", "operations")):
            # A legacy run whose lifecycle.json holds only classifications, such as a retained worker, still closes here.
            raise Refusal("reconcile first: use record-close for an observed archive, effect --intend archive for a new one")
        record, why = run.close_check(args.handle_id)
        if record is None:
            raise Refusal(f"{args.handle_id} is not a handle any dispatch recorded; pass the handle next lists under "
                          "toClose, or record an agent this run did not dispatch with adopt first")
        if run.settings.get("seatPlan") and args.handle_id in sibling_handles(run):
            raise Refusal("another run owns this handle")
        if args.handle_id in run.closed_handles():
            return {"ok": True, "agentId": args.handle_id, "unchanged": True}
        if why:
            raise Refusal(f"{args.handle_id} is not safe to close yet: {why}. If already archived, observe its "
                          "archive status and reconcile the receipt without another effect")
        if run.asks_first(record) and not args.owner_agreed:
            why = "this run did not dispatch it, so nothing here shows that its work is saved" \
                if record.get("adopted") is not None else "this run's authority says to ask before you close a worker"
            raise Refusal(f"{args.handle_id} is closed only after the owner agrees: {why}. Ask the owner through "
                          f"decision-needed, then repeat this command with --owner-agreed. Leave {args.handle_id} "
                          "open until then")
        closed = {"at": now(), "ownerAgreed": bool(args.owner_agreed)}
        for entry in [entry for row in run.rows.values() for entry in row["history"]] + run.adopted:
            if entry["agentId"] == args.handle_id:
                entry["closed"] = dict(closed)
        run.save()
        return {"ok": True, "agentId": args.handle_id, "task": record["task"], "closed": closed,
                "toClose": run.to_close()}


def cmd_adopt(args):
    """Record a delegate that belongs to this work and that no dispatch recorded, so the run
    can list it for closing."""
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        if args.handle_id in sibling_handles(run):
            raise Refusal("another run owns this handle; reconcile it there instead of adopting it")
        if any(r["reserved"].get("send", {}).get("handle") == args.handle_id for r in run.reserved()):
            raise Refusal("this handle has a pending send; confirm delivery or non-delivery before adoption")
        if args.handle_id in run.allocation.handles:
            raise Refusal("this worker belongs to a reserved launch; reconcile it instead of adopting it")
        note = " ".join(args.note.split())
        if not note:
            raise Refusal("--note is empty; say what the agent did and where its work is, in a sentence the owner "
                          "can check")
        if args.handle_id == run.meta["writer"]:
            raise Refusal(f"{args.handle_id} is you, the lead; adopt records another agent")
        used = next((r["name"] for r in run.rows.values() for entry in r["history"]
                     if entry["agentId"] == args.handle_id), None)
        if used:
            raise Refusal(f"{args.handle_id} already ran {used} in this run, so next lists it under toClose by itself "
                          "once nothing more is needed from it")
        if any(entry["agentId"] == args.handle_id for entry in run.adopted):
            return {"ok": True, "agentId": args.handle_id, "unchanged": True}
        kind = agent_kind(run, args.handle_kind)
        if kind["term"] != "delegate":
            raise Refusal(f"a {kind['native']} is not an agent you close: " + (
                "it is your own work" if kind["term"] == "lead" else "it ends by itself when it returns its result"))
        entry = {"agentId": args.handle_id, "handleKind": kind["native"], "note": note, "at": now(), "closed": None}
        run.adopted.append(entry)
        run.save()
        return {"ok": True, "adopted": entry, "toClose": run.to_close()}


def unowned_paths(run):
    """Paths changed in the run's checkout since its baseline that no task in plan.json may change."""
    top, baseline = top_of(run.meta["root"]), run.meta["baseline"]
    if not top or not baseline:
        return []
    try:
        changed = changed_since(top, baseline, run)
    except Refusal:
        return []
    allowed = [glob for task in run.tasks.values() for glob in task.get("pathsAllowed") or []]
    return [path for path in changed if not matches(allowed, path)]


def yes(value):
    return "yes" if value else "no"


def authority_line(authority):
    if authority is None:
        return "No authority on record: ask the owner before you push, open a pull request or close an agent."
    limits = ", ".join(authority["offLimits"]) or "none named"
    close = "only after the owner agrees" if authority.get("closeWorkers") is False else "yourself"
    merge = "Merge only checked stacked branches." if authority.get("mergeStack") else "Merging needs a grant."
    return (f"Authority: push branches {yes(authority.get('pushBranches'))}; open a pull request "
            f"{yes(authority.get('openPullRequest'))}; off limits: {limits}; close finished workers {close}. {merge}")


def report_text(run, out):
    """The report as Markdown, from what the files show. Mid-run it says where the run stands; settled, it
    is the base of the lead's final report."""
    live = [r for r in run.observed_rows(out.get("lifecycle")) if r["status"] != "pruned"]
    trouble = {}
    for item in out["exhausted"]:
        trouble[item["task"]] = f"needs review after attempt {item['attempts']}: {item['reason']}"
    for r in live:
        if r["type"] == "verifier" and r["status"] == "handed-off" and r["resultStatus"] in ("failed", "blocked"):
            target = run.tasks.get(r["name"], {}).get("verifies") or "the integrated result"
            trouble.setdefault(r["name"], f"reported {r['verification']} on {target} ({r['handoffPath']})")
        elif r["status"] == "handed-off" and r["resultStatus"] is None:
            trouble.setdefault(r["name"], f"its handoff could not be read ({r['handoffPath']}); ask for a resend")
        elif r["status"] == "error":
            trouble.setdefault(r["name"], "its last attempt ended in an error")
    for name, why in (out["held"] | out["leadHolds"]).items():
        trouble.setdefault(name, why)
    for name in out["unlocated"]:
        trouble.setdefault(name, "passed with no branch outside your checkout, so where its work is is unknown")
    stalled = {item["task"] for item in out["stalled"]}  # dispatched, and its agent was not at work when last seen
    running = [r for r in live if r["status"] == "running" and r["name"] not in stalled]
    unseen = {row["name"] for row in running if run.sighting(row) == "unknown"}
    removed = [r for r in run.rows.values() if r["status"] in ("pruned", "cancelled")]
    retrying = {item["task"] for item in out["retry"]}
    counts = {}
    for r in live:
        files = changes_files(run.tasks.get(r["name"], {}))
        verdict = r["type"] == "verifier" and r["resultStatus"] == "success" and not run.stale(r) \
            and not run.moved(r)
        group = ("superseded" if r["name"] in out["superseded"] else "on hold" if r["name"] in out["externalHolds"] else
                 "stalled" if r["name"] in stalled else "not seen lately" if r["name"] in unseen else
                 "running" if r["status"] == "running" else "removed" if r["status"] == "cancelled" else
                 "in trouble" if r["name"] in trouble else "integrated" if run.integrated(r) else
                 "passed, not integrated" if files and run.passed(r) else
                 "done" if run.passed(r) or verdict else "to retry" if r["name"] in retrying else
                 "awaiting its check" if r["status"] == "handed-off" and r["resultStatus"] == "success" else
                 "held by a decision" if r["name"] in out["awaitingDecision"] else "waiting or ready")
        counts[group] = counts.get(group, 0) + 1
    order = ("integrated", "passed, not integrated", "done", "running", "not seen lately", "stalled",
             "awaiting its check", "to retry",
             "held by a decision", "waiting or ready", "in trouble", "on hold", "superseded", "removed")
    tally = ", ".join(f"{counts[group]} {group}" for group in order if counts.get(group))
    limits = run.settings["limits"]
    lead = out["leadModel"]
    goal = (run.plan.get("goal") or "").strip().splitlines()
    head = "Final report" if out["settled"] else "Progress"
    pruned = len([r for r in removed if r["status"] == "pruned"])
    lines = [f"# {head}: {run.meta['runId']}", "", f"Goal: {goal[0] if goal else '(none on record)'}", "",
             f"As of {now()[:16].replace('T', ' ')} UTC. {len(live)} task(s): {tally or 'none'}"
             f"{f'; {pruned} removed from the plan' if pruned else ''}.", ""]
    if out["leadsWord"]:
        lines += [out["leadsWord"], ""]
    if "lifecycle" in out:
        inventory = out["lifecycle"]["counts"]
        backup = out["backup"]
        if backup:
            saved = backup["lastVerified"]
            last = (f"{saved['remote']}/{saved['branch']} at {saved['commit']} on {saved['verifiedAt']}"
                    if saved else "none verified")
            lines += [f"Last Git backup: {last}. HEAD matches: {backup['headMatches']}. "
                      f"Destination matches: {backup['destinationMatches']}. "
                      f"Uncommitted changes: {backup['uncommitted']}.", ""]
        lines += [f"Private recovery: {out['storage']['class']}. Goal status: {out['delivery']}.", ""]
        lines += [f"Goal accepted: {out['goalAccepted']}. Worker closeout: {out['closeout']}.",
                  f"Evidence gaps: {len(out['quality']['gaps'])}. Finished workers still open: {inventory['finishedStillOpen']}. "
                  f"Approvals: {inventory['pendingApprovals']}. Unknown workers: {inventory['unknown']}.", ""]
    if out["settled"]:
        lines += ["## Tasks", "", "| Task | Kind | Model that ran | Attempts | Verification | Integrated | PR |",
                  "|---|---|---|---|---|---|---|"]
        for r in live:
            models = " then ".join(dict.fromkeys(entry["model"] for entry in r["history"])) or "never ran"
            label = r["verification"] or "none"
            if r["type"] == "verifier":
                given = "its own verdict"
            else:
                checked = [v["name"] for v in run.verifiers(r["name"]) if v["resultStatus"] == "success"
                           and v["verifiedAttempt"] == r["attempts"]]
                given = f"verifier {', '.join(checked)}" if checked else ("the worker" if r["verification"] else "")
            merged = (r["integration"]["commit"][:12] if r["integration"]["commit"] else "in place") \
                if run.integrated(r) else ("not integrated" if changes_files(run.tasks.get(r["name"], {})) else "-")
            pull = f"#{r['prNumber']}" if r["prNumber"] else "-"
            lines.append(f"| {r['name']} | {r['type']} | {models} | {r['attempts']} | {label}"
                         f"{f' ({given})' if given else ''} | {merged} | {pull} |")
        finals = [r for r in live if run.final(r)]
        lines += ["", "## Final check", ""]
        for r in finals:
            stale = (" (stale: later work finished after it started)" if run.stale(r) else
                     f" (stale: {run.moved(r)})" if run.moved(r) else "")
            where = f", {r['handoffPath']}" if r["handoffPath"] else ""
            lines.append(f"- {r['name']}: {r['verification'] or 'no verdict'}{stale}{where}")
        lines += [] if finals else ["- The plan has no final check."]
        accept = out["acceptance"]
        if accept["state"] == "accepted" and not accept["release"]:
            lines.append("- Release acceptance: not-accepted (only the revision before closeout was checked)")
        else:
            lines.append(f"- Release acceptance: {accept['state']}" + (f" ({'; '.join(accept['blockers'])})" if accept["blockers"] else ""))
        lines += ["", "## Failed or removed", ""]
        gone = [f"- {name}: {why}" for name, why in trouble.items()] + \
               [f"- {r['name']}: {r['status']}" for r in removed]
        lines += gone or ["- Nothing."]
        still = []
        for r in run.rows.values():
            for entry in r["history"]:
                kind = run.kind_of(entry["handleKind"]) or {}
                text = f"- {entry['agentId']} ({entry['handleKind']}, {r['name']})"
                if kind.get("term") == "delegate" and not entry["closed"] and text not in still:
                    still.append(text)
        still += [f"- {entry['agentId']} ({entry['handleKind']}, adopted: {entry['note']})"
                  for entry in run.adopted if not entry["closed"]]
        lines += ["", "## Agents still open", ""] + (still or ["- None."])
        lines += ["", "## Authority on record", "", authority_line(run.may())]
    else:
        if running:
            lines += ["## Dispatched", ""]
            def seen(r):
                look = r["inspected"]
                if r["handleTerm"] == "lead":
                    return ""
                if look is None:
                    return "; its agent has not been inspected since dispatch"
                return f"; its agent was {look['state']} when inspected at {look['at'][:16].replace('T', ' ')} UTC"
            def late(r):
                over = {item["task"]: item["hours"] for item in out["overdue"]}
                return (f"; overdue, running {over[r['name']]} h" if r["name"] in over else "")
            lines += [f"- {r['name']}: {r['handleKind']} {r['agentId']} on {r['model']}, attempt {r['attempts']}, "
                      f"dispatched {hours_since(r['startedAt'], run.at):.1f} h ago{seen(r)}{late(r)}" for r in running]
            lines.append("")
        if out["waiting"]:
            lines += ["## Waiting", ""]
            lines += [f"- {name} waits on {', '.join(unmet)}" for name, unmet in out["waiting"].items()]
            lines.append("")
        needs = [f"- {name}: {why}" for name, why in trouble.items()]
        needs += [f"- {item['task']} is stalled: its agent was {item['state']} when inspected at "
                  f"{item['at'][:16].replace('T', ' ')} UTC" + (f" ({item['note']})" if item["note"] else "")
                  for item in out["stalled"]]
        needs += [f"- {item['task']}: nothing has shown its agent at work for {item['minutes']} minutes; inspect it"
                  for item in out["toInspect"]]
        needs += [f"- {item['task']} is overdue: running {item['hours']} h" for item in out["overdue"]]
        needs += [f"- the final check {r['name']} passed but no longer counts: {run.moved(r) or ', '.join(run.stale(r))}"
                  for r in live if run.final(r) and (run.moved(r) or run.stale(r))]
        unowned = unowned_paths(run)
        if unowned:
            needs.append(f"- {len(unowned)} changed path(s) no task may change: {', '.join(unowned[:5])}"
                         f"{', ...' if len(unowned) > 5 else ''}")
        if out["toClose"]:
            needs.append(f"- {len(out['toClose'])} finished agent(s) still open: "
                         f"{', '.join(item['agentId'] for item in out['toClose'])}")
        lines += ["## Needs you or the owner", ""] + (needs or ["- Nothing."])
    spent = out["launches"]["used"]
    workers = {**out["workers"], **out["agentStates"]}
    hours = f" of {limits['hours']}" if limits["hours"] else " (no budget set)"
    changes = recent_changes(run)
    if changes:
        lines += ["", "## Recent changes", ""] + [f"- {at[:16].replace('T', ' ')} UTC: {what}" for at, what in changes]
    on_lead = f" ({', '.join(lead['tasks'])})" if lead["tasks"] else ""
    lines += ["", "## Totals", "",
              f"- Launches: {spent}, retries included.",
              f"- Workers at once: at most {limits['concurrent']}. Open now: {workers['running']} dispatched "
              f"({workers['working']} working, {workers['unknown']} unconfirmed, "
              f"{workers['stalled']} stalled) and {workers['finishedStillOpen']} finished but not closed.",
              f"- Hours: {out['elapsedHours']}{hours}.",
              f"- On the lead's model: {lead['dispatches']} of {lead['of']} dispatch(es){on_lead}."]
    lines += [f"- {name} on hold: {why}" for name, why in out["externalHolds"].items()]
    lines += [f"- {name} replaced by {', '.join(info['by'])}." for name, info in out["superseded"].items()]
    if out["actions"] or out["gates"]:
        lines += ["", "## Next, as the recorder sees it", ""]
        labels = {"launch": "Launch", "integrate": "Integrate", "close-worker": "Close", "stale-worker": "Inspect",
                  "uninspected-worker": "Inspect", "stalled-worker": "Restart or replace"}
        retries = {r["task"]: r for r in out["retry"]}
        for item in out["actions"]:
            kind, subject = item["type"], item["subject"]
            label = item["what"]
            if item["run"] == run.workspace.name and not (out.get("pause") or run.retired_for_cleanup()):
                if kind == "launch" and subject in retries:
                    retry = retries[subject]
                    label = f"Retry: {subject} (attempt {retry['attempt']} of {retry['of']})"
                elif kind in labels:
                    label = f"{labels[kind]}: {subject}"
            said = "" if item["do"].startswith(label) else f"{label}. "
            lines.append(f"- {said}{item['do']} <!-- {item['id']} -->")
        lines += [f"- {item.get('what') or item['condition']}. {item.get('recovery', '')}".rstrip() for item in out["gates"]]
    decided = decisions_section(run, out)
    lines += decided
    lines += ["", "## What the recorder cannot know", "",
              "- What is pushed or published: the files hold branch names, not what is on the remote."]
    if not decided:
        lines += ["- What you decided without asking the owner.", "- What the owner still has to decide."]
    return "\n".join(lines) + "\n"


RECENT = 4  # the most changes the report lists; state.json holds the full account


def recent_changes(run, limit=RECENT):
    """The latest moments in the run, newest first, as (time, what): each dispatch, finished attempt, integration
    and close, and the lead's own attention log. All of it comes from state.json."""
    found = []
    for r in run.rows.values():
        for entry in r["history"]:
            who = f"{r['name']} attempt {entry['attempt']}"
            found.append((entry["startedAt"], f"{who} was dispatched to {entry['handleKind']} {entry['agentId']}"))
            if entry.get("finishedAt"):
                found.append((entry["finishedAt"], f"{who} {entry.get('result', 'ended')}"
                              + (f" ({r['resultStatus']}, {r['verification'] or 'no verification'})"
                                 if entry["attempt"] == r["attempts"] and r["resultStatus"] else "")))
            if entry["closed"]:
                found.append((entry["closed"]["at"], f"{entry['agentId']} was closed"))
        if r["integration"]:
            found.append((r["integration"]["at"], f"{r['name']} was integrated"))
    found += [(item["at"], item["message"]) for item in run.state["attention"]]
    newest = sorted(found, key=lambda item: datetime.fromisoformat(item[0]), reverse=True)
    return newest[:limit]


RULING_WIDTH = 160  # the most characters of a ruling the report prints; the ledger holds the owner's full words


def decisions_section(run, out):
    """The report's Decisions section, as lines, one per entry: none when the run has no ledger or an empty one.
    A ruling is flattened to one line and cut at RULING_WIDTH, and an open ask that has a notes file ends with
    the address its notes are published at, or with that file's path when the ledger records no address."""
    if run.ledger_fault:
        return ["", "## Decisions", "", f"- The ledger cannot be read, so no task starts until it is repaired: "
                                        f"{run.ledger_fault}"]
    entries = run.ledger["entries"] if run.ledger else []
    if not entries:
        return []
    lines = ["", "## Decisions", "", out["decisions"]["summary"]]
    lines.extend(sibling("decisions").owed_lines(run.ledger))

    def shown(entry):
        seen = entry["shown"]
        if not sibling("decisions").delivered(entry):
            return "not yet shown to the owner"
        return f"shown to the owner {seen['at']}" + (f" in {seen['where']}" if seen["where"] else "")

    one_line = sibling("decisions").one_line  # the same cut the ledger's rendered page makes

    def question(entry):
        return one_line(entry["question"])

    def notes(entry):
        path = sibling("decisions").notes_path(run.ledger_file, entry["id"])
        if not path.is_file():
            return ""
        address = run.ledger["notesPublished"]
        return f" Notes: {address.replace(sibling('decisions').EACH, entry['id']) if address else path}"

    order = [ask["id"] for ask in run.asks]
    opened = sorted((e for e in entries if e["kind"] == "ask" and e["status"] == "open"),
                    key=lambda e: order.index(e["id"]))
    standing = [e for e in entries if sibling("decisions").in_force(e) == "choice"]
    ruled = [e for e in entries if e["ruling"] is not None]
    def held(entry):
        names = [name for name in run.tasks if any(ask["id"] == entry["id"] for ask in run.holds(name))]
        return f" Holds this run's {', '.join(names)}." if names else ""

    if opened:
        lines += ["", "Open asks in the repository's ledger, in priority order:", ""]
        lines += [f"- {e['id']}: {question(e)} Blocks {', '.join(e['blocks']) or 'nothing'}; {shown(e)}.{held(e)}"
                  f"{notes(e)}" for e in opened]
    if standing:
        lines += ["", "Decided without the owner, still standing:", ""]
        lines += [f"- {e['id']}: {question(e)} ({shown(e)})" for e in standing]
    if ruled:
        lines += ["", "Rulings, each cut to one line (the ledger holds the owner's full words):", ""]
        for e in sorted(ruled, key=lambda e: datetime.fromisoformat(e["ruling"]["at"].replace("Z", "+00:00"))):
            verb = sibling("decisions").ruling_label(e)
            lines.append(f"- {e['id']}: {question(e)} {verb} {e['ruling']['at'][:10]}: \"{one_line(e['ruling']['text'], RULING_WIDTH)}\"")
    return lines


def cmd_report(args):
    """The report for the owner: it writes the same two files every save refreshes, and moves the owner's cursor,
    so next's sinceReport counts from now."""
    with Lock(args.workspace):
        run = Run(args.workspace)
        run.plan_current()
        out = run.write_views(reported=True)
        sibling("persistence").saved(run.workspace)
    return {"ok": True, "report": str(run.report_path()), "status": str(run.status_path()), "settled": out["settled"],
            **({"leadsWord": out["leadsWord"]} if out["leadsWord"] else {})}


def handoff_problems(text, verifier=False, target=None, candidate=None):
    """Every reason the recorder would not take this handoff as written, by the recorder's own parser: its
    problems, then each heading it reads that is missing. candidate is the full commit a final check was sent;
    the handoff must then name it under ## Target."""
    found = read_handoff(text, verifier=verifier, target=target, bound=bool(candidate))
    missing = [heading for heading in READ_HEADINGS[verifier] if not values(text, heading)]
    problems = list(found["problems"]) + [f"no line `## {heading}` with a value under it" for heading in missing]
    if candidate and verifier and found["checked"] and not candidate.lower().startswith(found["checked"]):
        problems.append(f"## Target names commit {found['checked']}, not the candidate {candidate} the brief named")
    return found, problems


def cmd_handoff(args):
    """Worker-side: write a handoff the recorder reads, or check one before sending it. Nothing here touches a run."""
    if args.handoff_command == "check":
        try:
            text = Path(args.file).read_text(encoding="utf-8")
        except OSError as err:
            raise Refusal(f"cannot read the handoff file: {err}")
        found, problems = handoff_problems(text, args.verifier, args.target, args.candidate)
        report = {"ok": not problems, "file": args.file, "kind": "verifier" if args.verifier else "worker",
                  "status": found["status"], "verification": found["verification"], "branch": found["branch"],
                  "commit": found["commit"], "checked": found["checked"], "problems": problems}
        if problems:
            raise Refusal(f"the lead's recorder would not read {args.file}: {'; '.join(problems)}. Correct it and check "
                          "it again before you send it, so the lead does not have to ask for a resend", report)
        return report
    if args.verifier:
        if not (args.target and args.verification and args.ran and args.finding):
            raise Refusal("a verifier's handoff needs --target, --verification, at least one --ran and at least one "
                          "--finding")
        where = f"`{args.target}`" + (f" at `{args.at}`" if args.at else "")
        parts = [("Verification", [args.verification]), ("Target", [where]),
                 ("What I ran", [f"- {item}" for item in args.ran]),
                 ("Findings", [f"- {item}" for item in args.finding]),
                 ("Notes", [f"- {item}" for item in args.note] or ["- None."])]
    else:
        if not (args.status and args.verification and args.did) or not (args.branch or args.no_branch):
            raise Refusal("a worker's handoff needs --status, --verification, --branch or --no-branch, and at least "
                          "one --did")
        branch = "(no branch)" if args.no_branch else args.branch
        if args.commit and not args.no_branch:
            branch += f" at {args.commit}" + (" (not pushed)" if args.not_pushed else "")
        parts = [("Status", [args.status]), ("Branch", [branch]), ("What I did", [f"- {item}" for item in args.did]),
                 ("Verification", [args.verification]), ("Notes", [f"- {item}" for item in args.note] or ["- None."]),
                 ("Suggested follow-ups", [f"- {item}" for item in args.follow_up] or ["- None."])]
    if args.findings is None:
        raise Refusal("pass --findings with a JSON array, [] only if there are no reports")
    for heading, lines in parts:
        if heading == "Notes":
            lines[:0] = [f"Findings: {args.findings}", *([f"Decisions: {args.decisions}"] if args.decisions else [])]
    text = "\n\n".join("\n".join([f"## {heading}", *lines]) for heading, lines in parts) + "\n"
    found, problems = handoff_problems(text, bool(args.verifier), None, args.candidate)
    if problems:
        raise Refusal(f"nothing was written: the handoff would not read: {'; '.join(problems)}", {"ok": False,
                      "problems": problems})
    Path(args.out).write_text(text, encoding="utf-8")
    return {"ok": True, "written": args.out, "status": found["status"], "verification": found["verification"],
            "branch": found["branch"], "commit": found["commit"], "checked": found["checked"], "problems": []}


def cmd_diagnostic(args):
    health = sibling("health")
    with Lock(args.workspace):
        run = open_run(args)
        try:
            if args.repaired is not None:
                if not args.repaired.strip() or not health.repair(run.workspace, args.writer, args.action, args.input_digest):
                    raise Refusal("supply a successful repair check and the exact current fault's action and input digest")
                return {"ok": True, "cleared": args.action}
            actions = stop_check(run, run.overview(across=False))["refusals"]
            if not any(item.get("id") == args.action and item.get("inputDigest") == args.input_digest for item in actions):
                raise Refusal("the same action and prerequisites did not recur on reload; follow next instead")
            health.record(run.workspace, args.writer, args.action, args.input_digest, args.failed, args.reason)
            return {"ok": True, "suppressed": args.action, "party": "recorder maintainer"}
        except OSError as err:
            raise Refusal(health.diagnostics.MANUAL) from err


def scan_member(args, run, leading, pointers, limits, progress):
    marker = run.workspace / "watchdog.paused"
    if args.pause_watchdog:
        if args.handle and run.meta.get("watchdog") is True and not marker.exists():
            marker.touch(exist_ok=False)
        return True
    ws = shell_word(run.workspace.resolve())
    if args.watchdog:
        if not args.handle or not run.watchdog_enabled() or run.hours_left() == 0:
            return False  # a skipped evaluation cannot clear a previous fault
        edited = run.plan_edited()
        if edited:
            pointers.append(f"{ws} (review unsynced plan before continuing)")
        else:
            out = run.overview(across=False)
            report = stop_check(run, out, automatic=True)
            progress[run.workspace.name] = run.progress(out)
            if report["verdict"] != "continue":
                return True
            kinds = sorted({item["kind"] for item in report["refusals"]})
            if out["reserved"]:
                kinds.append("reserved")
            first = report["refusals"][0]
            action = f"; first: {first['type']} {first['id']}" if "type" in first else ""
            pointers.append(f"{ws} ({', '.join(kinds)}{action})")
        limits.append(run.watchdog_limit())
        return not edited
    if marker.exists() and not args.paths:
        pointers.append(f"{ws}: watchdog.paused suspends automatic recovery only. Check the full instruction. "
                        "Use sync --watchdog only if continued monitoring is confirmed.")
    if run.meta["writer"] not in leading and not run.overview(across=False)["settled"]:
        pointers.append(str(run.workspace.resolve()) if args.paths else
                        f"You lead orchestrated run {run.meta['runId']} as {run.meta['writer']}, and it is not "
                        f"finished. Before anything else run `{CLI} next {ws}`: its output restores the run's "
                        f"state, rules and next steps. Read {SKILL_TEXT} if you no longer hold the skill's text.")
    return True


def cmd_leads(args):
    """Keep the plain CLI contract. Protocol 2 adapters require a positive receipt even for an empty scan."""
    if args.hook_protocol is not None or args.hook_skill:
        if args.hook_protocol != 2 or not args.hook_skill or Path(args.hook_skill).resolve() != SKILL:
            raise Refusal("hook binding mismatch")
    store, diag = sibling("persistence"), sibling("health").diagnostics
    records = Path(args.root) / ".orchestrate"
    mode = "watchdog" if args.watchdog else "pause" if args.pause_watchdog else "paths" if args.paths else "entry"
    pointers, limits, leading, progress, faults = [], [], set(), {}, []
    if mode in ("entry", "paths"):
        texts, paths, leading = store.pointers(args.root, args.handle, CLI, SKILL_TEXT, args.store, args.hook,
                                              args.hook_protocol, args.hook_skill)
        pointers = paths if args.paths else texts
    try:
        previous = diag.read(records, args.handle)
        manual = False
    except diag.ERRORS:
        previous, manual = [], True
    held = {item["scope"] for item in previous if item["operation"].endswith("-pause")}
    if mode == "entry" and not args.hook_protocol:
        pointers.extend(diag.notices(records, args.handle))
    expected = set()
    if args.handle:
        lead, _, _ = store.find_lead(records, args.handle)
        if lead:
            goals, _ = store.goals_of(records, lead["id"])
            expected = {name for goal in goals for name in goal.get("members", [])
                        if name and name != ".." and Path(name).name == name}
    try:
        found = {path.name for path in records.iterdir() if (path / "state.json").exists()}
    except FileNotFoundError:
        found = set()
    operation = f"scan-{mode}"
    for name in sorted(expected | found):
        workspace = records / name
        scope = diag.identity(name)
        if args.watchdog and ("lead" in held or scope in held):
            continue  # a failed suspension cannot authorize another automatic wake
        owned = name in expected or args.handle is None
        try:
            if workspace.is_symlink():
                raise ValueError
            if not owned:
                owned = json.loads((workspace / "state.json").read_bytes())["run"]["writer"] == args.handle
                if not owned:
                    continue
            run = Run(workspace)
            if args.handle is not None and run.meta["writer"] != args.handle:
                raise ValueError
            checked = scan_member(args, run, leading, pointers, limits, progress)
        except Exception:
            if not owned:  # no writer or membership links it to this handle
                continue
            if not args.handle:  # an inventory has no single lead whose private storage it can change
                if mode == "entry":
                    pointers.append(f"Orchestrating-work recovery fault: check {shell_word(workspace)} manually.")
                continue
            try:
                fault = diag.save(records, args.handle, operation, scope, "unchecked")
                faults.append(fault)
                if mode == "entry":
                    pointers.append(f"{shell_word(workspace)}: {diag.describe(fault)}")
            except OSError:
                manual = True
        else:
            if checked and previous:
                try:
                    diag.clear(records, args.handle, operation, scope)
                except OSError:
                    manual = True
    result = None
    if limits and not manual:
        message = ("Orchestration watchdog: respect any pause or stop request. Read next and stop-check for "
                   "these runs. Reconcile existing launches and collect results before retrying. Continue within the "
                   "original authority and limits, or report the blocker.\n" + "\n".join(pointers))
        result = {"message": message, "limit": min(limits), "progress": plan_digest(progress)}
    elif mode in ("entry", "paths"):
        result = ("\n" if args.paths else "\n\n").join(pointers)
    if args.hook_protocol:
        return json.dumps({"hookProtocol": 2, "result": result, "faults": faults, "manual": manual})
    if manual:
        return diag.MANUAL
    if mode in ("watchdog", "pause"):
        if faults:
            return json.dumps({**(result or {}), "faults": faults})
        return json.dumps(result) if result else ""
    return result


def run_overview(workspace, at=None):
    """Project this run's outstanding obligations for the resume card."""
    run = Run(workspace, at)
    out = run.overview(across=False)
    if run.limits:
        # Resume reads quality solely to request missing evidence. next still shows every failed check.
        out.pop("quality")
    return {**out, "settingsRevision": run.meta["settingsRevision"]}


def cmd_resume(args):
    root = Path(args.root).resolve()
    at = datetime.now(timezone.utc)
    card = sibling("persistence").resume(root, args.handle, lambda ws: run_overview(ws, at), CLI, SKILL_TEXT,
                                         args.store, args.hook, args.page,
                                         getattr(args, "hook_protocol", None), getattr(args, "hook_skill", None))
    if args.page is None and not card.get("role") and not card.get("faults"):
        plans = git(root, "grep", "-l", "^<!-- orchestration-plan: ", "HEAD", "--", "docs/plans/*.md")
        if plans:
            card["repositoryPlans"] = len(plans.splitlines())
            card["next"] = ("Read the active plans under docs/plans/ and the repository decision ledger. "
                            "Check which work belongs to you. Recover private state before using old assignments "
                            "or grants; the plans alone do not assign leadership.")
    return card


def cmd_checkpoint(args):
    store = sibling("persistence")
    records = Path(args.root).resolve() / ".orchestrate"
    with store.records_lock(records):
        lead, _, fault = store.find_lead(records, args.handle)
        if fault or lead is None:
            raise Refusal(fault or f"{args.handle} has no lead record under {records}")
        store.checkpoint(records, lead["id"])
    return {"ok": True, "lead": lead["id"], "storage": store.health(records, lead)}


def cmd_restore(args):
    return sibling("persistence").restore(args.root and Path(args.root).resolve(), args.handle, args.store)


def cmd_import(args):
    return sibling("persistence").import_runs(Path(args.root).resolve(), args.handle)


def standing_rules(workspace):
    """The rules a lead that lost the skill's text would break, built from the run's own files:
    state.json when there is one, plan.json before init."""
    def load(name):
        try:
            data = json.loads((Path(workspace) / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}
    state = load("state.json")
    meta = state.get("run")
    meta = meta if isinstance(meta, dict) else {}
    authority = None if "authority" in meta else load("plan.json").get("authority")
    if meta.get("authority"):
        recorded = intake.recorded_view.set(True)  # as next reads the run
        try:
            authority = Run(workspace).may()
        except (Refusal, lifecycle().LifecycleError, sibling("persistence").Refusal, OSError, ValueError, KeyError, TypeError):
            pass  # The command says what is wrong. Until it is put right, the lead asks.
        finally:
            intake.recorded_view.reset(recorded)
    if not (isinstance(authority, dict) and isinstance(authority.get("offLimits"), list)):
        authority = None
    writer = meta.get("writer") if isinstance(meta.get("writer"), str) else None
    ledger, _ = ledger_path(meta.get("root") if isinstance(meta.get("root"), str) else None)
    record = f"{DECISIONS_CLI} <command>" + (f" --ledger {shell_word(ledger)}" if ledger else "")
    tasks = state.get("tasks")
    reconcile = bool(load("lifecycle.json").get("observations")) or (
        isinstance(tasks, list) and any(isinstance(t, dict) and t.get("reserved") for t in tasks))
    return [f"Only you, the lead{f' {writer}' if writer else ''}, record in this run; agents report to you.",
            "Follow next for each reservation. Check holds and receipts first. Never resend an uncertain brief." if reconcile else
            "Reserve first. For seated work, confirm the seat and run dispatch --prepare before sending. Confirm delivery, then dispatch.",
            "Save each agent's final message to a file unedited and pass that file to complete.",
            "Running only means dispatched: before calling a task running, inspect its agent; idle with no handoff "
            "is stalled.",
            "Every write needs --seen with the token from a next run after the last change.",
            "Ask the owner anything only through the decision-needed skill.",
            f"Decisions: `{record}`. Use claim-card before sending, reconcile-card after delivery and "
            f"{'decisions.py answer then link-ruling' if meta.get('reader') is False else 'reply-card'} "
            "for answers. Give the summary line.",
            authority_line(authority),
            f"If you no longer hold the skill's text, read {SKILL_TEXT} before your next step."]


def cmd_reassess(args):
    with Lock(args.workspace):
        run = open_run(args)
        row = run.row(args.task)
        if args.task in run.slots or run.superseded(args.task) or row["status"] in ("running", "pruned") or not row["history"]:
            raise Refusal("reassess only an unsuccessful, unreserved task")
        if row["status"] != "pending" and not run.retry_reason(row):
            raise Refusal("no retry is due for this task")
        previous = row["history"][-1]
        evidence, approach = (" ".join(value.split()) for value in (args.evidence, args.approach))
        if len(evidence.split()) < 3 or len(approach.split()) < 3 or evidence.casefold() == approach.casefold():
            raise Refusal("describe the failure evidence and the different approach separately")
        if previous.get("reassessment") or any(a.get("reassessment", {}).get("approach", "").casefold() == approach.casefold()
                                                for a in row["history"]):
            raise Refusal("this attempt was already reassessed or the approach was already tried; replan")
        previous["reassessment"] = {"evidence": evidence, "approach": approach}
        if args.capability_failure:
            previous["reassessment"]["capabilityFailure"] = True
        run.attention(f"Reassessed {args.task} after attempt {row['attempts']}: {evidence}. Next: {approach}")
        run.save()
        return {"ok": True, "task": args.task, "approach": approach}


def cmd_note(args):
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        run.attention(args.message)
        run.save()
        return {"ok": True}


def cmd_intake(args):
    with Lock(args.workspace):
        run = open_run(args)
        inbox = ((args.command == "intake-sync" and args.role == "lead") or
                 (args.command == "route" and args.disposition in ("status", "clarification", "lead", "hold")))
        if (run.lead["handle"] != args.writer or run.lead["status"] != "active"
                or (run.goal["status"] != "open" and not inbox)):
            raise Refusal("only the current lead can route work in an open goal")
        if run.withdrawn() and args.command in ("intake", "intake-sync", "assign-role"):
            raise Refusal("use an active member of this goal to receive specialist requests")
        intake = sibling("intake")
        if args.command == "claim-card":
            for key in args.decision:
                entry = sibling("quality").entry(run.ledger, key)
                sibling("amp_cards").check_launch_card(entry, run.goal["id"])
                intake.check_letter_card(run, entry)
                if intake.lead_host(run):
                    sibling("amp_cards").check_requirement_card(run, entry)
        data = lifecycle_data(run) if args.command == "assign-role" else None
        linked = set(run.goal.get("rulings", {}))
        result = args.transition(run, args, data) if data else args.transition(run, args)
        for key in run.goal.get("rulings", {}).keys() - linked:  # reply-card or link-ruling recorded it just now
            run.goal["rulings"][key]["recordedIn"] = {"run": run.workspace.resolve().name}
        given = {}
        if args.command in ("reply-card", "link-ruling") and "observation" in result:
            grants = lifecycle_data(run)
            given = intake.grant_by_letter(run, grants, result["observation"])
            data = grants if "grant" in given else None
        changed = intake.save(run, args.command, data=data)
        return {"ok": True, "unchanged": not changed, "receipt": result, **given}


def cmd_record(args):
    """Record a sourced instruction or a goal disposition, without granting authority for external actions."""
    store = sibling("persistence")
    with Lock(args.workspace):
        run = open_run(args)
        records = store.records_of(run.workspace)
        goal, lead = run.goal, run.lead
        intake = sibling("intake")
        host = intake.adapter(run)
        event = intake.event_for(run, args, host)
        intake.remember(run, event["observation"])
        path = store.goal_path(records, goal["id"])
        record = goal
        if args.kind == "release-lead":
            record, path = lead, store.lead_path(records, lead["id"])
        events = record.setdefault("directives", [])
        for prior in events:
            if prior.get("id") == event["id"] and prior.get("run") == event.get("run"):
                if not intake.same(prior["observation"], event["observation"]):
                    raise Refusal("conflicting source part; inspect the original")
                return {"ok": True, "unchanged": True, "id": prior["id"], "revision": prior["revision"]}
        if args.kind in ("directive", "correction"):
            if goal["status"] != "open":
                raise Refusal("record new work against an open goal")
            sibling("directives").reconcile(run, event, host)
        if args.kind in ("pause", "resume"):
            if goal["status"] != "open" or lead["status"] != "active" or lead["handle"] != args.writer:
                raise Refusal("only the current lead can pause or resume an open goal")
            if any(e["source"] == args.source_ref and e["kind"] in ("pause", "resume") for e in events):
                raise Refusal("that source message already records a different control")
            current = run.pauses.get(args.scope)
            if args.kind == "resume" and (not current or current["source"] != args.pause_ref):
                raise Refusal("--pause-ref must name the current pause, not an earlier or released pause")
        if args.kind in ("delivery", "withdraw") and goal["status"] != "open":
            raise Refusal(f"the goal is {goal['status']}; only an open goal is delivered or has runs withdrawn")
        if args.kind == "delivery":
            if run.pauses:
                raise Refusal("the owner paused this goal or a member run; record its release before delivery")
            out = run.overview()
            if not out.get("goalAccepted"):
                raise Refusal("delivery requires current, independent coverage of the integrated result: "
                              + "; ".join(run_gaps(out)))
            if not out["goalWide"]["accepted"]:
                raise Refusal("delivery requires every run of the goal to be accepted on current evidence: "
                              + "; ".join(out["goalWide"]["blockers"]))
            goal["status"] = "delivered"
            goal["evidence"], goal["amendments"], decided = [], [], set()
            for entry in out["goalWide"]["runs"]:
                if entry["state"] != "accepted":
                    continue
                each = run if Path(entry["workspace"]).resolve() == run.workspace.resolve() else Run(entry["workspace"])
                evidence = sibling("quality").evidence(each)
                if not evidence or any(c["state"] != "pass" for c in evidence):
                    raise Refusal(f"{entry['run']}: evidence changed during delivery; run next again")
                goal["evidence"] += evidence
                goal["amendments"] += [{**a, "run": entry["run"]} for a in each.quality["amendments"]]
                decided.update(key for c in each.quality["checks"] for key in c["rulings"])
            goal["decisions"] = sorted(decided)
            goal["runs"] = [{"run": e["run"], "state": e["state"]} for e in out["goalWide"]["runs"]]
        elif args.kind == "withdraw":
            out = run.overview(across=False)
            if out["intake"]:
                item = out["intake"][0]
                raise Refusal(f"resolve specialist request {item['id']} before withdrawing: {item['do']}")
            directives = sibling("directives")
            if out["directiveGaps"] or any(directives.disposition(run, d["id"]).get("kind") not in ("unaffected", "transfer")
                                           for d in directives.obligations(goal)):
                raise Refusal("transfer each directive to an active member or disclose why it no longer applies")
            busy = ([r["task"] for r in out["running"]] + [r["task"] for r in out["reserved"]]
                    + out.get("pendingEffects", []))
            if busy:
                raise Refusal(f"{', '.join(busy)} {'is' if len(busy) == 1 else 'are'} still in flight; complete, "
                              "release or settle each before the run is withdrawn")
            goal.setdefault("withdrawn", []).append({"run": run.workspace.name, "source": args.source_ref,
                                                     "principal": args.principal, "at": now()})
        elif args.kind == "cancel":
            goal["status"] = "cancelled"
        elif args.kind == "release-lead":
            goals, faults = store.goals_of(records, lead["id"])
            runs, broken = store.runs_of(records, {g["id"] for g in goals})
            if faults or broken or any(g["status"] == "open" for g in goals) or any(
                    not Run(ws).overview(across=False).get("closeout") for ws in runs):
                raise Refusal("resolve open goals and worker obligations before release or transfer the lead")
            lead["status"] = "released"
        events.append({**event, "at": now(), "revision": record["revision"] + 1})
        intake.save(run, "record")
        return {"ok": True, "record": str(path), "id": event["id"], "revision": record["revision"], "status": record["status"]}


def cmd_status(args):
    """status.json for the dashboard skill: the same file every save refreshes. --link-prefix is kept in
    report-cursor.json, so a refresh after it keeps the links."""
    with Lock(args.workspace):
        run = Run(args.workspace)
        run.plan_current()
        out = run.write_views(link_prefix=args.link_prefix, status_out=args.out)
        sibling("persistence").saved(run.workspace)
    path = Path(args.out) if args.out else run.status_path()
    return {"ok": True, "status": str(path), "tasks": len(run.rows),
            **({"leadsWord": out["leadsWord"]} if out["leadsWord"] else {})}


# --------------------------------------------------------------------------
# Worker lifecycle and authority: lifecycle.py decides, these commands record (references/lifecycle.md)
# --------------------------------------------------------------------------

def lifecycle():
    return sibling("lifecycle")


def lifecycle_data(run):
    return lifecycle().load(run.workspace)


def state_digest(run):
    return hashlib.sha256((run.workspace / "state.json").read_bytes()).hexdigest()


def sibling_handles(run, reserved_only=False):
    handles = set()
    for ws in sibling("persistence").run_dirs(run.workspace.resolve().parent):
        if ws != run.workspace.resolve():
            other = lifecycle().unpack_releases(read_json(ws / "state.json", "state.json"))
            member = ws.name in getattr(run, "goal", {}).get("members", [])
            index = run.starts if member else lifecycle().StartIndex({ws.name: lifecycle().load(ws)})
            handles.update(lifecycle().Allocation(index, ws.name, other["run"]["runId"], other["tasks"]).handles)
            if reserved_only and not member:
                continue
            handles.update(e["agentId"] for row in other["tasks"] for e in row.get("history", []))
            handles.update(e["agentId"] for e in other.get("adopted", []))
            handles.update(row["agentId"] for row in other["tasks"] if row.get("agentId"))
    return handles


def lifecycle_records(run):
    """The run's records as lifecycle.reconcile reads them: every attempt with its handle, seat and closure."""
    attempts = []
    for row in run.rows.values():
        for entry in row["history"]:
            latest = entry is row["history"][-1]
            attempts.append({"task": row["name"], "attempt": entry["attempt"], "handle": entry["agentId"],
                             "kind": entry["handleKind"], "term": entry["term"], "model": entry["model"],
                             "startedAt": entry["startedAt"],
                             "running": latest and row["status"] == "running", "latest": latest,
                             "closed": bool(entry["closed"]), "collect": entry["collect"],
                             "completion": (run.kind_of(entry["handleKind"]) or {}).get("completion")})
            if run.tracks_closeout and latest and row["status"] == "running":
                attempts[-1].update(inspected=row["inspected"], reportGap=report_gap(run, row))
    kept = run.retention()
    return {"runId": run.meta["runId"], "writer": run.meta["writer"], "authority": run.meta["authority"],
            "seated": run.settings.get("seatPlan"), "idleReasons": {h: run.close_check(h, kept)[1] for h in run.holding()},
            "attempts": attempts, "busy": run.allocation.active.keys() | run.allocation.handles,
            "retained": [handle for handle, record in kept.items() if record["pending"]],
            "siblingHandles": sorted(sibling_handles(run)),
            "pendingCount": len(run.allocation.pending), "detached": run.allocation.detached(),
            "reserved": [{"task": r["name"], **r["reserved"]} for r in run.reserved()],
            "adopted": [{"handle": e["agentId"], "at": e["at"], "closed": bool(e["closed"])} for e in run.adopted],
            "toClose": [{"agentId": item["agentId"], "task": item["task"], "askOwner": run.asks_first(item, archive=True)}
                        for item in run.to_close(kept)]}


def shared_capacity(run, pool, claims=None, disposals=None, paths=None):
    """Count slots and collect claims across runs under the same .orchestrate/ directory."""
    runs, unreadable = [], []
    for path in sorted(run.workspace.parent.glob("*/state.json")):
        try:
            other = run if path.parent.resolve() == run.workspace.resolve() else Run(path.parent, run.at)
            if paths is not None and other is not run:
                paths.extend((f"{other.workspace.name}/{name}", owned, shared) for name, owned, shared in other.busy())
            allocation = other.allocation
            if claims is not None:
                for key, (name, binding) in (allocation.active | allocation.pending).items():
                    claim = binding.get("claim")
                    if binding.get("unbound") and "offer" not in other.rows[name]:
                        other.plan_current()
                        claim = other.tasks[name].get("fit")
                    if claim and claims.setdefault(key, claim) != claim:
                        raise Refusal(f"reconcile conflicting claims for worker {key}")
                disposals.extend({**op, "sibling": other is not run} for op in lifecycle_data(other)["operations"]
                                 if op["action"] == "delete")
            # Keyed by workspace: two runs under one root can carry the same run ID.
            runs.append({"runId": str(other.workspace.resolve()), "running": allocation.active.keys() | allocation.handles,
                         "reserved": allocation.pending.keys() - allocation.handles, "holding": other.holding()})
        except Exception:  # a run that cannot be read is reported, never guessed at
            unreadable.append(str(path.parent))
    return {**lifecycle().capacity(runs, pool), "unreadable": unreadable}


STORE_LINE = re.compile(r"^- \*\*Store\.\*\* Where `(\w+)` is set, `([^`]+)`", re.M)


def store_folder(run):
    """Where this lead keeps its checkpoints when nobody named a folder: the one its harness's reference names for
    this host, else one in the user's own state folder."""
    harness, intake = run.meta["harness"], sibling("intake")
    try:
        saved = (harness_facts.load(run.meta["root"] or ".") or {}).get("harnesses", {})
    except ValueError:
        saved = {}
    key = harness_facts.find(saved, harness)
    known = {harness_facts.slug(name) for name in (harness, intake.session_host(run.meta["writer"])) if name}
    for name in sorted(known | (harness_facts.names(key, saved[key]) if key else set())):
        path = SKILL / "references" / f"{name}.md"
        named = STORE_LINE.search(path.read_text(encoding="utf-8")) if path.is_file() else None
        if named and os.environ.get(named[1]):
            return Path(run.meta["root"]) / named[2]
    root = Path(run.meta["root"] or run.workspace.parent.parent).resolve()  # one lead may work in two repositories
    return (Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "orchestrate"
            / f"{root.name}-{hashlib.sha256(str(root).encode()).hexdigest()[:8]}")


def recovery_hold(run, storage):
    """Why an effect waits for a checkpoint, and the one command that makes it. The lead runs it without asking."""
    who = f"--root {shell_word(run.workspace.resolve().parent.parent)} --handle {shell_word(run.meta['writer'])}"
    hold = "Hold external effects until a verified durable checkpoint exists. Run"
    if (storage or {}).get("class") == "durable":
        return f"{hold} `{CLI} checkpoint {who}` yourself" + (f" ({storage['fault']})." if storage.get("fault") else ".")
    store = sibling("persistence")
    folder = store.store_dir(os.environ.get(store.STORE_ENV)) or store_folder(run)
    return (f"{hold} `{CLI} resume {who} --store {shell_word(folder)}` yourself; where the run keeps its records is "
            "your choice. Then observe the workers again.")


def reconcile_host(run, data, storage, view):
    lc = lifecycle()
    at = run.at.isoformat()
    records = lifecycle_records(run)
    records["controls"] = {"reservations": view.reservations, "advice": view.advice}
    report = lc.reconcile(records, {**data, "grants": list(sibling("intake").current_grants(run, data))}, at)
    for action in report["actions"][:]:
        reason = None
        if action["do"] == "release":
            name = action["task"]
            try:
                release_receipt(run, data, run.slots[name], view.reservations[name], action.get("evidence"))
            except Refusal as err:
                reason = str(err)
        elif action["do"] == "archive":
            why, _ = archive_gate(run, data, action["handle"], at)
            reason = view.pause or why or (run.tracks_closeout and not storage.get("current")
                                            and recovery_hold(run, storage))
        elif action["do"] == "record-close":
            action["command"] = (f"{CLI} record-close {shell_word(run.workspace.resolve())} "
                                 f"--writer {shell_word(run.meta['writer'])} --seen {run.token} --evidence {action['evidence']}")
        if reason:
            report["actions"].remove(action)
            report["holds"].append({**{k: action[k] for k in ("handle", "task") if k in action}, "why": reason})
    return report


def cmd_reconcile(args):
    """Compare the run's records with the host's observations of this epoch. With --entry, open a new epoch
    first: what the host showed before no longer counts, and effects without a receipt turn uncertain."""
    lc = lifecycle()
    if args.entry:
        if not args.writer:
            raise Refusal("--entry opens a reconciliation epoch for the run's writer; pass --writer")
        with Lock(args.workspace):
            run = Run(args.workspace)
            writer_check(run, args.writer)
            data = lifecycle_data(run)
            lc.start_epoch(data, args.writer)
            lc.save(run.workspace, data)
            if reader_again(run):  # after a transfer, the new writer's first own command
                run.save()
    run = Run(args.workspace)
    data = lifecycle_data(run)
    view = sibling("eligibility").read(run, data)
    report = reconcile_host(run, data, sibling("persistence").run_health(run.workspace), view)
    if hasattr(run, "goal"):
        report["intakeRanges"] = sibling("routing").ranges(run)
        report["intake"] = sibling("routing").pending(run, report["intakeRanges"])
    ws = shell_word(run.workspace.resolve())
    write = f"--writer {shell_word(run.meta['writer'])} --seen {run_token(run.workspace, run.ledger_file)}"

    def dispatch(action):
        name = action["task"]
        command = (f"{CLI} dispatch {ws} {write} --task {name} --handle-id {shell_word(action['handle'])} "
                   "--brief <the brief you sent>")
        if flags := view.advice[name].get("flags"):
            command += " " + flags
        if send := run.slots[name].get("send"):
            values = {"handle-kind": send["kind"], "route": send["route"], "collect": send["collect"],
                      "candidate-ref": send["candidateRef"], "start-commit": send["start"], "branch": send["branch"],
                      "evidence": view.reservations[name]["result"]}
            return command + "".join(f" --{flag} {shell_word(value)}" for flag, value in values.items() if value is not None)
        if run.settings.get("seatPlan"):
            command += " --route <original route> --collect <original collection>"
        return command

    commands = {
        "reserve": lambda a: f"{CLI} reserve {ws} {write} --task {a['task']} --reuse {shell_word(a['handle'])}",
        "dispatch": dispatch,
        "release": lambda a: f"{CLI} release {ws} {write} --task {a['task']}" +
                             (f" --evidence {a['evidence']}" if a.get("evidence") else ""),
        "settle": lambda a: f"{CLI} effect {ws} {write} --settle {a['op']} --outcome {a['outcome']} "
                            f"--evidence {a.get('evidence', '<the observation that shows it>')}",
        "archive": lambda a: f"{CLI} effect {ws} {write} --intend archive --target {shell_word(a['handle'])}",
        "adopt": lambda a: f"{CLI} adopt {ws} {write} --handle-id {shell_word(a['handle'])} --note <where its work is>",
    }
    for action in report["actions"]:
        if action["do"] in commands:
            action["command"] = commands[action["do"]](action)
    entry_needed = data["epoch"]["id"] == 0 or data["epoch"]["needsEntry"]
    return {"ok": True, "entryNeeded": entry_needed, "checkpoint": state_digest(run),
            "capacity": view.pool, **report}


def cmd_observe(args):
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        try:
            path = Path(args.file)
            given = json.loads(path.read_text(encoding="utf-8"))
            saved_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="milliseconds")
        except (OSError, ValueError) as err:
            raise Refusal(f"--file {args.file} cannot be read as JSON ({err}); save the host's listing as "
                          '{"workers": [{"handle": ..., "title": ..., "model": ..., "state": ..., "archived": ..., '
                          '"uniqueEvidence": [...]}]}')
        workers = given.get("workers") if isinstance(given, dict) else given
        if not isinstance(workers, list):
            raise Refusal("--file must hold a list of workers, or an object whose workers field is one")
        data = lifecycle_data(run)
        at = args.observed_at
        captured = given.get("observedAt") if isinstance(given, dict) else None
        if (captured is not None or run.settings.get("seatPlan") or run.reserved()) and data["epoch"]["startedAt"]:
            try:
                times = [datetime.fromisoformat(t) for t in (captured, at, saved_at) if t is not None]
                if any(t.tzinfo is None or t > datetime.now(timezone.utc) for t in times):
                    raise ValueError
            except (ValueError, TypeError):
                raise Refusal("use an ISO observation time with timezone, not in the future")
            at = min(times).isoformat()
            if min(times) < lifecycle().moment(data["epoch"]["startedAt"]):
                raise Refusal("listing predates this epoch; fetch a new host observation")
        obs = lifecycle().record_observation(data, args.source, workers, at=at, scope=args.scope,
                                             complete=not args.partial, fresh_minutes=args.fresh_minutes,
                                             pages=args.pages)
        for handle, path in args.inbox:
            worker = next((w for w in obs["workers"] if w["handle"] == handle), None)
            if (not worker or not obs["complete"] or obs["scope"] not in ("workers", f"handle:{handle}")
                    or "inbox" in worker):
                raise Refusal(f"supply one saved inbox brief for {handle} in a complete observation of that worker")
            try:
                raw = Path(path).read_bytes()
                text = raw.decode("utf-8")
            except (OSError, UnicodeError) as err:
                raise Refusal(f"cannot read the saved inbox brief for {handle}: {err}")
            exact = hashlib.sha256(raw).hexdigest()
            worker["inbox"] = {"id": lifecycle().short_id("inbox", handle, exact), "brief": exact,
                               "digest": hashlib.sha256(text.rstrip().encode()).hexdigest(),
                               "criteria": sibling("quality").received_criteria(text),
                               "says": sibling("quality").assigned(text)}
        if isinstance(given, dict):
            try:
                sibling("resources").inventory(data, obs, given, run.meta["runId"])
            except ValueError as error:
                raise Refusal(str(error)) from error
        lifecycle().save(run.workspace, data)
        return {"ok": True, "observation": {k: v for k, v in obs.items() if k != "workers"},
                "workers": len(obs["workers"])}


def cmd_grant(args):
    lc = lifecycle()
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        data = lifecycle_data(run)
        if args.action == "transfer" and not args.recipient:
            raise Refusal("bind the transfer grant to --recipient and the leadership as --target")
        missing = [flag for flag, value in (("--principal", args.principal), ("--action", args.action),
                                            ("--target", args.target), ("--source-channel", args.source_channel))
                   if not value]
        if not args.revoke and missing:
            raise Refusal(f"a grant needs {', '.join(missing)}")
        intake = sibling("intake")
        proof = intake.grant_source(run, args)
        intake.remember(run, proof)
        if args.revoke:
            grant = lc.revoke(data, args.revoke, args.source_ref, observation=proof)
            intake.save(run, "revoke", data=data)
            return {"ok": True, "revoked": grant}
        source = {"channel": args.source_channel, "ref": args.source_ref, "observation": proof}
        kind, entry = lc.record_grant(data, args.principal, args.action, args.target, source,
                                      until=args.until, scope=args.recipient, effect="deny" if args.deny else "allow",
                                      authenticated=args.authenticated)
        if kind != "grant":
            raise Refusal(entry["why"])
        intake.save(run, "grant", data=data)
        return {"ok": True, "grant": entry}


def archive_gate(run, data, handle, at=None):
    """Why an archive of handle may not happen now, or None, with the grant that allows it."""
    lc = lifecycle()
    if handle in sibling_handles(run):
        return "another run owns this handle; reconcile the conflict before archiving", None
    record, why = run.close_check(handle)
    if record is None:
        cls = data["classified"].get(handle, {}).get("class", "unknown")
        return (f"{handle} is not a worker this run dispatched or adopted (classified {cls}); never close an unknown "
                "worker. Adopt it first when it belongs to this work"), None
    if why:
        return f"{handle} is still needed: {why}", None
    if handle in run.closed_handles() or handle in data.get("archiveReceipts", {}):
        return "already recorded closed; reconcile before taking any other action", None
    if handle == run.meta["writer"] or handle in run.allocation.handles:
        return "never archive the lead or a worker with a pending assignment", None
    grants = list(sibling("intake").current_grants(run, data))
    ok, reason, grant = lc.archive_authority(handle, grants, at, run.meta["authority"], run.asks_first(record, archive=True))
    if not ok:
        return reason, None
    if any(g["source"]["channel"] == "host-rule" and lc.covers(g["action"], "archive")
           and lc.covers(g["target"], handle) and g not in grants for g in data["grants"]):
        return "recheck the host rule and its restrictions before archiving", None
    row = run.rows.get(record["task"]) if record["task"] else None
    worker, obs, stale = lc.latest_view(data, handle, at, since=row["lastUpdate"] if row else None)
    if obs is None:
        return f"closing needs a fresh host observation of {handle}: {stale}; observe it, then repeat", None
    if worker is None:
        return f"observation {obs['id']} does not list {handle}; a missing observation is not a closure", None
    if lc.archived_in(worker):
        return "already archived; reconcile the receipt without executing the effect again", None
    if not obs["complete"] or worker.get("state") != "idle" or worker.get("archived") is not False:
        return "archive needs a complete observation showing the worker idle and unarchived", None
    if worker.get("parent") not in (None, run.meta["writer"]) and not any(
            g["id"] == grant and g["source"]["channel"] == "owner-direct" for g in grants):
        return "the worker belongs to another parent; confirm ownership before archiving", None
    if worker.get("uniqueEvidence") != []:
        return "preserve unique evidence and observe uniqueEvidence: [] before archiving", None
    for r in run.rows.values():
        for entry in r["history"]:
            if entry["agentId"] != handle:
                continue
            path = entry.get("handoffPath") or (r["handoffPath"] if entry is r["history"][-1] else None)
            if (path and not (run.workspace / path).is_file()) or (not path and entry.get("result") == "finished"):
                return "recover the missing handoff before archiving", None
    return None, grant


def close_entries(run, data, batch):
    owner_grants = {g["id"] for g in data["grants"] if g["source"]["channel"] == "owner-direct"}
    at = now()
    changed = False
    for entry in [entry for row in run.rows.values() for entry in row["history"]] + run.adopted:
        if entry["agentId"] in batch and not entry["closed"]:
            op = batch[entry["agentId"]]
            entry["closed"] = {"at": at, "ownerAgreed": bool(op and op["grant"] in owner_grants)}
            changed = True
    if changed:
        run.save()
    return changed


def cmd_record_close(args):
    """Record one observation's confirmed archives, without inventing grants or intents."""
    lc = lifecycle()
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        data = lifecycle_data(run)
        batch = lc.archive_receipts(lifecycle_records(run), data, run.at.isoformat()).get(args.evidence, {})
        receipts = data.setdefault("archiveReceipts", {})
        if not batch and args.evidence not in receipts.values() and not any(
                op["action"] == "archive" and op["status"] == "done" and op["receipt"]["evidence"] == args.evidence
                for op in data["operations"]):
            raise Refusal("cite a fresh complete observation showing archived: true for a known inactive worker")
        for handle, op in batch.items():
            if op:
                lc.settle(data, op["id"], "done", args.evidence)
            else:
                receipts.setdefault(handle, args.evidence)
        if batch:
            lc.save(run.workspace, data)
            close_entries(run, data, batch)
        return {"ok": True, "recorded": list(batch), "evidence": args.evidence}


def cmd_effect(args):
    """Intent before an external effect, a check right before it runs, and the observed receipt after."""
    lc = lifecycle()
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        data = lifecycle_data(run)
        if data["epoch"]["needsEntry"]:
            raise Refusal("ownership changed since the last entry; run reconcile --entry as the new writer, observe "
                          "the workers, then repeat this command")
        if args.intend or args.check:
            if run.pause:
                raise Refusal("the owner paused this scope; collect receipts but do not execute effects")
            stack, op = sibling("stack"), None
            if args.check:
                op = next((o for o in data["operations"] if o["id"] == args.check), None)
                if op is None:
                    raise Refusal(f"{args.check} is not a recorded operation")
                if op["status"] != "intended":
                    raise Refusal(f"{op['id']} is {op['status']}; " + (
                        "look it up on the host and settle it before running it again" if op["status"] == "uncertain"
                        else "it needs no execution"))
            action, target = (op["action"], op["target"]) if op else (args.intend, args.target)
            held = stack.now(run) if action in stack.FLAGS else None
            if held and held.stop:
                raise Refusal(held.stop)
            if action not in lc.GUARDED or (action == "merge" and not held.counted):
                raise Refusal("name a concrete guarded action before acting" + (
                    f"; this run began before merge was one. {stack.ASK_AGAIN}" if action == "merge" else ""))
            if action != "merge" and (args.source or args.ci_passed):
                raise Refusal("--source and --ci-passed only apply to a merge")
            if action != "open-pr" and args.base:
                raise Refusal("--base only applies to open-pr")
            merge = {key: op.get(key) for key in ("source", "commit", "ci")} if op else \
                {"source": args.source, "commit": args.commit, "ci": args.ci_passed}
            needs_store = run.tracks_closeout or action == "delete"
            if op and needs_store and not (storage := sibling("persistence").run_health(run.workspace) or {}).get("current"):
                raise Refusal("hold the effect until its intent has a verified durable checkpoint. "
                              + recovery_hold(run, storage))
            if not target:
                raise Refusal("--intend needs --target")
            if action == "archive":
                done = next((o for o in data["operations"] if o["action"] == action and o["target"] == target
                             and o["status"] == "done"), None)
                if done:
                    return {"ok": True, "operation": done, "duplicate": True,
                            "advice": "Archive already settled. Reconcile the receipt; do not execute again."}
                why, grant = archive_gate(run, data, target)
                if why:
                    raise Refusal(why)
            elif action == "delete":
                full, _ = lc.complete_view(data)
                claims, disposals = {}, []
                if shared_capacity(run, run.settings["limits"]["concurrent"], claims, disposals)["unreadable"]:
                    raise Refusal("restore unreadable runs before disposing of resources")
                if why := sibling("resources").disposal(full, target, claims.values(), disposals,
                                                         op["intendedAt"] if op else None):
                    raise Refusal(why)
                grants = [g for g in sibling("intake").current_grants(run, data) if g["effect"] == "deny"
                          or (g["action"] == "delete" and g["target"] == target)]
                allowed, why, grant = lc.authorize(None, action, target, grants)
                if not allowed:
                    raise Refusal(why)
            else:
                grants = list(sibling("intake").current_grants(run, data))
                allowed, why, grant = stack.authorize(run, data, action, target, grants, merge, held)
                if not allowed:
                    raise Refusal(why)
            if op:
                if op["grant"] != grant:
                    raise Refusal("the original grant no longer applies; reconcile the intent before acting")
                if action in ("launch", "delete", "archive"):
                    if op.get("checkedAt"):
                        raise Refusal("this effect was checked already; inspect the destination and settle before retrying")
                    if action == "launch":
                        row = run.row(target)
                        assignment = launch_gate(run, target, "launch", effect=op["id"])
                        if not row["reserved"]:
                            # Persist the slot first. A crash can leave an unsent reservation, never an uncounted check.
                            row["reserved"] = reservation(run, row, assignment)
                            row["lastUpdate"] = now()
                            run.save()
                        op["title"] = row["reserved"]["title"]
                    op["checkedAt"] = now()
                    lc.save(run.workspace, data)
                if action == "launch":
                    return {"ok": True, "operation": op, "authorized": True,
                            "next": f"Launch once as `{op['title']}`. "
                                    + (f"Acknowledge only. Settle {op['id']} and observe the seat before dispatch --prepare."
                                       if run.settings.get("seatPlan") else
                                       f"Observe all workers, settle {op['id']} and record the working handle with dispatch.")}
                return {"ok": True, "operation": op, "authorized": True,
                        "next": f"execute it now with the host, then settle {op['id']} with what the host shows"}
            if args.commit:
                if action not in ("push", "merge"):
                    raise Refusal("--commit only applies to a push or a merge")
                check_product_commit(top_of(run.meta["root"]), args.commit)
            title = None
            if action == "launch":
                row = run.row(target)
                if row["reserved"]:
                    title = row["reserved"]["title"]
                elif row["status"] == "pending" or run.retry_reason(row):
                    title = lifecycle().launch_title(run.meta["runId"], row)
            op, new = lc.intend(data, action, target, grant, detail=args.detail, commit=args.commit, title=title,
                                source=args.source, ci=args.ci_passed,
                                base=args.base and stack.bare(args.base, stack.remotes(top_of(run.meta["root"]))))
            if new and action == "open-pr" and not args.base:
                raise Refusal("name the branch the pull request merges into with --base")
            if new and action == "launch":
                launch_gate(run, target, "launch", effect=op["id"])
            if new and action == "delete":
                op["location"] = full["resources"][target]["location"]
            if not new:
                return {"ok": True, "operation": op, "duplicate": True,
                        "advice": f"{op['id']} is already on record as {op['status']}; do not run the effect again. "
                                  + ("Settle it with what the host shows." if op["status"] != "done" else "")}
            if needs_store and not (storage := sibling("persistence").run_health(run.workspace) or {}).get("current"):
                raise Refusal(recovery_hold(run, storage))
            if action == "open-pr" and (top := top_of(run.meta["root"])):
                known = stack.remotes(top)
                op["bases"] = stack.plan_bases(run, known)
                stack.heads_now(run, data, top, stack.remote_of(target, known), stack.plain(target, known), known)
            lc.save(run.workspace, data)
            return {"ok": True, "operation": op, "duplicate": False,
                    "next": f"run effect --check {op['id']} right before you execute it, then settle it"}
        if not (args.settle and args.outcome and args.evidence):
            raise Refusal("pass --intend ACTION --target T, --check OP, or --settle OP --outcome O --evidence TEXT")
        op = next((o for o in data["operations"] if o["id"] == args.settle), None)
        if op is None:
            raise Refusal(f"{args.settle} is not a recorded operation")
        if op["status"] in ("failed", "absent"):
            raise Refusal("this operation was already settled; reconcile instead of rewriting its receipt")
        since = op.get("checkedAt", op["intendedAt"])
        if op["action"] == "delete":
            full, _ = lc.complete_view(data)
            item = (full or {}).get("resources", {}).get(op["target"])
            if (not item or lc.moment(full["at"]) < lc.moment(since) or args.evidence != full["id"]
                    or item["present"] != (args.outcome != "done")):
                raise Refusal("cite a fresh observation ID showing the exact generation absent for done, present otherwise")
        if op["action"] == "archive":
            worker, obs, _ = lc.latest_view(data, op["target"], since=since)
            if not worker or not obs["complete"] or worker.get("archived") is not (args.outcome == "done"):
                raise Refusal("observe the worker's explicit archive status after the effect: archived: true for done, "
                              "false otherwise")
            if args.outcome == "done" and op["status"] != "done" and op["target"] not in lc.archive_receipts(
                    lifecycle_records(run), data, run.at.isoformat()).get(obs["id"], {}):
                raise Refusal("confirm the archived worker's identity and reconcile active assignments first")
            args.evidence = obs["id"]
        proof = None
        if op["action"] == "launch" and op["status"] != "done":
            states = reservation_states(run, data)
            state = states.get(op["target"])
            seated = run.settings.get("seatPlan")
            if args.outcome == "done" and not seated:
                proof = (state or {}).get("settlement")
                if not proof:
                    raise Refusal("refresh the complete worker listing before settling done; the reserved title "
                                  "must have identified one new, unarchived worker doing the work")
            elif args.outcome == "absent" and op.get("checkedAt"):
                if not state or not state.get("absent"):
                    raise Refusal("confirm absence under the checked title in a fresh listing of all workers")
        lc.settle(data, op["id"], args.outcome, args.evidence)
        if proof:
            op["receipt"]["launch"] = proof
        lc.save(run.workspace, data)  # the receipt first: a crash before the next line leaves record-close to do
        closed = op["action"] == "archive" and op["status"] == "done" and \
            close_entries(run, data, {op["target"]: op})
        return {"ok": True, "operation": op, "recordedClose": bool(closed)}


def cmd_classify(args):
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        data = lifecycle_data(run)
        if args.handle_id in sibling_handles(run):
            raise Refusal("another run owns this handle; reconcile it there instead of adopting it")
        note = " ".join(args.note.split())
        if not note:
            raise Refusal("--note is empty; say why")
        if args.as_ == "retained":
            record, why = run.close_check(args.handle_id, retained={})
            if not record or why or args.handle_id in run.closed_handles():
                raise Refusal(f"retain only a finished, open worker of this run: {why or args.handle_id}")
            until = [retention_condition(run, text) for text in args.until]
            if not until:
                raise Refusal("keeping a finished worker open needs --until: what it waits for, as task:<name>, "
                              "decision:<id> or follow-up:<id>. The lead looks at it again once that clears")
            data["retained"] = [r for r in data["retained"] if r["handle"] != args.handle_id] + \
                [{"handle": args.handle_id, "reason": note, "until": until, "at": now(),
                  **({"review": args.review} if args.review else {})}]
        elif args.until:
            raise Refusal("--until goes with --as retained")
        else:
            if args.as_ == "related":
                data["retained"] = [r for r in data["retained"] if r["handle"] != args.handle_id]
            data["classified"][args.handle_id] = {"class": args.as_, "note": note, "at": now()}
        lifecycle().save(run.workspace, data)
        return {"ok": True, "handle": args.handle_id, "as": args.as_}


def retention_condition(run, text):
    """A condition a retained worker waits for, checked against the run and its ledger. A time is refused: it is
    advisory, and nothing resumes the lead when it passes."""
    text = text.strip()
    if is_moment(text):
        raise Refusal(f"--until {text} is a time, not a condition: nothing wakes you then. Name what the worker is "
                      "kept for, as task:<name>, decision:<id> or follow-up:<id>")
    kind, _, value = text.partition(":")
    if kind == "task":
        if value not in run.tasks:
            raise Refusal(f"--until {text} names no task in plan.json")
    elif kind in ("decision", "follow-up"):
        entries = (run.ledger or {}).get("entries", [])
        known = {e["id"] for e in entries} if kind == "decision" else \
            {c["id"] for e in entries for c in e.get("consequences") or []}
        if value not in known:
            raise Refusal(f"--until {text}: the decision ledger holds no {kind} {value}")
    else:
        raise Refusal(f"--until {text} is not a condition: use task:<name>, decision:<id> or follow-up:<id>")
    if not run.pending_conditions(text, {item["id"] for item in run.owed_work()}):
        raise Refusal(f"--until {text} is not pending in this run; name a condition that still holds")
    return text


def cmd_except(args):
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        row = run.row(args.task)
        if not row["history"]:
            raise Refusal(f"{args.task} has no attempt to keep on another model")
        reason = " ".join(args.reason.split())
        if not reason:
            raise Refusal("--reason is empty; say why the attempt stays on the model it runs on")
        data = lifecycle_data(run)
        entry = {"task": args.task, "attempt": row["attempts"], "recorded": row["model"], "reason": reason,
                 "at": now()}
        data["exceptions"] = [e for e in data["exceptions"]
                              if (e["task"], e["attempt"]) != (args.task, row["attempts"])] + [entry]
        lifecycle().save(run.workspace, data)
        return {"ok": True, "exception": entry}


def cmd_transfer(args):
    """Hand the run to a new writer on an owner's grant and a verified checkpoint, fencing the old writer."""
    lc = lifecycle()
    with Lock(args.workspace):
        run = Run(args.workspace)
        if not run.plan_edited():
            seen_check(run, args.seen)
        old = run.meta["writer"]
        if args.from_writer != old:
            raise Refusal(f"--from must name the run's current writer, {old}")
        if args.writer == old:
            return {"ok": True, "writer": old, "unchanged": True}
        data = lifecycle_data(run)
        grants = list(sibling("intake").current_grants(run, data))
        grant = next((g for g in grants if g["id"] == args.grant), None)
        if grant is None:
            raise Refusal(f"{args.grant} is not a recorded grant; a transfer needs the owner's authenticated grant "
                          "for transfer on this run, and knowing the writer's handle grants nothing")
        denies = [g for g in grants if g["effect"] == "deny"]
        target = run.lead["id"] if run.settings.get("seatPlan") else run.meta["runId"]
        if grant.get("scope") != args.writer or grant["target"] != target or grant["action"] != "transfer":
            raise Refusal("transfer grant must name this lead and the exact new writer")
        if run.settings.get("seatPlan"):
            if not sibling("persistence").run_health(run.workspace)["current"]:
                raise Refusal("transfer requires a current verified durable checkpoint")
        ok, why, _ = lc.authorize(None, "transfer", target, [grant] + denies)
        if not ok:
            raise Refusal(why)
        digest = state_digest(run)
        if len(args.checkpoint) < 12 or not digest.startswith(args.checkpoint):
            raise Refusal(f"--checkpoint {args.checkpoint} does not match state.json as it is now; run reconcile and "
                          "pass the checkpoint it prints once you have verified that state")
        store = sibling("persistence")
        records = store.records_of(run.workspace)
        goal, lead = store.lineage(run.workspace)
        existing, _, fault = store.find_lead(records, args.writer)
        if existing or fault:
            raise Refusal("the recipient already owns a lead or has an unresolved recovery fault")
        goals, faults = store.goals_of(records, lead["id"])
        runs, broken = store.runs_of(records, {g["id"] for g in goals})
        if faults or broken or (len(runs) > 1 and not run.settings.get("seatPlan")):
            raise Refusal("recover all runs and obtain a grant for the whole lead before transfer")
        routing = sibling("routing")
        view = routing.lead_reader(records, deepcopy(lead), goals)
        routing.capture(view)  # Include what arrived since the last resume, when this session can still read it.
        unsettled = [item["what"] for item in routing.direct_pending(records, view.lead, goals)]
        lead.get("cursors", {}).pop("lead", None)
        lead["handle"] = args.writer
        lead["ownershipRevision"] += 1
        lead["revision"] += 1
        path = store.lead_path(records, lead["id"])
        writes = [(path, store.file_sha(path), store.encode(lead))]
        for ws in runs:
            other = Run(ws)
            if other.meta["writer"] != old:
                raise Refusal("the run writers disagree; reconcile ownership before transfer")
            local = lifecycle_data(other)
            ownership = lc.transfer(local, old, args.writer, grant["id"], digest)
            other.meta["writer"] = args.writer
            reader_again(other)
            other.meta.pop("watchdog", None)  # the new writer opts in again with sync --watchdog
            other.meta["revision"] += 1
            other.attention(f"transfer: {args.writer} replaced {old} on grant {grant['id']}")
            writes += [(ws / lc.SIDECAR, store.file_sha(ws / lc.SIDECAR), store.encode(local)),
                       (ws / "state.json", store.file_sha(ws / "state.json"), encode_state(other.state))]
        store.commit(records, "transfer", writes)
        store.checkpoint(records, lead["id"])
        for ws in runs:
            store.changed(ws)
        return {"ok": True, "writer": args.writer, "from": old, "ownership": ownership, "unsettledRequests": unsettled,
                "next": f"run reconcile --entry --writer {args.writer} before any effect"}


WORKER_STATE = {"pending": "waiting", "running": "active", "handed-off": "complete", "error": "blocked",
               "cancelled": "closed", "pruned": "closed"}


def status_record(run, out, link_prefix=None):
    """One row per task, in the shape the dashboard skill's status contract reads (schema_version 3). out is the
    run's overview, so a row and the report count a task the same way. Beyond the minimum a row carries `blocker`
    and `next_action`, an agent's `last_checked_at`, and the record carries `history`, the latest changes."""
    rows = []
    for row in run.observed_rows(out.get("lifecycle")):
        task = run.tasks.get(row["name"], {})
        kind = {"worker": "Worker", "subplanner": "Second-level lead", "verifier": "Verifier"}[row["type"]]
        label = "The lead, doing it itself" if row["handleTerm"] == "lead" else f"{kind} {row['handleKind']}"
        worker = {"id": row["agentId"] or f"unassigned-{row['name']}",
                  "label": label if row["agentId"] else "Not assigned yet",
                  "state": WORKER_STATE[row["status"]],
                  "location": "in the lead's checkout" if row["whereabouts"] == "in-place" else row["branch"]}
        if row["history"] and row["history"][-1]["closed"]:
            worker["state"] = "closed"
            worker["activity"] = f"Closed at {row['history'][-1]['closed']['at']}."
        if row["agentId"] and row["handleKind"] == "thread" and link_prefix:
            worker["href"] = link_prefix.rstrip("/") + "/" + row["agentId"]
        if row["status"] == "running":
            look = row["inspected"]
            worker["activity"] = (f"Dispatched {row['startedAt']} ({hours_since(row['startedAt'], run.at):.1f} h ago) on "
                                 f"{row['model']}, attempt {row['attempts']}.")
            if look:
                worker["activity"] += f" Its agent was {look['state']} when the lead inspected it at {look['at']}."
                worker["last_checked_at"] = look["at"]
                worker["state"] = {"working": "active", "scheduled": "waiting", "idle": "waiting", "blocked": "blocked",
                                  "unreachable": "unreachable"}[look["state"]]
            if run.sighting(row) == "unknown":
                worker["state"] = "unreachable"
                worker["activity"] += " Nothing has shown it at work lately, so the lead has to inspect it."
        elif row["status"] == "handed-off" and "activity" not in worker:
            worker["activity"] = (f"Handed off attempt {row['attempts']} at {row['finishedAt']}; "
                                 f"{'accepted' if run.passed(row) else 'not accepted yet'}.")
        if row["handoffPath"]:
            worker["handoff"] = row["handoffPath"]
        title = (task.get("scopedGoal") or row["name"]).strip().splitlines()[0]
        work, next_action = work_status(run, row, out)
        entry = {"id": row["name"], "title": title if len(title) <= 90 else title[:87] + "...",
                 "worker": worker, "work": work}
        if work["state"] in ("blocked", "needs_decision", "unknown"):
            entry["blocker"] = work["reason"]
        if next_action:
            entry["next_action"] = next_action
        unmet = run.unmet(row) if row["status"] == "pending" else []
        if unmet:
            entry["blocked_by"] = unmet
        rows.append(entry)
    record = {"schema_version": 3, "run_id": run.meta["runId"],
              "title": run.plan.get("summary") or run.plan["rootSlug"],
              "presentation": {"actions": out["actions"], "gates": out["gates"]},
              "updated_at": run.at.isoformat(timespec="milliseconds"), "tasks": rows}
    notice = [f"Result: {out['acceptance']['state']}. Launches: {out['launches']['used']}."]
    if out["actions"]:
        notice.append(f"Next: {out['actions'][0]['what']}.")
    if out.get("pause"):
        notice.append(f"{out['pause']['condition']}. {out['pause']['recovery']}")
    if out["decisions"]:
        counts = out["decisions"]["counts"]
        notice.append(f"Repository: {counts['open']} open decisions, {counts['followUps']} follow-ups, "
                      f"{counts['missingLinks']} missing action links." if counts else "Decision ledger unavailable.")
        publication = out["decisions"].get("publication")
        if publication and not publication["ready"]:
            notice.append(f"Decision page not current. {publication['action']}")
    if out["leadsWord"]:
        notice.append(out["leadsWord"])
    record["notice"] = " ".join(notice)
    history = [f"{at[:16].replace('T', ' ')} UTC: {what}" for at, what in recent_changes(run)]
    if history:
        record["history"] = history
    if run.plan.get("summary"):
        record["goal"] = run.plan["goal"].strip().splitlines()[0]
    return record


def work_status(run, row, out):
    """(work, next_action) for one row: where the task stands and what moves it. Separate questions get separate
    states: a task whose agent was seen at work is working, one nothing has confirmed is unknown, one seen not at
    work is blocked (stalled) until it is seen working again, and one the lead will send back is waiting to be
    retried. needs_decision is for an owner question. Reassessment is work for the lead.
    A task its worker handed off as finished is not accepted until its checks pass and its work is integrated."""
    status, name = row["status"], row["name"]
    if name in run.slots and out["preflight"][name]["fresh"]["kind"] != "reserved":
        action = next((a for a in out["actions"] if a["type"] == "reservation" and a["subject"] == name
                       and a["run"] == run.workspace.name), None)
        if action:
            return ({"state": "blocked", "summary": "No fresh launch.", "reason": action["what"]}, action["do"])
    if name in out["superseded"]:
        by = ", ".join(out["superseded"][name]["by"])
        return ({"state": "cancelled", "summary": f"Replaced by {by}.", "reason": "Work moved to replacement tasks.",
                 "receipt": f"plan.json supersededBy: {by}"}, None)
    if status == "pending":
        for gate in out["gates"]:
            if gate["kind"] == "pause" or (gate["kind"] == "recorder-fault" and gate.get("run") == run.workspace.name
                                           and gate.get("subject") == name):
                return ({"state": "blocked", "summary": "On hold.", "reason": gate["condition"]}, gate["recovery"])
        if run.retired_for_cleanup() or out.get("delivery") == "delivered":
            return ({"state": "blocked", "summary": "No new work.", "reason": "The run is no longer open."}, None)
        if out.get("quality", {}).get("issues"):
            return ({"state": "blocked", "summary": "Checks need repair.",
                     "reason": out["quality"]["issues"][0]["message"]}, out["doNow"][0])
    if name in out["externalHolds"]:
        return ({"state": "blocked", "summary": "On hold.", "reason": out["externalHolds"][name]},
                "Clear the hold and sync the plan once the condition is met.")
    if name in out["leadHolds"]:
        return ({"state": "blocked", "summary": "Waiting for the lead.", "reason": out["leadHolds"][name]},
                "The lead schedules the work or names the outside gate and release condition.")
    asks = run.decision_hold(row)
    if asks:
        return ({"state": "needs_decision", "summary": "Waiting for the owner's decision.",
                 "reason": "; ".join(f"{ask['id']}: {' '.join(ask['question'].split())}" for ask in asks)},
                "The owner rules in the decisions ledger; the task starts once the ask is answered or withdrawn.")
    review = next((item for item in out["exhausted"] if item["task"] == name), None)
    if review:
        return ({"state": "blocked", "summary": "The approach needs review.", "reason": review["reason"]},
                "The lead reassesses the evidence and changes the approach or replans the task.")
    if status == "pending":
        unmet = run.unmet(row)
        if unmet:
            return ({"state": "waiting", "summary": "Waiting for earlier work to finish.",
                     "reason": f"Not started; waits on {', '.join(unmet)}"}, f"It starts after {', '.join(unmet)}.")
        if name not in out["launchable"]:
            reuse = next((a for a in out["actions"] if a["type"] == "reuse" and a["run"] == run.workspace.name
                          and a["subject"] == name), None)
            if reuse:
                return ({"state": "ready", "summary": "Ready for reuse.", "reason": reuse["what"]}, reuse["do"])
            reason = out.get("preflight", {}).get(name, {}).get("fresh")
            why = reason["message"] if reason else "Not in the current launch batch."
            return ({"state": "blocked", "summary": "No fresh launch.", "reason": why}, out["doNow"][0])
        return ({"state": "ready", "summary": "Ready to start.", "reason": "Not started; nothing blocks it"},
                "The lead launches it.")
    if status == "running":
        look, seen = row["inspected"], run.sighting(row)
        since = f"Attempt {row['attempts']} running since {row['startedAt']}"
        if seen == "stalled":
            if out.get("pause") or run.retired_for_cleanup():
                return ({"state": "blocked", "summary": "Worker stalled.", "reason": "New launches are on hold."},
                        "Inspect the worker and collect any result without restarting it.")
            return ({"state": "blocked", "summary": "Its agent stopped before finishing and has not been restarted.",
                     "reason": f"Attempt {row['attempts']}: the agent was {look['state']} when inspected at {look['at']}"
                               + (f" ({look['note']})" if look["note"] else "")},
                    "The lead restarts it or replaces it; it counts as working only once seen at work.")
        if seen == "unknown":
            if not look and not any(item["task"] == name for item in out["toInspect"]):
                return ({"state": "unknown", "summary": "Dispatched, awaiting first inspection.",
                         "reason": f"Dispatched at {row['startedAt']}; no observation yet."}, "Inspect the agent.")
            last = look["at"] if look else row["startedAt"]
            return ({"state": "unknown", "summary": "Started, but nothing has confirmed it is at work.",
                     "reason": f"{since}; last sign {int(hours_since(last, run.at) * 60)} min ago, past limits.check_minutes"},
                    "The lead inspects its agent and records what it sees.")
        task_hours = run.settings["limits"].get("task_hours") or 0
        if task_hours and hours_since(row["startedAt"], run.at) > task_hours:
            return ({"state": "working", "summary": f"In progress, but past its planned {task_hours} h.",
                     "reason": f"{since}; overdue"}, "The lead checks on it: it is overdue.")
        if row["attempts"] > 1:
            return ({"state": "working", "summary": f"Restarted: attempt {row['attempts']} is in progress.",
                     "reason": since}, None)
        return {"state": "working", "summary": "In progress.", "reason": since}, None
    if status in ("cancelled", "pruned"):
        return ({"state": "cancelled", "summary": "Removed from the run.", "reason": f"state.json status {status}",
                 "receipt": f"state.json status={status}"}, None)
    if status == "error":
        return ({"state": "waiting", "summary": "The agent stopped; the lead is sending the task back.",
                 "reason": f"Attempt {row['attempts']} ended in an error; attempt {row['attempts'] + 1} of "
                           f"{run.limit(row)} is next"}, "The lead dispatches it again.")
    reason = f"{row['handoffPath']}: status {row['resultStatus'] or 'missing'}, verification {row['verification'] or 'none'}"
    if row["verification"] == "verifier-failed" or row["resultStatus"] in ("failed", "blocked", "partial"):
        retry = f"attempt {row['attempts'] + 1} of {run.limit(row)} is next"
        if row["resultStatus"] == "blocked":
            return ({"state": "blocked", "summary": "Stopped on a blocker.", "reason": f"{reason}; {retry}"},
                    "The lead clears the blocker, then sends it back.")
        if run.overruled(row) or (row["type"] != "verifier" and row["verification"] == "verifier-failed"
                                  and not run.retry_reason(row)):
            return ({"state": "waiting", "summary": "The check's objections were rejected with evidence; the check runs again.",
                     "reason": f"{reason}; every defect rejected with evidence"}, "The lead dispatches the check again.")
        if run.final(row) and run.final_hold(row):
            return ({"state": "waiting", "summary": "Failed the check of the whole result; it runs again after a fix.",
                     "reason": f"{reason}; {run.final_hold(row)}"}, "A fix task passes and is integrated first.")
        summary = ("Partly done; the lead is sending it back." if row["resultStatus"] == "partial" else
                   "The independent check found the change does not work yet; the lead is sending it back.")
        return ({"state": "waiting", "summary": summary, "reason": f"{reason}; {retry}"}, "The lead dispatches it again.")
    if row["verification"] == "verifier-blocked":
        return ({"state": "blocked", "summary": "Stopped on a blocker.", "reason": reason},
                "The lead clears the blocker, then sends it back.")
    if row["resultStatus"] != "success":
        return ({"state": "unknown", "summary": "Confirming how this item ended.", "reason": reason},
                "The lead asks its agent to resend the handoff.")
    if row["type"] != "verifier" and not run.passed(row):
        return ({"state": "awaiting_acceptance", "summary": "Finished; waiting for its independent check.",
                 "reason": reason}, "Its independent check runs next.")
    if row["type"] == "verifier" and (run.stale(row) or run.moved(row)):
        why = (f"{', '.join(run.stale(row))} finished after this check started" if run.stale(row) else run.moved(row))
        return ({"state": "awaiting_acceptance", "summary": "Passed, but later work needs checking again.",
                 "reason": f"{reason}; {why}"},
                "The check runs again on the current result.")
    if changes_files(run.tasks.get(name, {})):
        if run.integrated(row):
            where = row["integration"]["commit"] or "in place"
            return ({"state": "delivered", "summary": "Passed and brought into the result.",
                     "reason": f"{reason}; integrated at {where}"}, None)
        if not run.located(row):
            return ({"state": "needs_decision", "summary": "Passed, but where its work is has not been found yet.",
                     "reason": f"{reason}; no branch, and it did not work in the lead's checkout"},
                    "The lead finds its work and brings it over.")
        return ({"state": "awaiting_acceptance", "summary": "Passed; not yet brought into the result.",
                 "reason": f"{reason}; not integrated"}, "The lead merges it and records the integration.")
    return {"state": "delivered", "summary": "Finished.", "reason": reason}, None


@lru_cache(maxsize=1)
def build_parser():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     epilog="See the module docstring (run.py with no arguments) for every command.")
    sub = parser.add_subparsers(dest="command")

    def command(name, func, writes=False):
        p = sub.add_parser(name)
        p.add_argument("workspace")
        if writes:
            p.add_argument("--writer", required=True, help="the lead's own handle, such as its conversation ID")
            if name != "init":
                p.add_argument("--seen", metavar="TOKEN",
                               help="the token the latest next printed, proving you read the run as it is now")
        p.set_defaults(func=func)
        return p

    p = command("init", cmd_init, writes=True)
    p.add_argument("--watchdog", action="store_true", help="allow this run's installed turn-end hook to resume work")
    p.add_argument("--run-id")
    p.add_argument("--harness", default="unknown", help="the harness's name, as harness-discovery saved it")
    p.add_argument("--root", default=".", help="repository whose orchestrate settings, saved discovery and working tree apply")
    p.add_argument("--models", metavar="FILE", help=MODELS_HELP)
    p.add_argument("--depth", type=int, default=1, help="1 for the lead the owner invoked, 2 for a lead it spawned")
    p.add_argument("--parent-run", metavar="WORKSPACE", help="with --depth 2, the workspace of the run that "
                                                             "dispatched you, whose authority limits this one's; without it this run has none")
    p.add_argument("--goal", help="an open goal of yours this run continues; without it, init records a new goal")
    p.add_argument("--store", help="a folder that survives losing this workspace, where every transition is "
                                   "checkpointed; defaults to ORCHESTRATE_STORE, else recovery is local-only")
    p = command("check", cmd_check)
    p.add_argument("--root", default=".")
    p.add_argument("--models", metavar="FILE", help=MODELS_HELP)
    p.add_argument("--depth", type=int, default=1)
    p = command("budget", cmd_budget, writes=True)
    p.add_argument("--decision", required=True, help="answered owner decision for this goal's launch ceiling")
    amount = p.add_mutually_exclusive_group(required=True)
    amount.add_argument("--ceiling", type=int)
    amount.add_argument("--unlimited", action="store_true")
    p = command("sync", cmd_sync, writes=True)
    p.add_argument("--watchdog", action=argparse.BooleanOptionalAction, help="enable or disable the turn-end hook for this run")
    p.add_argument("--refresh-settings", action="store_true")
    p.add_argument("--models", metavar="FILE", help=MODELS_HELP + "; without it, a refresh keeps the versions already chosen")
    p.add_argument("--model-event", choices=MODEL_EVENTS, help="record a confirmed quota change for future launches")
    p.add_argument("--evidence", help="host evidence of the usage limit or recovery, without credentials")
    p.add_argument("--root", help="the repository, when it is not the one this run recorded")
    p.add_argument("--parent-run", metavar="WORKSPACE", help="tie a second-level run with no task above on record to the run "
                                                             "that dispatched its lead")
    command("next", cmd_next)
    command("plan-record", cmd_plan_record, writes=True)
    p = command("review-decisions", cmd_review_decisions, writes=True)
    p.add_argument("--area", nargs=3, action=Values, default=[], metavar=("ID", "KIND", "DETAIL"))
    p.add_argument("--change", nargs=4, action=Values, default=[], metavar=("ID", "DIGEST", "ACTION", "REASON"))
    p.add_argument("--reconsider", nargs=3, action=Values, default=[], metavar=("ID", "ACTION", "REASON"))
    p.add_argument("--impact", required=True)
    p.add_argument("--defer", action="append", default=[])
    p = command("keep-citation", cmd_keep_citation, writes=True)
    p.add_argument("--line", required=True, help="the criterion, acceptance line or amendment, such as R1")
    p.add_argument("--decision", required=True)
    p.add_argument("--reason", required=True)
    p = command("backup", cmd_backup, writes=True)
    p.add_argument("--remote", required=True)
    p.add_argument("--branch", required=True)
    p.add_argument("--commit", required=True)
    sibling("routing").commands(command, cmd_intake)
    sibling("presentation").commands(command, cmd_intake)
    p = command("accept-limits", cmd_intake, writes=True)
    p.set_defaults(transition=sibling("findings").accept_limits)
    p.add_argument("--decision", required=True)
    p = command("link-ruling", cmd_intake, writes=True)
    p.set_defaults(transition=sibling("directives").link)
    p.add_argument("--decision", required=True)
    p.add_argument("--purpose", choices=("amend", "budget", "design", "limitation"), required=True)
    p.add_argument("--source-ref", required=True)
    p.add_argument("--principal", required=True)
    p.add_argument("--conversation")
    p.add_argument("--part", default="1")
    p = command("resolve-directive", cmd_intake, writes=True)
    p.set_defaults(transition=sibling("directives").resolve)
    p.add_argument("--request", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--disclosed")
    resolution = p.add_mutually_exclusive_group(required=True)
    resolution.add_argument("--amendment")
    resolution.add_argument("--criterion")
    resolution.add_argument("--unaffected", action="store_true")
    resolution.add_argument("--transfer")
    resolution.add_argument("--clarify", action="store_true")
    resolution.add_argument("--rewound", action="store_true", help="the owner rewound the conversation past it")
    guard = p.add_mutually_exclusive_group()
    guard.add_argument("--guard", metavar="CRITERION", help="for a correction: the task criterion that adds a check "
                       "which fails if the mistake comes back")
    guard.add_argument("--no-guard", metavar="WHY", help="for a correction: why no check can catch the mistake")
    p = command("record", cmd_record, writes=True)
    p.add_argument("--kind", choices=("directive", "correction", "pause", "resume", "delivery", "withdraw", "cancel", "release-lead"),
                   required=True)
    p.add_argument("--pause-ref", help="on resume, the source message of the current pause")
    p.add_argument("--scope", default="goal", help="goal or the affected member run's name")
    p.add_argument("--conversation")
    p.add_argument("--part", default="1")
    p.add_argument("--principal", required=True)
    p.add_argument("--source-ref", required=True)
    p.add_argument("--authenticated", action="store_true")
    p.add_argument("--text", required=True)
    p = command("continuation-check", cmd_renamed_check)
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p = command("stop-check", cmd_stop_check)
    p.add_argument("--local-command", action="append", default=[], metavar="TEXT",
                   help="a command you started on this machine whose result you have not read; repeat for each")
    p.add_argument("--wake", choices=WAKES,
                   help="report (default, a worker's message with live monitoring), wait (short local commands only) "
                        "or schedule (a check the owner asked for)")
    p.add_argument("--until", metavar="MOMENT", help="with --wake wait or schedule: when the wait times out or the check fires")
    p.add_argument("--authorized-by", metavar="TEXT", help="with --wake schedule: the owner's words asking for monitoring")
    for name, func in (("reserve", cmd_reserve), ("release", cmd_release)):
        p = command(name, func, writes=True)
        p.add_argument("--task", required=True)
        if name == "reserve":
            p.add_argument("--reuse", metavar="HANDLE",
                           help="reserve an idle agent, or bind the exact working handle reconcile identified without sending")
        else:
            p.add_argument("--evidence", help="confirmation that a reused worker did not receive the brief, or why "
                                              "the title it was seen working under cannot be bound")
    p = command("dispatch", cmd_dispatch, writes=True)
    p.add_argument("--prepare", action="store_true", help="check the confirmed seat and record a one-use send intent")
    p.add_argument("--task", required=True)
    p.add_argument("--evidence", help="new result reference when a reused worker has already finished")
    p.add_argument("--reason", help="why a confirmed start differed from the plan, including any seat exception")
    p.add_argument("--handle-id", required=True, help="the handle the launch tool returned, or the writer with --handle-kind lead")
    p.add_argument("--handle-kind", help="the harness's name for the agent, as next lists under agents, or lead for the "
                                         "lead's own work; defaults to the harness's one delegate kind")
    p.add_argument("--model", help="the model the agent runs on, when it differs from the plan")
    p.add_argument("--branch")
    p.add_argument("--start-commit", help="the commit the agent started from, when not what startingRef names now")
    p.add_argument("--where", help="where the agent works, such as a worktree path, its own sandbox or this checkout")
    p.add_argument("--route", choices=("shared", "push", "transfer"),
                   help="how the starting work reached it: it shares your checkout, a pushed branch, or the harness's "
                        "file transfer")
    p.add_argument("--collect", choices=("report", "wait", "check"),
                   help="report (default for workers, including transfers), check (inspect the result yourself) or "
                        "wait (short local commands run by the lead only)")
    p.add_argument("--brief", metavar="FILE",
                   help="the file holding the brief you sent the agent, unedited; required unless --handle-kind lead")
    p.add_argument("--candidate-ref", metavar="REF",
                   help="a final check only: the ref of your checkout that holds the integration candidate, as the "
                        "brief names its commit; defaults to HEAD. The check's pass stops counting when this ref moves")
    p = command("inspect", cmd_inspect, writes=True)
    p.add_argument("--task", required=True, action="append",
                   help="a running task whose agent you just inspected; repeat for each one you saw in the same state")
    p.add_argument("--state", required=True, choices=INSPECTED,
                   help="what the harness showed: working (mid-turn), scheduled (the monitor, asleep with its next "
                        "check set), idle (its turn ended and no handoff came), "
                        "blocked (waiting on a dialog, an approval or an error) or unreachable")
    p.add_argument("--note", help="what you saw, in a few words; required with blocked and unreachable")
    p = command("complete", cmd_complete, writes=True)
    p.add_argument("--attempt", type=int)
    p.add_argument("--handle-id")
    p.add_argument("--task", required=True)
    p.add_argument("--result", required=True, choices=("finished", "error", "cancelled"))
    p.add_argument("--handoff", help="file holding the agent's final message, unedited; required with finished")
    p = command("receipt", cmd_receipt)
    p.add_argument("--task", required=True)
    how = p.add_mutually_exclusive_group()
    how.add_argument("--ref", help="the ref that holds the task's work; defaults to the task's branch")
    how.add_argument("--in-place", action="store_true", help="the task worked in the run's checkout with no branch")
    how.add_argument("--merged", metavar="SHA", help="the commit a pull request landed the work as, squashed or rebased")
    p.add_argument("--after", metavar="SHA", help="with --merged: the commit just before the first one the pull "
                                                  "request landed; defaults to the first parent of --merged")
    p = command("integrate", cmd_integrate, writes=True)
    p.add_argument("--task", required=True)
    how = p.add_mutually_exclusive_group(required=True)
    how.add_argument("--commit", help="the commit on the integration branch that holds the task's work")
    how.add_argument("--in-place", action="store_true", help="the work is in the shared checkout; there is no branch")
    how.add_argument("--merged", metavar="SHA",
                     help="the commit on the base branch that a pull request landed the work as, squashed or rebased, "
                          "so that no commit there contains the task's branch")
    p.add_argument("--ref", help="with --commit: the ref that holds the task's work; defaults to the task's branch")
    p.add_argument("--after", metavar="SHA", help="with --merged: the commit just before the first one the pull "
                                                  "request landed; defaults to the first parent of --merged")
    p = command("reassess", cmd_reassess, writes=True)
    p.add_argument("--task", required=True)
    p.add_argument("--evidence", required=True)
    p.add_argument("--approach", required=True)
    p.add_argument("--capability-failure", action="store_true",
                   help="the evidence shows the prior worker lacked capability; request one step up for this retry")
    p = command("note", cmd_note, writes=True)
    p.add_argument("--message", required=True)
    p = command("status", cmd_status)
    p.add_argument("--out")
    p.add_argument("--link-prefix", help="URL that an agent's handle is appended to, such as https://host.example/conversations")
    p = command("adopt", cmd_adopt, writes=True)
    p.add_argument("--handle-id", required=True, help="an open agent that belongs to this work and that no dispatch recorded")
    p.add_argument("--handle-kind", help="the harness's name for the agent; defaults to its one delegate kind")
    p.add_argument("--note", required=True, help="what the agent did and where its work is, in one sentence")
    p = command("close", cmd_close, writes=True)
    p.add_argument("--handle-id", required=True, help="the agent you closed with the harness's own tool, as next lists it")
    p.add_argument("--owner-agreed", action="store_true",
                   help="the owner agreed to closing it: needed when authority says to ask, and for an adopted agent")
    command("report", cmd_report)
    p = sub.add_parser("handoff", help="for workers: write a handoff the recorder reads, or check one before sending it")
    hand = p.add_subparsers(dest="handoff_command", required=True)
    q = hand.add_parser("check", help="read FILE as the recorder would; exit 1 and say why when it would not take it")
    q.add_argument("file")
    q.add_argument("--verifier", action="store_true", help="a verifier's handoff, not a worker's")
    q.add_argument("--target", help="a verifier's task: ## Target must name it")
    q.add_argument("--candidate", metavar="COMMIT",
                   help="a final check's brief named this full commit: ## Target must write `<branch> at <commit>` for it")
    q = hand.add_parser("write", help="write the handoff from its values, reading it back before saving it")
    q.add_argument("--out", required=True)
    q.add_argument("--verifier", action="store_true")
    q.add_argument("--status", choices=STATUSES)
    q.add_argument("--verification", choices=VERDICTS)
    q.add_argument("--branch")
    q.add_argument("--no-branch", action="store_true")
    q.add_argument("--commit", help="the commit your work ends at, written after the branch")
    q.add_argument("--not-pushed", action="store_true", help="with --commit: the branch is not pushed")
    q.add_argument("--did", action="append", default=[], help="a line for What I did; repeat")
    q.add_argument("--note", action="append", default=[], help="a line for Notes; repeat")
    q.add_argument("--follow-up", action="append", default=[], help="a line for Suggested follow-ups; repeat")
    q.add_argument("--target", help="a verifier's task, or a final check's integration branch")
    q.add_argument("--at", help="a verifier: the full commit it checked; a final check: the full candidate commit")
    q.add_argument("--candidate", metavar="COMMIT", help="a final check: the full commit its brief named")
    q.add_argument("--ran", action="append", default=[], help="a line for What I ran; repeat")
    q.add_argument("--finding", action="append", default=[], help="a line for Findings; repeat")
    q.add_argument("--findings", metavar="JSON", help="structured reports; [] if none")
    q.add_argument("--decisions", metavar="JSON", help="decisions the work proposes, for the lead to record or reject")
    p.set_defaults(func=cmd_handoff)
    p = command("diagnostic", cmd_diagnostic, writes=True)
    p.add_argument("--action", required=True)
    p.add_argument("--input-digest", required=True)
    mode = p.add_mutually_exclusive_group(required=True)
    failed = mode.add_argument("--failed", metavar="COMMAND", help="recorder command name, without arguments")
    mode.add_argument("--repaired", metavar="CHECK", help="the successful manual check for this exact failure")
    p.add_argument("--reason", choices=("refused", "exception", "timeout"), default="refused")
    p = sub.add_parser("leads", help="for harness hooks: a pointer to each unsettled run this handle leads")
    p.add_argument("--root", default=".", help="the repository that holds .orchestrate/")
    p.add_argument("--handle", help="the lead's handle; without it, every unsettled run")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--paths", action="store_true", help="print only each run's workspace path, one per line")
    mode.add_argument("--watchdog", action="store_true", help="only opted-in runs needing a wake for --handle")
    mode.add_argument("--pause-watchdog", action="store_true", help="suspend automatic recovery for --handle until sync --watchdog")
    p.add_argument("--store", help="the lead's store, to report a lead whose record is gone; defaults to ORCHESTRATE_STORE")
    p.add_argument("--hook", metavar="HARNESS", help="the harness whose hook asks, named in the resume command it prints")
    p.add_argument("--hook-protocol", type=int)
    p.add_argument("--hook-skill")
    p.set_defaults(func=cmd_leads)
    p = sub.add_parser("resume", help="the lead's resume card, also with no run open; run it first after any restart")
    p.add_argument("--root", default=".", help="the folder that holds .orchestrate/")
    p.add_argument("--handle", required=True, help="the lead's own handle")
    p.add_argument("--store", help="the lead's store; defaults to the one its record names, then ORCHESTRATE_STORE")
    p.add_argument("--hook", metavar="HARNESS", help="set when a hook's pointer brought you here, to record it works")
    p.add_argument("--hook-protocol", type=int)
    p.add_argument("--hook-skill")
    p.add_argument("--page", type=int, help="print this page of obligations instead of the card")
    p.set_defaults(func=cmd_resume)
    p = sub.add_parser("checkpoint", help="checkpoint the lead's records to its store now")
    p.add_argument("--root", default=".")
    p.add_argument("--handle", required=True)
    p.set_defaults(func=cmd_checkpoint)
    p = sub.add_parser("restore", help="put back missing or damaged records from the lead's latest checkpoint")
    p.add_argument("--root", help="where to restore; defaults to the root the checkpoint was taken at")
    p.add_argument("--handle", required=True)
    p.add_argument("--store", help="defaults to ORCHESTRATE_STORE")
    p.set_defaults(func=cmd_restore)
    p = sub.add_parser("import", help="link runs from before lead records to a lead and goal, without moving them")
    p.add_argument("--root", default=".")
    p.add_argument("--handle", help="only runs this handle writes")
    p.set_defaults(func=cmd_import)
    p = command("takeover", cmd_takeover, writes=True)
    p.add_argument("--from", dest="from_writer", required=True, help="the run's current writer, which --writer replaces")
    p = command("reconcile", cmd_reconcile)
    p.add_argument("--entry", action="store_true", help="open a new reconciliation epoch first, on entering the run")
    p.add_argument("--writer", help="with --entry: the run's writer")
    p = command("observe", cmd_observe, writes=True)
    p.add_argument("--source", required=True, help="what showed the workers, such as the host tool that listed them")
    p.add_argument("--file", required=True, help="JSON: the workers as the host listed them")
    p.add_argument("--inbox", nargs=2, action=Values, default=[], metavar=("HANDLE", "FILE"),
                   help="recover an unprepared start with the unedited brief saved by this worker")
    p.add_argument("--partial", action="store_true", help="the listing missed pages or workers the host could not show")
    p.add_argument("--scope", default="workers", help="workers for every related worker, or handle:<id> for one")
    p.add_argument("--fresh-minutes", type=int, default=15, help="how long the observation may be relied on")
    p.add_argument("--observed-at", help="when the host showed it, when that was not now")
    p.add_argument("--pages", type=int, default=1, help="how many pages the listing took")
    p = command("record-close", cmd_record_close, writes=True)
    p.add_argument("--evidence", required=True, help="complete observation ID confirming one or more archived workers")
    p = command("grant", cmd_grant, writes=True)
    p.add_argument("--conversation")
    p.add_argument("--part", default="1")
    p.add_argument("--recipient", help="the new handle authorized to take over this leadership")
    p.add_argument("--principal")
    p.add_argument("--action", help=f"one of {', '.join(sibling('lifecycle').GUARDED)}, or * for all")
    p.add_argument("--target", help="a handle, run ID or other target; a trailing * covers a prefix")
    p.add_argument("--source-channel", help="use owner-direct or host-rule with --authenticated and the original "
                                            "--source-ref; quotations are refused without saving")
    p.add_argument("--source-ref", required=True, help="the message the grant came from")
    p.add_argument("--authenticated", action="store_true", help="required: the host authenticated the original sender")
    p.add_argument("--deny", action="store_true", help="a prohibition, which wins over every grant")
    p.add_argument("--until", help="when the grant expires")
    p.add_argument("--revoke", metavar="GRANT", help="revoke a recorded grant")
    p = command("effect", cmd_effect, writes=True)
    p.add_argument("--intend", metavar="ACTION", help="save the intent of an effect before it runs")
    p.add_argument("--commit", help="full local commit ID for a push to a named target, or the head of the branch a merge "
                                    "takes in")
    p.add_argument("--source", metavar="BRANCH", help="the pushed branch a merge takes into --target")
    p.add_argument("--ci-passed", metavar="JSON", help="CI's result for --commit, for a merge; see "
                                                                  "references/integration.md")
    p.add_argument("--base", metavar="BRANCH", help="the branch a pull request from --target merges into, for open-pr")
    p.add_argument("--target")
    p.add_argument("--detail")
    p.add_argument("--check", metavar="OP", help="check authority and freshness again right before executing OP")
    p.add_argument("--settle", metavar="OP", help="record the receipt the host showed after OP")
    p.add_argument("--outcome", choices=("done", "absent", "failed"))
    p.add_argument("--evidence", help="where the host showed the outcome")
    p = command("classify", cmd_classify, writes=True)
    p.add_argument("--handle-id", required=True)
    p.add_argument("--as", dest="as_", required=True, choices=("related", "unrelated", "unknown", "retained"))
    p.add_argument("--note", required=True)
    p.add_argument("--until", action="append", default=[],
                   help="with retained: what it is kept for, as task:NAME, decision:ID or follow-up:ID; repeat")
    p.add_argument("--review", help="with retained: a note on when to look at it again; it wakes nobody")
    p = command("except", cmd_except, writes=True)
    p.add_argument("--task", required=True)
    p.add_argument("--reason", required=True)
    p = command("transfer", cmd_transfer, writes=True)
    p.add_argument("--from", dest="from_writer", required=True)
    p.add_argument("--grant", required=True, help="the owner's transfer grant on this run")
    p.add_argument("--checkpoint", required=True, help="the checkpoint reconcile printed, after you verified it")

    failed.choices = (*sub.choices, "freeze", "amend", "brief")
    return parser


@intake.invocation()
def main(argv=None):
    args = build_parser().parse_args(argv)
    if not args.command:
        print(__doc__)
        return 2
    if args.command == "leads":
        try:
            text = args.func(args)
        except Exception:
            if args.hook_protocol is not None:
                return 1  # the supervising adapter records this independently of the failed recorder
            text = "Orchestrating-work recovery fault: run.py leads failed. Check the recorder and run resume manually."
        if text:
            print(text)
        return 0
    try:
        if args.command == "resume":
            for workspace in sibling("persistence").run_dirs(Path(args.root).resolve() / ".orchestrate"):
                keep_reader(workspace)
        elif hasattr(args, "workspace"):
            keep_reader(args.workspace)
        if args.command == "next" or (args.command == "stop-check" and args.wake != "schedule"):
            view = intake.recorded_view
            token = view.set(True)
            try:
                out = args.func(args)
            finally:
                view.reset(token)
        else:
            out = args.func(args)
        if args.command in ("resume", "checkpoint", "restore", "import"):
            print(json.dumps(out, indent=2 if args.command != "resume" else None, ensure_ascii=False))
            return 0
        if args.command != "handoff":  # a worker's command belongs to no run
            out["rules"] = standing_rules(args.workspace)
        print(json.dumps(out, indent=2))
        return 0
    except (Refusal, lifecycle().LifecycleError, sibling("persistence").Refusal) as err:
        if not hasattr(args, "workspace"):
            if getattr(err, "report", None) is not None:  # handoff: a worker's report, with no run's rules
                print(json.dumps(err.report, indent=2))
            print(f"error: {err}", file=sys.stderr)
            return 1
        if getattr(err, "report", None) is not None:
            print(json.dumps({**err.report, "rules": standing_rules(args.workspace)}, indent=2))
        print(f"error: {err}", file=sys.stderr)
        return 1
    finally:
        for workspace in ([args.workspace] if hasattr(args, "workspace") else
                          sibling("persistence").run_dirs(Path(args.root).resolve() / ".orchestrate")
                          if args.command == "resume" else ()):
            notice_releases(workspace, args.command in ("next", "stop-check"))


if __name__ == "__main__":
    sys.exit(main())
