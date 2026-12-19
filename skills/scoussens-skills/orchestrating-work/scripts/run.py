#!/usr/bin/env python3
"""Record an orchestrated run: check the plan, say what may launch, record what did.

Usage:
  run.py init <workspace> --writer ID [--run-id ID] [--harness NAME] [--root DIR] [--depth N]
  run.py check <workspace> [--root DIR] [--depth N]
  run.py sync <workspace> --writer ID [--refresh-settings] [--root DIR]
  run.py next <workspace>
  run.py review-decisions <workspace> --writer ID --seen TOKEN --impact TEXT [--defer ID ...]
  run.py plan-record <workspace> --writer ID --seen TOKEN
  run.py backup <workspace> --writer ID --remote NAME --branch BRANCH --commit SHA
  run.py reserve <workspace> --writer ID --task NAME [--reuse HANDLE]
  run.py release <workspace> --writer ID --task NAME
  run.py dispatch <workspace> --writer ID --task NAME --handle-id ID [--handle-kind KIND] [--model M] [--branch B]
                  [--start-commit SHA] [--where TEXT] [--route shared|push|transfer] [--collect report|wait|check]
                  [--brief FILE]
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
  run.py grant <workspace> --writer ID (--principal P --action A --target T --source-channel C --source-ref REF
               [--authenticated] [--deny] [--until TIME] | --revoke GRANT --source-ref REF)
  run.py effect <workspace> --writer ID (--intend ACTION --target T [--detail TEXT] |
                --settle OP --outcome done|absent|failed --evidence TEXT)
  run.py classify <workspace> --writer ID --handle-id ID --as related|unrelated|unknown|retained --note TEXT
                  [--review TEXT]
  run.py except <workspace> --writer ID --task NAME --reason TEXT
  run.py transfer <workspace> --writer NEW --from OLD --grant GRANT --checkpoint DIGEST

The last seven keep the run's worker lifecycle and authority in lifecycle.json beside state.json, through
scripts/lifecycle.py: see references/lifecycle.md.
  run.py leads --root DIR [--handle ID] [--paths] [--store DIR] [--hook HARNESS]
  run.py resume --root DIR --handle ID [--store DIR] [--hook HARNESS] [--page N]
  run.py checkpoint --root DIR --handle ID
  run.py restore --handle ID [--root DIR] [--store DIR]
  run.py import --root DIR [--handle ID]

The workspace holds plan.json, which the lead writes, and state.json,
decision-weights.json, handoffs/ and briefs/, which only this script writes. It never launches, messages or stops
an agent: the lead does that with the harness's own tools and records the
result here. So a task it shows as running is one the lead dispatched; only
inspect, which records what the lead saw of the agent, says it is at work. Every writing command but init takes --seen TOKEN, the token the
latest next printed; a write, or an edit to plan.json, makes the token stale.
Every command but leads, resume, checkpoint, restore and import prints JSON that ends with `rules`, the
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

The repository's ledger of owner decisions, .nthplusio-skills/decisions.json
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

Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from contextlib import contextmanager
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
DECLARATION = SKILL / "config" / "orchestrate.section.json"
ASSETS = SKILL / "assets"
SCHEMA_VERSION = 6
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
PASSED = ("live-ui-verified", "unit-test-verified", "type-check-only")
VERDICTS = PASSED + ("verifier-blocked", "verifier-failed", "not-verified")
STATUSES = ("success", "partial", "blocked")
INSPECTED = ("working", "idle", "blocked", "unreachable")  # what the lead saw of a running task's agent
STALLED = INSPECTED[1:]  # the agent is not at work, so the task is not running whatever its status says
CHECK_MINUTES = 30  # limits.check_minutes for a run whose saved settings predate it
# The handoff headings the recorder reads, which every first brief must therefore hold: a worker's, then a verifier's.
READ_HEADINGS = {False: ("Status", "Branch", "Verification"), True: ("Verification", "Target")}
RESEND = "Ask the agent to resend its handoff in the handoff format; do not edit it yourself."
TERMS = ("owner", "helper")  # the pack's own names for an agent a lead can start
# Accepted when harness-discovery saved no agents for the run's harness. Nothing is known about them.
FALLBACK_KINDS = {"thread": "owner", "subagent": "helper"}
LEDGER = "decisions.json"  # a workspace ledger from before the repository's; next says to move its entries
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
                      f"{SCHEMA_VERSION}; use the version of the skill that wrote this run")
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
    return version


def read_state(workspace):
    """(state, whether it was upgraded in memory). Refuses a file this script did not write."""
    path = Path(workspace) / "state.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Refusal(f"state.json not found at {path}; run init first")
    except (json.JSONDecodeError, UnicodeDecodeError) as err:
        raise Refusal(f"state.json at {path} is not valid JSON ({err}); only run.py writes this file, so restore "
                      "the copy from before it was edited or cut short: state.json.bak beside it holds the one "
                      "before the last save")
    upgraded = upgrade(state)
    found = state_problems(state)
    if found:
        more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
        raise Refusal(f"state.json {found[0]}{more}; {path} is not as run.py wrote it, so restore the copy "
                      "from before it was edited")
    return state, upgraded


def write_state(workspace, state):
    found = state_problems(state)
    if found:
        raise Refusal(f"nothing was saved: state.json {found[0]}, which run.py would refuse to read back; "
                      "correct the value you passed, or report this as a fault in run.py")
    # Keeps the copy before this save as state.json.bak, for a file later edited or cut short.
    sibling("persistence").atomic_write(Path(workspace) / "state.json", encode_state(state))


def encode_state(state):
    return (json.dumps(state, indent=2) + "\n").encode("utf-8")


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
    found = git(root, "rev-parse", "--show-toplevel") if root else None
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
    ledger = ledger_path(top)
    names, notes = set(), None
    if ledger is not None:
        rel = ledger.relative_to(Path(top).resolve()).as_posix()
        names = {rel, rel + ".bak", rel + ".tmp", rel[:-len(".json")] + ".md", rel[:-len(".json")] + "-notes.md"}
        notes = rel[:-len(".json")] + "/"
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


def segments(glob):
    """A glob as path segments for the overlap test: `./`, a leading `/` and doubled slashes dropped,
    letters folded to one case so a case-insensitive disk is covered, and any segment holding `**`
    taken as `**`, which spans zero or more segments."""
    glob = glob.strip().replace("\\", "/").lower()
    return tuple("**" if "**" in part else part for part in glob.split("/") if part and part != ".")


@lru_cache(maxsize=None)
def names_overlap(a, b):
    """Whether one file name can match both segment globs, where `*` is any run and `?` one character."""
    if not a and not b:
        return True
    if a[:1] == "*":
        return names_overlap(a[1:], b) or (bool(b) and names_overlap(a, b[1:]))
    if b[:1] == "*":
        return names_overlap(a, b[1:]) or (bool(a) and names_overlap(a[1:], b))
    if not a or not b:
        return False
    return (a[0] == b[0] or "?" in (a[0], b[0])) and names_overlap(a[1:], b[1:])


@lru_cache(maxsize=None)
def globs_overlap(a, b):
    """Whether one path can match both globs, given as segments."""
    if not a and not b:
        return True
    if a[:1] == ("**",):
        return globs_overlap(a[1:], b) or (bool(b) and globs_overlap(a, b[1:]))
    if b[:1] == ("**",):
        return globs_overlap(a, b[1:]) or (bool(a) and globs_overlap(a[1:], b))
    if not a or not b:
        return False
    return names_overlap(a[0], b[0]) and globs_overlap(a[1:], b[1:])


@lru_cache(maxsize=None)
def glob_covers(outer, inner):
    """Whether every path inner matches, outer matches too. It may answer no for a pair that is, which
    only keeps a clash it could have cleared."""
    if not outer and not inner:
        return True
    if outer[:1] == ("**",):
        return glob_covers(outer[1:], inner) or (bool(inner) and glob_covers(outer, inner[1:]))
    if not outer or not inner or inner[0] == "**":
        return False
    first, part = outer[0], inner[0]
    fits = first == part or first == "*" or ("*" not in part and "?" not in part and fnmatchcase(part, first))
    return fits and glob_covers(outer[1:], inner[1:])


def path_clash(mine, theirs):
    """The glob of `mine` that may write a path `theirs` may write too, or None. Each is (pathsAllowed,
    pathsForbidden); a shared area that either side forbids is not a clash."""
    forbidden = [segments(glob) for glob in mine[1] + theirs[1]]
    for glob in mine[0]:
        a = segments(glob)
        for other in theirs[0]:
            b = segments(other)
            if globs_overlap(a, b) and not any(glob_covers(f, a) or glob_covers(f, b) for f in forbidden):
                return glob
    return None


def plan_digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode("utf-8")).hexdigest()


def on_lead_model(kind):
    """The lead itself, or a kind the launcher cannot give a model, which runs on the lead's."""
    return kind["term"] == "lead" or kind.get("model") is False


def lead_bound(task):
    """Work that must not land on the lead's model by accident: it changes files or leads a slice."""
    return task.get("type") == "subplanner" or (task.get("type") != "verifier" and bool(task.get("pathsAllowed")))


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def fallback_kinds():
    return [{"native": native, "term": term, "tool": None, "model": None, "effort": None, "workspace": "unknown",
             "completion": None, "follow_up": None, "launch": None} for native, term in FALLBACK_KINDS.items()]


def harness_entry(saved, harness):
    """(key, entry) of the harness in saved discovery, matched by the slug of its key or of an alias."""
    harnesses = saved.get("harnesses") if isinstance(saved, dict) else None
    harnesses = harnesses if isinstance(harnesses, dict) else {}

    def names(name):  # the entry's key and every alias it lists
        aliases = harnesses[name].get("aliases") if isinstance(harnesses[name], dict) else None
        return [name] + [alias for alias in (aliases if isinstance(aliases, list) else []) if isinstance(alias, str)]

    key = next((name for name in harnesses if slug(harness) in map(slug, names(name))), None)
    entry = harnesses.get(key) if key is not None else None
    return key, entry if isinstance(entry, dict) else None


def saved_facts(root, harness):
    """fact(group, name): the text harness-discovery saved for this harness under that name, or None."""
    try:
        saved = json.loads((Path(root) / ".nthplusio-skills" / "discovery.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = None
    entry = harness_entry(saved, harness)[1] or {}

    def fact(group, name):
        value = entry.get(group, {}).get(name) if isinstance(entry.get(group), dict) else None
        return value if isinstance(value, str) and value.strip() else None
    return fact


def read_closing(root, harness):
    """How this harness closes an agent and what to fetch first, as harness-discovery saved them, or nulls."""
    fact = saved_facts(root, harness)
    return {"how": fact("owners", "close"), "retain": fact("evidence", "retain_before_close")}


def read_inspecting(root, harness):
    """How this harness reads the state of an agent the lead started, as harness-discovery saved it, or None."""
    return saved_facts(root, harness)("owners", "inspect")


def read_agents(root, harness):
    """(the run's agent kinds, a warning or None), from what harness-discovery saved in the repository."""
    path = Path(root) / ".nthplusio-skills" / "discovery.json"
    fallback = {"source": "default", "kinds": fallback_kinds()}
    accepted = ("so --handle-kind accepts thread and subagent and no rule about their model or workspace applies; "
                "run harness-discovery, then sync")
    if not path.exists():
        return fallback, f"harness-discovery has not been run: {path} does not exist, {accepted}"
    key, entry = harness_entry(read_json(path, "discovery.json"), harness)
    terms = entry.get("terms") if entry is not None else None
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


def check_plan(plan, settings, depth, kinds=None):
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
    if any(path[:1] == ("tasks",) for path, _ in shape):
        return errors, warnings
    if any(t.get("seat") for t in tasks) and (not all(t.get("seat") for t in tasks) or not plan.get("acceptanceCriteria")):
        errors.append("every task needs a configured seat and the goal needs acceptanceCriteria")
    names = [task["name"] for task in tasks]
    by_name = {task["name"]: task for task in tasks}
    for task in tasks:
        label = task["name"]
        if names.count(label) > 1:
            errors.append(f"{label}: name is used by more than one task")
        seat = task.get("seat")
        seat = lifecycle().SEATS.get(seat, (seat,))[0]
        model = task.get("model")
        if seat:
            allowed = {"worker": ("worker", "worker_judgment", "worker_mechanical"),
                       "verifier": ("verifier",), "subplanner": ("sublead",)}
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
    if not errors:
        cycle = find_cycle(by_name)
        if cycle:
            errors.append("tasks depend on each other in a loop: " + " -> ".join(cycle))
        coded = [task["name"] for task in tasks if changes_files(task)]
        finals = [task for task in tasks if task["type"] == "verifier" and "verifies" not in task]
        if coded and not finals:
            warnings.append(f"no final check: add a verifier with no verifies whose dependsOn lists {', '.join(coded)}, "
                            "so the integrated result is checked once, on the whole")
        elif coded:
            gaps = min(([name for name in coded if name not in (final.get("dependsOn") or [])], final["name"])
                       for final in finals)
            if gaps[0]:
                warnings.append(f"no final check covers {', '.join(gaps[0])}: add them to {gaps[1]}'s dependsOn")
    return errors, warnings


def model_problem(model):
    if not isinstance(model, str) or not model.strip():
        return "is missing"
    if model.strip().lower() in ("inherit", "default"):
        return f"is {model}, which names no model"
    return None


def find_cycle(by_name):
    seen, stack = set(), []

    def visit(name):
        if name in stack:
            return stack[stack.index(name):] + [name]
        if name in seen or name not in by_name:
            return None
        seen.add(name)
        stack.append(name)
        for wanted in needs(by_name[name]):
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


CLI = "python3 -B " + shlex.quote(str(Path(__file__).resolve()))
DECISIONS_CLI = "python3 -B " + shlex.quote(str(Path(__file__).resolve().parent / "decisions.py"))
SKILL_TEXT = SKILL / "SKILL.md"


def shell_word(value):
    return shlex.quote(str(value))


def hours_since(moment):
    return (datetime.now(timezone.utc) - datetime.fromisoformat(moment)).total_seconds() / 3600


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
        return {**task, "model": lifecycle().resolve_seat(task, settings)["model"]}
    return task


def new_row(task, plan):
    return {"name": task["name"], "type": task["type"],
            "branch": f"orch/{plan['rootSlug']}/{task['name']}",
            "startingRef": task.get("startingRef") or plan.get("baseBranch", "workspace"), "startCommit": None,
            "dependsOn": needs(task), "model": task["model"], "agentId": None, "handleKind": None,
            "handleTerm": None, "status": "pending", "resultStatus": None, "handoffPath": None, "startedAt": None,
            "finishedAt": None, "lastUpdate": None, "note": None, "attempts": 0, "prNumber": None,
            "verification": None, "verifiedAttempt": None, "integration": None, "reserved": None, "paths": None,
            "whereabouts": None, "inspected": None, "headCommit": None, "history": []}


class Run:
    """plan.json and state.json of one workspace, with the rules that read them."""

    def __init__(self, workspace):
        self.workspace = Path(workspace)
        self.plan = read_json(self.workspace / "plan.json", "plan.json")
        if not isinstance(self.plan, dict):
            raise Refusal("plan.json must hold one JSON object; correct it, then run check")
        self.state, self.upgraded_from = read_state(self.workspace)
        self.upgraded = self.upgraded_from is not None
        self.meta = self.state["run"]
        self.settings = self.meta["settings"]
        tasks = self.plan.get("tasks")
        self.tasks = {t["name"]: resolved_task(t, self.settings) for t in (tasks if isinstance(tasks, list) else [])
                      if isinstance(t, dict) and isinstance(t.get("name"), str)}
        self.rows = {r["name"]: r for r in self.state["tasks"]}
        self.adopted = self.state["adopted"]
        self.ledger_file = ledger_path(self.meta["root"])
        self.token = run_token(self.workspace, self.ledger_file)
        self.ledger, self.ledger_fault = read_ledger(self.ledger_file)
        if self.ledger is None and not self.ledger_fault and self.settings.get("ledgerRequired"):
            self.ledger_fault = f"expected decision ledger missing at {self.ledger_file}"
        self.quality, self.quality_fault = sibling("quality").load(self.workspace)
        sibling("quality").apply_vetoes(self.quality, self.ledger)
        if self.settings.get("seatPlan"):
            if not self.quality or not (self.workspace / "lifecycle.json").is_file():
                raise Refusal("recovery fault: restore quality.json and lifecycle.json before continuing")
            self.goal, self.lead = sibling("persistence").lineage(self.workspace)
            if self.lead["handle"] != self.meta["writer"]:
                raise Refusal("recovery fault: writer and lead disagree; resume to finish any transfer")
        # In the ledger's priority order, which every list of asks below keeps.
        self.asks = sibling("decisions").open_asks(self.ledger, self.ledger_file) if self.ledger else []
        slug = self.plan.get("rootSlug")
        self.prefix = f"{slug}/" if isinstance(slug, str) else None  # a block names this run's task after it

    def ledger_path(self):
        """The ledger for this run's authorized workspace."""
        return self.ledger_file

    def decisions_cli(self, command, *rest):
        where = ["--ledger", shell_word(self.ledger_file)] if self.ledger_file else []
        return " ".join([DECISIONS_CLI, command, *rest, *where])

    def holds(self, name):
        """The open asks whose blocks name this run's task name, as <rootSlug>/<name>."""
        return [ask for ask in self.asks if self.prefix and self.prefix + name in ask["blocks"]]

    def decision_hold(self, row):
        """The open asks that hold row back: each one whose blocks names it, while it has an attempt still to
        make. A running task is not held, having no retry reason: the lead decides whether to stop it."""
        return self.holds(row["name"]) if self.holdable(row) else []

    def holdable(self, row):
        """Whether row has an attempt still to make, so that an open ask can hold it."""
        return row["attempts"] < self.limit(row) and (row["status"] == "pending" or self.retry_reason(row) is not None)

    def decision_weights(self):
        """What decisions.py reads of this run to order the open asks: each task with an attempt still to make,
        with whether only an owner decision could keep it from starting now (`ready`) and the other such tasks
        that wait on it, directly or through another task (`behind`)."""
        live = {name for name, row in self.rows.items() if self.holdable(row)}
        waits = {}
        for row in self.rows.values():
            for need in row["dependsOn"]:
                waits.setdefault(need, []).append(row["name"])
        tasks = {}
        for name in sorted(live):
            row, seen, queue = self.rows[name], set(), [name]
            while queue:
                for other in waits.get(queue.pop(), []):
                    if other != name and other not in seen:
                        seen.add(other)
                        queue.append(other)
            tasks[name] = {"ready": not (self.unmet(row) or self.final_hold(row)), "behind": sorted(seen & live)}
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
        path = str(self.ledger_file)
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
        return {"ledger": path, "fault": None, "summary": decisions.summary_line(self.ledger, path),
                "counts": decisions.counts(self.ledger), "details": self.ledger["published"] or path,
                "outsidePlan": outside, "holdingThisRun": holding, "priority": [ask["id"] for ask in self.asks]}

    def decision_queue(self):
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
        # Showing a card changes delivery, not the decision the lead reviewed.
        children = {}
        for entry in entries:
            for parent in entry["after"]:
                children.setdefault(parent, []).append(entry["id"])
        inputs = {e["id"]: plan_digest({k: v for k, v in e.items() if k != "shown"})
                  for e in (self.ledger or {}).get("entries", []) if e["id"] in scoped or e["id"] in children}
        missing = children.keys() - inputs.keys()
        if missing:
            return {"fault": "Missing decision prerequisites: " + ", ".join(sorted(missing))}
        directives = [d for d in getattr(self, "goal", {}).get("directives", [])
                      if d["kind"] in ("directive", "correction")]
        goal = plan_digest([self.plan, directives, (self.quality or {}).get("amendments", [])])
        prior = self.meta.get("decisionReview", {})
        old = prior.get("inputs", {})
        changed = sorted(i for i in old.keys() | inputs.keys() if old.get(i) != inputs.get(i))
        plan_changed = goal != prior.get("goal")
        review = bool(changed or revisit or (plan_changed and (prior or self.settings.get("seatPlan"))))
        affected = set(scoped if plan_changed else changed)
        todo = list(affected)
        while todo:
            for child in children.get(todo.pop(), []):
                if child not in affected:
                    affected.add(child)
                    todo.append(child)
        ready = [e["id"] for e in pending if not waiting[e["id"]]]
        shown = [e["id"] for e in pending if e["shown"]]
        deferred = [] if review else prior.get("deferred", [])
        candidate = next((i for i in ready if i not in shown), None)
        held = sorted({b[len(self.prefix):] for e in entries if e["id"] in affected and e["status"] != "open"
                       for b in e["blocks"] if b.startswith(self.prefix)}) if prior else []
        return {"snapshot": {"goal": goal, "inputs": inputs}, "reviewRequired": review,
                "heldForReview": held,
                "planChanged": plan_changed, "changed": changed, "reviewIds": sorted(affected),
                "lastImpact": prior.get("impact"), "routes": routes, "revisit": revisit,
                "open": list(waiting), "waitingOn": {i: ids for i, ids in waiting.items() if ids},
                "awaitingReply": shown, "deferred": deferred, "ready": ready,
                "askNext": None if review or set(shown).difference(deferred) else candidate,
                "disclose": [e["id"] for e in entries if e["status"] == "standing" and not e["shown"]]}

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

    def limit(self, row):
        task = self.tasks.get(row["name"], {})
        return task.get("maxAttempts") or 1 + self.settings["retry"]["rounds"]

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
        """For a final check that passed: the tasks that finished after it started, which its verdict does not cover."""
        if not self.final(row) or row["resultStatus"] != "success" or not row["startedAt"]:
            return []
        began = datetime.fromisoformat(row["startedAt"])
        return [r["name"] for r in self.rows.values() if r["type"] != "verifier" and r["status"] != "pruned"
                and r["finishedAt"] and datetime.fromisoformat(r["finishedAt"]) > began]

    def final_hold(self, row):
        """Why a failed final check may not run again yet, or None. It waits for a fix: a task it
        waits on that passed after it failed."""
        if not self.final(row) or row["status"] != "handed-off" or row["resultStatus"] != "failed":
            return None
        ended = datetime.fromisoformat(row["finishedAt"])
        for name in row["dependsOn"]:
            dep = self.rows.get(name)
            if dep and self.passed(dep) and dep["finishedAt"] and datetime.fromisoformat(dep["finishedAt"]) > ended:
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
        return [name for name in row["dependsOn"]
                if name in self.rows and changes_files(self.tasks.get(name, {}))
                and self.passed(self.rows[name]) and not self.integrated(self.rows[name])]

    def unmet(self, row):
        task = self.tasks.get(row["name"], {})
        target = task.get("verifies") if row["type"] == "verifier" else None
        out = []
        for wanted in row["dependsOn"]:
            dep = self.rows.get(wanted)
            if dep is None:
                out.append(wanted)
            elif wanted == target:
                if dep["status"] != "handed-off" or dep["resultStatus"] != "success":
                    out.append(wanted)
            elif not self.passed(dep):
                out.append(wanted)
        return out + self.unintegrated(row)

    def retry_reason(self, row):
        """Why a task that already ran should run again, or None."""
        if row["status"] in ("error", "cancelled"):
            return f"the last attempt ended as {row['status']}"
        if handoff_status(row) != "accepted":
            return None
        if row["type"] == "verifier":
            target = self.rows.get(self.tasks.get(row["name"], {}).get("verifies"))
            if target and row["verifiedAttempt"] is not None and target["attempts"] > row["verifiedAttempt"]:
                return f"{target['name']} was reworked after this verdict"
            if row["verification"] in ("verifier-blocked", "not-verified"):
                return "the verifier could not run its checks"
            if self.final(row) and row["resultStatus"] != "success":
                return "the integrated result did not pass; run it again once the fixes are integrated"
            late = self.stale(row)
            if late:
                return f"{', '.join(late)} finished after this check started, so its pass does not cover them"
            return None
        # A verifier that could not run its checks found nothing wrong with the work: it is not sent back.
        if row["verification"] == "verifier-failed":
            return "its verifier reported verifier-failed"
        if row["resultStatus"] != "success":
            return f"its handoff reported {row['resultStatus']}"
        return None

    def suggested_model(self, row):
        """One effort step up to the configured ceiling, then the step-up seat, then nothing.
        A verifier keeps its seat: it runs again because the work changed, not because it fell short."""
        if row["type"] == "verifier":
            return row["model"]
        model, step_up = row["model"], self.settings["seats"]["step_up"]
        name, _, effort = model.partition("@")
        ceiling = EFFORTS.index(self.settings["retry"]["effort_ceiling"])
        if effort in EFFORTS and EFFORTS.index(effort) < ceiling:
            return f"{name}@{EFFORTS[EFFORTS.index(effort) + 1]}"
        return step_up if step_up != model else None

    def running(self):
        return [r for r in self.rows.values() if r["status"] == "running"]

    def reserved(self, skip=None):
        return [r for r in self.rows.values() if r["reserved"] and r["name"] != skip]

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
                    used += sum(t["attempts"] + bool(t.get("reserved")) for t in state["tasks"])
        return used

    def busy(self, skip=None):
        """Running and reserved tasks other than skip, as (name, (allowed, forbidden), shares the lead's checkout).
        A running task keeps the paths its dispatch read, so removing it from plan.json does not hide them."""
        out = []
        for r in self.rows.values():
            if r["name"] == skip or not (r["status"] == "running" or r["reserved"]):
                continue
            if r["status"] == "running":
                paths = (r["paths"]["allowed"], r["paths"]["forbidden"]) if r["paths"] \
                    else task_paths(self.tasks.get(r["name"], {}))
                kind = self.kind_of(r["handleKind"]) or {"term": None, "workspace": "unknown"}
                out.append((r["name"], paths, shares_checkout(kind, r["history"][-1]["route"])))
            else:  # reserved: not launched yet, so where it will work is not known
                out.append((r["name"], task_paths(self.tasks.get(r["name"], {})), True))
        return out

    def closed_handles(self):
        return {entry["agentId"] for r in self.rows.values() for entry in r["history"] if entry["closed"]} | \
               {entry["agentId"] for entry in self.adopted if entry["closed"]}

    def close_check(self, handle):
        """(what is on record for handle, why its agent may not be closed yet or None). The record is
        None when no dispatch used the handle and adopt did not record it. An adopted agent no dispatch
        used has no task here to wait for, and its record holds the note adopt was given."""
        uses = [(r, entry) for r in self.rows.values() for entry in r["history"] if entry["agentId"] == handle]
        if not uses:
            mine = next((entry for entry in self.adopted if entry["agentId"] == handle), None)
            if mine is None:
                return None, None
            return {"task": None, "agentId": handle, "handleKind": mine["handleKind"], "attempt": None,
                    "adopted": mine["note"]}, None
        row, entry = max(uses, key=lambda use: use[1]["startedAt"])
        record = {"task": row["name"], "agentId": handle, "handleKind": entry["handleKind"], "attempt": entry["attempt"]}
        kind = self.kind_of(entry["handleKind"]) or {}
        if kind.get("term") == "lead":
            return record, "it is you, the lead"
        if kind.get("term") != "owner":
            return record, (f"a {entry['handleKind']} is a helper, which ends by itself when it returns its result"
                            if kind.get("term") == "helper" else
                            f"{entry['handleKind']} is not an agent kind on record for this run")
        for r, _ in uses:
            # An agent a later attempt replaced with another handle is needed no more.
            if r["history"][-1]["agentId"] == handle:
                why = self.done_with(r)
                if why:
                    return record, f"{r['name']}: {why}"
        return record, None

    def done_with(self, row):
        """Why the agent of row's latest attempt is still needed, or None: the recorder will not offer
        the task again and its work, when it changes files, is in the result."""
        if row["status"] == "running":
            return "it is still running"
        if row["status"] in ("pruned", "cancelled"):
            return None
        if handoff_status(row) == "needs-resend":
            return "its agent still needs to resend the handoff for this attempt"
        if row["status"] == "handed-off" and self.retry_reason(row) is None:
            if row["type"] == "verifier":
                return None
            if self.passed(row):
                if changes_files(self.tasks.get(row["name"], {})) and not self.integrated(row):
                    return "its work passed but is not recorded as integrated yet; integrate it first"
                return None
            return "its check has not passed yet, so it may be sent back to the same agent"
        if row["attempts"] >= self.limit(row):
            return ("it used its attempts without passing; replan around it, and once removing it from plan.json "
                    "has pruned it, its agent can be closed")
        return "a retry is still possible, and a follow-up to the same agent keeps what it has read"

    def to_close(self):
        """Each owner-kind agent that may be closed now, once per handle."""
        closed, out = self.closed_handles(), []
        handles = dict.fromkeys([entry["agentId"] for r in self.rows.values() for entry in r["history"]]
                                + [entry["agentId"] for entry in self.adopted])
        for handle in handles:
            if handle in closed:
                continue
            record, why = self.close_check(handle)
            if why is None:
                out.append(record)
        return out

    def asks_first(self, record):
        """Whether closing this agent takes the owner's leave: authority says to ask, or the run never
        dispatched it, so nothing here shows that its work is saved."""
        return not self.may_close() or record.get("adopted") is not None

    def holding(self, reuse=None):
        """The finished agents the lead may close on its own and has not. Each holds one of the run's
        worker slots, so the number of open workers stays within limits.concurrent. reuse names one the
        next task goes to, which then takes the slot its agent already holds."""
        if self.settings.get("seatPlan"):
            active = {r["agentId"] for r in self.running()}
            owners = {e["agentId"] for r in self.rows.values() for e in r["history"] if e["term"] == "owner"}
            return sorted((owners | {a["agentId"] for a in self.adopted}) - active - self.closed_handles() - {reuse})
        return [item["agentId"] for item in self.to_close()
                if not self.asks_first(item) and item["agentId"] != reuse]

    def located(self, row):
        return row["whereabouts"] != "unknown"

    def to_integrate(self):
        return [r["name"] for r in self.rows.values()
                if r["status"] != "pruned" and changes_files(self.tasks.get(r["name"], {}))
                and self.passed(r) and not self.integrated(r) and self.located(r)]

    def hours_left(self):
        """None without an hours budget; otherwise the hours the run has left, never below 0."""
        budget = self.settings["limits"]["hours"]
        return max(0.0, budget - hours_since(self.meta["startedAt"])) if budget else None

    def overview(self):
        limits = self.settings["limits"]
        running, reserved = self.running(), self.reserved()
        to_close, holding, spent = self.to_close(), self.holding(), self.spent()
        quality = self.quality_summary()
        queue = self.decision_queue()
        queue.pop("snapshot", None)
        free = max(0, min(limits["concurrent"] - len(running) - len(reserved) - len(holding),
                          limits["dispatches"] - spent - len(reserved)))
        if self.settings.get("seatPlan"):
            pool = shared_capacity(self, limits["concurrent"])
            free = 0 if pool["unreadable"] else min(free, pool["free"])
        if self.hours_left() == 0:
            free = 0
        ready, waiting, retry, exhausted, needs_integration, held = [], {}, [], [], {}, {}
        awaiting = {}
        for row in self.rows.values():
            asks = [ask["id"] for ask in self.decision_hold(row)]
            if asks:
                awaiting[row["name"]] = asks
            if row["status"] in ("running", "pruned") or row["reserved"]:
                continue
            reason = "not started" if row["status"] == "pending" else self.retry_reason(row)
            if reason is None:
                continue
            if row["attempts"] >= self.limit(row):
                exhausted.append({"task": row["name"], "reason": reason, "attempts": row["attempts"]})
                continue
            unmet = self.unmet(row)
            if unmet:
                waiting[row["name"]] = unmet
                if self.unintegrated(row):
                    needs_integration[row["name"]] = self.unintegrated(row)
            elif self.final_hold(row):
                held[row["name"]] = self.final_hold(row)
            elif asks:
                continue  # it starts once the owner has answered: awaitingDecision lists it
            elif row["name"] in queue.get("heldForReview", []):
                held[row["name"]] = "Review the changed decision before launching"
            elif row["status"] == "pending":
                ready.append(row["name"])
            else:
                retry.append({"task": row["name"], "reason": reason, "attempt": row["attempts"] + 1,
                              "of": self.limit(row), "suggestedModel": self.suggested_model(row)})
        launchable, serialized, overlaps = [], {}, {}
        busy = self.busy()
        for name in ready + [r["task"] for r in retry]:
            mine = task_paths(self.tasks.get(name, {}))
            clash = [(other, shares) for other, theirs, shares in busy if path_clash(mine, theirs)]
            if any(shares for _, shares in clash):
                serialized[name] = next(other for other, shares in clash if shares)
                continue
            if clash:
                overlaps[name] = clash[0][0]
            if len(launchable) < free and not self.ledger_fault:  # a ledger it cannot read may hold any task
                launchable.append(name)
                busy.append((name, mine, True))
        started = datetime.fromisoformat(self.meta["startedAt"])
        elapsed = round((datetime.now(timezone.utc) - started).total_seconds() / 3600, 2)
        live = [r for r in self.rows.values() if r["status"] != "pruned"]
        notices = []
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
        for r in running:
            asks = [ask["id"] for ask in self.holds(r["name"])]
            if asks:
                notices.append(f"{r['name']} is running, and open decision {', '.join(asks)} names it in blocks. The "
                               "recorder lets it run and holds only its next launch; whether to stop it until the "
                               "owner answers is your call.")
        ledger = self.decisions()
        for name, ids in (ledger or {}).get("outsidePlan", {}).items():
            notices.append(f"Open decision {', '.join(ids)} blocks {name}, which starts with this run's "
                           f"{self.prefix} but names no task in plan.json, so it holds nothing: probably a "
                           f"mistake. Correct it with `{self.decisions_cli('edit', ids[0], '--block <rootSlug>/<task>')}`"
                           f" (--block replaces the whole list).")
        if os.path.lexists(self.workspace / LEDGER):
            notices.append(f"{(self.workspace / LEDGER).resolve()} is not read: the recorder reads the repository's "
                           f"ledger now, {self.ledger_file or 'which needs the run root in a Git repository'}. Move "
                           f"each entry there by hand with `{self.decisions_cli('add')}` and its field flags "
                           f"(--question, --recommendation, --why, --now, and --option or --step), writing each "
                           f"block of a task as {self.prefix or '<rootSlug>/'}<task>, then delete the old file.")
        for r in reserved:
            notices.append(f"{r['name']} was reserved at {r['reserved']['at']} and has no handle on record, so its "
                           f"launch is unknown: look for an agent titled `{r['reserved']['title']}` with the harness's "
                           "tools, then record it with dispatch, or release it when nothing was launched.")
        attempts = [entry for r in self.rows.values() for entry in r["history"]]
        task_hours = limits.get("task_hours") or 0
        check_minutes = limits.get("check_minutes", CHECK_MINUTES) or 0

        def unseen(r):  # minutes since something showed the agent at work: its dispatch, or the lead's last look
            last = r["inspected"]["at"] if r["inspected"] else r["startedAt"]
            return int(hours_since(last) * 60)

        def look(r):
            return {"task": r["name"], "agentId": r["agentId"], "handleKind": r["handleKind"],
                    "brief": r["history"][-1]["briefPath"] if r["history"] else None}
        stalled = [{**look(r), **r["inspected"]} for r in running
                   if r["inspected"] and r["inspected"]["state"] in STALLED]
        to_inspect = [{**look(r), "minutes": unseen(r), "lastInspected": (r["inspected"] or {}).get("at")}
                      for r in running if check_minutes and r["handleTerm"] == "owner"
                      and not (r["inspected"] and r["inspected"]["state"] in STALLED) and unseen(r) >= check_minutes]
        resend = [{"task": r["name"], "attempt": r["attempts"], "agentId": r["agentId"], "handoff": r["handoffPath"]}
                  for r in live if handoff_status(r) == "needs-resend"]
        settled = not (running or reserved or ready or retry or resend or waiting or held or awaiting)
        left = max(0, limits["dispatches"] - spent)
        if holding:
            notices.append(f"{len(holding)} finished agent(s) are still open ({', '.join(holding)}) and hold "
                           f"{len(holding)} of the run's {limits['concurrent']} worker slots: close each one, as "
                           "doNow says, before you launch more.")
        if not settled and left * 5 <= limits["dispatches"]:
            notices.append(f"{left} of the run's {limits['dispatches']} launches are left. limits.dispatches is the "
                           "total over the whole run: every retry and every new task given to an agent you already "
                           f"use spends one. It is not the number of workers at once, which is {limits['concurrent']}. "
                           "If the plan needs more launches, ask the owner in those words.")
        out = {
            "runId": self.meta["runId"], "writer": self.meta["writer"], "harness": self.meta["harness"],
            "determination": self.settings.get("policy"),
            "root": self.meta["root"], "depth": self.meta["depth"],
            "authority": self.meta["authority"], "agents": self.meta["agents"],
            "elapsedHours": elapsed, "hoursBudget": limits["hours"] or None, "taskHours": task_hours or None,
            "running": [{"task": r["name"], "agentId": r["agentId"], "handleKind": r["handleKind"],
                         "completion": (self.kind_of(r["handleKind"]) or {}).get("completion"),
                         "since": r["startedAt"], "inspected": r["inspected"]} for r in running],
            "inspecting": {"how": self.meta["inspecting"], "everyMinutes": check_minutes or None},
            "toInspect": to_inspect, "stalled": stalled,
            "overdue": [{"task": r["name"], "since": r["startedAt"], "hours": round(hours_since(r["startedAt"]), 2)}
                        for r in running if task_hours and hours_since(r["startedAt"]) > task_hours],
            "reserved": [{"task": r["name"], "title": r["reserved"]["title"], "since": r["reserved"]["at"]}
                         for r in reserved],
            "workers": {"atOnce": limits["concurrent"], "running": len(running), "reserved": len(reserved),
                        "finishedStillOpen": len(holding)},
            "launches": {"total": limits["dispatches"], "used": spent, "left": left},
            "free": free, "launchable": launchable, "serialized": serialized, "overlaps": overlaps,
            "ready": ready, "retry": retry, "waiting": waiting, "needsIntegration": needs_integration,
            "needsResend": resend,
            "held": held, "exhausted": exhausted, "decisions": ledger, "awaitingDecision": awaiting,
            "leadModel": {"tasks": [r["name"] for r in self.rows.values() if any(e["onLeadModel"] for e in r["history"])],
                          "dispatches": sum(1 for entry in attempts if entry["onLeadModel"]), "of": len(attempts)},
            "toIntegrate": self.to_integrate(),
            "unlocated": [r["name"] for r in live if changes_files(self.tasks.get(r["name"], {})) and self.passed(r)
                          and not self.integrated(r) and not self.located(r)],
            "integrated": {r["name"]: r["integration"]["commit"] or "in-place" for r in live if self.integrated(r)},
            "toClose": [{**item, "askOwner": self.asks_first(item)} for item in to_close],
            "adopted": self.adopted,
            "closing": {**self.meta["closing"], "closeWorkers": self.may_close()},
            "settled": settled,
            "allPassed": bool(live) and all(self.passed(r) if r["type"] != "verifier"
                                           else r["resultStatus"] == "success" and not self.stale(r) for r in live)
            and (self.settings.get("seatPlan") or quality is None or quality.get("allCovered") is True),
            "attention": self.state["attention"], "notices": notices,
        }
        if quality is not None:
            out["quality"] = quality
        out["decisionQueue"] = queue
        if self.settings.get("seatPlan"):
            data = lifecycle_data(self)
            out["storage"] = sibling("persistence").run_health(self.workspace)
            host = reconcile_host(self, data, out["storage"])
            out["lifecycle"] = host
            out["delivery"] = self.goal["status"]
            out["goalId"] = self.goal["id"]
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
            out["goalAccepted"] = bool(out["allPassed"] and quality.get("allCovered") and not self.ledger_fault
                                       and not queue.get("fault") and not queue["reviewRequired"]
                                       and not queue["open"] and not queue["disclose"]
                                       and not out["awaitingDecision"] and not out["toIntegrate"] and not out["unlocated"]
                                       and not host["observationGap"] and not host["discrepancies"]
                                       and not host["modelUnverified"] and not out["pendingEffects"])
            out["closeout"] = bool(settled and not host["counts"]["openWorkers"] and not host["observationGap"]
                                   and not host["discrepancies"] and not out["pendingEffects"] and not out["unmatchedWorkers"])
            if host["observationGap"] or quality.get("drift") or self.goal["status"] != "open" or self.lead["status"] != "active":
                out["launchable"] = []
        since = self.since_report(out)
        out["sinceReport"] = since
        if since:
            notices.append(f"Since the last report ({self.report_time() or 'none written yet'}): "
                           f"{'; '.join(item['event'] for item in since)}. Whether the owner hears about it now is "
                           "your judgment; report writes the report.")
        out["doNow"] = self.do_now(out)
        if self.settings.get("seatPlan") and host["observationGap"]:
            out["doNow"] = ["Observe all worker pages for this entry, then reconcile and run next again."]
        return out

    def quality_summary(self):
        """What next says of the frozen criteria and their evidence: None before quality.py froze any."""
        if self.quality_fault:
            return {"fault": self.quality_fault}
        if self.quality is None:
            return None
        quality = sibling("quality")
        return quality.summary(self.quality, self.plan, quality.observe(self), quality.live_scopes(self))

    def may_close(self):
        """Whether the lead closes a finished worker without asking the owner: yes, unless authority
        says closeWorkers false. A run with no authority on record asks."""
        authority = self.meta["authority"]
        return authority is not None and authority.get("closeWorkers") is not False

    def report_path(self):
        return self.workspace / "report.md"

    def report_time(self):
        path = self.report_path()
        if not path.exists():
            return None
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="milliseconds")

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
                events.append((r["finishedAt"], f"{r['name']} used up its {r['attempts']} attempt(s)"))
        ends = [r["finishedAt"] for r in self.rows.values() if r["finishedAt"]]
        if out["settled"] and ends:
            events.append((max(ends, key=datetime.fromisoformat), "the run settled"))
        written = self.report_time()
        cutoff = datetime.fromisoformat(written) if written else None
        return [{"at": at, "event": event} for at, event in sorted(events, key=lambda e: datetime.fromisoformat(e[0]))
                if cutoff is None or datetime.fromisoformat(at) > cutoff]

    def do_now(self, out):
        """The lead's next steps, in order, as exact commands."""
        ws, writer = shell_word(self.workspace.resolve()), self.meta["writer"]

        def cli(command, *rest, writes=True):
            return " ".join([CLI, command, ws] + (["--writer", shell_word(writer), "--seen", self.token] if writes else [])
                            + list(rest))
        steps = []
        ledger = out["decisions"]
        if ledger and ledger["fault"]:
            steps.append(f"Repair the decision ledger, which no task may start without: {ledger['fault']}. Once "
                         f"`{self.decisions_cli('check')}` prints ok, run `{cli('next', writes=False)}` again.")
        for item in out["needsResend"]:
            assignment = (f" --attempt {item['attempt']} --handle-id {shell_word(item['agentId'])}"
                          if self.settings.get("seatPlan") else "")
            steps.append(f"{item['task']} attempt {item['attempt']}: ask {item['agentId']} to resend the handoff "
                         f"in the required format. Record it without a new launch: "
                         f"`{cli('complete', '--task', item['task'])}{assignment} --result finished --handoff <file>`.")
        for item in out["reserved"]:
            row = self.rows[item["task"]]
            if handoff_status(row) == "needs-resend":
                steps.append(f"Release the unused retry reservation: `{cli('release', '--task', item['task'])}`.")
                continue
            asks = out["awaitingDecision"].get(item["task"])
            if asks:
                steps.append(f"{item['task']} is reserved, and open decision {', '.join(asks)} now holds it. If you "
                             f"launched an agent titled `{item['title']}`, stop it; then "
                             f"`{cli('release', '--task', item['task'])}`.")
                continue
            model = self.suggested_model(row) if row["status"] != "pending" and row["model"] else None
            seat = f" --model {shell_word(model)}" if model else ""  # a retry keeps the seat retry suggested
            steps.append(f"Find the agent titled `{item['title']}` with the harness's tools. Record it with "
                         f"`{cli('dispatch', '--task', item['task'], '--handle-id <its handle> --handle-kind <kind>')}"
                         f"{seat} --brief <the file holding the brief you sent it>`"
                         f", or `{cli('release', '--task', item['task'])}` when nothing was launched.")
        for item in out["overdue"]:
            steps.append(f"Check {item['task']}: it has run {item['hours']} hours, past limits.task_hours. Inspect "
                         "its agent with the tool that launched it before deciding anything.")
        for item in out["stalled"]:
            who = f"its {item['handleKind']} {item['agentId']}"
            note = f" ({item['note']})" if item["note"] else ""
            again = cli("inspect", "--task", item["task"], "--state working")
            brief = f", whose brief is {item['brief']}," if item["brief"] else ""
            if item["state"] == "idle":
                steps.append(f"{item['task']} is stalled, not running: {who} was idle with no handoff when you "
                             f"inspected it at {item['at']}{note}. Say so to the owner if you report now. Send it the "
                             f"task again{brief} with what is left and ask for its handoff; once you see it at work, "
                             f"`{again}`. When it will not go on, record it with complete --result error instead.")
            elif item["state"] == "blocked":
                steps.append(f"{item['task']} is stalled, not running: {who} was blocked when you inspected it at "
                             f"{item['at']}{note}. Say so to the owner if you report now. Clear what blocks it; once "
                             f"you see it at work, `{again}`. When it cannot go on, record it with complete --result "
                             "error instead.")
            else:
                steps.append(f"{item['task']} is stalled, not running: {who} could not be reached when you inspected "
                             f"it at {item['at']}{note}. Find out what it changed before you replace it, then record "
                             f"it with complete --result error; if you reach it after all and see it at work, "
                             f"`{again}`.")
        for item in out["toInspect"]:
            how = " (inspecting.how names it)" if out["inspecting"]["how"] else ""
            steps.append(f"Inspect {item['task']}: nothing has shown its {item['handleKind']} {item['agentId']} at "
                         f"work for {item['minutes']} minutes. Read its state with the harness's own tool{how}, then "
                         f"record what you saw with `{cli('inspect', '--task', item['task'], '--state <working|idle|blocked|unreachable>')}`. "
                         "Until then, do not tell the owner it is running.")
        if "lifecycle" in out and out["toClose"]:
            steps.append(f"Retain evidence, then `{cli('reconcile', writes=False)}`. Batch pending approvals. "
                         + ("Use effect --intend archive, --check, observe and --settle. Never infer closure from idle."
                            if out["storage"].get("current") else RECOVERY_HOLD))
        asked = [item for item in out["toClose"] if item["askOwner"]] if "lifecycle" not in out else []
        if asked:
            why = [reason for reason, some in (
                ("authority says to ask before you close a worker", any(not item.get("adopted") for item in asked)),
                ("the run did not dispatch an adopted agent, so nothing here shows its work is saved",
                 any(item.get("adopted") for item in asked))) if some]
            steps.append(f"Ask the owner, in one decision-needed card, whether you may close "
                         f"{', '.join(item['agentId'] for item in asked)}: {'; '.join(why)}. Say what each one did "
                         "and where its work is. If that ask is already open, wait for the answer.")
        for item in out["toClose"]:
            if "lifecycle" in out:
                break
            what = item["task"] or f"adopted: {item['adopted']}"
            agreed = " --owner-agreed" if item["askOwner"] else ""
            first = "Once the owner has agreed, close" if item["askOwner"] else "Close"
            steps.append(f"{first} {item['agentId']} ({what}): fetch what closing.retain names, close it with "
                         f"the harness's own tool as closing.how says, then "
                         f"`{cli('close', '--handle-id', shell_word(item['agentId']) + agreed)}`.")
        seats = {item["task"]: item["suggestedModel"] for item in out["retry"]}
        for name in out["launchable"]:
            seat = f" --model {shell_word(seats[name])}" if seats.get(name) else ""
            # One write per step: the reserve changes the token, so the dispatch comes from the next that follows.
            steps.append(f"Launch {name}: save its brief to a file, `{cli('reserve', '--task', name)}`, start the "
                         f"agent with that brief under the title it prints, then run `{cli('next', writes=False)}` and record the launch with the dispatch "
                         f"command its doNow prints" + (f", adding{seat}" if seat else "") + ".")
        for name in out["toIntegrate"]:
            row = self.rows[name]
            top = top_of(self.meta["root"])
            if row["whereabouts"] == "in-place":
                steps.append(f"Integrate {name}: `{cli('receipt', '--task', name, '--in-place', writes=False)}`, then "
                             f"`{cli('integrate', '--task', name, '--in-place')}`.")
            elif row["whereabouts"] == "local-branch" and not (top and commit_of(top, row["branch"])):
                # The branch exists only where its agent worked; a worktree of this repository would show it here.
                at = f" at {row['headCommit']}" if row["headCommit"] else ""
                steps.append(f"Integrate {name}: its branch {row['branch']}{at} is not pushed and is not in your "
                             "checkout. Bring its work over with the harness's file transfer, copying in only the "
                             f"task's paths, then `{cli('receipt', '--task', name, '--in-place', writes=False)}` and "
                             f"`{cli('integrate', '--task', name, '--in-place')}`.")
            else:
                branch = shell_word(self.rows[name]["branch"])
                landed = self.plan.get("prBase") or self.plan.get("baseBranch")
                steps.append(f"Integrate {name}: `{cli('receipt', '--task', name, '--ref', branch, writes=False)}`, "
                             f"merge {branch} into your integration branch keeping its commits, then "
                             f"`{cli('integrate', '--task', name, '--commit <merge commit>')}`. When a pull request "
                             f"already landed it on {landed} squashed or rebased, pass `--merged <the commit it "
                             "landed as>` to both commands in place of --ref and --commit.")
        for name in out["unlocated"]:
            steps.append(f"Find where {name}'s work is: it reported success with no branch outside your checkout. "
                         "Bring it over, then integrate it.")
        queue = out["decisionQueue"]
        if queue.get("fault"):
            if not self.ledger_fault:
                steps.append(f"Repair decision planning: {queue['fault']}")
        elif out.get("delivery", "open") == "open":
            if queue["reviewRequired"]:
                steps.append("Before asking or pausing, review the goal and affected rulings, resolve due routes, "
                             "and record every independent choice. Sync edits, then run "
                             f"`{cli('review-decisions')} --impact <what changed or why nothing remains>`. "
                             "Run next and ask the next question in this reply.")
            else:
                cards = ([queue["askNext"]] if queue["askNext"] else []) + queue["disclose"]
                if cards:
                    steps.append(f"Show the owner {', '.join(cards)} now: print "
                                 f"`{self.decisions_cli('card', *cards)}` and put that output in your reply as printed; "
                                 f"then record it with `{self.decisions_cli('shown', *cards)} "
                                 "--where <a link to your reply, or this thread's link or id>`.")
                elif queue["awaitingReply"]:
                    steps.append("Await the existing question without repeating it. Continue independent work.")
                elif queue["waitingOn"]:
                    steps.append("Check the upstream run for the open prerequisites in decisionQueue.waitingOn.")
        if out["awaitingDecision"] and not (out["running"] or out["reserved"] or out["launchable"]):
            holds = {}
            for name, asks in out["awaitingDecision"].items():
                for ident in asks:
                    holds.setdefault(ident, []).append(name)
            order = [ask["id"] for ask in self.asks]
            waits = "; ".join(f"{ident} holds {', '.join(names)}"
                              for ident, names in sorted(holds.items(), key=lambda held: order.index(held[0])))
            steps.append(f"Nothing else can start until the owner answers, in priority order: {waits}. Give the owner the summary line "
                         f"({ledger['summary']}) and record each answer in their words with "
                         f"`{self.decisions_cli('answer', '<id>', '--ruling <their words>')}`, or withdraw an ask "
                         "that no longer matters.")
        once = (f" --seen {self.token} holds for one write only: after each write, run `{cli('next', writes=False)}` "
                "again and take the next command, with its new token, from the doNow it prints.")
        if out["settled"] and not (queue.get("fault") or queue["reviewRequired"] or queue["open"] or queue["disclose"]):
            steps.append(f"The run is settled: `{cli('report', writes=False)}` writes the base of your final report."
                         + (once if steps else ""))
        elif steps:
            steps.append(f"Then run `{cli('next', writes=False)}` again." + once)
        else:
            steps.append(f"Nothing to start now. Wait for the running agents (see notices), record each result with "
                         f"complete, then run `{cli('next', writes=False)}` again.")
        return steps

    def save(self):
        self.meta["revision"] += 1
        if self.ledger is not None:
            self.settings["ledgerRequired"] = True
        self.state["tasks"] = list(self.rows.values())
        write_state(self.workspace, self.state)
        self.write_weights()
        sibling("persistence").saved(self.workspace)

    def attention(self, message):
        self.state["attention"].append({"at": now(), "message": message})


@contextmanager
def Lock(workspace):
    """Serialize ownership, reservations and capacity across all runs in this boundary."""
    store = sibling("persistence")
    records = store.records_of(workspace)
    try:
        with store.records_lock(records), store.locked(Path(workspace) / ".run.lock"):
            store.recover(records)
            yield
    except store.Refusal as err:
        raise Refusal(str(err)) from err


def writer_check(run, writer):
    if writer != run.meta["writer"]:
        raise Refusal(f"this run's only writer is {run.meta['writer']}, not {writer}; report your result to the lead "
                      f"instead of recording it. A lead that restarted with a new handle takes the run over with "
                      f"takeover --writer {writer} --from {run.meta['writer']}")


def run_token(workspace, ledger=None):
    """A short digest of state.json, plan.json and, when there is one, the repository's decision ledger, as they
    are now. Any recorder write, plan edit or ledger change changes it, another skill's included, so a writing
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
    if (Path(workspace) / "lifecycle.json").exists() and (Path(workspace) / "quality.json").exists():
        for parent in sibling("persistence").lineage(workspace):
            digest.update(sibling("persistence").encode(parent))
    if ledger is not None and os.path.lexists(ledger):
        try:
            digest.update(ledger.read_bytes())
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
    """A script beside this one, imported without leaving a compiled copy inside the skill folder."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.dont_write_bytecode = True  # a compiled copy inside the skill folder would ship as a binary file
    return __import__(name)


def ledger_path(root):
    """Never cross an explicit workspace boundary by searching parent repositories."""
    return Path(root) / ".nthplusio-skills" / "decisions.json" if root else None


def read_ledger(path):
    """(the decision ledger, why it cannot be trusted). Both are None when there is none."""
    if path is None or not os.path.lexists(path):
        return None, None
    decisions = sibling("decisions")
    try:
        return decisions.load(path), None
    except decisions.Refusal as err:
        return None, str(err)


def load_settings(root):
    skills_config = sibling("skills_config")
    try:
        found = skills_config.resolve(root, "orchestrate", DECLARATION)
    except ValueError as err:
        raise Refusal(f"the orchestrate settings do not resolve: {err}")
    settings = found["values"]
    settings["determinationSource"] = found["sources"].get("determination", "default")
    return settings, found["revision"]


def snapshot_policy(settings, plan, root):
    settings["policy"] = {"version": 1, "level": plan.get("determination", settings.get("determination", "balanced")),
                          "source": "run" if "determination" in plan else settings.get("determinationSource", "default")}
    settings["ledgerRequired"] = bool(plan.get("ledgerRequired") or ledger_path(root).exists())


def agent_kind(run, wanted):
    """The run's record of the agent kind a dispatch names. `lead` is the lead's own work."""
    kinds, harness = run.meta["agents"]["kinds"], run.meta["harness"]
    names = ", ".join([kind["native"] for kind in kinds] + ["lead"])
    if wanted is None:
        owners = [kind for kind in kinds if kind["term"] == "owner"]
        if len(owners) != 1:
            raise Refusal(f"pass --handle-kind: {harness} has {len(owners)} owner-kind agents on record, so none is "
                          f"the default. Use one of {names}")
        return owners[0]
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


def read_handoff(text, verifier=False, target=None):
    """What a handoff says, and `problems`: each reason its values cannot be taken as written. A value
    counts only when the whole line is one allowed value and every repeat of its heading agrees."""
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
    pull = re.search(r"/pull/(\d+)", text)
    return {"status": status, "verification": verdict, "branch": branch, "commit": commit, "unpushed": unpushed,
            "prNumber": int(pull.group(1)) if pull else None, "problems": problems}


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

def plan_or_refuse(plan, settings, depth, kinds=None):
    errors, warnings = check_plan(plan, settings, depth, kinds)
    if errors:
        raise Refusal("plan.json has problems:\n  " + "\n  ".join(errors))
    return warnings


def cmd_init(args):
    workspace = Path(args.workspace)
    plan = read_json(workspace / "plan.json", "plan.json")
    if (workspace / "state.json").exists():
        raise Refusal("state.json already exists; this workspace holds a run. Use sync after editing plan.json")
    kept = sorted(path.name for path in (workspace / "handoffs").glob("*")) if (workspace / "handoffs").is_dir() else []
    if kept:
        raise Refusal(f"{workspace / 'handoffs'} already holds {len(kept)} handoff(s) ({', '.join(kept[:3])}), so this "
                      "workspace held a run whose state.json is gone; restore state.json from state.json.bak beside it "
                      "and run next, or move handoffs/ aside to start a new run here")
    settings, revision = load_settings(args.root)
    root = Path(args.root).resolve()
    agents, warning = read_agents(root, args.harness)
    warnings = plan_or_refuse(plan, settings, args.depth, agents["kinds"])
    snapshot_policy(settings, plan, root)
    settings["seatPlan"] = any(t.get("seat") for t in plan["tasks"])
    if warning:
        warnings.append(warning)
    baseline = take_baseline(root, workspace)
    if baseline is None:
        warnings.append(f"{root} is not a Git repository with a commit, so no baseline of the working tree was "
                        "recorded and no receipt can be taken for work done in place")
    state = {"rootSlug": plan["rootSlug"],
             "run": {"schemaVersion": SCHEMA_VERSION, "runId": args.run_id or f"{plan['rootSlug']}-{now()[:10]}",
                     "writer": args.writer, "harness": args.harness, "depth": args.depth,
                     "startedAt": now(), "revision": 0, "settings": settings, "settingsRevision": revision,
                     "root": str(root), "authority": plan["authority"], "agents": agents, "baseline": baseline,
                     "planDigest": plan_digest(plan), "closing": read_closing(root, args.harness),
                     "inspecting": read_inspecting(root, args.harness)},
             "tasks": [new_row(resolved_task(t, settings), plan) for t in plan["tasks"]], "adopted": [], "attention": []}
    found = state_problems(state)
    if found:
        raise Refusal(f"nothing was saved: state.json {found[0]}; report this as a fault in run.py")
    (workspace / "handoffs").mkdir(exist_ok=True)
    lead, goal = sibling("persistence").init_run(workspace, encode_state(state), plan, args.writer, args.goal,
                                                 args.store)
    Run(workspace).write_weights()
    return {"ok": True, "runId": state["run"]["runId"], "lead": lead, "goal": goal, "tasks": len(state["tasks"]),
            "warnings": warnings,
            "limits": settings["limits"], "authority": plan["authority"], "determination": settings["policy"],
            "handleKinds": [kind["native"] for kind in agents["kinds"]] + ["lead"],
            "baseline": baseline and baseline["head"]}


def cmd_check(args):
    workspace = Path(args.workspace)
    plan = read_json(workspace / "plan.json", "plan.json")
    if (workspace / "state.json").exists():
        run = Run(workspace)
        settings, depth, kinds = run.settings, run.meta["depth"], run.meta["agents"]["kinds"]
    else:
        settings, depth, kinds = load_settings(args.root)[0], args.depth, None
    return {"ok": True, "warnings": plan_or_refuse(plan, settings, depth, kinds)}


def cmd_sync(args):
    with Lock(args.workspace):
        run = Run(args.workspace)
        writer_check(run, args.writer)
        # next refuses a plan edited since the last sync, so sync takes no token then: it would deadlock.
        if not run.plan_edited():  # next refuses an edited plan, so sync takes it without a token
            seen_check(run, args.seen)
        root = Path(args.root or run.meta["root"] or ".").resolve()
        limits = {"before": dict(run.settings["limits"])}
        previous_policy = run.settings.get("policy")
        required = run.settings.get("ledgerRequired", False)
        seat_plan = run.settings.get("seatPlan", False)
        if args.refresh_settings:
            run.meta["settings"], run.meta["settingsRevision"] = load_settings(root)
            run.settings = run.meta["settings"]
            limits["after"] = run.settings["limits"]
            if limits["after"] != limits["before"]:
                run.attention(f"sync --refresh-settings: limits changed from {json.dumps(limits['before'])} to "
                              f"{json.dumps(limits['after'])}, read from {root}")
        agents, warning = read_agents(root, run.meta["harness"])
        if agents["source"] == "discovery" or run.meta["agents"]["source"] == "default":
            run.meta["agents"] = agents
        else:
            warning = (f"discovery.json no longer maps the agents of {run.meta['harness']}; the run keeps the kinds "
                       "it recorded earlier")
        warnings = plan_or_refuse(run.plan, run.settings, run.meta["depth"], run.meta["agents"]["kinds"])
        snapshot_policy(run.settings, run.plan, root)
        run.settings["ledgerRequired"] |= required
        run.settings["seatPlan"] = seat_plan
        if seat_plan and not all(t.get("seat") for t in run.plan["tasks"]):
            raise Refusal("every task needs a configured seat")
        if previous_policy and previous_policy != run.settings["policy"]:
            run.attention(f"Determination changed from {previous_policy} to {run.settings['policy']}; applies to new choices only")
        run.tasks = {t["name"]: resolved_task(t, run.settings) for t in run.plan["tasks"]}
        if warning:
            warnings.append(warning)
        run.meta["root"] = str(root)
        closing = read_closing(root, run.meta["harness"])
        if any(closing.values()) or not any(run.meta["closing"].values()):
            run.meta["closing"] = closing
        run.meta["inspecting"] = read_inspecting(root, run.meta["harness"]) or run.meta["inspecting"]
        before, run.meta["authority"] = run.meta["authority"], run.plan["authority"]
        if before is not None and before != run.plan["authority"]:
            run.attention(f"sync: authority changed from {json.dumps(before)} to {json.dumps(run.plan['authority'])}")
        if run.meta["baseline"] is None:
            run.meta["baseline"] = take_baseline(root, run.workspace)
            if run.meta["baseline"]:
                late = (f"the baseline of the working tree was recorded at this sync, not when the run began; a "
                        f"receipt for work done in place counts only what changed after {run.meta['baseline']['at']}")
                run.attention(late)
                warnings.append(late)
        added, pruned, kept, restored = [], [], [], []
        for name, task in run.tasks.items():
            row = run.rows.get(name)
            if row is None:
                run.rows[name] = new_row(task, run.plan)
                added.append(name)
                continue
            if row["status"] == "pruned":
                # Put back in the plan: it runs again, and the attempts it already spent still count.
                row.update(status="pending", resultStatus=None, verification=None, verifiedAttempt=None,
                           integration=None, whereabouts=None, handoffPath=None, agentId=None, handleKind=None,
                           handleTerm=None, inspected=None, headCommit=None, startedAt=None, finishedAt=None, lastUpdate=now())
                restored.append(name)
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
            if row["status"] == "running":
                kept.append(name)
            elif row["status"] == "pending" and not row["attempts"]:
                del run.rows[name]
                pruned.append(name)
            else:
                row.update(status="pruned", reserved=None)
                pruned.append(name)
        if kept:
            run.attention(f"sync kept {', '.join(kept)}: removed from plan.json while running")
        run.meta["planDigest"] = plan_digest(run.plan)
        run.save()
        return {"ok": True, "added": added, "restored": restored, "pruned": pruned, "stillRunning": kept,
                "warnings": warnings, "schemaVersion": SCHEMA_VERSION, "upgradedFrom": run.upgraded_from,
                "authority": run.meta["authority"], "limits": limits if args.refresh_settings else run.settings["limits"],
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
        cancelled = out.get("delivery") == "cancelled"
        open_ids = {entry["id"] for entry in run.asks}
        record["readyToConsolidate"] = bool(
            record["state"] == "current" and record["committed"] and out.get("closeout")
            and not out["closureApprovals"] and not out["lifecycle"]["holds"]
            and (cancelled or (out["goalAccepted"] and not open_ids.intersection(record["decisionIds"]))))
        if record["readyToConsolidate"]:
            out["doNow"].insert(0, "Check all contributing runs before using consolidating-orchestration for the outcome and ADRs.")
        if record["state"] == "blocked":
            out["notices"].append(record["reason"])
        elif record["state"] in ("missing", "stale"):
            out["notices"].append(f"Repository plan {record['state']}: run plan-record before committing the work.")
        elif record["state"] == "current" and not record["committed"]:
            out["notices"].append("Review and commit the plan and its decision files with the work.")
    if "storage" not in out:
        out["storage"] = store.run_health(run.workspace)
    return {"token": run.token, **out}


def cmd_review_decisions(args):
    with Lock(args.workspace):
        run = open_run(args)
        queue = run.decision_queue()
        if queue.get("fault"):
            raise Refusal(queue["fault"])
        if queue["revisit"]:
            raise Refusal("resolve or re-link these topics in plan.json and sync: " + ", ".join(queue["revisit"]))
        impact = args.impact.strip()
        if not impact:
            raise Refusal("describe how the review affects the plan or why no choices remain")
        if set(args.defer) - set(queue["awaitingReply"]):
            raise Refusal("defer only an open question already shown in this run")
        run.meta["decisionReview"] = {**queue["snapshot"], "impact": impact, "deferred": args.defer}
        run.attention(f"Decision review ({', '.join(queue['changed']) or 'plan'}): {impact}")
        run.save()
        return {"ok": True}


def cmd_plan_record(args):
    with Lock(args.workspace):
        run = open_run(args)
        if not run.meta["root"] or not top_of(run.meta["root"]):
            raise Refusal("plan-record needs a Git repository; keep non-repository plans in the run workspace")
        record = sibling("repo_plan").inspect(run, git, write=True)
        if record["state"] != "current":
            raise Refusal(record.get("reason", "preserve the consolidated outcome; use a new slug for follow-up work"))
        return {"ok": True, "repositoryPlan": record}


def launch_gate(run, row, task, name, launched, reuse=None):
    """Refuse a launch the run cannot take now. launched says the agent already exists; reuse names
    the open agent the task goes to, whose slot it takes."""
    stop = "stop the agent you launched and " if launched else ""
    if run.settings.get("seatPlan") and (run.goal["status"] != "open" or run.lead["status"] != "active"):
        raise Refusal("this goal or leadership has ended; no new launch belongs here")
    limits = run.settings["limits"]
    if task is None:
        raise Refusal(f"{name} is no longer in plan.json; run sync")
    if row["status"] == "running":
        raise Refusal(f"{name} is already running as {row['agentId']}; record its result with complete first")
    if handoff_status(row) == "needs-resend":
        raise Refusal(f"{name} needs a resend for attempt {row['attempts']}, not a retry. {RESEND} Record it with complete.")
    if row["status"] != "pending" and run.retry_reason(row) is None:
        raise Refusal(f"{name} finished and passed; add a new task for follow-up work")
    if row["attempts"] >= run.limit(row):
        raise Refusal(f"{name} has used its {run.limit(row)} attempts; replan around it or take the blocker to the owner")
    if run.settings.get("seatPlan") and any(op["status"] in ("uncertain", "intended") and
            op["target"] in (name, run.meta["runId"]) for op in lifecycle_data(run)["operations"]):
        raise Refusal("resolve the outstanding effect on this assignment before launching")
    if run.quality_fault:
        raise Refusal(f"no task starts while the run's frozen criteria cannot be read: {run.quality_fault}; "
                      f"{stop}then run next")
    drift = sibling("quality").drift(run.quality, run.plan) if run.quality else []
    if drift:
        raise Refusal(f"no task starts while plan.json and the frozen criteria disagree: {'; '.join(drift)}; "
                      f"{stop}then run next")
    if run.ledger_fault:
        raise Refusal(f"no task starts while the decision ledger cannot be read, since it may hold this one: "
                      f"{run.ledger_fault}; {stop}repair it until `{run.decisions_cli('check')}` prints ok, "
                      "then run next")
    asks = run.decision_hold(row)
    if asks:
        which = "; ".join(f"{ask['id']} ({' '.join(ask['question'].split())})" for ask in asks)
        raise Refusal(f"{name} waits on decision {which}, which the owner has to answer first; {stop}see it with "
                      f"`{run.decisions_cli('list', '--status open')}`, and once the owner has answered it, run next")
    if name in run.decision_queue().get("heldForReview", []):
        raise Refusal(f"{name} depends on a changed decision; {stop}review-decisions before launching")
    held = run.unintegrated(row)
    unmet = [other for other in run.unmet(row) if other not in held]
    if unmet:
        raise Refusal(f"{name} waits on {', '.join(unmet)}; {stop}run next first")
    if held:
        raise Refusal(f"{name} checks the integrated result, and {', '.join(held)} passed but is not recorded "
                      f"as integrated; {stop.replace(' and ', ', ')}bring each into the result, record it with "
                      "integrate, then dispatch again")
    hold = run.final_hold(row)
    if hold:
        raise Refusal(f"{name} {hold}; {stop}run next first")
    others = len(run.reserved(skip=name))
    busy, holding = len(run.running()) + others, run.holding(reuse)
    if busy >= limits["concurrent"]:
        raise Refusal(f"{limits['concurrent']} tasks are already running or reserved, the configured limit; "
                      f"{stop}run next first")
    pool, here = shared_capacity(run, limits["concurrent"]), str(run.workspace.resolve())
    if run.settings.get("seatPlan") and pool["unreadable"]:
        raise Refusal("cannot confirm capacity; restore unreadable runs before launching")
    elsewhere = pool["used"] - pool["byRun"].get(here, 0)
    if elsewhere and busy + len(holding) + elsewhere >= limits["concurrent"]:
        others = ", ".join(f"{where} ({n})" for where, n in pool["byRun"].items() if where != here and n)
        raise Refusal(f"runs under this root share one pool of {limits['concurrent']} worker slots, and other runs "
                      f"hold {elsewhere} of them ({others}) besides this run's {busy + len(holding)}; {stop}close "
                      "finished workers there, or wait for their tasks to finish")
    if busy + len(holding) >= limits["concurrent"]:
        raise Refusal(f"the run may have {limits['concurrent']} workers open at once: {busy} task(s) are running or "
                      f"reserved, and {', '.join(holding)} finished and is still open, which holds a slot; {stop}"
                      f"close each agent next lists under toClose and record it with close, or, to give {name} to one "
                      "of them, reserve it with --reuse <that handle>")
    if run.spent() + others >= limits["dispatches"]:
        raise Refusal(f"the run has used all {limits['dispatches']} of its launches. limits.dispatches is the total "
                      "over the whole run, retries and new tasks on a reused agent included, not the number of "
                      f"workers at once, which stays {limits['concurrent']}; {stop}ask the owner in those words "
                      "whether to raise the total, then run sync --refresh-settings")
    if run.hours_left() == 0:
        raise Refusal(f"the run has used its {limits['hours']}-hour budget; {stop}ask the owner before raising "
                      "limits.hours and running sync --refresh-settings")


def cmd_reserve(args):
    with Lock(args.workspace):
        run = open_run(args)
        row, task = run.row(args.task), run.tasks.get(args.task)
        if row["reserved"]:
            raise Refusal(f"{args.task} was reserved at {row['reserved']['at']} as `{row['reserved']['title']}`; "
                          "record its launch with dispatch, or release it when nothing was launched")
        launch_gate(run, row, task, args.task, launched=False, reuse=args.reuse)
        if run.settings.get("seatPlan"):
            data = lifecycle_data(run)
            full, why = lifecycle().complete_view(data)
            if not full or not data["epoch"]["id"] or data["epoch"]["needsEntry"]:
                raise Refusal(f"resume and observe all workers before reserving: {why or 'entry required'}")
            title = f"{run.meta['runId']} {args.task} a{row['attempts'] + 1}"
            if any(w.get("title") == title for w in full["workers"]):
                raise Refusal(f"the host already shows {title}; reconcile instead of launching again")
        mine = task_paths(task)
        for other, theirs, shares in run.busy(skip=args.task):
            glob = path_clash(mine, theirs)
            if glob and shares:
                raise Refusal(f"{args.task} may write {glob}, which running task {other} also owns, in the same "
                              "checkout; run them one after the other or narrow pathsAllowed")
        title = f"{run.meta['runId']} {args.task} a{row['attempts'] + 1}"
        row["reserved"] = {"at": now(), "title": title}
        row["lastUpdate"] = now()
        run.save()
        requested = run.suggested_model(row) if row["attempts"] else task["model"]
        return {"ok": True, "task": args.task, "attempt": row["attempts"] + 1, "title": title,
                "seat": task.get("seat"), "seatReason": task.get("seatReason"), "model": requested or row["model"],
                "reserved": row["reserved"]["at"]}


def cmd_release(args):
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        row = run.row(args.task)
        if not row["reserved"]:
            raise Refusal(f"{args.task} is not reserved; there is nothing to release")
        if run.settings.get("seatPlan"):
            full, _ = lifecycle().complete_view(lifecycle_data(run))
            if not full or full["at"] <= row["reserved"]["at"] or any(
                    w.get("title") == row["reserved"]["title"] for w in full["workers"]):
                raise Refusal("observe all workers after reservation and confirm the title is absent before release")
        row["reserved"] = None
        row["lastUpdate"] = now()
        run.save()
        return {"ok": True, "task": args.task}


def cmd_dispatch(args):
    with Lock(args.workspace):
        run = open_run(args)
        row, task = run.row(args.task), run.tasks.get(args.task)
        launch_gate(run, row, task, args.task, launched=True, reuse=args.handle_id)
        kind = agent_kind(run, args.handle_kind)
        if run.settings.get("seatPlan") and not row["reserved"]:
            raise Refusal("reserve this attempt before launching it")
        if run.settings.get("seatPlan") and args.handle_id in sibling_handles(run):
            raise Refusal("another run owns this handle")
        if args.handle_id in run.closed_handles():
            raise Refusal(f"{args.handle_id} is recorded as closed, so it cannot work on {args.task}; stop the agent "
                          "you launched if that handle is not new, and record the handle of an open agent")
        if kind["term"] != "lead":
            twin = next((r["name"] for r in run.running() if r["agentId"] == args.handle_id), None)
            if twin:
                raise Refusal(f"{args.handle_id} is already recorded for running task {twin}, and one agent works on "
                              f"one task; pass the handle of the agent you launched for {args.task}")
        warnings = []
        mine, here = task_paths(task), shares_checkout(kind, args.route)
        for other, theirs, shares in run.busy(skip=args.task):
            glob = path_clash(mine, theirs)
            if glob and shares and here:
                raise Refusal(f"{args.task} may write {glob}, which running task {other} also owns, and both work in "
                              "the same checkout; stop the agent you launched, then run them one after the other or "
                              "narrow pathsAllowed")
            if glob:
                warnings.append(f"{args.task} may write {glob}, which running task {other} also owns; they work in "
                                "separate checkouts, so their branches may conflict when you integrate them")
        if kind["term"] == "lead" and task["type"] != "worker":
            raise Refusal(f"{args.task} is a {task['type']}, and --handle-kind lead records only a worker task the "
                          "lead does itself: a verifier is an independent check and a subplanner is another "
                          "lead. Launch an agent for it and record that agent's kind")
        if on_lead_model(kind) and lead_bound(task) and \
                task.get("agent") != ("lead" if kind["term"] == "lead" else "helper"):
            what = "is a second-level lead" if task["type"] == "subplanner" else "changes files"
            who = "you" if kind["term"] == "lead" else f"a {kind['native']}"
            raise Refusal(f"{args.task} {what}, and {who} would run it on the lead's own model, the run's most "
                          f"expensive seat; stop the agent you launched, then launch a kind that can be given its "
                          f"seat {task['model']}, or, when running it on the lead's model is your choice, set "
                          f"\"agent\": \"{'lead' if kind['term'] == 'lead' else 'helper'}\" on {args.task} in "
                          "plan.json and run sync")
        if kind["term"] == "lead":
            if args.handle_id != run.meta["writer"]:
                raise Refusal(f"--handle-kind lead records work the lead does itself, so --handle-id must be the "
                              f"run's writer, {run.meta['writer']}; for an agent you launched, pass its own kind")
            if not args.model:
                raise Refusal(f"the lead runs on its own model, not on {args.task}'s seat {task['model']}; "
                              "pass --model with the model you run on")
        elif kind["model"] is False and not args.model:
            raise Refusal(f"a {kind['native']} cannot be given a model on {run.meta['harness']}, so it does not run on "
                          f"{args.task}'s seat {task['model']}; pass --model with the model it really runs on, "
                          "or launch an agent kind that can be given the seat")
        pushing = run.meta["authority"]["pushBranches"]
        if args.route == "push" and not pushing:
            raise Refusal("--route push says the agent's starting work reached it on a pushed branch, and this run's "
                          "authority does not allow pushing branches; stop the agent you launched, then use --route "
                          "transfer or shared for how its work really reached it, or get the owner's leave to push")
        if kind["workspace"] == "isolated" and not pushing and args.route != "transfer":
            raise Refusal(f"a {kind['native']} on {run.meta['harness']} works in its own workspace and cannot see "
                          "unpushed commits, and this run's authority does not allow pushing branches; when the "
                          "harness's file transfer carried your unpushed work to it, record the launch with --route "
                          "transfer. Otherwise stop the agent you launched, then use an agent kind that shares your "
                          "workspace, or get the owner's leave to push, set authority.pushBranches to true in "
                          "plan.json and run sync")
        model = args.model or task["model"]
        if run.settings.get("seatPlan"):
            model = (run.suggested_model(row) if row["attempts"] else None) or task["model"]
            if kind["term"] == "lead":
                raise Refusal("delegate the assignment to its configured seat")
            if args.model and args.model != model:
                raise Refusal(f"expected {model}; stop the mismatched launch and reassign it")
        problem = model_problem(model)
        if problem:
            raise Refusal(f"model {problem}; pass the model the agent actually runs on")
        brief = read_brief(run, row, task, args.brief, kind)
        if run.quality and brief is not None:
            if run.settings.get("seatPlan"):
                issued = run.quality["briefs"].get(args.task, {})
                if (issued.get("digest") != sibling("quality").sha(brief.rstrip().encode()) or
                        issued.get("attempt") != row["attempts"] + 1 or issued.get("plan") != run.meta["planDigest"] or
                        issued.get("writer") != run.meta["writer"]):
                    raise Refusal("generate and send the exact current brief for this attempt before dispatch")
            stale = sibling("quality").brief_problem(run.quality, run.plan, run.ledger, args.task, brief, run.workspace)
            if stale:
                raise Refusal(f"{stale}; stop the agent you launched, send it that brief, then record the launch")
        top = top_of(run.meta["root"])
        if args.start_commit:
            start = commit_of(top, args.start_commit) if top else args.start_commit
            if start is None:
                raise Refusal(f"--start-commit {args.start_commit} is not a commit in {top}; pass the commit the "
                              "agent started from")
            row["startCommit"] = start
        elif row["startCommit"] is None and top:
            row["startCommit"] = commit_of(top, row["startingRef"])
        if row["type"] != "verifier":
            row["verification"] = None
            row["integration"] = None  # rework: what was integrated is no longer this task's latest attempt
            row["whereabouts"] = None
        elif task.get("verifies"):
            row["verifiedAttempt"] = run.rows[task["verifies"]]["attempts"]
        row.update(status="running", agentId=args.handle_id, handleKind=kind["native"], handleTerm=kind["term"],
                   model=model, attempts=row["attempts"] + 1, startedAt=now(), finishedAt=None, lastUpdate=now(),
                   resultStatus=None, handoffPath=None, reserved=None, inspected=None, headCommit=None,
                   paths={"allowed": mine[0], "forbidden": mine[1]})
        if args.branch:
            row["branch"] = args.branch
        stored = None
        if brief is not None:
            stored = run.workspace / "briefs" / f"{args.task}.{row['attempts']}.md"
            stored.parent.mkdir(exist_ok=True)
            sibling("persistence").atomic_write(stored, brief.encode())
        row["history"].append({"attempt": row["attempts"], "agentId": args.handle_id, "handleKind": kind["native"],
                               "term": kind["term"], "model": model, "startedAt": row["startedAt"],
                               "where": args.where, "route": args.route, "collect": args.collect,
                               "onLeadModel": on_lead_model(kind), "closed": None,
                               "briefPath": str(stored.relative_to(run.workspace)) if stored else None})
        run.save()
        return {"ok": True, "task": args.task, "attempt": row["attempts"], "of": run.limit(row), "model": model,
                "brief": str(stored) if stored else None,
                "handleKind": kind["native"], "term": kind["term"], "onLeadModel": on_lead_model(kind),
                "completion": kind.get("completion"), "startCommit": row["startCommit"],
                "running": len(run.running()), "dispatchesLeft": run.settings["limits"]["dispatches"] - run.spent(),
                "warnings": warnings}


def read_brief(run, row, task, path, kind):
    """The text of the brief the lead sent for this attempt, or None for the lead's own work with none. Refuses
    a launch with no brief, and a brief the agent could not report from: it names the task and the lead, and a
    task's first brief holds the handoff headings the recorder reads."""
    name, writer = row["name"], run.meta["writer"]
    if path is None:
        if kind["term"] == "lead":
            return None
        raise Refusal(f"{name} needs --brief FILE, the file holding the brief you sent its agent, unedited. Every task "
                      "goes to its agent as its own brief, also on an agent you already use: it names the task, names "
                      "you as the lead and gives the handoff format. If you only told the agent to carry on, send it "
                      "a brief now, then record the launch with that file")
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as err:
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
        if args.state in ("blocked", "unreachable") and not note:
            raise Refusal(f"--state {args.state} needs --note saying what you saw: what blocks the agent, or how you "
                          "tried to reach it")
        for row in rows:
            row["inspected"] = {"at": now(), "state": args.state, "note": note}
            row["lastUpdate"] = now()
        names = ", ".join(row["name"] for row in rows)
        advice = []
        if args.state != "working":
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
            if lifecycle().full_model(worker) != row["model"] and not any(
                    e["task"] == args.task and e["attempt"] == row["attempts"] for e in data["exceptions"]):
                raise Refusal("worker model or effort unknown or mismatched; reassign or record an explicit exception")
        if row["status"] != "running" and text is not None and last and last.exists() \
                and last.read_text(encoding="utf-8") == text:
            return completion_result(row, [RESEND] if handoff_status(row) == "needs-resend" else [], unchanged=True)
        resend = handoff_status(row) == "needs-resend" and args.result == "finished"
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
        found = read_handoff(text or "", verifier=row["type"] == "verifier", target=target_name)
        status = {"finished": "handed-off", "error": "error", "cancelled": "cancelled"}[args.result]
        unreadable = args.result == "finished" and found["problems"]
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
            if args.result != "finished":
                row["resultStatus"] = None
            elif verdict in ("verifier-blocked", "not-verified"):
                advice.append(f"The verifier reported {verdict}: it could not run its checks, and found nothing wrong "
                              f"with the work. Fix the environment problem it names, then dispatch {args.task} again"
                              + (f"; do not send {target['name']} back." if target else "."))
            elif target is None:
                if verdict == "verifier-failed":
                    advice.append(f"The integrated result failed. For each failed check in {row['handoffPath']}, add a fix task "
                                  f"for the code's owner, add those tasks to {args.task}'s dependsOn, and run sync. "
                                  f"{args.task} runs again once they pass and you have integrated them.")
            elif row["verifiedAttempt"] != target["attempts"]:
                run.attention(f"{args.task}: verdict is for attempt {row['verifiedAttempt']} of {target['name']}, now at {target['attempts']}")
            else:
                target["verification"] = verdict
                if verdict == "verifier-failed":
                    advice.append(retry_advice(run, target, f"Send the failed checks from {row['handoffPath']} to the worker of {target['name']}"))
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
        run.save()
        return completion_result(row, advice)


def retry_advice(run, row, lead_in):
    left = run.limit(row) - row["attempts"]
    if left <= 0:
        return (f"{row['name']} has used its {run.limit(row)} attempts. Do not dispatch it again: replan around it, "
                "or take the blocker to the owner.")
    model = run.suggested_model(row)
    seat = f" on {model}" if model else "; it already runs on the step-up seat, so change the approach, not the model"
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
        if report["ok"] is None:
            run.attention(f"{args.task}: recorded as integrated with no receipt, because {report['reason']}; "
                          "its changed paths were not compared with its pathsAllowed")
        row["whereabouts"] = "in-place" if args.in_place else "branch"  # the lead found the work and brought it in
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
        if (run.workspace / "lifecycle.json").exists():
            raise Refusal("use effect --intend archive and settle with an observed receipt, not close")
        record, why = run.close_check(args.handle_id)
        if record is None:
            raise Refusal(f"{args.handle_id} is not a handle any dispatch recorded; pass the handle next lists under "
                          "toClose, or record an agent this run did not dispatch with adopt first")
        if run.settings.get("seatPlan") and args.handle_id in sibling_handles(run):
            raise Refusal("another run owns this handle")
        if args.handle_id in run.closed_handles():
            return {"ok": True, "agentId": args.handle_id, "unchanged": True}
        if why:
            raise Refusal(f"{args.handle_id} is not safe to close yet: {why}. If you already closed it, say so in a "
                          "note; the recorder lists it under toClose once nothing more is needed from it")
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
    """Record an owner-kind agent that belongs to this work and that no dispatch recorded, so the run
    can list it for closing."""
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        if args.handle_id in sibling_handles(run):
            raise Refusal("another run owns this handle; reconcile it there instead of adopting it")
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
        if kind["term"] != "owner":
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
    return (f"Authority: push branches {yes(authority.get('pushBranches'))}; open a pull request "
            f"{yes(authority.get('openPullRequest'))}; off limits: {limits}; close finished workers {close}.")


def report_text(run, out):
    """The report as Markdown, from what the files show. Mid-run it says where the run stands; settled, it
    is the base of the lead's final report."""
    live = [r for r in run.rows.values() if r["status"] != "pruned"]
    trouble = {}
    for item in out["exhausted"]:
        trouble[item["task"]] = f"used its {item['attempts']} attempt(s): {item['reason']}"
    for r in live:
        if r["type"] == "verifier" and r["status"] == "handed-off" and r["resultStatus"] in ("failed", "blocked"):
            target = run.tasks.get(r["name"], {}).get("verifies") or "the integrated result"
            trouble.setdefault(r["name"], f"reported {r['verification']} on {target} ({r['handoffPath']})")
        elif r["status"] == "handed-off" and r["resultStatus"] is None:
            trouble.setdefault(r["name"], f"its handoff could not be read ({r['handoffPath']}); ask for a resend")
        elif r["status"] == "error":
            trouble.setdefault(r["name"], "its last attempt ended in an error")
    for name, why in out["held"].items():
        trouble.setdefault(name, why)
    for name in out["unlocated"]:
        trouble.setdefault(name, "passed with no branch outside your checkout, so where its work is is unknown")
    stalled = {item["task"] for item in out["stalled"]}  # dispatched, and its agent was not at work when last seen
    running = [r for r in live if r["status"] == "running" and r["name"] not in stalled]
    removed = [r for r in run.rows.values() if r["status"] in ("pruned", "cancelled")]
    retrying = {item["task"] for item in out["retry"]}
    counts = {}
    for r in live:
        files = changes_files(run.tasks.get(r["name"], {}))
        verdict = r["type"] == "verifier" and r["resultStatus"] == "success" and not run.stale(r)
        group = ("stalled" if r["name"] in stalled else
                 "running" if r["status"] == "running" else "removed" if r["status"] == "cancelled" else
                 "in trouble" if r["name"] in trouble else "integrated" if run.integrated(r) else
                 "passed, not integrated" if files and run.passed(r) else
                 "done" if run.passed(r) or verdict else "to retry" if r["name"] in retrying else
                 "awaiting its check" if r["status"] == "handed-off" and r["resultStatus"] == "success" else
                 "held by a decision" if r["name"] in out["awaitingDecision"] else "waiting or ready")
        counts[group] = counts.get(group, 0) + 1
    order = ("integrated", "passed, not integrated", "done", "running", "stalled", "awaiting its check", "to retry",
             "held by a decision", "waiting or ready", "in trouble", "removed")
    tally = ", ".join(f"{counts[group]} {group}" for group in order if counts.get(group))
    limits = run.settings["limits"]
    lead = out["leadModel"]
    goal = (run.plan.get("goal") or "").strip().splitlines()
    head = "Final report" if out["settled"] else "Progress"
    pruned = len([r for r in removed if r["status"] == "pruned"])
    lines = [f"# {head}: {run.meta['runId']}", "", f"Goal: {goal[0] if goal else '(none on record)'}", "",
             f"As of {now()[:16].replace('T', ' ')} UTC. {len(live)} task(s): {tally or 'none'}"
             f"{f'; {pruned} removed from the plan' if pruned else ''}.", ""]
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
            stale = " (stale: later work finished after it started)" if run.stale(r) else ""
            where = f", {r['handoffPath']}" if r["handoffPath"] else ""
            lines.append(f"- {r['name']}: {r['verification'] or 'no verdict'}{stale}{where}")
        lines += [] if finals else ["- The plan has no final check."]
        lines += ["", "## Failed or removed", ""]
        gone = [f"- {name}: {why}" for name, why in trouble.items()] + \
               [f"- {r['name']}: {r['status']}" for r in removed]
        lines += gone or ["- Nothing."]
        still = []
        for r in run.rows.values():
            for entry in r["history"]:
                kind = run.kind_of(entry["handleKind"]) or {}
                text = f"- {entry['agentId']} ({entry['handleKind']}, {r['name']})"
                if kind.get("term") == "owner" and not entry["closed"] and text not in still:
                    still.append(text)
        still += [f"- {entry['agentId']} ({entry['handleKind']}, adopted: {entry['note']})"
                  for entry in run.adopted if not entry["closed"]]
        lines += ["", "## Agents still open", ""] + (still or ["- None."])
        lines += ["", "## Authority on record", "", authority_line(run.meta["authority"])]
    else:
        if running:
            lines += ["## Running", ""]
            def seen(r):
                look = r["inspected"]
                if r["handleTerm"] == "lead":
                    return ""
                if look is None:
                    return "; its agent has not been inspected since dispatch"
                return f"; its agent was {look['state']} when inspected at {look['at'][:16].replace('T', ' ')} UTC"
            lines += [f"- {r['name']}: {r['handleKind']} {r['agentId']} on {r['model']}, attempt {r['attempts']}, "
                      f"dispatched {hours_since(r['startedAt']):.1f} h ago{seen(r)}" for r in running]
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
        unowned = unowned_paths(run)
        if unowned:
            needs.append(f"- {len(unowned)} changed path(s) no task may change: {', '.join(unowned[:5])}"
                         f"{', ...' if len(unowned) > 5 else ''}")
        if out["toClose"]:
            needs.append(f"- {len(out['toClose'])} finished agent(s) still open: "
                         f"{', '.join(item['agentId'] for item in out['toClose'])}")
        lines += ["## Needs you or the owner", ""] + (needs or ["- Nothing."])
    spent = out["launches"]["used"]
    hours = f" of {limits['hours']}" if limits["hours"] else " (no budget set)"
    on_lead = f" ({', '.join(lead['tasks'])})" if lead["tasks"] else ""
    lines += ["", "## Totals", "",
              f"- Launches: {spent} of {limits['dispatches']} over the whole run, retries included.",
              f"- Workers at once: at most {limits['concurrent']}.",
              f"- Hours: {out['elapsedHours']}{hours}.",
              f"- On the lead's model: {lead['dispatches']} of {lead['of']} dispatch(es){on_lead}."]
    if not out["settled"]:
        lines += ["", "## Next, as the recorder sees it", "",
                  f"- Launch: {', '.join(out['launchable']) or 'nothing'}.",
                  f"- Integrate: {', '.join(out['toIntegrate']) or 'nothing'}.",
                  f"- Close: {', '.join(item['agentId'] for item in out['toClose']) or 'nothing'}."]
    decided = decisions_section(run, out)
    lines += decided
    lines += ["", "## What the recorder cannot know", "",
              "- What is pushed or published: the files hold branch names, not what is on the remote."]
    if not decided:
        lines += ["- What you decided without asking the owner.", "- What the owner still has to decide."]
    return "\n".join(lines) + "\n"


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

    def shown(entry):
        seen = entry["shown"]
        if seen is None:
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
    standing = [e for e in entries if e["kind"] == "decided" and e["status"] == "standing"]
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
            verb = "Answered" if e["status"] == "answered" else "Vetoed"
            lines.append(f"- {e['id']}: {question(e)} {verb} {e['ruling']['at'][:10]}: \"{one_line(e['ruling']['text'], RULING_WIDTH)}\"")
    return lines


def cmd_report(args):
    run = Run(args.workspace)
    run.plan_current()
    out = run.overview()
    path = run.report_path()
    path.write_text(report_text(run, out), encoding="utf-8")
    return {"ok": True, "report": str(path), "settled": out["settled"]}


def cmd_leads(args):
    """One pointer per lead with a record under root, idle or not, or a recovery fault for one, then one per
    unsettled run under root that handle leads and no lead record covers. Never writes and never fails."""
    texts, paths, leading = sibling("persistence").pointers(args.root, args.handle, CLI, SKILL_TEXT, args.store,
                                                                args.hook)
    pointers = paths if args.paths else texts
    try:
        found = sorted((Path(args.root) / ".orchestrate").glob("*/state.json"))
    except OSError:
        found = []
    for path in found:
        try:
            run = Run(path.parent)
            if args.handle is not None and run.meta["writer"] != args.handle or run.meta["writer"] in leading:
                continue
            if run.overview()["settled"]:
                continue
            if args.paths:
                pointers.append(str(run.workspace.resolve()))
                continue
            ws = shell_word(run.workspace.resolve())
            pointers.append(f"You lead orchestrated run {run.meta['runId']} as {run.meta['writer']}, and it is not "
                            f"finished. Before anything else run `{CLI} next {ws}`: its output restores the run's "
                            f"state, rules and next steps. Read {SKILL_TEXT} if you no longer hold the skill's text.")
        except Exception:  # a workspace it cannot read is skipped, never an error for the hook calling this
            continue
    return ("\n" if args.paths else "\n\n").join(pointers)


def run_overview(workspace):
    """What resume reads of one run: next's overview and the revision of its settings."""
    run = Run(workspace)
    return {**run.overview(), "settingsRevision": run.meta["settingsRevision"]}


def cmd_resume(args):
    root = Path(args.root).resolve()
    card = sibling("persistence").resume(root, args.handle, run_overview, CLI, SKILL_TEXT,
                                         args.store, args.hook, args.page)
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
    meta = load("state.json").get("run")
    meta = meta if isinstance(meta, dict) else {}
    authority = meta["authority"] if "authority" in meta else load("plan.json").get("authority")
    if not (isinstance(authority, dict) and isinstance(authority.get("offLimits"), list)):
        authority = None
    writer = meta.get("writer") if isinstance(meta.get("writer"), str) else None
    ledger = ledger_path(meta.get("root") if isinstance(meta.get("root"), str) else None)
    record = f"{DECISIONS_CLI} <command>" + (f" --ledger {shell_word(ledger)}" if ledger else "")
    return [f"Only you, the lead{f' {writer}' if writer else ''}, record in this run; agents report to you.",
            "Record each launch at once: reserve, launch, then dispatch with the handle the launch returned.",
            "Save each agent's final message to a file unedited and pass that file to complete.",
            "Running only means dispatched: before calling a task running, inspect its agent; idle with no handoff "
            "is stalled.",
            "Every write needs --seen with the token from a next run after the last change: run next before each write.",
            "Ask the owner anything only through the decision-needed skill.",
            f"Record owner decisions with `{record}`: add, show the owner what card prints once; afterwards give "
            "the summary line.",
            authority_line(authority),
            f"If you no longer hold the skill's text, read {SKILL_TEXT} before your next step."]


def cmd_note(args):
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        run.attention(args.message)
        run.save()
        return {"ok": True}


def cmd_record(args):
    """Record a sourced instruction or a goal disposition, without granting authority for external actions."""
    store = sibling("persistence")
    with Lock(args.workspace):
        run = open_run(args)
        records = store.records_of(run.workspace)
        goal, lead = store.lineage(run.workspace)
        if not args.authenticated or not args.source_ref.strip() or not args.principal.strip():
            raise Refusal("record requires the authenticated principal and source message")
        event = {"kind": args.kind, "source": args.source_ref, "principal": args.principal, "text": args.text}
        path = store.goal_path(records, goal["id"])
        record = goal
        if args.kind == "release-lead":
            record, path = lead, store.lead_path(records, lead["id"])
        events = record.setdefault("directives", [])
        if any(all(e[k] == v for k, v in event.items()) for e in events):
            return {"ok": True, "unchanged": True}
        if args.kind == "delivery":
            out = run.overview()
            if not out.get("goalAccepted"):
                raise Refusal("delivery requires current, independent coverage of the integrated result")
            goal["status"] = "delivered"
            quality = sibling("quality")
            checks = quality.coverage(run.quality, quality.observe(run), set(quality.live_scopes(run)))
            goal["evidence"] = [{"criterion": ident, "check": c["check"], "run": run.workspace.name}
                                for ident, c in checks.items()]
            goal["amendments"] = run.quality["amendments"]
            goal["decisions"] = sorted({key for c in run.quality["checks"] for key in c["rulings"]})
        elif args.kind == "cancel":
            goal["status"] = "cancelled"
        elif args.kind == "release-lead":
            goals, faults = store.goals_of(records, lead["id"])
            runs, broken = store.runs_of(records, {g["id"] for g in goals})
            if faults or broken or any(g["status"] == "open" for g in goals) or any(
                    not Run(ws).overview().get("closeout") for ws in runs):
                raise Refusal("resolve open goals and worker obligations before release or transfer the lead")
            lead["status"] = "released"
        events.append({**event, "at": now()})
        record["revision"] += 1
        store.atomic_write(path, store.encode(record))
        store.saved(run.workspace)
        return {"ok": True, "record": str(path), "revision": record["revision"], "status": record["status"]}


def cmd_status(args):
    run = Run(args.workspace)
    run.plan_current()
    record = status_record(run, args.link_prefix)
    out = Path(args.out) if args.out else run.workspace / "status.json"
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "status": str(out), "tasks": len(record["tasks"])}


# --------------------------------------------------------------------------
# Worker lifecycle and authority: lifecycle.py decides, these commands record (references/lifecycle.md)
# --------------------------------------------------------------------------

def lifecycle():
    return sibling("lifecycle")


def lifecycle_data(run):
    return lifecycle().load(run.workspace)


def state_digest(run):
    return hashlib.sha256((run.workspace / "state.json").read_bytes()).hexdigest()


def sibling_handles(run):
    handles = set()
    for ws in sibling("persistence").run_dirs(run.workspace.resolve().parent):
        if ws != run.workspace.resolve():
            other = read_json(ws / "state.json", "state.json")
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
                             "running": latest and row["status"] == "running", "latest": latest,
                             "closed": bool(entry["closed"]), "collect": entry["collect"],
                             "completion": (run.kind_of(entry["handleKind"]) or {}).get("completion")})
    return {"runId": run.meta["runId"], "writer": run.meta["writer"], "authority": run.meta["authority"],
            "attempts": attempts,
            "siblingHandles": sorted(sibling_handles(run)),
            "reserved": [{"task": r["name"], "title": r["reserved"]["title"]} for r in run.reserved()],
            "adopted": [{"handle": e["agentId"], "closed": bool(e["closed"])} for e in run.adopted],
            "toClose": [{"agentId": item["agentId"], "task": item["task"], "askOwner": run.settings.get("seatPlan") or run.asks_first(item)}
                        for item in run.to_close()]}


def shared_capacity(run, pool):
    """Worker slots every run under the same .orchestrate/ directory holds, counted once per handle."""
    runs, unreadable = [], []
    for path in sorted(run.workspace.parent.glob("*/state.json")):
        try:
            other = run if path.parent.resolve() == run.workspace.resolve() else Run(path.parent)
            # Keyed by workspace: two runs under one root can carry the same run ID.
            runs.append({"runId": str(other.workspace.resolve()), "running": [r["agentId"] for r in other.running()],
                         "reserved": [r["name"] for r in other.reserved()], "holding": other.holding()})
        except Exception:  # a run that cannot be read is reported, never guessed at
            unreadable.append(str(path.parent))
    return {**lifecycle().capacity(runs, pool), "unreadable": unreadable}


RECOVERY_HOLD = ("Hold external effects until a verified durable checkpoint exists. Resume with an owner-approved "
                 "--store outside the workspace or repair the existing store and run checkpoint.")


def reconcile_host(run, data, storage):
    lc = lifecycle()
    report = lc.reconcile(lifecycle_records(run), data)
    if run.settings.get("seatPlan"):
        for action in report["actions"][:]:
            if action["do"] != "archive":
                continue
            handle = action["handle"]
            why, _ = archive_gate(run, data, handle)
            reason = why or (not storage.get("current") and RECOVERY_HOLD)
            if reason:
                report["actions"].remove(action)
                report["holds"].append({"handle": handle, "why": reason})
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
    run = Run(args.workspace)
    data = lifecycle_data(run)
    report = reconcile_host(run, data, sibling("persistence").run_health(run.workspace))
    ws = shell_word(run.workspace.resolve())
    write = f"--writer {shell_word(run.meta['writer'])} --seen {run_token(run.workspace, run.ledger_file)}"
    commands = {
        "dispatch": lambda a: f"{CLI} dispatch {ws} {write} --task {a['task']} --handle-id {shell_word(a['handle'])} "
                              "--brief <the brief you sent>",
        "release": lambda a: f"{CLI} release {ws} {write} --task {a['task']}",
        "settle": lambda a: f"{CLI} effect {ws} {write} --settle {a['op']} --outcome {a['outcome']} "
                            "--evidence <the observation that shows it>",
        "archive": lambda a: f"{CLI} effect {ws} {write} --intend archive --target {shell_word(a['handle'])}",
        "record-close": lambda a: f"{CLI} effect {ws} {write} --intend archive --target {shell_word(a['handle'])}",
        "adopt": lambda a: f"{CLI} adopt {ws} {write} --handle-id {shell_word(a['handle'])} --note <where its work is>",
    }
    for action in report["actions"]:
        if action["do"] in commands:
            action["command"] = commands[action["do"]](action)
    entry_needed = data["epoch"]["id"] == 0 or data["epoch"]["needsEntry"]
    return {"ok": True, "entryNeeded": entry_needed, "checkpoint": state_digest(run),
            "capacity": shared_capacity(run, run.settings["limits"]["concurrent"]), **report}


def cmd_observe(args):
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        try:
            path = Path(args.file)
            given = json.loads(path.read_text(encoding="utf-8"))
            saved_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="milliseconds")
        except (OSError, ValueError) as err:
            raise Refusal(f"--file {args.file} cannot be read as JSON ({err}); save the host's listing as "
                          '{"workers": [{"handle": ..., "title": ..., "model": ..., "state": ..., "archived": ...}]}')
        workers = given.get("workers") if isinstance(given, dict) else given
        if not isinstance(workers, list):
            raise Refusal("--file must hold a list of workers, or an object whose workers field is one")
        data = lifecycle_data(run)
        at = args.observed_at
        if run.settings.get("seatPlan") and data["epoch"]["startedAt"]:
            captured = given.get("observedAt") if isinstance(given, dict) else None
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
        lifecycle().save(run.workspace, data)
        return {"ok": True, "observation": {k: v for k, v in obs.items() if k != "workers"},
                "workers": len(obs["workers"])}


def cmd_grant(args):
    lc = lifecycle()
    with Lock(args.workspace):
        run = open_run(args, plan=False)
        data = lifecycle_data(run)
        if args.action == "transfer" and run.settings.get("seatPlan") and not args.recipient:
            raise Refusal("bind the transfer grant to --recipient and the lead ID as --target")
        if args.revoke:
            grant = lc.revoke(data, args.revoke, args.source_ref)
            lc.save(run.workspace, data)
            return {"ok": True, "revoked": grant}
        missing = [flag for flag, value in (("--principal", args.principal), ("--action", args.action),
                                            ("--target", args.target), ("--source-channel", args.source_channel))
                   if not value]
        if missing:
            raise Refusal(f"a grant needs {', '.join(missing)}")
        kind, entry = lc.record_grant(data, args.principal, args.action, args.target,
                                      {"channel": args.source_channel, "ref": args.source_ref},
                                      until=args.until, scope=args.recipient, effect="deny" if args.deny else "allow",
                                      authenticated=args.authenticated)
        lc.save(run.workspace, data)
        out = {"ok": True, kind: entry}
        if kind == "quoted":
            out["warning"] = f"recorded as quoted evidence, not a grant: {entry['why']}"
        return out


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
    ok, reason, grant = lc.authorize(None, "archive", handle, data["grants"], at,
                                     None if run.settings.get("seatPlan") or run.asks_first(record) else run.meta["authority"])
    if not ok:
        return reason, None
    row = run.rows.get(record["task"]) if record["task"] else None
    worker, obs, stale = lc.latest_view(data, handle, at, since=row["lastUpdate"] if row else None)
    if obs is None:
        return f"closing needs a fresh host observation of {handle}: {stale}; observe it, then repeat", None
    if worker is None:
        return f"observation {obs['id']} does not list {handle}; a missing observation is not a closure", None
    if run.settings.get("seatPlan") and not lc.archived_in(worker) and (
            not obs["complete"] or worker.get("state") != "idle" or worker.get("archived") is not False):
        return "archive needs a complete observation showing the worker idle and unarchived", None
    return None, grant


def close_entries(run, handle, agreed):
    closed = {"at": now(), "ownerAgreed": agreed}
    changed = False
    for entry in [entry for row in run.rows.values() for entry in row["history"]] + run.adopted:
        if entry["agentId"] == handle and not entry["closed"]:
            entry["closed"] = dict(closed)
            changed = True
    if changed:
        run.save()
    return changed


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
            if run.settings.get("seatPlan") and args.check and not sibling("persistence").run_health(run.workspace).get("current"):
                raise Refusal("hold the effect until its intent has a verified durable checkpoint")
            op = None
            if args.check:
                op = next((o for o in data["operations"] if o["id"] == args.check), None)
                if op is None:
                    raise Refusal(f"{args.check} is not a recorded operation")
                if op["status"] != "intended":
                    raise Refusal(f"{op['id']} is {op['status']}; " + (
                        "look it up on the host and settle it before running it again" if op["status"] == "uncertain"
                        else "it needs no execution"))
            action, target = (op["action"], op["target"]) if op else (args.intend, args.target)
            if not target:
                raise Refusal("--intend needs --target")
            if action == "archive":
                why, grant = archive_gate(run, data, target)
                if why:
                    raise Refusal(why)
                if op and lc.archived_in(lc.latest_view(data, target)[0]):
                    raise Refusal("already archived; settle the receipt without executing the effect again")
            else:
                allowed, why, grant = lc.authorize(None, action, target, data["grants"], legacy=None if run.settings.get("seatPlan") else run.meta["authority"])
                if not allowed:
                    raise Refusal(why)
            if op:
                if op["grant"] != grant:
                    raise Refusal("the original grant no longer applies; reconcile the intent before acting")
                return {"ok": True, "operation": op, "authorized": True,
                        "next": f"execute it now with the host, then settle {op['id']} with what the host shows"}
            if args.commit:
                if action != "push":
                    raise Refusal("--commit only applies to a push")
                check_product_commit(top_of(run.meta["root"]), args.commit)
            op, new = lc.intend(data, action, target, grant, detail=args.detail, commit=args.commit)
            if not new:
                if op["status"] == "done" and action == "archive":  # the receipt was saved and the close was not
                    close_entries(run, target, agreed=op["grant"] is not None)
                return {"ok": True, "operation": op, "duplicate": True,
                        "advice": f"{op['id']} is already on record as {op['status']}; do not run the effect again. "
                                  + ("Settle it with what the host shows." if op["status"] != "done" else "")}
            if run.settings.get("seatPlan") and not sibling("persistence").run_health(run.workspace).get("current"):
                raise Refusal(RECOVERY_HOLD)
            lc.save(run.workspace, data)
            return {"ok": True, "operation": op, "duplicate": False,
                    "next": f"run effect --check {op['id']} right before you execute it, then settle it"}
        if not (args.settle and args.outcome and args.evidence):
            raise Refusal("pass --intend ACTION --target T, --check OP, or --settle OP --outcome O --evidence TEXT")
        op = next((o for o in data["operations"] if o["id"] == args.settle), None)
        if op is None:
            raise Refusal(f"{args.settle} is not a recorded operation")
        if op["action"] == "archive" and args.outcome == "done":
            worker, obs, why = lc.latest_view(data, op["target"], since=op["intendedAt"])
            if not lc.archived_in(worker):
                raise Refusal(f"settling an archive as done needs a fresh observation showing {op['target']} "
                              f"archived: true; {why or 'the latest one shows it open'}. Observe it, then repeat")
        lc.settle(data, op["id"], args.outcome, args.evidence)
        lc.save(run.workspace, data)  # the receipt first: a crash before the next line leaves record-close to do
        closed = op["action"] == "archive" and op["status"] == "done" and \
            close_entries(run, op["target"], agreed=op["grant"] is not None)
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
            if not args.review:
                raise Refusal("keeping a finished worker open needs --review: when to look at it again")
            data["retained"] = [r for r in data["retained"] if r["handle"] != args.handle_id] + \
                [{"handle": args.handle_id, "reason": note, "review": args.review, "at": now()}]
        else:
            data["classified"][args.handle_id] = {"class": args.as_, "note": note, "at": now()}
        lifecycle().save(run.workspace, data)
        return {"ok": True, "handle": args.handle_id, "as": args.as_}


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
        grant = next((g for g in data["grants"] if g["id"] == args.grant), None)
        if grant is None:
            raise Refusal(f"{args.grant} is not a recorded grant; a transfer needs the owner's authenticated grant "
                          "for transfer on this run, and knowing the writer's handle grants nothing")
        denies = [g for g in data["grants"] if g["effect"] == "deny"]
        target = run.meta["runId"]
        if run.settings.get("seatPlan"):
            target = run.lead["id"]
            if grant.get("scope") != args.writer or grant["target"] != target or grant["action"] != "transfer":
                raise Refusal("transfer grant must name this lead and the exact new writer")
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
            other.meta["revision"] += 1
            other.attention(f"transfer: {args.writer} replaced {old} on grant {grant['id']}")
            writes += [(ws / lc.SIDECAR, store.file_sha(ws / lc.SIDECAR), store.encode(local)),
                       (ws / "state.json", store.file_sha(ws / "state.json"), encode_state(other.state))]
        store.commit(records, "transfer", writes)
        store.checkpoint(records, lead["id"])
        return {"ok": True, "writer": args.writer, "from": old, "ownership": ownership,
                "next": f"run reconcile --entry --writer {args.writer} before any effect"}


OWNER_STATE = {"pending": "waiting", "running": "active", "handed-off": "complete", "error": "blocked",
               "cancelled": "closed", "pruned": "closed"}


def status_record(run, link_prefix=None):
    """One row per task, in the shape the dashboard skill's status contract reads."""
    rows = []
    for row in run.rows.values():
        task = run.tasks.get(row["name"], {})
        kind = {"worker": "Worker", "subplanner": "Second-level lead", "verifier": "Verifier"}[row["type"]]
        label = "The lead, doing it itself" if row["handleTerm"] == "lead" else f"{kind} {row['handleKind']}"
        owner = {"id": row["agentId"] or f"unassigned-{row['name']}",
                 "label": label if row["agentId"] else "Not assigned yet",
                 "state": OWNER_STATE[row["status"]],
                 "location": "in the lead's checkout" if row["whereabouts"] == "in-place" else row["branch"]}
        if row["history"] and row["history"][-1]["closed"]:
            owner["state"] = "closed"
            owner["activity"] = f"Closed at {row['history'][-1]['closed']['at']}."
        if row["agentId"] and row["handleKind"] == "thread" and link_prefix:
            owner["href"] = link_prefix.rstrip("/") + "/" + row["agentId"]
        if row["status"] == "running":
            look = row["inspected"]
            owner["activity"] = f"Dispatched {row['startedAt']} on {row['model']}, attempt {row['attempts']}."
            if look:
                owner["activity"] += f" Its agent was {look['state']} when the lead inspected it at {look['at']}."
                owner["state"] = {"working": "active", "idle": "waiting", "blocked": "blocked",
                                  "unreachable": "unreachable"}[look["state"]]
        if row["handoffPath"]:
            owner["handoff"] = row["handoffPath"]
        title = (task.get("scopedGoal") or row["name"]).strip().splitlines()[0]
        entry = {"id": row["name"], "title": title if len(title) <= 90 else title[:87] + "...",
                 "owner": owner, "work": work_status(run, row)}
        unmet = run.unmet(row) if row["status"] == "pending" else []
        if unmet:
            entry["blocked_by"] = unmet
        rows.append(entry)
    record = {"schema_version": 2, "run_id": run.meta["runId"],
              "title": run.plan.get("summary") or run.plan["rootSlug"], "presentation": {},
              "updated_at": now(), "tasks": rows}
    if run.plan.get("summary"):
        record["goal"] = run.plan["goal"].strip().splitlines()[0]
    return record


def work_status(run, row):
    status = row["status"]
    asks = run.decision_hold(row)
    if asks:
        return {"state": "needs_decision", "summary": "Waiting for the owner's decision.",
                "reason": "; ".join(f"{ask['id']}: {' '.join(ask['question'].split())}" for ask in asks)}
    if status == "pending":
        unmet = run.unmet(row)
        if unmet:
            return {"state": "waiting", "summary": "Waiting for earlier work to finish.",
                    "reason": f"Not started; waits on {', '.join(unmet)}"}
        return {"state": "ready", "summary": "Ready to start.", "reason": "Not started; nothing blocks it"}
    if status == "running":
        look = row["inspected"]
        if look and look["state"] in STALLED:
            return {"state": "blocked", "summary": "Its agent stopped before finishing; the lead is restarting it.",
                    "reason": f"Attempt {row['attempts']}: the agent was {look['state']} when inspected at {look['at']}"
                              + (f" ({look['note']})" if look["note"] else "")}
        return {"state": "working", "summary": "In progress.", "reason": f"Attempt {row['attempts']} running since {row['startedAt']}"}
    if status == "error":
        return {"state": "blocked", "summary": "The agent stopped before finishing.", "reason": "Last attempt ended in an error"}
    if status in ("cancelled", "pruned"):
        return {"state": "cancelled", "summary": "Removed from the run.", "reason": f"state.json status {status}",
                "receipt": f"state.json status={status}"}
    reason = f"{row['handoffPath']}: status {row['resultStatus'] or 'missing'}, verification {row['verification'] or 'none'}"
    if row["verification"] == "verifier-failed" or row["resultStatus"] == "failed":
        return {"state": "needs_decision", "summary": "The independent check found the change does not work yet.", "reason": reason}
    if row["verification"] == "verifier-blocked" or row["resultStatus"] == "blocked":
        return {"state": "blocked", "summary": "Stopped on a blocker.", "reason": reason}
    if row["resultStatus"] == "partial":
        return {"state": "needs_decision", "summary": "Partly done; the lead decides whether to retry.", "reason": reason}
    if row["resultStatus"] != "success":
        return {"state": "unknown", "summary": "Confirming how this item ended.", "reason": reason}
    if row["type"] != "verifier" and not run.passed(row):
        return {"state": "awaiting_acceptance", "summary": "Finished; waiting for its independent check.", "reason": reason}
    if row["type"] == "verifier" and run.stale(row):
        return {"state": "awaiting_acceptance", "summary": "Passed, but later work needs checking again.",
                "reason": f"{reason}; {', '.join(run.stale(row))} finished after this check started"}
    if changes_files(run.tasks.get(row["name"], {})):
        if run.integrated(row):
            where = row["integration"]["commit"] or "in place"
            return {"state": "delivered", "summary": "Passed and brought into the result.",
                    "reason": f"{reason}; integrated at {where}"}
        if not run.located(row):
            return {"state": "needs_decision", "summary": "Passed, but where its work is has not been found yet.",
                    "reason": f"{reason}; no branch, and it did not work in the lead's checkout"}
        return {"state": "awaiting_acceptance", "summary": "Passed; not yet brought into the result.",
                "reason": f"{reason}; not integrated"}
    return {"state": "delivered", "summary": "Finished.", "reason": reason}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     epilog="See the module docstring (run.py with no arguments) for every command.")
    sub = parser.add_subparsers(dest="command")

    def command(name, func, writes=False):
        p = sub.add_parser(name)
        p.add_argument("workspace")
        if writes:
            p.add_argument("--writer", required=True, help="the lead's own handle, such as its thread ID")
            if name != "init":
                p.add_argument("--seen", metavar="TOKEN",
                               help="the token the latest next printed, proving you read the run as it is now")
        p.set_defaults(func=func)
        return p

    p = command("init", cmd_init, writes=True)
    p.add_argument("--run-id")
    p.add_argument("--harness", default="unknown", help="the harness's name, as harness-discovery saved it")
    p.add_argument("--root", default=".", help="repository whose orchestrate settings, saved discovery and working tree apply")
    p.add_argument("--depth", type=int, default=1, help="1 for the lead the owner invoked, 2 for a lead it spawned")
    p.add_argument("--goal", help="an open goal of yours this run continues; without it, init records a new goal")
    p.add_argument("--store", help="a folder that survives losing this workspace, where every transition is "
                                   "checkpointed; defaults to ORCHESTRATE_STORE, else recovery is local-only")
    p = command("check", cmd_check)
    p.add_argument("--root", default=".")
    p.add_argument("--depth", type=int, default=1)
    p = command("sync", cmd_sync, writes=True)
    p.add_argument("--refresh-settings", action="store_true")
    p.add_argument("--root", help="the repository, when it is not the one this run recorded")
    command("next", cmd_next)
    command("plan-record", cmd_plan_record, writes=True)
    p = command("review-decisions", cmd_review_decisions, writes=True)
    p.add_argument("--impact", required=True)
    p.add_argument("--defer", action="append", default=[])
    p = command("backup", cmd_backup, writes=True)
    p.add_argument("--remote", required=True)
    p.add_argument("--branch", required=True)
    p.add_argument("--commit", required=True)
    p = command("record", cmd_record, writes=True)
    p.add_argument("--kind", choices=("directive", "correction", "delivery", "cancel", "release-lead"), required=True)
    p.add_argument("--principal", required=True)
    p.add_argument("--source-ref", required=True)
    p.add_argument("--authenticated", action="store_true")
    p.add_argument("--text", required=True)
    for name, func in (("reserve", cmd_reserve), ("release", cmd_release)):
        p = command(name, func, writes=True)
        p.add_argument("--task", required=True)
        if name == "reserve":
            p.add_argument("--reuse", metavar="HANDLE",
                           help="the finished agent, still open, that you will give this task to; it takes the slot "
                                "that agent holds")
    p = command("dispatch", cmd_dispatch, writes=True)
    p.add_argument("--task", required=True)
    p.add_argument("--handle-id", required=True, help="the handle the launch tool returned, or the writer with --handle-kind lead")
    p.add_argument("--handle-kind", help="the harness's name for the agent, as next lists under agents, or lead for the "
                                         "lead's own work; defaults to the harness's one owner-kind agent")
    p.add_argument("--model", help="the model the agent runs on, when it differs from the plan")
    p.add_argument("--branch")
    p.add_argument("--start-commit", help="the commit the agent started from, when not what startingRef names now")
    p.add_argument("--where", help="where the agent works, such as a worktree path, its own orb or this checkout")
    p.add_argument("--route", choices=("shared", "push", "transfer"),
                   help="how the starting work reached it: it shares your checkout, a pushed branch, or the harness's "
                        "file transfer")
    p.add_argument("--collect", choices=("report", "wait", "check"),
                   help="how you learn its result: it reports back, you wait on the call, or you must check it")
    p.add_argument("--brief", metavar="FILE",
                   help="the file holding the brief you sent the agent, unedited; required unless --handle-kind lead")
    p = command("inspect", cmd_inspect, writes=True)
    p.add_argument("--task", required=True, action="append",
                   help="a running task whose agent you just inspected; repeat for each one you saw in the same state")
    p.add_argument("--state", required=True, choices=INSPECTED,
                   help="what the harness showed: working (mid-turn), idle (its turn ended and no handoff came), "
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
    p = command("note", cmd_note, writes=True)
    p.add_argument("--message", required=True)
    p = command("status", cmd_status)
    p.add_argument("--out")
    p.add_argument("--link-prefix", help="URL that a thread handle is appended to, such as https://ampcode.com/threads")
    p = command("adopt", cmd_adopt, writes=True)
    p.add_argument("--handle-id", required=True, help="an open agent that belongs to this work and that no dispatch recorded")
    p.add_argument("--handle-kind", help="the harness's name for the agent; defaults to its one owner-kind agent")
    p.add_argument("--note", required=True, help="what the agent did and where its work is, in one sentence")
    p = command("close", cmd_close, writes=True)
    p.add_argument("--handle-id", required=True, help="the agent you closed with the harness's own tool, as next lists it")
    p.add_argument("--owner-agreed", action="store_true",
                   help="the owner agreed to closing it: needed when authority says to ask, and for an adopted agent")
    command("report", cmd_report)
    p = sub.add_parser("leads", help="for harness hooks: a pointer to each unsettled run this handle leads")
    p.add_argument("--root", default=".", help="the repository that holds .orchestrate/")
    p.add_argument("--handle", help="the lead's handle; without it, every unsettled run")
    p.add_argument("--paths", action="store_true", help="print only each run's workspace path, one per line")
    p.add_argument("--store", help="the lead's store, to report a lead whose record is gone; defaults to ORCHESTRATE_STORE")
    p.add_argument("--hook", metavar="HARNESS", help="the harness whose hook asks, named in the resume command it prints")
    p.set_defaults(func=cmd_leads)
    p = sub.add_parser("resume", help="the lead's resume card, also with no run open; run it first after any restart")
    p.add_argument("--root", default=".", help="the folder that holds .orchestrate/")
    p.add_argument("--handle", required=True, help="the lead's own handle")
    p.add_argument("--store", help="the lead's store; defaults to the one its record names, then ORCHESTRATE_STORE")
    p.add_argument("--hook", metavar="HARNESS", help="set when a hook's pointer brought you here, to record it works")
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
    p.add_argument("--partial", action="store_true", help="the listing missed pages or workers the host could not show")
    p.add_argument("--scope", default="workers", help="workers for every related worker, or handle:<id> for one")
    p.add_argument("--fresh-minutes", type=int, default=15, help="how long the observation may be relied on")
    p.add_argument("--observed-at", help="when the host showed it, when that was not now")
    p.add_argument("--pages", type=int, default=1, help="how many pages the listing took")
    p = command("grant", cmd_grant, writes=True)
    p.add_argument("--recipient", help="the new handle authorized to take over this leadership")
    p.add_argument("--principal")
    p.add_argument("--action", help=f"one of {', '.join(sibling('lifecycle').GUARDED)}, or * for all")
    p.add_argument("--target", help="a handle, run ID or other target; a trailing * covers a prefix")
    p.add_argument("--source-channel", help="owner-direct or host-rule carry authority; relay, handoff, summary, "
                                            "note and copied are quoted as evidence")
    p.add_argument("--source-ref", required=True, help="the message the grant came from")
    p.add_argument("--authenticated", action="store_true", help="the host authenticated the message's sender")
    p.add_argument("--deny", action="store_true", help="a prohibition, which wins over every grant")
    p.add_argument("--until", help="when the grant expires")
    p.add_argument("--revoke", metavar="GRANT", help="revoke a recorded grant")
    p = command("effect", cmd_effect, writes=True)
    p.add_argument("--intend", metavar="ACTION", help="save the intent of an effect before it runs")
    p.add_argument("--commit", help="full local commit ID for a push to a named target")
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
    p.add_argument("--review", help="with retained: when to look at it again")
    p = command("except", cmd_except, writes=True)
    p.add_argument("--task", required=True)
    p.add_argument("--reason", required=True)
    p = command("transfer", cmd_transfer, writes=True)
    p.add_argument("--from", dest="from_writer", required=True)
    p.add_argument("--grant", required=True, help="the owner's transfer grant on this run")
    p.add_argument("--checkpoint", required=True, help="the checkpoint reconcile printed, after you verified it")

    args = parser.parse_args(argv)
    if not args.command:
        print(__doc__)
        return 2
    if args.command == "leads":
        try:
            text = args.func(args)
        except Exception as err:  # silence would hide a lead; the hook passes this on
            text = f"Orchestrating-work recovery fault: run.py leads failed ({err.__class__.__name__}: {err})."
        if text:
            print(text)
        return 0
    try:
        out = args.func(args)
        if args.command in ("resume", "checkpoint", "restore", "import"):
            print(json.dumps(out, indent=2 if args.command != "resume" else None, ensure_ascii=False))
            return 0
        out["rules"] = standing_rules(args.workspace)
        print(json.dumps(out, indent=2))
        return 0
    except (Refusal, lifecycle().LifecycleError, sibling("persistence").Refusal) as err:
        if not hasattr(args, "workspace"):
            print(f"error: {err}", file=sys.stderr)
            return 1
        if getattr(err, "report", None) is not None:
            print(json.dumps({**err.report, "rules": standing_rules(args.workspace)}, indent=2))
        print(f"error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
